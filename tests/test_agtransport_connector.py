"""AgTransport 커넥터 — 모의 HTTP(네트워크 없음): 스키마·고유 키·대두 Gulf/PNW 필터·as-of 필드·발표 지연."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src.features.build_feature_mart import EXCLUDE_PREFIXES
from src.forecasting.variable_importance_g1 import FILE_PATTERNS
from src.pipeline import asof
from src.pipeline.connectors import agtransport_connector as agt

FIXTURE_ROWS: dict[str, list[dict]] = {
    agt.DS_VESSEL: [
        {"date": "2020-01-01T00:00:00.000", "gulf_to_japan": "40.1", "pnw_to_japan": "22.0",
         "gulf_pnw_spread": "18.1"},
        {"date": "2020-02-01T00:00:00.000", "gulf_to_japan": "41.0", "pnw_to_japan": "23.0",
         "gulf_pnw_spread": "18.0"},
    ],
    agt.DS_BUNKER: [
        {"day": "2020-03-02T00:00:00.000", "vlsfo_fuel_oil_imo_2020_grade_0_5": "550.5",
         "marine_gas_oil": "600.0", "intermdiate_fuel_oil_380cst": "300.0"},
        {"day": "2020-03-03T00:00:00.000", "marine_gas_oil": "601.0",          # VLSFO 결측 → 행 제외
         "intermdiate_fuel_oil_380cst": "301.0"},
        {"day": "2020-03-03T00:00:00.000", "marine_gas_oil": "601.0",          # 완전 중복 → 1행
         "intermdiate_fuel_oil_380cst": "301.0"},
    ],
    agt.DS_BRENT: [{"date": f"2020-03-0{d}T00:00:00.000", "brent": f"{50 + d}.5"} for d in (2, 3, 4)],
    agt.DS_SOY_OCEAN: [
        {"quarter_ending_date": "2020-01-31T00:00:00.000", "year": "2020", "quarter": "1",
         "port": "Santos", "destination": "China (Shanghai)", "rate": "35.0", "year_quarter": "2020Q1"},
        {"quarter_ending_date": "2020-01-31T00:00:00.000", "year": "2020", "quarter": "1",
         "port": "Rio Grande", "destination": "Germany (Hamburg)", "rate": "30.0",
         "year_quarter": "2020Q1"},
    ],
    agt.DS_BASIS: [
        {"date": "2020-03-06T00:00:00.000", "market_name": "Gulf - Louisiana",
         "market_type": "30-Day to Arrive", "commodity": "Soybeans", "bid": "9.50",
         "contract_month": "May", "futures_price": "8.90", "basis": "0.60"},
        {"date": "2020-08-21T00:00:00.000", "market_name": "Portland",
         "market_type": "30-Day to Arrive", "commodity": "Soybeans", "bid": "9.90",
         "contract_month": "Nov", "futures_price": "8.95", "basis": "0.95"},
        # 아래 2행은 서버 필터가 빠뜨려도 파서가 걸러야 한다
        {"date": "2020-03-06T00:00:00.000", "market_name": "Iowa", "market_type": "Elevator Bid",
         "commodity": "Soybeans", "bid": "8.10", "futures_price": "8.90", "basis": "-0.80"},
        {"date": "2020-03-06T00:00:00.000", "market_name": "Gulf - Louisiana",
         "market_type": "30-Day to Arrive", "commodity": "Corn", "bid": "4.10",
         "futures_price": "3.70", "basis": "0.40"},
    ],
}


class FakeResponse:
    def __init__(self, payload: list[dict], status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def json(self) -> list[dict]:
        return self._payload


@pytest.fixture
def calls() -> list[dict]:
    return []


@pytest.fixture
def fake_get(calls: list[dict]):
    """Socrata 모의: $offset/$limit으로 잘라 돌려준다(페이지 동작까지 재현)."""
    def _get(url: str, params: dict | None = None, **_: object) -> FakeResponse:
        dataset = url.rsplit("/", 1)[-1].removesuffix(".json")
        calls.append({"dataset": dataset, **(params or {})})
        rows = FIXTURE_ROWS[dataset]
        off, lim = int(params["$offset"]), int(params["$limit"])
        return FakeResponse(rows[off:off + lim])
    return _get


@pytest.fixture
def stored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_get) -> pd.DataFrame:
    monkeypatch.setattr(agt, "limited_get", fake_get)
    monkeypatch.setattr(agt, "OUTPUT_DIR", str(tmp_path / "raw"))
    monkeypatch.setenv("NEXUS_RUN_STATUS_DIR", str(tmp_path / "ops"))
    out = agt.run()
    assert out is not None and out.name.startswith("agtransport_")
    return pd.read_parquet(out)


def test_schema_and_asof_fields(stored: pd.DataFrame) -> None:
    need = {"price_date", "source_name", "indicator_code", "value", "unit", "note", "ingested_at",
            *asof.ASOF_FIELDS}
    assert need <= set(stored.columns)
    assert stored[asof.ASOF_REQUIRED].notna().all().all()
    assert (stored["source_name"] == agt.SOURCE_NAME).all()
    assert stored["indicator_code"].str.startswith("AGT_").all()
    assert not asof.missing_asof(stored)


def test_unique_keys(stored: pd.DataFrame) -> None:
    assert not stored.duplicated(["price_date", "indicator_code"]).any()


def test_expected_codes_and_values(stored: pd.DataFrame) -> None:
    codes = set(stored["indicator_code"])
    assert {"AGT_VESSEL_GULF_JAPAN", "AGT_VESSEL_PNW_JAPAN", "AGT_VESSEL_GULF_PNW_SPREAD",
            "AGT_BUNKER_VLSFO", "AGT_BUNKER_MGO", "AGT_BUNKER_IFO380", "AGT_BRENT",
            "AGT_SOY_OCEAN_BR_CN_SANTOS", "AGT_SOY_OCEAN_BR_DE_RIO_GRANDE"} <= codes
    vlsfo = stored[stored["indicator_code"] == "AGT_BUNKER_VLSFO"]
    assert len(vlsfo) == 1                       # 결측 행 제외
    assert len(stored[stored["indicator_code"] == "AGT_BUNKER_MGO"]) == 2   # 완전 중복 1행으로
    ocean = stored[stored["indicator_code"] == "AGT_SOY_OCEAN_BR_CN_SANTOS"].iloc[0]
    assert ocean["price_date"] == pd.Timestamp("2020-03-31")       # 달력 분기 말일


def test_basis_soybean_gulf_pnw_only(stored: pd.DataFrame, calls: list[dict]) -> None:
    basis_codes = {c for c in stored["indicator_code"] if c.startswith(("AGT_BASIS_", "AGT_BID_"))}
    assert basis_codes == {"AGT_BASIS_SOY_GULF_LA", "AGT_BID_SOY_GULF_LA",
                           "AGT_BASIS_SOY_PNW_PORTLAND", "AGT_BID_SOY_PNW_PORTLAND"}
    gulf = stored[(stored["indicator_code"] == "AGT_BASIS_SOY_GULF_LA")]
    assert gulf["value"].tolist() == [0.60]      # 옥수수 0.40 제외
    where = next(c["$where"] for c in calls if c["dataset"] == agt.DS_BASIS)
    assert "commodity='Soybeans'" in where and "'Gulf - Louisiana'" in where and "'Portland'" in where


def test_available_at_respects_release_lag(stored: pd.DataFrame) -> None:
    for code, grp in stored.groupby("indicator_code"):
        rule = asof.rule_for(code)
        assert rule is not asof._DEFAULT_RULE, f"{code}: 규칙 미등록"
        expected = grp["event_time"].map(lambda e: asof._release_for(e, rule))
        assert (grp["available_at"] >= expected).all(), code
    lags = {"AGT_BUNKER_MGO": 9, "AGT_BRENT": 9, "AGT_BASIS_SOY_GULF_LA": 8,
            "AGT_SOY_OCEAN_BR_CN_SANTOS": 160}
    for code, days in lags.items():
        row = stored[stored["indicator_code"] == code].iloc[0]
        assert row["available_at"] - row["event_time"] >= pd.Timedelta(days=days), code
    jan = stored[(stored["indicator_code"] == "AGT_VESSEL_GULF_JAPAN")
                 & (stored["price_date"] == pd.Timestamp("2020-01-01"))].iloc[0]
    assert jan["available_at"] == pd.Timestamp("2020-02-15")         # 익월 15일


def test_paging_reads_all_pages(monkeypatch: pytest.MonkeyPatch, fake_get, calls) -> None:
    monkeypatch.setattr(agt, "limited_get", fake_get)
    rows = agt.fetch_dataset(agt.DS_BRENT, page_size=2)
    assert len(rows) == 3
    assert [c["$offset"] for c in calls] == [0, 2]


def test_conflicting_values_dropped() -> None:
    recs = [{"price_date": pd.Timestamp("2020-01-01"), "indicator_code": "AGT_BRENT",
             "value": v, "unit": "USD/bbl", "note": ""} for v in (50.0, 51.0)]
    assert agt.to_frame(recs).empty


def test_partial_failure_is_nonfatal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_get) -> None:
    def flaky(url: str, params: dict | None = None, **kw: object) -> FakeResponse:
        if agt.DS_BUNKER in url:
            return FakeResponse([], status_code=500)
        return fake_get(url, params=params, **kw)
    monkeypatch.setattr(agt, "limited_get", flaky)
    monkeypatch.setattr(agt, "OUTPUT_DIR", str(tmp_path / "raw"))
    monkeypatch.setenv("NEXUS_RUN_STATUS_DIR", str(tmp_path / "ops"))
    df = pd.read_parquet(agt.run())
    assert not df["indicator_code"].str.startswith("AGT_BUNKER_").any()
    assert (df["indicator_code"] == "AGT_BRENT").any()


def test_store_only_excluded_from_mart_and_g1() -> None:
    name = "agtransport_20261207.parquet"
    assert name.startswith(EXCLUDE_PREFIXES)
    assert not any(Path(name).stem.startswith(k) for k in FILE_PATTERNS)
