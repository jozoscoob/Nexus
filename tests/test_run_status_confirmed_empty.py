"""정상 응답한 '사건 0건'은 성공 — USGS·NOAA 0건 때문에 GeoIntel이 '전량 실패'로 잘못 나오던 문제(2026-12-11)."""
import pandas as pd

from src.pipeline import run_status as rs


def test_confirmed_empty_counts_as_ok():
    sink = []
    tok = rs._records.set(sink)
    try:
        ok0 = pd.DataFrame(); ok0.attrs["confirmed"] = True
        rs.track("USGS", ok0)
        rs.track("GDELT", pd.DataFrame())
    finally:
        rs._records.reset(tok)
    assert [r["status"] for r in sink] == ["ok", "empty"]
    assert rs.summarize("geointel", sink)["total_failure"] is False
