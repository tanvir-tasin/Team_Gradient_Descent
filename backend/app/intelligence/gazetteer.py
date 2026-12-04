"""Resolving a citizen report to a DMA. Ambiguous mentions go to review; nothing is guessed."""

import math
import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz, process

from app.intelligence.contracts import DmaGeo, LandmarkIn, ReportIn
from app.intelligence.text import normalize


@dataclass
class Resolution:
    dma_id: str | None
    method: str  # hint | landmark | text_alias | coordinates | fuzzy | ambiguous | unresolved
    candidates: list[str] = field(default_factory=list)

    @property
    def needs_review(self) -> bool:
        return self.dma_id is None


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def _in_ring(lon: float, lat: float, ring: list[list[float]]) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:], strict=False):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


class Gazetteer:
    def __init__(
        self,
        landmarks: list[LandmarkIn],
        geos: list[DmaGeo],
        fuzzy_score: float = 88.0,
        nearest_centroid_km: float = 1.5,
    ) -> None:
        self.known = {g.dma_id for g in geos}
        self.geos = geos
        self.fuzzy_score = fuzzy_score
        self.nearest_centroid_km = nearest_centroid_km
        self.alias_to_dmas: dict[str, set[str]] = {}
        self.token_to_dmas: dict[str, set[str]] = {}
        for item in landmarks:
            for raw in (item.landmark, *item.aliases):
                alias = normalize(raw)
                if not alias:
                    continue
                self.alias_to_dmas.setdefault(alias, set()).add(item.dma_id)
                for token in alias.split():
                    if len(token) >= 4 and not token.isdigit():
                        self.token_to_dmas.setdefault(token, set()).add(item.dma_id)
        self._alias_patterns = {
            alias: re.compile(rf"(?<!\w){re.escape(alias)}(?!\w)") for alias in self.alias_to_dmas
        }

    def _from_text(self, text: str) -> tuple[set[str], set[str]]:
        """DMAs named by a full alias in the text, and the tokens those aliases cover."""
        matched = [a for a, pattern in self._alias_patterns.items() if pattern.search(text)]
        if not matched:
            return set(), set()
        # A longer alias is more specific: "mirpur 10" beats any shorter overlapping alias.
        longest = max(len(a) for a in matched)
        best = [a for a in matched if len(a) == longest]
        dmas = set().union(*(self.alias_to_dmas[a] for a in best))
        return dmas, {token for a in matched for token in a.split()}

    def _from_coordinates(self, lat: float, lon: float) -> str | None:
        for geo in self.geos:
            if geo.polygon and _in_ring(lon, lat, geo.polygon[0]):
                return geo.dma_id
        nearest = min(
            self.geos,
            key=lambda g: _haversine_km(lat, lon, g.centroid_lat, g.centroid_lon),
            default=None,
        )
        if nearest is None:
            return None
        distance = _haversine_km(lat, lon, nearest.centroid_lat, nearest.centroid_lon)
        return nearest.dma_id if distance <= self.nearest_centroid_km else None

    def resolve(self, report: ReportIn) -> Resolution:
        if report.dma_id_hint and report.dma_id_hint in self.known:
            return Resolution(report.dma_id_hint, "hint")

        landmark = normalize(report.landmark or "")
        text = normalize(report.text)
        candidates: set[str] = set()

        if landmark:
            exact = self.alias_to_dmas.get(landmark, set())
            if len(exact) == 1:
                return Resolution(next(iter(exact)), "landmark")
            candidates |= exact

        named, covered = self._from_text(f"{landmark} {text}".strip())
        if len(named) == 1:
            return Resolution(next(iter(named)), "text_alias")
        candidates |= named

        if report.lat is not None and report.lon is not None:
            located = self._from_coordinates(report.lat, report.lon)
            if located:
                return Resolution(located, "coordinates")

        if landmark and not candidates:
            # A misspelt landmark is accepted only if every close alias agrees on the DMA and
            # the numbers match exactly: "Mirpur 11" must not become Mirpur 10 or Mirpur 12.
            digits = sorted(t for t in landmark.split() if t.isdigit())
            close = [
                alias
                for alias, _, _ in process.extract(
                    landmark,
                    list(self.alias_to_dmas),
                    scorer=fuzz.ratio,
                    score_cutoff=self.fuzzy_score,
                    limit=None,
                )
                if sorted(t for t in alias.split() if t.isdigit()) == digits
            ]
            fuzzy = set().union(*(self.alias_to_dmas[a] for a in close)) if close else set()
            if len(fuzzy) == 1:
                return Resolution(next(iter(fuzzy)), "fuzzy")
            candidates |= fuzzy

        # An incomplete mention ("Mirpur") can mean several DMAs. Collect them; do not pick one.
        for token in f"{landmark} {text}".split():
            if token not in covered:
                candidates |= self.token_to_dmas.get(token, set())
        if candidates:
            return Resolution(None, "ambiguous", sorted(candidates))
        return Resolution(None, "unresolved")
