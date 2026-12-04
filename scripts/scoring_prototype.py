"""Throwaway prototype: checks the planned scoring maths against the real Data_Pack."""

import csv
import json
import math
import re
import sys
import unicodedata
import zlib
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from jsonschema import Draft202012Validator, FormatChecker
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

DP = Path(sys.argv[1])
P = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
rows = lambda p: list(csv.DictReader(open(DP / p, encoding="utf-8")))

# ---------- 1. schema validation of invalid_ingest ----------
schema = json.load(open(DP / "schemas/dma_metrics.schema.json"))
val = Draft202012Validator(schema, format_checker=FormatChecker())
master = {r["dma_id"]: r for r in rows("samples/dma_master.csv")}
print("== invalid_ingest.csv")
for i, r in enumerate(rows("samples/invalid_ingest.csv"), 2):
    rec, coerce = (
        {
            "dma_id": r["dma_id"],
            "ts": r["ts"],
            "data_quality_flags": r["data_quality_flags"].split("|"),
        },
        [],
    )
    for k in ("metered_consumption_kl", "night_flow_kl_h", "inflow_kl"):
        try:
            rec[k] = float(r[k])
        except ValueError:
            coerce.append(f"{k}:not_a_number")
    schema_err = [e.validator + ":" + "/".join(map(str, e.path)) for e in val.iter_errors(rec)]
    ref = [] if rec["dma_id"] in master else ["dma_id:not_in_master"]
    print(f" line {i}: schema={schema_err or '-'} coerce={coerce or '-'} referential={ref or '-'}")


# ---------- 2. metrics + generated baseline ----------
def gen_baseline(dma, anchor):
    rng = np.random.default_rng(zlib.crc32(dma.encode()))
    out, al0 = [], anchor["i"] - anchor["c"]
    for d in range(28, 0, -1):
        c = anchor["c"] * (1 + rng.normal(0, 0.005))
        out.append(
            dict(
                ts=anchor["ts"] - timedelta(days=d),
                c=c,
                n=anchor["n"] * (1 + rng.normal(0, 0.007)),
                i=c + al0 * (1 + rng.normal(0, 0.05)),
                flags=["ok"],
                gen=True,
            )
        )
    return out


def load_metrics(extra=()):
    m = {}
    for src in ("samples/dma_metrics.csv",) + tuple(extra):
        for r in rows(src):
            m.setdefault(r["dma_id"], []).append(
                dict(
                    ts=P(r["ts"]),
                    c=float(r["metered_consumption_kl"]),
                    n=float(r["night_flow_kl_h"]),
                    i=float(r["inflow_kl"]) if r.get("inflow_kl") else None,
                    flags=r["data_quality_flags"].split("|"),
                    gen=False,
                )
            )
    for d, rs in m.items():
        rs.sort(key=lambda x: x["ts"])
        m[d] = gen_baseline(d, rs[0]) + rs
        assert all(x["n"] < x["i"] / 24 for x in m[d] if x["i"]), d
    return m


med = lambda v: float(np.median(v))


def temporal(rs, as_of):
    cur = [x for x in rs if x["ts"] <= as_of][-1]
    day = cur["ts"].replace(hour=0, minute=0)
    base = [x for x in rs if day - timedelta(days=31) <= x["ts"] < day - timedelta(days=3)]
    bn, bc, bi = (
        med([x["n"] for x in base]),
        med([x["c"] for x in base]),
        med([x["i"] for x in base]),
    )
    bal = med([x["i"] - x["c"] for x in base])
    nf, cd, idl = cur["n"] / bn - 1, cur["c"] / bc - 1, cur["i"] / bi - 1
    al = cur["i"] - cur["c"]
    alx = al - bal
    alp = alx / bi
    # one-sided CUSUM on standardised night flow over the last 7 daily rows (k=0.5, h=5)
    sd = max(1.4826 * med([abs(x["n"] - bn) for x in base]), 0.005 * bn)
    S = 0.0
    for x in [x for x in rs if x["ts"] <= day and x["ts"] > day - timedelta(days=7)]:
        S = max(0.0, S + (x["n"] - bn) / sd - 0.5)
    ls = 0.5 * min(1, max(0, nf / 0.15)) + 0.5 * min(1, max(0, alp / 0.05))
    if cd >= 0.10 and abs(idl) < 0.02 and abs(nf) < 0.03 and al < 0:
        pat = "billing_artifact"
    elif ls >= 0.25 and cd >= 0.05 and idl >= 0.05:
        pat = "loss_plus_demand"
    elif ls >= 0.25:
        pat = "suspected_physical_loss"
    elif cd >= 0.05 and idl >= 0.05 and abs(nf) < 0.03:
        pat = "demand_surge"
    else:
        pat = "normal"
    s = ls if ls >= 0.25 else (0.0 if ls >= 0.10 else -0.5)
    band = sorted([max(0, alx), max(0, (cur["n"] - bn) * 24)])
    return dict(
        pat=pat,
        s=round(s, 3),
        nf=round(nf * 100, 1),
        cd=round(cd * 100, 1),
        idl=round(idl * 100, 1),
        al=round(al, 1),
        alx=round(alx, 1),
        cusum=round(S, 1),
        band=[round(b) for b in band],
        real_days=sum(1 for x in rs if not x["gen"] and x["ts"] < day),
        ts=cur["ts"],
    )


# ---------- 3. citizen NLP ----------
BN_DIG = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def norm(t):
    t = unicodedata.normalize("NFC", t).translate(BN_DIG).lower()
    t = re.sub("[‌‍]", "", t)
    return re.sub(r"[^\wঀ-৿]+", " ", t).strip()


SYM = {
    "no_water": [
        r"পানি নেই",
        r"পানি নাই",
        r"পানি আসে না",
        r"no water",
        r"\bdry\b",
        r"pani na[iy]",
        r"pani nei",
    ],
    "low_pressure": [r"চাপ.{0,12}কম", r"low pressure", r"pani kom", r"trickle", r"cha+p kom"],
    "off_topic_waterlogging": [r"জলাবদ্ধতা", r"waterlogging"],
}


def symptom(t):
    hits = [k for k, pats in SYM.items() if any(re.search(p, t) for p in pats)]
    if not hits:
        return "vague"
    return hits[0] if len(hits) == 1 else "ambiguous"


def lang(t):
    bn = sum("ঀ" <= ch <= "৿" for ch in t)
    la = sum("a" <= ch <= "z" for ch in t)
    if bn and la / (bn + la) < 0.2:
        return "bn"
    if bn:
        return "mixed"
    return (
        "banglish" if set(t.split()) & {"e", "pani", "kom", "nai", "nei", "matro", "chap"} else "en"
    )


gaz = {}
for r in rows("samples/landmark_gazetteer.csv"):
    for a in [r["landmark"]] + r["aliases"].split("|"):
        gaz.setdefault(norm(a), set()).add(r["dma_id"])


def resolve(r):
    if r["dma_id_hint"] in master:
        return r["dma_id_hint"], "hint"
    c = gaz.get(norm(r["landmark"]), set())
    if len(c) == 1:
        return next(iter(c)), "landmark"
    t = norm(r["text"])
    c = set().union(
        *[v for k, v in gaz.items() if re.search(rf"(?<!\w){re.escape(k)}(?!\w)", t)] or [set()]
    )
    return (
        (next(iter(c)), "text_alias") if len(c) == 1 else (None, "ambiguous" if c else "unresolved")
    )


CH = {"call_center": 1.0, "ward_booth": 1.0, "app": 0.8, "social": 0.5}
SW = {
    "no_water": 1.0,
    "low_pressure": 1.0,
    "ambiguous": 0.5,
    "vague": 0.3,
    "off_topic_waterlogging": 0.0,
}


def citizen(reports, dma, as_of, verbose=False):
    rs = [
        r for r in reports if r["_dma"] == dma and as_of - timedelta(hours=24) < P(r["ts"]) <= as_of
    ]
    if not rs:
        return dict(s=0.0, raw=0, groups=0, n_eff=0.0)
    ids = {r["report_id"]: r for r in rs}
    key = {
        r["report_id"]: (ids[r["duplicate_of"]]["_sym"] if r["duplicate_of"] in ids else r["_sym"])
        for r in rs
    }
    groups = {}
    for r in rs:
        groups.setdefault(key[r["report_id"]], []).append(r)
    n_eff = sum(max(CH[r["channel"]] for r in g) * SW[k] for k, g in groups.items())
    if verbose:
        for k, g in groups.items():
            print("   group", k, [r["report_id"][-4:] + ":" + r["channel"] for r in g])
    return dict(
        s=round(min(1.0, n_eff / 3), 3),
        raw=len(rs),
        groups=len(groups),
        n_eff=round(n_eff, 2),
        social=round(sum(r["channel"] == "social" for r in rs) / len(rs), 2),
    )


def load_reports(extra=()):
    out = []
    for src in ("samples/citizen_reports.csv",) + tuple(extra):
        for r in rows(src):
            r["_n"] = norm(r["text"])
            r["_sym"] = symptom(r["_n"])
            r["_lang"] = lang(r["_n"])
            r["_dma"], r["_how"] = resolve(r)
            out.append(r)
    return out


# ---------- 4. hydraulic ----------
SEV = {"low": 0.3, "medium": 0.6, "high": 0.9}
WOT = {
    "suspected_leak": 1.0,
    "pressure_survey": 0.6,
    "meter_audit": 0.0,
    "illegal_connection_review": 0.0,
}
pev, wos = rows("samples/pressure_events.csv"), rows("samples/work_orders.csv")


def hydraulic(dma, as_of, closed=()):
    ev = [e for e in pev if e["dma_id"] == dma and P(e["ts_start"]) <= as_of]
    p = 0.0
    for e in ev:
        age = (
            0
            if not e["ts_end"] or P(e["ts_end"]) > as_of
            else (as_of - P(e["ts_end"])).total_seconds() / 3600
        )
        p = max(
            p,
            SEV[e["severity"]]
            * (1.0 if age == 0 else 0.7 if age <= 24 else 0.4 if age <= 72 else 0.0),
        )
    w = max(
        [
            min(1, (as_of - P(o["opened_at"])).total_seconds() / 86400 / 14) * WOT[o["type"]]
            for o in wos
            if o["dma_id"] == dma and o["status"] != "closed" and o["wo_id"] not in closed
        ]
        or [0.0]
    )
    has_sensor = any(e["dma_id"] == dma for e in pev)
    s = 0.6 * p + 0.4 * w
    if has_sensor and s < 0.05:
        s = -0.3
    return dict(s=round(s, 3), p=round(p, 2), wo=round(w, 2), sensor=has_sensor)


# ---------- 5. impact + fusion ----------
sites = rows("samples/critical_sites.csv")
SITEW = {"hospital": 1.0, "clinic": 0.8, "school": 0.6, "other": 0.3}


def impact(dma, band, closed=()):
    loss = min(1, (sum(band) / 2) / 200)
    site = min(1, sum(SITEW[s["site_type"]] for s in sites if s["dma_id"] == dma))
    pop = min(1, int(master[dma]["population_est"]) / 60000)
    sla = max(
        [
            max(0, 1 - float(o["sla_hours_remaining"]) / 168)
            for o in wos
            if o["dma_id"] == dma and o["status"] != "closed" and o["wo_id"] not in closed
        ]
        or [0.0]
    )
    return round(0.35 * loss + 0.25 * site + 0.15 * pop + 0.25 * sla, 3), dict(
        loss=round(loss, 2), site=site, pop=round(pop, 2), sla=round(sla, 2)
    )


W = dict(t=3.0, h=1.5, c=1.5)
B0 = -1.5
FLAGQ = {"ok": 1.0, "billing_batch": 1.0, "estimated": 0.8, "interpolated": 0.8, "stale": 0.6}
FEEDQ = {"live": 1.0, "stale": 0.6, "offline": 0.2}
band_of = lambda c: "high" if c >= 0.80 else "medium" if c >= 0.55 else "low"


def run(
    name, as_of, metrics_extra=(), report_extra=(), feed=None, flag_overlay=None, closed=(), down=()
):
    feed, flag_overlay = feed or {}, flag_overlay or {}
    M, R = load_metrics(metrics_extra), load_reports(report_extra)
    out = []
    for d in master:
        t, h, c = temporal(M[d], as_of), hydraulic(d, as_of, closed), citizen(R, d, as_of)
        st, sh, sc = (
            (0 if "t" in down else t["s"]),
            (0 if "h" in down else h["s"]),
            (0 if "c" in down else c["s"]),
        )
        risk = 1 / (1 + math.exp(-(B0 + W["t"] * st + W["h"] * sh + W["c"] * sc)))
        imp, parts = impact(d, t["band"], closed)
        pri = 100 * risk * (0.5 + 0.5 * imp)
        flags = flag_overlay.get(d) or [x for x in M[d] if x["ts"] == t["ts"]][0]["flags"]
        qt = math.prod(FLAGQ[f] for f in flags) * (1.0 if t["real_days"] >= 3 else 0.8)
        fs = feed.get(d, "live" if h["sensor"] else None)
        qh = FEEDQ[fs] if fs else 0.4
        qc = 1.0
        if "t" in down:
            qt = 0
        if "h" in down:
            qh = 0
        if "c" in down:
            qc = 0
        conflict = sc >= 0.5 and st <= 0 and qt >= 0.8
        if conflict:
            qh *= 0.5
        conf = 0.5 * qt + 0.25 * qh + 0.25 * qc
        caps = []
        if conflict:
            conf = min(conf, 0.54)
            caps.append("C1_conflict<=0.54")
        if "stale" in flags or fs == "stale":
            conf = min(conf, 0.79)
            caps.append("stale<=0.79")
        if fs == "offline":
            conf = min(conf, 0.54)
            caps.append("offline<=0.54")
        if t["real_days"] < 3:
            conf = min(conf, 0.79)
            caps.append("thin_history<=0.79")
        if down:
            conf = min(conf, 0.79)
            caps.append("role_down<=0.79")
        conf = min(conf, 0.90)
        out.append((pri, d, t, h, c, risk, imp, parts, conf, caps))
    out.sort(key=lambda x: -x[0])
    print(f"\n== {name}  as_of={as_of:%m-%d %H:%M}Z")
    for k, (pri, d, t, h, c, risk, imp, parts, conf, caps) in enumerate(out, 1):
        print(
            f" #{k} {d} P={pri:5.1f} risk={risk:.2f} imp={imp:.2f} conf={conf:.2f}/{band_of(conf):6s} | T {t['pat']}"
            f" s={t['s']} nf={t['nf']}% cons={t['cd']}% infl={t['idl']}% AL={t['al']}(x{t['alx']}) cusum={t['cusum']} band={t['band']}"
            f" | H s={h['s']} (p={h['p']},wo={h['wo']}) | C s={c['s']} raw={c['raw']} grp={c['groups']} neff={c['n_eff']} | {parts} {caps}"
        )


S = "scenarios/"
A0 = P("2025-12-01T16:14:00Z")
A1 = P("2025-12-01T18:00:00Z")
C = json.load(open(DP / S / "scenario_c_stale_pressure/pressure_feed_status.json"))
feedC = {s["dma_id"]: s["feed_status"] for s in C["sensors"]}
flagC = {o["dma_id"]: o["data_quality_flags"] for o in C["dma_metric_overlay"]}
B = dict(
    metrics_extra=(S + "scenario_b_report_flood/dma_metrics_overlay.csv",),
    report_extra=(S + "scenario_b_report_flood/citizen_reports_burst.csv",),
)
run("BASELINE", A0)
run("SCENARIO B", A1, **B)
run("SCENARIO C", A1, feed=feedC, flag_overlay=flagC)
run("SCENARIO B+C", A1, **B, feed=feedC, flag_overlay=flagC)
run(
    "SCENARIO A",
    P("2025-12-02T00:00:00Z"),
    metrics_extra=(S + "scenario_a_billing_spike/dma_metrics_overlay.csv",),
)
run(
    "SCENARIO D",
    P("2025-12-03T00:00:00Z"),
    metrics_extra=(S + "scenario_d_combined_stress/dma_metrics_overlay.csv",),
)
run(
    "SCENARIO E",
    P("2025-12-02T00:00:00Z"),
    metrics_extra=(S + "scenario_e_case_closure/dma_metrics_normalize.csv",),
    closed=("WO-8831",),
)
run("BASELINE, citizen role down", A0, down=("c",))

print("\n== report NLP detail (scenario B + baseline)")
R = load_reports(B["report_extra"])
for r in R:
    print(
        f" {r['report_id']:11s} label={r['language']:5s} detected={r['_lang']:8s} sym={r['_sym']:22s} dma={r['_dma']} via {r['_how']:10s} dup_of={r['duplicate_of'] or '-'}"
    )
citizen(R, "DMA-DHN-003", A1, verbose=True)
bt = [r for r in R if r["report_id"].startswith("RPT-B")]
X = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4)).fit_transform([r["_n"] for r in bt])
sim = cosine_similarity(X)
print(" char-ngram TF-IDF cosine vs RPT-B-0001:", [round(float(v), 2) for v in sim[0]])
print(" 'Mirpur' alone ->", resolve(dict(dma_id_hint="", landmark="", text="Mirpur e pani nai")))
print(
    " holdout BRD-005 night flow 14.2 vs 8.5 ->",
    round((14.2 / 8.5 - 1) * 100, 1),
    "% ; UTT-011 11.1 vs 11.2 ->",
    round((11.1 / 11.2 - 1) * 100, 1),
    "%",
)
print("\n== early detection check, GUL-014 only")
M = load_metrics()
for d in ("2025-11-28", "2025-11-29", "2025-11-30", "2025-12-01"):
    t = temporal(M["DMA-GUL-014"], P(d + "T12:00:00Z"))
    print(" ", d, t["pat"], "s=", t["s"], "nf%=", t["nf"], "ALx=", t["alx"], "cusum=", t["cusum"])
t = temporal(M["DMA-MDP-007"], P("2025-11-29T12:00:00Z"))
print(
    "  MDP-007 11-29",
    t["pat"],
    "s=",
    t["s"],
    "nf%=",
    t["nf"],
    "cons%=",
    t["cd"],
    "infl%=",
    t["idl"],
    "ALx=",
    t["alx"],
)
t = temporal(M["DMA-DHN-003"], P("2025-11-30T12:00:00Z"))
print(
    "  DHN-003 11-30", t["pat"], "s=", t["s"], "cons%=", t["cd"], "infl%=", t["idl"], "AL=", t["al"]
)
