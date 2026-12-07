"""GDELT 원시 파일 커넥터 — 합성 CSV(zip) 기반 단위 테스트(네트워크 없음)."""
from __future__ import annotations

import io
import json
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from src.pipeline.connectors import gdelt_raw_connector as g

DAY = date(2026, 12, 6)
NOW = datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc)
FIRST_TS = "20261206000000"
MISSING_TS = "20261206120000"


def _zip(lines: list[str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("x.CSV", "\n".join(lines) + ("\n" if lines else ""))
    return buf.getvalue()


def _event(eid: str, root: str, cc: str, adm1: str = "", name: str = "") -> str:
    p = [""] * g.EV_NCOLS
    p[g.EV_ID], p[g.EV_ROOT], p[g.EV_CODE], p[g.EV_QUAD] = eid, root, root + "0", "4"
    p[g.EV_GOLD], p[g.EV_NMENT], p[g.EV_NSRC] = "-10", "5", "2"
    p[g.EV_NART], p[g.EV_TONE] = "4", "-6.5"
    p[g.EV_GEO_NAME], p[g.EV_GEO_CC], p[g.EV_GEO_ADM1] = name, cc, adm1
    p[g.EV_LAT], p[g.EV_LON], p[g.EV_DATEADDED] = "15.0", "42.0", FIRST_TS
    p[g.EV_URL] = f"https://example.org/{eid}"
    return "\t".join(p)


def _gkg(gid: str, url: str, themes: str, locs: str, tone: str, title: str) -> str:
    p = [""] * g.GK_NCOLS
    p[g.GK_ID], p[g.GK_DATE], p[g.GK_SRC], p[g.GK_URL] = gid, FIRST_TS, "example.org", url
    p[g.GK_THEMES], p[g.GK_LOCS], p[g.GK_TONE] = themes, locs, tone
    p[g.GK_EXTRAS] = f"<PAGE_TITLE>{title}</PAGE_TITLE>"
    return "\t".join(p)


def _mention(eid: str) -> str:
    p = [""] * g.MN_NCOLS
    p[g.MN_ID], p[g.MN_TIME], p[g.MN_SRC] = eid, FIRST_TS, "example.org"
    p[g.MN_URL] = f"https://m/{eid}"
    p[g.MN_CONF], p[g.MN_TONE] = "80", "-3.0"
    return "\t".join(p)


@pytest.fixture
def events_lines() -> list[str]:
    return [
        _event("1001", "19", "YM", name="Aden, Yemen"),           # 홍해 폭력 — 보존
        _event("1002", "14", "US", adm1="USLA", name="New Orleans"),  # 미 걸프 시위 — 보존
        _event("1003", "01", "YM"),                                # 위험 루트 아님 — 제외
        _event("1004", "19", "FR", name="Paris, France"),          # 관심 지역 밖 — 제외
    ]


@pytest.fixture
def gkg_lines() -> list[str]:
    return [
        _gkg("g1", "https://news/red-sea-attack", "MARITIME_INCIDENT;ARMEDCONFLICT",
             "1#Yemen#YM#YM#15#48#YM", "-7.5,1,8", "Ship attacked in Red Sea"),
        _gkg("g2", "https://news/argentina-export-tax-soybean-cut", "ECON_TAXATION",
             "1#Argentina#AR#AR#-34#-64#AR", "-1.0,2,3", "Argentina cuts soybean export tax"),
        _gkg("g3", "https://news/india-palm-oil-import-duty", "",
             "1#India#IN#IN#21#78#IN", "2.0,3,1", "India raises palm oil import duty"),
        _gkg("g4", "https://news/football", "SPORTS", "1#France#FR#FR#46#2#FR", "5,6,1",
             "Cup final"),
        # 스페인어 'soy'(=나는) — 품목 기사 아님(시험일 실측 오탐)
        _gkg("g5", "https://news/no-soy-un-heroe", "", "1#Mexico#MX#MX#19#-99#MX", "0,1,1",
             "No soy un héroe"),
        # 같은 제목의 재배포 기사 — 지표에서 1건으로 계산
        _gkg("g6", "https://mirror/argentina-tax", "ECON_TAXATION",
             "1#Argentina#AR#AR#-34#-64#AR", "-1.0,2,3", "Argentina cuts soybean export tax"),
    ]


@pytest.fixture
def fake_feed(monkeypatch: pytest.MonkeyPatch, events_lines: list[str],
              gkg_lines: list[str]) -> list[str]:
    """첫 슬롯만 데이터, 정오 슬롯은 404(원천 결측), 나머지는 빈 파일."""
    calls: list[str] = []
    payload = {"events": _zip(events_lines), "gkg": _zip(gkg_lines),
               "mentions": _zip([_mention("1001"), _mention("9999")])}
    empty = _zip([])

    def _download(url: str) -> bytes | None:
        calls.append(url)
        ts = url.rsplit("/", 1)[-1][:14]
        if ts == MISSING_TS:
            return None
        if ts != FIRST_TS:
            return empty
        kind = "mentions" if ".mentions." in url else "gkg" if ".gkg." in url else "events"
        return payload[kind]

    monkeypatch.setattr(g, "download", _download)
    monkeypatch.setattr(g, "free_disk_gb", lambda _p: 100.0)
    return calls


def test_filter_events_keeps_risk_events_in_scope(events_lines: list[str]) -> None:
    rows = (line.split("\t") for line in events_lines)
    n_in, kept = g.filter_events(rows, FIRST_TS, "events")
    assert n_in == 4
    regions = {r["global_event_id"]: r["regions"] for r in kept}
    assert regions == {"1001": "RED_SEA", "1002": "US_GULF"}


def test_filter_gkg_themes_regions_and_analogs(gkg_lines: list[str]) -> None:
    rows = (line.split("\t") for line in gkg_lines)
    _, kept = g.filter_gkg(rows, FIRST_TS, "gkg")
    by_id = {r["gkg_id"]: r for r in kept}
    assert set(by_id) == {"g1", "g2", "g3", "g6"}            # 스포츠·스페인어 soy 제외
    assert by_id["g1"]["regions"] == "RED_SEA" and "MARITIME_PORTS" in by_id["g1"]["theme_groups"]
    assert by_id["g2"]["commodity"] and "ARG_EXPORT_TAX" in by_id["g2"]["analogs"]
    assert "INDIA_PALM_DUTY" in by_id["g3"]["analogs"]       # 지역 밖이라도 품목 기사는 보존
    assert by_id["g1"]["tone"] == pytest.approx(-7.5)


def test_run_publishes_daily_indicators_without_leak(fake_feed: list[str], tmp_path: Path) -> None:
    feeds = ("events", "mentions", "gkg")
    stats = g.run([DAY], feeds=feeds, root=tmp_path, now=NOW)
    assert stats["aborted"] == ""
    assert stats["events"]["files_ok"] == 95 and stats["events"]["files_missing"] == 1
    assert stats["mentions"]["rows"] == 1                    # 대상 사건 1001의 언급만
    out = pd.read_parquet(tmp_path / "raw" / "gdelt_raw_20261206.parquet")
    val = out.set_index("indicator_code")["value"]
    assert val["GDELT_EVT_RED_SEA_COUNT"] == 1
    assert val["GDELT_EVT_US_GULF_PROTEST_COUNT"] == 1
    assert val["GDELT_GKG_RED_SEA_MARITIME_PORTS_COUNT"] == 1
    assert val["GDELT_GKG_COMMODITY_COUNT"] == 2
    assert val["GDELT_QUERY_ANALOG_SCORE"] == 3              # SBO 1 + ARG 1 + INDIA 1
    assert "GDELT_GKG_BLACK_SEA_TONE" not in val              # 건수 0인 날의 톤은 발행 안 함
    # 누수 검증: UTC 하루 집계는 그 날 마지막 파일(23:45)보다 이르게 사용 가능하면 안 됨
    last_file = pd.Timestamp(g.slot_timestamps(DAY)[-1])
    assert (out["available_at"] > last_file).all()
    assert (out["event_time"] == pd.Timestamp(DAY)).all()
    assert not list((tmp_path / "gdelt_raw" / "staging").rglob("*.parquet"))   # 합본 후 정리


def test_run_is_idempotent(fake_feed: list[str], tmp_path: Path) -> None:
    g.run([DAY], feeds=("events", "gkg"), root=tmp_path, now=NOW)
    first = len(fake_feed)
    stats = g.run([DAY], feeds=("events", "gkg"), root=tmp_path, now=NOW)
    assert len(fake_feed) == first                           # 두 번째 실행은 다운로드 0건
    assert stats["events"]["files_ok"] == 0
    state = json.loads((tmp_path / "gdelt_raw" / "_state.json").read_text(encoding="utf-8"))
    assert state["days"]["20261206"] == "published"


def test_disk_guard_aborts_before_download(fake_feed: list[str], tmp_path: Path,
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(g, "free_disk_gb", lambda _p: 1.0)
    stats = g.run([DAY], feeds=("events",), root=tmp_path, now=NOW)
    assert stats["aborted"] and not fake_feed
    assert not (tmp_path / "raw").exists()


def test_incomplete_day_withholds_indicators(monkeypatch: pytest.MonkeyPatch,
                                             tmp_path: Path) -> None:
    monkeypatch.setattr(g, "download", lambda _url: None)    # 전 슬롯 404
    monkeypatch.setattr(g, "free_disk_gb", lambda _p: 100.0)
    g.run([DAY], feeds=("events",), root=tmp_path, now=NOW)
    assert not (tmp_path / "raw" / "gdelt_raw_20261206.parquet").exists()
    state = json.loads((tmp_path / "gdelt_raw" / "_state.json").read_text(encoding="utf-8"))
    assert state["days"]["20261206"] == "incomplete"
