"""ACLED 지역 주간 집계 커넥터 — 링크 판독·지역 합산·0 채움·as-of(네트워크 없음)."""
import pandas as pd
import pytest

from src.pipeline.asof import attach_asof
from src.pipeline.connectors import acled_connector as ac

LATEST = "2026-11-21"   # ACLED 'up to week of'(토요일)


@pytest.fixture
def raw() -> dict[str, pd.DataFrame]:
    def frame(rows: list[tuple]) -> pd.DataFrame:
        return pd.DataFrame(rows, columns=ac.COLS)
    w1, w2 = pd.Timestamp("2026-11-14"), pd.Timestamp(LATEST)
    return {
        "europe-and-central-asia": frame([
            (w2, "Ukraine", "Odesa", 10, 2), (w2, "Russia", "Krasnodar", 3, 0),
            (w2, "Mediterranean Sea", "Wider Black Sea Region", 4, 1),
            (w2, "Mediterranean Sea", "Eastern Mediterranean Sea", 99, 99)]),   # 흑해 아님
        "middle-east": frame([
            (w1, "Yemen", "Sanaa", 5, 7), (w2, "Iran", "Tehran", 2, 0),
            (w2, "Indian Ocean", "North Indian Ocean", 1, 0)]),
        "africa": frame([(w2, "Somalia", "Banadir", 6, 3), (w2, "Kenya", "Nairobi", 50, 50),
                         (w2, "Indian Ocean", "North Indian Ocean", 1, 0)]),   # 중복 수록 — 무시
        "latin-america-caribbean": frame([(w2, "Brazil", "Sao Paulo", 8, 1)]),
        "asia-pacific": frame([(w1, "Indonesia", "Papua", 1, 1)]),
    }


@pytest.fixture
def agg(raw: dict[str, pd.DataFrame]) -> pd.DataFrame:
    return ac.aggregate_regions(raw, {s: LATEST for s in raw})


def _val(agg: pd.DataFrame, code: str, week: str) -> float:
    return agg.loc[(agg.indicator_code == code) & (agg.price_date == week), "value"].item()


def test_find_file_url() -> None:
    html = ('<a href="https://acleddata.com/system/files/2026-12/'
            'Middle-East_aggregated_data_up_to_week_of-2026-11-21.xlsx">x</a>')
    url, week = ac.find_file_url(html)
    assert url.endswith(".xlsx") and week == "2026-11-21"
    assert ac.find_file_url("<html>로그인 필요</html>") is None


def test_region_sums(agg: pd.DataFrame) -> None:
    assert _val(agg, "ACLED_BLACK_SEA_EVENTS", LATEST) == 13
    assert _val(agg, "ACLED_RED_SEA_FATALITIES", LATEST) == 3      # 소말리아만, 케냐 제외
    assert _val(agg, "ACLED_RED_SEA_EVENTS", "2026-11-14") == 5     # 예멘(중동 파일)
    assert _val(agg, "ACLED_MARITIME_BLACK_SEA_EVENTS", LATEST) == 4
    assert _val(agg, "ACLED_MARITIME_N_INDIAN_OCEAN_EVENTS", LATEST) == 1   # 이중 계상 없음


def test_zero_fill_full_weekly_grid(agg: pd.DataFrame) -> None:
    sea = agg[agg.indicator_code == "ACLED_SE_ASIA_PALM_EVENTS"]
    assert _val(agg, "ACLED_SE_ASIA_PALM_EVENTS", LATEST) == 0      # 사건 없는 주 = 0
    assert sea.price_date.min() >= pd.Timestamp(ac.BACKFILL_START)
    assert (sea.price_date.dt.dayofweek == 5).all()                  # 토요일 시작 주
    assert sea.price_date.diff().dropna().eq(pd.Timedelta(days=7)).all()
    assert agg.price_date.max() == pd.Timestamp(LATEST)


def test_no_lookahead(agg: pd.DataFrame) -> None:
    """주 시작일에 그 주 집계가 보이면 누수 — 실측 게시 지연(10일+)이 적용돼야 함."""
    published = {s: pd.Timestamp("2026-12-01 04:47:59") for s in
                 {p[0] for parts in ac.REGIONS.values() for p in parts}}
    agg = agg.assign(release_time=ac.release_times(agg, published))
    d = attach_asof(agg, source="ACLED")
    assert (d["available_at"] - d["event_time"]).dt.days.min() >= 7
    latest = d[d.event_time == pd.Timestamp(LATEST)]
    assert (latest["available_at"] == pd.Timestamp("2026-12-01 04:47:59")).all()
