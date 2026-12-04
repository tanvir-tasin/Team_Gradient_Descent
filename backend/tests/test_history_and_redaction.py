from datetime import UTC, datetime, timedelta

from app.core.redaction import mask_pii, redact_row
from app.ingest.history import BASELINE_DAYS, generate_baseline

ANCHOR = {
    "ts": datetime(2025, 11, 28, tzinfo=UTC),
    "metered_consumption_kl": 700.0,
    "night_flow_kl_h": 18.2,
    "inflow_kl": 735.0,
}


def test_baseline_is_deterministic_and_complete():
    first = generate_baseline("DMA-GUL-014", ANCHOR)
    assert first == generate_baseline("DMA-GUL-014", ANCHOR)
    assert first != generate_baseline("DMA-DHN-003", ANCHOR)
    assert len(first) == BASELINE_DAYS
    assert first[0]["ts"] == ANCHOR["ts"] - timedelta(days=28)
    assert first[-1]["ts"] == ANCHOR["ts"] - timedelta(days=1)


def test_baseline_stays_close_to_the_anchor_and_keeps_readme_invariants():
    rows = generate_baseline("DMA-GUL-014", ANCHOR)
    for row in rows:
        assert abs(row["night_flow_kl_h"] / 18.2 - 1) < 0.04
        assert abs(row["metered_consumption_kl"] / 700.0 - 1) < 0.03
        assert row["night_flow_kl_h"] < row["inflow_kl"] / 24
        assert row["inflow_kl"] > row["metered_consumption_kl"]  # apparent loss stays positive
        assert row["data_quality_flags"] == ["ok"]


def test_baseline_without_inflow_generates_no_inflow():
    rows = generate_baseline("DMA-BRD-005", {**ANCHOR, "inflow_kl": None})
    assert all(row["inflow_kl"] is None for row in rows)


def test_phone_numbers_and_emails_are_masked_in_both_scripts():
    assert mask_pii("call 01712345678 now") == "call <phone> now"
    assert mask_pii("+8801712345678") == "<phone>"
    assert mask_pii("ফোন ০১৭১২৩৪৫৬৭৮") == "ফোন <phone>"
    assert mask_pii("mail a.b@example.com") == "mail <email>"
    assert mask_pii("DMA-GUL-014 at 2025-12-01T16:05:00Z, 18.2 kL/h") == (
        "DMA-GUL-014 at 2025-12-01T16:05:00Z, 18.2 kL/h"
    )


def test_rejected_report_rows_never_keep_the_text():
    row = redact_row({"report_id": "RPT-1", "text": "আমার নম্বর 01712345678", "lat": "23.75681"})
    assert "01712345678" not in str(row)
    assert row["text"].startswith("<redacted len=")
    assert row["lat"] == 23.757
    assert row["report_id"] == "RPT-1"
