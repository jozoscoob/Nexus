"""일별 브리프 표시 보강 — AIS 수신 0건 '관측 없음'(A10)·원천 기준일(A8). 표시 전용, 점수 불변."""
from __future__ import annotations

import pandas as pd
import pytest

from src.reporting import daily_brief as db


@pytest.fixture
def ais_frames() -> dict[str, pd.DataFrame]:
    """최신일 호르무즈·수에즈 0건, 말라카 정상 — 전날 호르무즈는 수신 있었음."""
    d0, d1 = pd.Timestamp("2026-12-05"), pd.Timestamp("2026-12-06")
    rows = [(d0, "AIS_HORMUZ_POSITION_MSGS", 120.0), (d1, "AIS_HORMUZ_POSITION_MSGS", 0.0),
            (d1, "AIS_SUEZ_POSITION_MSGS", 0.0), (d1, "AIS_MALACCA_POSITION_MSGS", 82000.0)]
    return {"ais_strait_risk": pd.DataFrame(rows, columns=["price_date", "indicator_code", "value"])}


@pytest.fixture
def base_frames() -> dict[str, pd.DataFrame]:
    rows = [("2026-07-01", "ALLSKY_SFC_SW_DWN_US_Iowa"), ("2026-06-01", "ALLSKY_SFC_PAR_TOT_Iowa"),
            ("2026-11-23", "DEXKOUS"), ("2026-12-01", "COT_SBO_NET_MM"),
            ("2026-10-01", "ESR_SBO_KR_NET_SALES"), ("2026-11-26", "ESR_SBO_WORLD_NET_SALES")]
    df = pd.DataFrame(rows, columns=["price_date", "indicator_code"])
    df["price_date"] = pd.to_datetime(df["price_date"])
    df["value"] = 1.0
    return {"mixed": df}


def test_zero_messages_flagged_latest_day_only(ais_frames) -> None:
    assert db._ais_unobserved(ais_frames) == {"HORMUZ": "2026-12-06", "SUEZ": "2026-12-06"}
    assert db._ais_unobserved({}) == {}


def test_source_base_dates_per_group(base_frames) -> None:
    assert db._source_base_dates(base_frames) == [
        ("NASA 일사·PAR", "2026-07-01"), ("FRED 환율", "2026-11-23"),
        ("COT", "2026-12-01"), ("ESR 한국 대두유", "2026-10-01")]   # 한국 계열만(세계 11-26 제외)


def test_brief_shows_captions(ais_frames, base_frames) -> None:
    frames = {**ais_frames, **base_frames}
    html = db.build_daily_brief(frames, pd.DataFrame(), [], pd.DataFrame(), "2026-12-07T05:30:00",
                                "1", "target_ret20")
    assert "원천 기준일: NASA 일사·PAR 2026-07-01" in html
    assert "선박 위치 관측 없음" in html and "수신 범위 없음(no coverage)" in html and "통항 0척이 아님" in html
