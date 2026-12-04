"""Build docs/architecture.html: the four-page architecture diagram set.

Print it to docs/ARCHITECTURE.pdf with any Chromium (A4 landscape, backgrounds on), e.g.
    chromium --headless --print-to-pdf=docs/ARCHITECTURE.pdf --no-pdf-header-footer docs/architecture.html
Everything is drawn as SVG from the helpers below, so a change to a box is a one-line edit.
"""

import base64
import textwrap
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "frontend/node_modules/@fontsource-variable"
W, H = 1300, 760

INK, DEEP, SKY, MINT, CREAM = "#1d3b5c", "#3368a0", "#66a3bf", "#c8dfdb", "#f2efe7"
MUTED, LINE, CARD = "#5b7089", "#b9c9c6", "#ffffff"
OK, OK_SOFT, WARN, WARN_SOFT, RISK, RISK_SOFT = "#1f7a4d", "#e3f1ea", "#9a6a00", "#fdf0d2", "#b3261e", "#fde7e4"

KIND = {  # fill, stroke, title colour, text colour
    "node": (CARD, LINE, INK, MUTED),
    "accent": (DEEP, DEEP, "#ffffff", "#dbe8f3"),
    "soft": ("#e6f1ef", MINT, INK, MUTED),
    "sky": ("#e3eff5", SKY, INK, MUTED),
    "ok": (OK_SOFT, "#9fd0b6", OK, "#2f5d47"),
    "warn": (WARN_SOFT, "#e6c876", WARN, "#6b5210"),
    "risk": (RISK_SOFT, "#eeb0aa", RISK, "#7c2f29"),
    "db": ("#eef3f8", DEEP, INK, MUTED),
}


def wrap(text: str, width_px: float, size: float) -> list[str]:
    return textwrap.wrap(text, max(6, int(width_px / (size * 0.47)))) or [""]


class Svg:
    def __init__(self) -> None:
        self.out: list[str] = []
        self.late: list[str] = []  # labels, drawn above every line

    def add(self, s: str) -> None:
        self.out.append(s)

    def text(self, x, y, s, size=11, fill=MUTED, weight=400, anchor="start", late=False, rotate=None) -> None:
        tr = f' transform="rotate({rotate} {x} {y})"' if rotate is not None else ""
        el = f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" text-anchor="{anchor}"{tr}>{escape(s)}</text>'
        (self.late if late else self.out).append(el)

    def box(self, x, y, w, h, title, body="", kind="node", size=11, title_size=13, pad=10, icon=False, top=False):
        fill, stroke, tcol, bcol = KIND[kind]
        lines = [ln for part in ([body] if isinstance(body, str) else body) if part for ln in wrap(part, w - 2 * pad, size)]
        titles = wrap(title, w - 2 * pad, title_size * 1.08) if title else []
        need = len(titles) * (title_size + 3) + len(lines) * (size + 3.5)
        if need > h - 6:
            print(f"overflow: {title!r} needs {need:.0f} of {h}")
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{fill}" stroke="{stroke}" stroke-width="1.3"/>')
        ty = (y + pad + 2 if top else y + (h - need) / 2) + (title_size if titles else size) - 1
        for t in titles:
            self.text(x + pad, ty, t, title_size, tcol, 650)
            ty += title_size + 3
        ty += 0.5
        for ln in lines:
            self.text(x + pad, ty, ln, size, bcol)
            ty += size + 3.5
        if icon:
            self.cyl(x + w - 19, y + h - 17, 12, 11, small=True)
        return (x, y, w, h)

    def group(self, x, y, w, h, label, tone=DEEP, fill="#f7faf9"):
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{fill}" stroke="{tone}" stroke-opacity=".45" stroke-width="1.3" stroke-dasharray="5 4"/>')
        lw = len(label) * 6.1 + 18
        self.add(f'<rect x="{x + 12}" y="{y - 10}" width="{lw}" height="20" rx="10" fill="{tone}"/>')
        self.text(x + 21, y + 4, label, 10.5, "#fff", 600)

    def stage(self, x, y, n, label):
        self.add(f'<circle cx="{x + 11}" cy="{y + 11}" r="11" fill="{INK}"/>')
        self.text(x + 11, y + 15.5, str(n), 12, "#fff", 700, "middle")
        self.text(x + 29, y + 15.5, label, 13.5, INK, 700)

    def cyl(self, x, y, w, h, small=False):
        ry = h * 0.16
        sw = 1 if small else 1.4
        f = "#dbe7f2" if small else "#eef3f8"
        self.add(
            f'<path d="M{x},{y + ry} v{h - 2 * ry} a{w / 2},{ry} 0 0 0 {w},0 v-{h - 2 * ry}" fill="{f}" stroke="{DEEP}" stroke-width="{sw}"/>'
            f'<ellipse cx="{x + w / 2}" cy="{y + ry}" rx="{w / 2}" ry="{ry}" fill="#fff" stroke="{DEEP}" stroke-width="{sw}"/>'
        )

    def arrow(self, pts, label=None, at=None, dashed=False, color=INK, head=True, rotate=None, width=1.6, start_dot=False, end_dot=False):
        d = "M" + " L".join(f"{x},{y}" for x, y in pts)
        dash = ' stroke-dasharray="5 4"' if dashed else ""
        marker = f' marker-end="url(#a{color[1:]})"' if head else ""
        self.add(f'<path d="{d}" fill="none" stroke="#fff" stroke-width="{width + 4}"/>')
        self.add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}"{dash}{marker} stroke-linejoin="round"/>')
        if start_dot:
            self.add(f'<circle cx="{pts[0][0]}" cy="{pts[0][1]}" r="3" fill="{color}"/>')
        if end_dot:
            self.add(f'<circle cx="{pts[-1][0]}" cy="{pts[-1][1]}" r="3" fill="{color}"/>')
        if label:
            x, y = at
            lw = len(label) * 5.35 + 10
            tr = f' transform="rotate({rotate} {x} {y})"' if rotate is not None else ""
            self.late.append(f'<g{tr}><rect x="{x - lw / 2}" y="{y - 8}" width="{lw}" height="15" rx="4" fill="#fff" stroke="{color}" stroke-opacity=".35" stroke-width=".8"/>'
                             f'<text x="{x}" y="{y + 3.4}" font-size="10" fill="{color}" font-weight="600" text-anchor="middle">{escape(label)}</text></g>')

    def chip(self, x, y, label, tone="soft", size=10.5, w=None):
        fill, stroke, tcol, _ = KIND[tone]
        w = w or len(label) * size * 0.56 + 16
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="20" rx="10" fill="{fill}" stroke="{stroke}"/>')
        self.text(x + w / 2, y + 14, label, size, tcol, 600, "middle")
        return w

    def render(self) -> str:
        colours = [INK, DEEP, WARN, RISK, OK, MUTED, SKY]
        defs = "".join(
            f'<marker id="a{c[1:]}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>'
            for c in colours
        )
        return f'<svg viewBox="-3 -12 {W + 6} {H + 16}" xmlns="http://www.w3.org/2000/svg"><defs>{defs}</defs>{"".join(self.out)}{"".join(self.late)}</svg>'


# --------------------------------------------------------------------------- page 1
def overview() -> str:
    s = Svg()
    s.stage(0, 0, 1, "Sources")
    s.stage(200, 0, 2, "Ingest and store")
    s.stage(612, 0, 3, "Decision intelligence")
    s.stage(960, 0, 4, "Operator application")

    s.group(200, 44, 390, 392, "api container · FastAPI")
    s.group(612, 44, 300, 392, "intelligence container · stateless", SKY, "#f4f9fb")
    s.group(960, 44, 340, 262, "api container · serving")
    s.group(960, 346, 340, 226, "frontend container · React + nginx", OK, "#f5faf7")

    # 1 sources
    for y, title, body in [
        (70, "Data pack samples", "9 files: metrics, reports, work orders, pressure, master data"),
        (160, "Scenario bundles", "A to E: billing spike, report flood, stale pressure, case closure"),
        (250, "Operator uploads", "CSV through the UI (coordinator, analyst)"),
    ]:
        s.box(0, y, 170, 76, title, body, "sky")
        s.arrow([(170, y + 38), (186, y + 38)], head=False)
    s.arrow([(186, 108), (186, 288)], head=False)
    s.arrow([(186, 116), (226, 116)])

    # 2 api: ingest and scoring preparation
    s.box(226, 70, 170, 92, "Ingest validation", ["1 coerce types", "2 JSON-schema check", "3 business rules"])
    s.box(226, 182, 170, 66, "Rejection log", "line number, reason codes, personal data redacted", "risk", icon=True)
    s.box(226, 266, 170, 66, "History extension", "28 generated days per DMA, labelled as generated", icon=True)
    s.box(226, 350, 170, 66, "Batch log", "received, accepted, duplicates, rejected", icon=True)
    s.arrow([(311, 162), (311, 182)], "rejected", (350, 172), color=RISK)
    s.box(408, 70, 174, 66, "Replay clock", "as_of = latest event time; data version bumps on change")
    s.box(408, 154, 174, 66, "Scoring request builder", "all data for as_of; one run at a time")
    s.box(408, 238, 174, 66, "Scoring client", "HTTP to /internal/score, 3 s timeout, circuit breaker")
    s.box(408, 350, 174, 66, "Fallback ranker", "plain arithmetic, confidence 0.40, manual review", "warn")
    s.arrow([(495, 136), (495, 154)])
    s.arrow([(495, 220), (495, 238)])
    s.arrow([(495, 304), (495, 350)], "on failure", (495, 327), dashed=True, color=WARN)

    # database
    s.cyl(226, 468, 170, 84)
    s.text(311, 512, "PostgreSQL 18", 13, INK, 650, "middle")
    s.text(311, 528, "data · snapshots · cases · audit", 10.5, MUTED, 400, "middle")
    s.arrow([(226, 140), (213, 140), (213, 452), (262, 452), (262, 470)], "accepted rows", (262, 452))
    s.arrow([(226, 299), (213, 299)], head=False, end_dot=True)
    s.arrow([(372, 470), (372, 452), (402, 452), (402, 187), (408, 187)], "current data", (380, 440))

    # 3 intelligence
    roles = [
        (70, "① Temporal", "flow against a 28-day baseline; CUSUM, anomaly vote"),
        (152, "② Hydraulic", "pressure events, work orders, sensor status"),
        (234, "③ Citizen", "EN, Bangla and Banglish reports; dedupe, landmarks"),
    ]
    s.arrow([(582, 271), (619, 271)], head=False)
    s.arrow([(619, 105), (619, 271)], head=False)
    for y, title, body in roles:
        s.box(630, y, 150, 70, title, body, size=10.5)
        s.arrow([(619, y + 35), (630, y + 35)])
        s.arrow([(780, y + 35), (798, y + 35)])
    s.box(798, 70, 102, 234, "Fusion policy", ["risk", "confidence + ceilings", "conflict rules C1 to C4", "review flag", "policy v1.0.0"], "accent", size=10.5)
    s.box(630, 318, 270, 52, "④ Impact and crew plan", "loss, critical sites, population, SLA → priority", size=10.5)
    s.box(630, 382, 270, 48, "⑤ Explainer", "alert text: English · বাংলা · Banglish", size=10.5)
    s.arrow([(849, 304), (849, 318)])
    s.arrow([(765, 370), (765, 382)])

    # 4 api serving + UI
    s.box(974, 70, 150, 66, "Ranking snapshots", "one per data version; past queues kept", icon=True)
    s.box(1138, 70, 148, 66, "Queue and DMA API", "rank, factors, evidence, policy version")
    s.box(974, 150, 150, 66, "Cases and audit", "assign → act → resolve or escalate; hash chain", icon=True)
    s.box(1138, 150, 148, 66, "Sign-in and roles", "JWT, Argon2, rate limit; four roles", icon=True)
    s.box(974, 230, 312, 56, "Context API", "map, night-flow series, asset graph, weather context")
    s.arrow([(1124, 103), (1138, 103)])
    s.arrow([(900, 406), (928, 406), (928, 103), (974, 103)], "scored queue", (928, 250), rotate=-90)
    s.arrow([(582, 383), (600, 383), (600, 456), (928, 456), (928, 406)], "fallback queue when intelligence is unreachable", (764, 456), dashed=True, color=WARN, head=False, end_dot=True)

    pages = ["Queue: list · map · matrix", "DMA record", "Cases and case record", "Data review and upload", "Overview dashboard", "Demo controls"]
    for i, name in enumerate(pages):
        s.box(974 + (i % 2) * 160, 372 + (i // 2) * 44, 152, 36, name, kind="node", title_size=11)
    s.box(974, 506, 312, 52, "Coordinator · Crew lead · Analyst · Admin", "each role sees only its own actions", "ok", title_size=12)
    s.arrow([(1272, 306), (1272, 346)], "JSON over /api (nginx proxy)", (1180, 321))

    # 5 monitoring
    s.stage(0, 590, 5, "Monitoring and evidence")
    s.add(f'<rect x="0" y="622" width="{W}" height="138" rx="14" fill="{CREAM}" stroke="{LINE}"/>')
    s.box(14, 640, 176, 102, "Structured JSON logs", "request id, fusion decisions, conflicts; personal data masked")
    s.box(226, 640, 170, 102, "Grafana 13", "Operations dashboard and Analysis dashboard, 35 panels")
    s.box(440, 640, 360, 102, "Prometheus 3", ["scrapes api and intelligence", "9 alert rules, e.g. FallbackRankerActive", "request latency, errors, rejects, role status"])
    s.box(836, 640, 204, 102, "Health endpoints", "/health per component and role; /readyz for the database")
    s.box(1060, 640, 226, 102, "Load test (Locust)", "50 concurrent operators: p95 22 ms, p99 66 ms, 0 errors in 4,765 requests", "ok")
    s.arrow([(500, 436), (500, 640)], "metrics", (500, 560), dashed=True, color=MUTED)
    s.arrow([(756, 436), (756, 640)], "metrics", (756, 560), dashed=True, color=MUTED)
    s.arrow([(440, 691), (396, 691)], color=MUTED)
    s.arrow([(311, 552), (311, 640)], "read-only views", (311, 596), color=MUTED)
    return s.render()


# --------------------------------------------------------------------------- page 2
def ingest() -> str:
    s = Svg()
    s.stage(0, 0, 1, "Every file takes the same path")
    steps = [
        (0, 160, "File or request", ["CSV, JSON or GeoJSON", "one batch per file"], "sky"),
        (200, 190, "1 · Coerce types", ["CSV text becomes numbers, dates and lists", "“abc” → not_a_number"], "node"),
        (430, 190, "2 · Schema check", ["the organisers' JSON schemas", "required, minimum, enum, format"], "node"),
        (660, 190, "3 · Business rules", ["the DMA must exist in the master list", "duplicates are skipped, not reloaded"], "node"),
        (890, 170, "Store", ["accepted rows, unchanged", "tagged with their batch"], "ok"),
        (1100, 200, "Trigger a re-score", ["replay clock moves to the latest event", "data version bumps; the next queue read re-scores"], "accent"),
    ]
    for x, w, title, body, kind in steps:
        s.box(x, 44, w, 116, title, body, kind, title_size=14)
    for a, b in [(160, 200), (390, 430), (620, 660), (850, 890), (1060, 1100)]:
        s.arrow([(a, 102), (b, 102)])
    s.box(200, 214, 650, 92, "Rejection log: a bad row is never dropped silently", [
        "Each rejected row keeps its file line number and reason codes: minimum:metered_consumption_kl · format:ts · not_in_master:dma_id · enum:data_quality_flags",
        "Report text and phone numbers are redacted before the row is stored. One bad row never blocks the good ones.",
    ], "risk", title_size=13.5)
    for x in (295, 525, 755):
        s.arrow([(x, 160), (x, 214)], "fails", (x, 187), color=RISK)
    s.box(890, 214, 410, 92, "Batch log, verified on the running stack", [
        "organisers' invalid_ingest.csv: received 6 · accepted 0 · rejected 6",
        "queue unchanged afterwards; a crew lead's upload is refused (403)",
    ], "soft", title_size=13.5)

    s.stage(0, 340, 2, "Source types")
    groups = [
        (0, 410, "Master data · replaced on reload", ["dma_master", "dma_boundaries (GeoJSON)", "critical_sites", "crews", "landmark_gazetteer"], "sky"),
        (440, 410, "Signals · appended, duplicates skipped", ["dma_metrics", "citizen_reports", "work_orders", "pressure_events"], "soft"),
        (880, 420, "Scenario documents · change existing state", ["pressure_feed_status → sensor status, stale flags (C)", "work_order_update → closes the linked case (E)"], "warn"),
    ]
    for x, w, title, chips, tone in groups:
        s.add(f'<rect x="{x}" y="378" width="{w}" height="112" rx="12" fill="#fff" stroke="{LINE}"/>')
        s.text(x + 14, 402, title, 13, INK, 650)
        cx, cy = x + 14, 418
        for c in chips:
            cw = len(c) * 10.5 * 0.56 + 16
            if cx + cw > x + w - 10:
                cx, cy = x + 14, cy + 28
            s.chip(cx, cy, c, tone)
            cx += cw + 8

    s.stage(0, 540, 3, "History extension: the starter data is too short to know what normal looks like")
    x0, bw = 14, 20.5
    for d in range(32):
        gen = d < 28
        s.add(f'<rect x="{x0 + d * (bw + 2)}" y="{604 if gen else 592}" width="{bw}" height="{38 if gen else 50}" rx="4" fill="{"#c5ced6" if gen else DEEP}"/>')
    s.text(x0, 596, "31 Oct", 10.5, MUTED)
    s.text(x0 + 27 * (bw + 2) + bw, 596, "27 Nov", 10.5, MUTED, anchor="end")
    s.text(x0 + 28 * (bw + 2), 584, "28 Nov to 1 Dec", 10.5, DEEP, 650)
    s.text(x0, 664, "28 generated days (grey), anchored on the DMA's earliest real day", 12, INK, 600)
    s.text(x0 + 28 * (bw + 2), 664, "real readings", 12, DEEP, 650)
    s.text(x0, 684, "Example: DMA-GUL-014. Every DMA gets 28 generated days before its own first real reading.", 11, MUTED)
    s.text(x0, 712, "Baseline window: 28 days with a 3-day gap, so a developing leak never becomes part of its own baseline.", 11, MUTED)
    s.box(760, 578, 540, 168, "Rules the generator follows", [
        "Noise sized from the real rows: night flow 0.7%, consumption 0.5%, apparent loss 5%.",
        "Seeded per DMA, so every run produces the same numbers.",
        "Never reads the ground_truth_tag column: the answer cannot leak in.",
        "224 generated rows (8 DMAs × 28 days) and 17 real rows; every generated row is flagged and drawn grey in the UI.",
        "Used only to set a baseline, never as evidence of a leak. Confidence is capped at 0.90 because of it.",
    ], "soft", title_size=13.5)
    return s.render()


# --------------------------------------------------------------------------- page 3
def intelligence() -> str:
    s = Svg()
    s.stage(0, 0, 1, "Three signal roles")
    s.stage(360, 0, 2, "Fusion policy")
    s.stage(890, 0, 3, "Impact, priority, plan")
    roles = [
        (44, "① Temporal · flow readings", ["Compares each day with a 28-day baseline.", "Patterns: night-flow drift, step, widening apparent loss, billing artifact, demand surge.", "Methods: robust z-score (MAD), CUSUM, Isolation Forest vote."]),
        (188, "② Hydraulic · pressure and field", ["Pressure events weighted by severity and recency; work orders by type and age.", "Quality follows the sensor feed: live 1.0, stale 0.6, offline 0.2."]),
        (332, "③ Citizen · reports", ["English, Bangla and Banglish text; symptom classified.", "Near-duplicates merged (TF-IDF cosine ≥ 0.9); landmark matched to a DMA.", "Channel weight: call centre 1.0, app 0.8, social 0.5."]),
    ]
    for y, title, body in roles:
        s.box(0, y, 300, 128, title, body, size=10.5, title_size=13.5)
        s.arrow([(300, y + 64), (360, y + 64)])
    s.text(0, 478, "Each arrow carries the role contract: signal (−1 to +1) and quality (0 to 1),", 10.5, MUTED)
    s.text(0, 493, "plus patterns, evidence and gaps. A failed role is isolated; the others carry on.", 10.5, MUTED)

    s.add(f'<rect x="360" y="44" width="480" height="416" rx="14" fill="#eef3f8" stroke="{DEEP}" stroke-width="1.4"/>')
    s.box(376, 60, 448, 86, "Risk · how likely is a leak?", ["risk = logistic(−1.5 + 3.0·T + 1.5·H + 1.5·C)", "Flow evidence weighs double. Reports alone can never push risk above 0.50."], title_size=13.5)
    s.box(376, 158, 448, 152, "Confidence · how far can we trust that?", ["0.50·qT + 0.25·qH + 0.25·qC, then the lowest ceiling that applies:"], title_size=13.5, top=True)
    for i, (cap, tone, why) in enumerate([("0.90", "ok", "always: the baseline is generated data"), ("0.79", "warn", "stale data, thin history or a missing role → never High"), ("0.54", "risk", "conflict, offline sensor, fallback, ingest down → always Low")]):
        s.chip(388, 214 + i * 25, cap, tone, 11, 46)
        s.text(442, 228 + i * 25, why, 10.5, INK)
    s.text(388, 301, "Bands: High ≥ 0.80 · Medium ≥ 0.55 · Low below", 10.5, MUTED)
    s.box(376, 322, 448, 126, "Conflict rules · any hit forces human review", [
        "C1  many reports, but flow is flat",
        "C2  billing-batch flag, but night flow is up",
        "C3  significant pressure event, but flow is flat",
        "C4  work order closed as fixed, but the loss persists",
    ], "warn", title_size=13.5)
    s.arrow([(840, 150), (890, 150)], "risk", (865, 138))
    s.arrow([(840, 300), (866, 300), (866, 430), (890, 430)], "confidence, review", (866, 366), rotate=-90)

    s.box(890, 44, 410, 150, "④ Impact · if it is real, how much does it matter?", ["impact = weighted sum of four parts, each 0 to 1"], title_size=13.5, top=True)
    for i, (name, pct) in enumerate([("water lost", 35), ("critical sites", 25), ("SLA urgency", 25), ("population", 15)]):
        y = 112 + i * 19
        s.text(904, y + 9, name, 10.5, INK)
        s.add(f'<rect x="990" y="{y}" width="240" height="10" rx="5" fill="#e8eef0"/><rect x="990" y="{y}" width="{240 * pct / 35 * 0.9:.0f}" height="10" rx="5" fill="{WARN}"/>')
        s.text(1242, y + 9, f"{pct}%", 10.5, INK, 650)
    s.box(890, 208, 410, 66, "priority = 100 × risk × (0.5 + 0.5 × impact)", "Impact can double a priority; it cannot create one where there is no risk.", "accent", title_size=14)
    s.arrow([(1095, 194), (1095, 208)])
    s.box(890, 290, 410, 58, "Ranked queue", "highest priority first; ties go to the tighter SLA", title_size=13.5)
    s.arrow([(1095, 274), (1095, 290)])
    s.box(890, 362, 410, 92, "Crew plan · advisory only", ["Free crew slots matched to items by assignment optimisation (Hungarian method).", "No crew is suggested for an item that needs review. Nothing is ever dispatched."], "ok", title_size=13.5)
    s.arrow([(1095, 348), (1095, 362)])
    s.box(890, 468, 410, 50, "⑤ Explainer", "templates that quote stored evidence: EN · বাংলা · Banglish", size=10.5)
    s.arrow([(1095, 454), (1095, 468)])

    s.stage(0, 530, 4, "Worked example and verified outcomes")
    s.add(f'<rect x="0" y="562" width="{W}" height="198" rx="14" fill="{CREAM}" stroke="{LINE}"/>')
    s.text(16, 586, "DMA-GUL-014, Mohammadpur Beribadh, at baseline", 13, INK, 650)
    chain = [("flow +2.98", "node"), ("pressure +1.11", "node"), ("reports +0.40", "node"), ("risk 0.95", "accent"), ("impact 0.653", "warn"), ("priority 78.7", "accent"), ("confidence 0.90 · High", "ok"), ("rank #1", "accent")]
    x = 16
    for i, (label, kind) in enumerate(chain):
        w = len(label) * 7.0 + 22
        s.box(x, 598, w, 34, label, kind=kind, title_size=12)
        if i < len(chain) - 1:
            s.arrow([(x + w, 615), (x + w + 16, 615)], color=MUTED, width=1.3)
        x += w + 16
    cols = [(16, "Situation"), (300, "What the queue shows"), (800, "Why")]
    for cx, label in cols:
        s.text(cx, 660, label, 10.5, MUTED, 650)
    rows = [
        ("B · report flood (80% social)", "Dhanmondi #3, priority 8.5, confidence 0.54 Low, review", "C1 fires: 10 reports (4 distinct) against flat flow"),
        ("C · stale pressure feed", "GUL-014 keeps #1; confidence 0.90 → 0.64 Medium, degraded", "ceiling 0.79 applies only to the affected DMAs"),
        ("Citizen role switched off", "queue stays up; all items ≤ 0.75 Medium and marked for review", "a missing role caps confidence and is named on every item"),
        ("Intelligence service down", "fallback ranker, confidence 0.40 Low, no crew suggested", "the api cannot reach scoring; manual review on every item"),
    ]
    for i, (a, b, c) in enumerate(rows):
        y = 680 + i * 19
        s.add(f'<line x1="16" x2="{W - 16}" y1="{y - 13}" y2="{y - 13}" stroke="{LINE}" stroke-width=".8"/>')
        s.text(16, y, a, 11, INK, 600)
        s.text(300, y, b, 11, INK)
        s.text(800, y, c, 11, MUTED)
    return s.render()


# --------------------------------------------------------------------------- page 4
def operations() -> str:
    s = Svg()
    s.stage(0, 0, 1, "Deployment: one Docker Compose file, six containers")
    s.box(0, 150, 120, 76, "Browser", "operator on a laptop or phone", "sky")
    s.group(160, 44, 600, 316, "Compose network · published on 127.0.0.1 only")
    s.box(180, 150, 150, 76, "frontend :8080", "nginx serves the React build and proxies /api", "ok")
    s.box(390, 150, 150, 76, "api :8000", "ingest, queue, cases, sign-in; one process", "accent")
    s.box(596, 76, 150, 70, "intelligence", "stateless scoring; not published", "sky")
    s.cyl(596, 226, 150, 86)
    s.text(671, 272, "db · PostgreSQL", 12.5, INK, 650, "middle")
    s.text(671, 288, "not published", 10.5, MUTED, 400, "middle")
    s.box(390, 272, 150, 70, "prometheus :9090", "metrics and alert rules")
    s.box(180, 272, 150, 70, "grafana :3001", "dashboards; read-only database user")
    s.arrow([(120, 188), (180, 188)], "HTTP", (150, 176))
    s.arrow([(330, 188), (390, 188)], "/api", (360, 176))
    s.arrow([(540, 170), (568, 170), (568, 111), (596, 111)], "/internal/score", (568, 132), rotate=-90)
    s.arrow([(540, 206), (568, 206), (568, 269), (596, 269)], "SQL", (568, 240), rotate=-90)
    s.arrow([(465, 272), (465, 226)], "scrape", (465, 249), dashed=True, color=MUTED)
    s.arrow([(540, 300), (582, 300), (582, 136), (596, 136)], dashed=True, color=MUTED)
    s.arrow([(330, 307), (390, 307)], "PromQL", (360, 295), color=MUTED)
    s.arrow([(255, 342), (255, 352), (671, 352), (671, 312)], "read-only reporting views", (470, 352), color=MUTED)

    s.stage(800, 0, 2, "Delivery: every push is checked")
    steps = [
        ("Push to main", "", "sky", 40),
        ("CI · quality", "lint, type check, 167 tests against PostgreSQL", "node", 54),
        ("CI · safety", "dependency audit, static security scan, offline validation", "node", 54),
        ("CI · the real stack", "frontend build, clean Compose start, 30 smoke checks, dashboard check", "node", 66),
        ("CD · publish", "api and ui images pushed to GitHub Container Registry, tagged by commit", "ok", 66),
    ]
    y = 44
    for i, (title, body, kind, h) in enumerate(steps):
        s.box(800, y, 500, h, title, body, kind, title_size=13)
        if i < len(steps) - 1:
            s.arrow([(1050, y + h), (1050, y + h + 14)])
        y += h + 14

    s.stage(0, 392, 3, "Resilience: what happens when something fails")
    rows = [
        ("A feed goes stale or a sensor is offline", "Only the affected DMAs lose confidence; their rank is held, not dropped", "warn"),
        ("One role fails or is switched off", "The other roles are fused; confidence capped below High; every item reviewed", "warn"),
        ("Intelligence service unreachable", "Fallback ranker takes over; manual review; no crew suggested; alert fires", "risk"),
        ("Database unreachable", "Read-only queue from the last good copy; writes refused with 503", "risk"),
        ("Invalid rows in a file", "Rejected with reason codes and logged; good rows still load", "soft"),
        ("Low confidence or conflicting sources", "Human review required; the next step is “verify first”, never excavation", "soft"),
    ]
    for i, (cond, does, tone) in enumerate(rows):
        y = 426 + i * 55
        s.box(0, y, 236, 46, cond, kind=tone, title_size=11.5)
        s.arrow([(236, y + 23), (262, y + 23)], color=MUTED, width=1.3)
        s.box(262, y, 378, 46, "", does, "node", size=11)

    s.stage(680, 392, 4, "Case workflow: a person owns every decision")
    states = ["New", "Assigned", "Acknowledged", "In progress", "Resolved", "Closed"]
    x = 680
    pos = {}
    for i, name in enumerate(states):
        w = len(name) * 7.2 + 22
        kind = "ok" if name in ("Resolved", "Closed") else "accent" if i == 0 else "node"
        s.box(x, 440, w, 40, name, kind=kind, title_size=11.5, pad=9)
        pos[name] = (x, w)
        if i < len(states) - 1:
            s.arrow([(x + w, 460), (x + w + 18, 460)])
        x += w + 18
    s.box(770, 536, 190, 50, "Escalated", "from any open state: needs a decision", "risk", title_size=12)
    s.box(1010, 536, 240, 50, "Closed as false positive", "with a reason: billing, demand, duplicate reports", "warn", title_size=12)
    for name in ("Assigned", "Acknowledged", "In progress"):
        px, pw = pos[name]
        s.arrow([(px + pw / 2, 480), (px + pw / 2, 508), (865, 508), (865, 536)], color=RISK, dashed=True, head=name == "In progress")
    px, pw = pos["New"]
    s.arrow([(px + pw / 2, 480), (px + pw / 2, 520), (1130, 520), (1130, 536)], color=WARN, dashed=True)
    s.box(680, 612, 620, 136, "What makes it auditable", [
        "Every transition is appended to a hash-chained history: each event's hash covers the one before it, so an edit is detectable. The UI shows “Verified”.",
        "Role checks on every action: a coordinator assigns, a crew lead acknowledges and works, an analyst reviews data.",
        "Review-required items need a written note before a crew can be assigned.",
        "The history exports as CSV or JSON. Closing a work order (scenario E) closes its linked case and re-ranks the queue.",
    ], "soft", title_size=13.5)
    return s.render()


PAGES = [
    ("System overview", "From raw utility signals to a ranked, explained queue: ingest → roles → fusion → application → monitoring.", overview),
    ("Data ingest and history extension", "How a file becomes trusted data, what happens to bad rows, and how a baseline is built from four days of readings.", ingest),
    ("Decision intelligence and fusion", "Three signal roles feed one fusion policy; impact turns risk into priority; every number can be traced.", intelligence),
    ("Deployment, resilience and case workflow", "How it runs, how it is checked, how it degrades safely, and how a person stays in charge.", operations),
]


def font(name: str, file: str, rng: str = "") -> str:
    data = base64.b64encode((FONTS / file).read_bytes()).decode()
    unicode_range = f"unicode-range:{rng};" if rng else ""
    return f'@font-face{{font-family:"{name}";font-weight:100 900;src:url(data:font/woff2;base64,{data}) format("woff2");{unicode_range}}}'


def build() -> str:
    css = (
        font("Geist", "geist/files/geist-latin-wght-normal.woff2")
        + font("Noto Sans Bengali", "noto-sans-bengali/files/noto-sans-bengali-bengali-wght-normal.woff2", "U+0980-09FF")
        + f"""
@page{{size:A4 landscape;margin:0}}
*{{box-sizing:border-box}}
html,body{{margin:0;font-family:"Geist","Noto Sans Bengali",system-ui,sans-serif;color:{INK};-webkit-print-color-adjust:exact;print-color-adjust:exact}}
.page{{width:297mm;height:210mm;padding:9mm 11mm 7mm;display:flex;flex-direction:column;page-break-after:always;background:#fbfaf7;overflow:hidden}}
header{{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:1.5px solid {INK};padding-bottom:2.6mm;margin-bottom:4mm}}
.eyebrow{{font-size:8pt;letter-spacing:.08em;text-transform:uppercase;color:{DEEP};font-weight:650}}
h1{{font-size:19pt;margin:.6mm 0 .8mm;letter-spacing:-.01em}}
.sub{{font-size:9.5pt;color:{MUTED}}}
.no{{font-size:8.5pt;color:{MUTED};text-align:right;white-space:nowrap}}
.no b{{display:block;font-size:20pt;color:{INK};line-height:1}}
svg{{flex:1;width:100%;min-height:0}}
svg text{{font-family:"Geist","Noto Sans Bengali",system-ui,sans-serif}}
footer{{display:flex;gap:6mm;align-items:center;font-size:7.5pt;color:{MUTED};padding-top:2mm}}
footer i{{display:inline-block;width:8mm;border-top:1.6px solid {INK};vertical-align:middle;margin-right:1.5mm}}
footer i.d{{border-top-style:dashed;border-color:{MUTED}}}
footer span.r{{margin-left:auto}}
"""
    )
    pages = "".join(
        f'<section class="page"><header><div><div class="eyebrow">Water Loss &amp; Leak Prioritization Command Platform · Team Gradient Descent</div>'
        f'<h1>{escape(title)}</h1><div class="sub">{escape(sub)}</div></div><div class="no"><b>{i}</b>of {len(PAGES)} · Architecture</div></header>'
        f"{draw()}"
        f'<footer><span><i></i>data flow</span><span><i class="d"></i>metrics or failure path</span><span>cylinder mark: stored in PostgreSQL</span>'
        f'<span class="r">NSUCEC NeuraHack 2026 · fusion policy v1.0.0</span></footer></section>'
        for i, (title, sub, draw) in enumerate(PAGES, start=1)
    )
    return f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Architecture · Leak Prioritization Platform</title><style>{css}</style></head><body>{pages}</body></html>'


if __name__ == "__main__":
    target = ROOT / "docs" / "architecture.html"
    target.write_text(build(), encoding="utf-8")
    print(f"wrote {target}")
