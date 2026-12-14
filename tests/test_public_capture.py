"""동결 BDI 대체 확인값 '캡처'(2026-12-12) — 기사 제목 판독과 산술 검증."""
from __future__ import annotations

import pytest

from src.pipeline.connectors.public_capture_connector import check_bdi_chain, parse_bdi_feed


@pytest.fixture()
def feed() -> bytes:
    items = [("Thu, 10 Dec 2026 13:00:07 +0000", "Baltic Dry Index falls to 3273 down 84 points"),
             ("Thu, 10 Dec 2026 22:00:59 +0000", "Baltic Dry Index Eases to 1-Week Low"),
             ("Fri, 11 Dec 2026 13:00:14 +0000", "Baltic Dry Index falls to 3,247, down 26 points"),
             ("Wed, 09 Dec 2026 13:00:47 +0000", "Baltic Dry Index climbs to 3357 up 21 points"),
             ("Mon, 14 Dec 2026 13:00:00 +0000", "Baltic Dry Index rises to 3400 up 99 points")]
    body = "".join(f"<item><title>{t}</title><pubDate>{d}</pubDate><link>https://x/{i}</link></item>"
                   for i, (d, t) in enumerate(items))
    return f"<rss><channel>{body}</channel></rss>".encode()


def test_parse_keeps_only_value_titles(feed):
    df = parse_bdi_feed(feed)
    assert list(df["value"]) == [3357.0, 3273.0, 3247.0, 3400.0]
    assert list(df["change"]) == [21.0, -84.0, -26.0, 99.0]
    assert (df["release_time"].dt.date == df["price_date"].dt.date).all()   # 발표 시각 = 기사 게시 시각(UTC)


def test_chain_check_drops_inconsistent_rows(feed):
    out = check_bdi_chain(parse_bdi_feed(feed))
    assert list(out["chain_check"]) == ["미검증", "일치", "일치"]          # 3400−99≠3247 → 제외
    assert 3400.0 not in set(out["value"])


def test_out_of_range_values_dropped():
    import pandas as pd
    df = pd.DataFrame({"price_date": pd.to_datetime(["2026-12-10", "2026-12-11"]), "value": [3273.0, 99999.0],
                       "change": [0.0, 0.0], "release_time": pd.to_datetime(["2026-12-10", "2026-12-11"])})
    assert list(check_bdi_chain(df)["value"]) == [3273.0]


def _rows(dates, values, changes):
    import pandas as pd
    d = pd.to_datetime(dates)
    return pd.DataFrame({"price_date": d, "value": values, "change": changes, "release_time": d})


def test_gap_is_unverified_not_dropped():
    """기사 누락(10일 빠짐)으로 간격이 있으면 비교하지 않고 '미검증'으로 보존(12-13 검토 10번)."""
    out = check_bdi_chain(_rows(["2026-12-09", "2026-12-11"], [3357.0, 3247.0], [21.0, -26.0]))
    assert list(out["chain_check"]) == ["미검증", "미검증"] and len(out) == 2


def test_row_after_rejected_value_compares_to_last_accepted():
    """제외된 값은 다음 행의 비교 기준이 되지 않는다 — 다음 행은 간격이 생겨 '미검증'."""
    out = check_bdi_chain(_rows(["2026-12-09", "2026-12-10", "2026-12-11"],
                                [3357.0, 9999.0, 3247.0], [21.0, 5.0, -26.0]))
    assert list(out["value"]) == [3357.0, 3247.0]
    assert list(out["chain_check"]) == ["미검증", "미검증"]


def test_malformed_pubdate_skips_only_that_item():
    body = ("<rss><channel><item><title>Baltic Dry Index falls to 3273 down 84 points</title>"
            "<pubDate>not a date</pubDate></item><item><title>Baltic Dry Index rises to 3400 up 9 points</title>"
            "<pubDate>Mon, 14 Dec 2026 13:00:00 +0000</pubDate></item></channel></rss>").encode()
    assert list(parse_bdi_feed(body)["value"]) == [3400.0]


def test_bdry_drops_unfinished_bar(monkeypatch):
    import sys
    import types
    from datetime import datetime, timezone

    import pandas as pd

    from src.pipeline.connectors import public_capture_connector as pc
    idx = pd.DatetimeIndex(["2026-12-11", "2026-12-14"]).tz_localize("America/New_York")
    hist = pd.DataFrame({"Close": [10.0, 11.0]}, index=idx)
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(
        Ticker=lambda s: types.SimpleNamespace(history=lambda **k: hist)))
    out = pc.fetch_bdry(now=datetime(2026, 12, 14, 18, 0, tzinfo=timezone.utc))   # 뉴욕 13:00 — 장중
    assert list(out["value"]) == [10.0] and out["release_time_estimated"].all()
    assert out["release_time"].iloc[0] == pd.Timestamp("2026-12-11 21:00")      # 겨울(EST) 16:00 = 21:00 UTC


def test_early_and_weekend_articles_map_to_previous_session():
    """런던 확정 전 게시·주말 게시 기사는 직전 영업일 세션으로(12-13 3차 검토 9번)."""
    body = ("<rss><channel>"
            "<item><title>Baltic Dry Index falls to 3247 down 26 points</title>"
            "<pubDate>Sat, 12 Dec 2026 09:00:00 +0000</pubDate></item>"
            "<item><title>Baltic Dry Index rises to 3300 up 53 points</title>"
            "<pubDate>Tue, 15 Dec 2026 08:00:00 +0000</pubDate></item>"
            "<item><title>Baltic Dry Index rises to 3301 up 1 points</title>"
            "<pubDate>Tue, 15 Dec 2026 08:00:00 -0000</pubDate></item>"
            "</channel></rss>").encode()
    df = parse_bdi_feed(body)
    assert [str(d.date()) for d in df["price_date"]] == ["2026-12-11", "2026-12-14"]   # '-0000'은 모호 → 제외


def test_friday_to_saturday_pair_not_compared():
    out = check_bdi_chain(_rows(["2026-12-11", "2026-12-12"], [3247.0, 3000.0], [-26.0, -247.0]))
    assert list(out["chain_check"]) == ["미검증", "미검증"]


def test_same_session_keeps_earlier_valid_candidate():
    """최신 후보가 산술 불일치면 같은 세션의 앞선 정상 후보를 쓴다 — 검증 전 중복 제거 금지."""
    import pandas as pd
    df = pd.DataFrame({"price_date": pd.to_datetime(["2026-12-09", "2026-12-10", "2026-12-10"]),
                       "value": [3357.0, 3273.0, 3999.0], "change": [21.0, -84.0, 5.0],
                       "release_time": pd.to_datetime(["2026-12-09 13:00", "2026-12-10 13:00", "2026-12-10 18:00"])})
    out = check_bdi_chain(df)
    assert list(out["value"]) == [3357.0, 3273.0] and list(out["chain_check"]) == ["미검증", "일치"]


def test_uk_bank_holiday_is_skipped_in_session_and_chain():
    """영국 공휴일(2026-08-31 월)은 BDI 세션이 아님 — 화요일 이른 기사는 금요일 세션, 금→화는 1영업일(4차 검토 8번)."""
    from datetime import datetime, timezone

    from src.pipeline.connectors.public_capture_connector import _bdi_session
    assert str(_bdi_session(datetime(2026, 9, 1, 8, 0, tzinfo=timezone.utc))) == "2026-08-28"
    out = check_bdi_chain(_rows(["2026-08-28", "2026-09-01"], [2000.0, 2010.0], [5.0, 10.0]))
    assert list(out["chain_check"]) == ["미검증", "일치"]


def test_outside_holiday_calendar_is_unverified():
    """공휴일 달력이 덮지 않는 연도는 영업일을 확정할 수 없어 비교하지 않음."""
    out = check_bdi_chain(_rows(["2028-03-01", "2028-03-02"], [2000.0, 2010.0], [5.0, 10.0]))
    assert list(out["chain_check"]) == ["미검증", "미검증"]
