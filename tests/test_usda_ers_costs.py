"""USDA ERS 생산비·농가재무 커넥터 — 네트워크 없는 단위 테스트 (2026-12-07)."""
from __future__ import annotations

from datetime import date

import httpx
import pandas as pd
import pytest

from src.pipeline.connectors import usda_ers_costs as ec


@pytest.fixture
def arms_records() -> list[dict]:
    base = {"stat_Year": 2024, "reportName": "Farm Business Income Statement",
            "statistic": "MEAN", "rse": 5.1, "unreliable_Est": 0}
    return [
        {**base, "report_Num": 2, "variableId": "evfertc", "variableName": "Fertilizer and chemicals",
         "variableUnit": "Dollars per farm", "estimate": 120000},
        {**base, "report_Num": 2, "variableId": "evfertc", "variableName": "dup",
         "variableUnit": "Dollars per farm", "estimate": 1},           # 중복 → 첫 행 유지
        {**base, "report_Num": 5, "variableId": "igcfi", "estimate": 9},  # 비선별(리포트 5)
        {**base, "report_Num": 3, "variableId": "frdanum", "variableUnit": "Percent",
         "estimate": 12.5, "unreliable_Est": 1},
        {**base, "report_Num": 2, "variableId": "infi", "estimate": None},  # 값 없음
    ]


@pytest.fixture
def ccr_raw() -> pd.DataFrame:
    return pd.DataFrame({
        "Commodity": ["Soybean"] * 3, "Category": ["Operating costs"] * 3,
        "Item": ["Fertilizer  ", "Seed", "Seed"],
        "Units": ["dollars per planted acre"] * 3,
        "Region": ["U.S. total", "Heartland", "Prairie Gateway"],
        "Year": [2025, 2025, 2025], "Value": [59.18, 63.0, 50.0],
        "Survey base year": ["Base survey of 2023"] * 3,
    })


@pytest.fixture
def copf_raw() -> pd.DataFrame:
    return pd.DataFrame({
        "Commodity": ["Soybeans", "Soybeans", "Corn"], "Category": ["Operating costs"] * 3,
        "Item": ["Fertilizer", "Fertilizer", "Fertilizer"],
        "Units": ["Dollars per planted acre"] * 3, "Region": ["U.S. total"] * 3,
        "Year": ["2026F", "2027F", "2026F"], "Value": [70.04, 70.03, 203.43],
    })


def test_parse_arms_selects_and_codes(arms_records):
    df = ec.parse_arms(arms_records, "SOY_FB")
    assert sorted(df["indicator_code"]) == ["ARMS_SOY_FB_EVFERTC", "ARMS_SOY_FB_FRDANUM"]
    fert = df.set_index("indicator_code").loc["ARMS_SOY_FB_EVFERTC"]
    assert fert["value"] == 120000 and fert["price_date"] == pd.Timestamp("2024-01-01")
    assert "신뢰도 낮음" in df.set_index("indicator_code").loc["ARMS_SOY_FB_FRDANUM", "note"]


def test_parse_ccr_regions_and_strip(ccr_raw):
    df = ec.parse_ccr(ccr_raw)
    assert set(df["indicator_code"]) == {"ERS_CCR_SOY_US_FERTILIZER", "ERS_CCR_SOY_HEARTLAND_SEED"}
    assert (df["unit"] == "dollars per planted acre").all()


def test_parse_copf_soy_only_release_is_ingest(copf_raw):
    ing = pd.Timestamp("2026-12-07 03:00")
    df = ec.parse_copf(copf_raw, ing, "v1")
    assert set(df["indicator_code"]) == {"ERS_COPF_SOY_US_FERTILIZER"}
    assert sorted(df["price_date"].dt.year) == [2026, 2027]
    assert (df["release_time"] == pd.Timestamp("2026-12-07")).all()


def test_find_ccr_links_and_fallback():
    html = ('<a href="/media/4976/soybeans.csv?v=1">x</a>'
            '<a href="/media/5000/cost-of-production-forecasts-for-major-us-field-crops-2027f-2028f.csv?v=2">')
    soy, copf = ec.find_ccr_links(html)
    assert soy == "https://www.ers.usda.gov/media/4976/soybeans.csv"
    assert copf.endswith("/media/5000/cost-of-production-forecasts-for-major-us-field-crops-2027f-2028f.csv")
    assert ec.find_ccr_links("") == (ec.CCR_SOY_FALLBACK, ec.COPF_FALLBACK)


def _snap(tmp_path, day: str, sources: list[str]) -> None:
    pd.DataFrame({"source_name": sources}).to_parquet(tmp_path / f"{ec.FILE_PREFIX}_{day}.parquet")


def test_weekly_guard(tmp_path, monkeypatch):
    monkeypatch.delenv(ec.FORCE_ENV, raising=False)
    today = date(2026, 12, 7)
    assert ec.should_refresh(str(tmp_path), today)                       # 파일 없음
    _snap(tmp_path, "20261203", sorted(ec.EXPECTED_SOURCES))
    assert not ec.should_refresh(str(tmp_path), today)                   # 4일 경과 → 건너뜀
    assert ec.should_refresh(str(tmp_path), date(2026, 12, 10))          # 7일 경과
    _snap(tmp_path, "20261205", [ec.SRC_CCR])                            # 최신이 부분 수집
    assert ec.should_refresh(str(tmp_path), today)
    monkeypatch.setenv(ec.FORCE_ENV, "1")
    assert ec.should_refresh(str(tmp_path), today)


class _Resp:
    def __init__(self, status: int, payload=None, text: str = "", content: bytes = b""):
        self.status_code, self._payload, self.text, self.content = status, payload, text, content

    def json(self):
        return self._payload


def test_fetch_arms_key_in_header_not_url(monkeypatch, arms_records):
    calls = []

    def fake_get(url, params=None, headers=None, label="", follow_redirects=False):
        calls.append((params, headers))
        return _Resp(200, {"data": arms_records})

    monkeypatch.setattr(ec, "limited_get", fake_get)
    df = ec.fetch_arms("dummy-key", last_year=2024)
    assert len(calls) == len(ec.ARMS_GROUPS)
    for params, headers in calls:
        assert "api_key" not in params and headers == {"X-Api-Key": "dummy-key"}
        assert params["year"].startswith("1996,") and params["year"].endswith(",2024")
    assert df["indicator_code"].str.startswith("ARMS_").all()


def test_fetch_arms_non_fatal(monkeypatch):
    def boom(*_a, **_k):
        raise httpx.ConnectTimeout("t")

    monkeypatch.setattr(ec, "limited_get", boom)
    assert ec.fetch_arms("k").empty
    assert ec.fetch_arms("").empty                                       # 키 없음 → 건너뜀


def test_run_writes_asof(tmp_path, monkeypatch, arms_records, ccr_raw, copf_raw):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("USDA_ARM_API_KEY", "dummy-key")
    soy_csv, copf_csv = ccr_raw.to_csv(index=False).encode(), copf_raw.to_csv(index=False).encode()

    def fake_get(url, params=None, headers=None, label="", follow_redirects=False):
        if "arms" in url:
            return _Resp(200, {"data": arms_records})
        if url == ec.CCR_PAGE_URL:
            return _Resp(200, text="")
        return _Resp(200, content=soy_csv if "soybeans" in url else copf_csv)

    monkeypatch.setattr(ec, "limited_get", fake_get)
    out = ec.run(force=True)
    df = pd.read_parquet(out)
    assert set(df["source_name"]) == set(ec.EXPECTED_SOURCES)
    for col in ("event_time", "available_at", "release_time"):
        assert df[col].notna().all()
    # 누수 방지: 가용 시점은 관측 이후·수집 시점 이전
    ing = pd.to_datetime(df["ingested_at"])
    assert (df["available_at"] >= df["event_time"]).all() or (df["event_time"] > ing).any()
    assert (df["available_at"] <= ing).all()
    arms = df[df["indicator_code"] == "ARMS_SOY_FB_EVFERTC"].iloc[0]
    assert arms["release_time"] == pd.Timestamp("2025-12-20")          # 2024년분 → 익년 12/20
    ccr = df[df["indicator_code"] == "ERS_CCR_SOY_US_FERTILIZER"].iloc[0]
    assert ccr["release_time"] == pd.Timestamp("2026-11-15")
    # 같은 (지표, 연도)에 값 하나 — 마트 값충돌 게이트 대비
    assert not df.duplicated(["indicator_code", "event_time"]).any()
