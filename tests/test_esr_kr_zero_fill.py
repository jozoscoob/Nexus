"""ESR 한국 미등재 주 잠정 0 채우기(승인 2026-12-10, Codex 교차검증 반영) — 장애를 0으로 가리지 않는지."""
import json

import pandas as pd

from src.pipeline.connectors import production_connector as pc

NOW = pd.Timestamp("2026-12-10T11:30:00Z")
WORLD = [{"countryCode": 5700, "weekEndingDate": d} for d in ("2026-10-01T00:00:00", "2026-10-08T00:00:00", "2026-11-26T00:00:00")]
OFFICIAL_BOUNDARY = [{"indicator_code": f"ESR_SBO_KR_{s}", "price_date": "2026-10-01", "value": 1.0}
                     for s in ("WEEKLY_EXPORTS", "OUTSTANDING_SALES", "NET_SALES", "ACCUM_EXPORTS")]


def test_fills_only_published_weeks_and_keeps_official_boundary(tmp_path):
    lp = tmp_path / "ledger.json"
    rows = pc.esr_kr_zero_fill(OFFICIAL_BOUNDARY, WORLD, "902", "SBO_EXPORT", 2027, now=NOW, ledger_path=lp)
    weeks = sorted({r["price_date"] for r in rows})
    assert weeks == ["2026-10-08", "2026-11-26"]                  # 공식 경계 주(10-01)는 그대로
    assert len(rows) == 2 * 4 and all(r["value"] == 0.0 and r["note"] == pc.ESR_ZERO_NOTE for r in rows)
    assert all(r["release_time"] == pd.Timestamp("2026-12-10T11:30:00") for r in rows)


def test_first_verification_time_is_kept_on_later_runs(tmp_path):
    lp = tmp_path / "ledger.json"
    pc.esr_kr_zero_fill([], WORLD, "902", "SBO_EXPORT", 2027, now=NOW, ledger_path=lp)
    later = pc.esr_kr_zero_fill([], WORLD, "902", "SBO_EXPORT", 2027, now=NOW + pd.Timedelta(days=3), ledger_path=lp)
    assert {r["release_time"] for r in later} == {pd.Timestamp("2026-12-10T11:30:00")}
    assert len(json.loads(lp.read_text(encoding="utf-8"))) == 3


def test_no_fill_when_world_has_korea_or_is_empty(tmp_path):
    lp = tmp_path / "ledger.json"
    with_kr = WORLD + [{"countryCode": 5800, "weekEndingDate": "2026-11-26T00:00:00"}]
    assert pc.esr_kr_zero_fill([], with_kr, "902", "SBO_EXPORT", 2027, now=NOW, ledger_path=lp) == []
    assert pc.esr_kr_zero_fill([], [], "902", "SBO_EXPORT", 2027, now=NOW, ledger_path=lp) == []
    assert pc.esr_kr_zero_fill([], None, "902", "SBO_EXPORT", 2027, now=NOW, ledger_path=lp) == []
    assert not lp.exists()


def test_filled_rows_are_not_available_before_verification(tmp_path):
    from src.pipeline.asof import attach_asof
    rows = pc.esr_kr_zero_fill([], WORLD, "902", "SBO_EXPORT", 2027, now=NOW, ledger_path=tmp_path / "l.json")
    df = pd.DataFrame(rows)
    df["price_date"] = pd.to_datetime(df["price_date"])
    df["ingested_at"] = NOW
    out = attach_asof(df, source="PRODUCTION")
    assert (pd.to_datetime(out["available_at"]) >= pd.Timestamp("2026-12-10T11:30:00")).all()
    assert not out["release_time_estimated"].any()
