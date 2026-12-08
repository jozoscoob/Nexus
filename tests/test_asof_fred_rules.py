"""FRED 무빈티지 계열 발표일·IMF 팜유 대리 계열 월간 규칙 회귀 테스트 (te_to_fred_impact_2026_12_07 §0)."""
from __future__ import annotations

import pandas as pd
import pytest

from src.pipeline import asof
from src.pipeline.connectors import economic_connector as ec

EIA_MIN_LAG = pd.Timedelta(days=6)          # 승인 하한(실측 중앙 5일 · 최대 8일)
EIA_CODES = ["DCOILBRENTEU", "DCOILWTICO", "DDFUELNYH", "DHOILNYH", "DGASNYH"]
REQUEST_DAY = "2026-12-04"                 # 표준 요청 응답의 realtime_start = 요청일


@pytest.fixture
def standard_payload() -> dict:
    """표준(비 ALFRED) FRED 응답 — realtime_start가 관측일이 아니라 요청일."""
    return {"observations": [
        {"realtime_start": REQUEST_DAY, "realtime_end": REQUEST_DAY, "date": d, "value": v}
        for d, v in (("2015-03-02", "60.1"), ("2015-03-03", "61.2"))]}


@pytest.fixture
def fred_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    monkeypatch.setenv("FRED_API_KEY", "test")
    return monkeypatch


def _row(code: str, event: str, ingested: str = "2026-12-07 20:30") -> pd.DataFrame:
    return pd.DataFrame({"price_date": [pd.Timestamp(event)], "indicator_code": [code], "value": [1.0],
                         "ingested_at": [pd.Timestamp(ingested, tz="UTC")]})


@pytest.mark.parametrize("code", EIA_CODES)
def test_no_vintage_series_drop_request_date(code: str, fred_env, standard_payload) -> None:
    """무빈티지 계열은 요청일 realtime_start를 release_time으로 남기지 않는다."""
    assert code in ec.FRED_NO_VINTAGE
    fred_env.setattr(ec, "_fetch", lambda *a, **k: standard_payload)
    df = ec.fetch_fred_series(code, "2015-03-01", "2015-03-05")
    assert "release_time" not in df.columns and "source_vintage" not in df.columns


@pytest.mark.parametrize("code", EIA_CODES)
def test_no_vintage_release_estimated_after_lag(code: str, fred_env, standard_payload) -> None:
    """추정 발표일 ≥ 관측일+6일, 그리고 요청일(2026-12-04)로 몰리지 않는다 — 누수 검증."""
    fred_env.setattr(ec, "_fetch", lambda *a, **k: standard_payload)
    df = ec.fetch_fred_series(code, "2015-03-01", "2015-03-05")
    df["ingested_at"] = pd.Timestamp("2026-12-07 20:30", tz="UTC")
    out = asof.attach_asof(df, source="ECONOMIC")
    lag = pd.to_datetime(out["available_at"]) - out["event_time"]
    assert (lag >= EIA_MIN_LAG).all()
    assert (pd.to_datetime(out["available_at"]) < pd.Timestamp(REQUEST_DAY)).all()


def test_alfred_fallback_also_drops_request_date(fred_env, standard_payload) -> None:
    """ALFRED가 빈 응답을 주고 표준 요청으로 폴백해도 요청일을 게시일로 쓰지 않는다(DEX 등)."""
    calls: list[dict] = []

    def fake(url: str, params: dict, *a, **k) -> dict:
        calls.append(dict(params))
        return {} if "output_type" in params else standard_payload

    fred_env.setattr(ec, "_fetch", fake)
    df = ec.fetch_fred_series("DEXUSEU", "2015-03-01", "2015-03-05")
    assert "output_type" in calls[0] and "release_time" not in df.columns


def test_alfred_release_time_kept(fred_env) -> None:
    """ALFRED 응답(vintage 계열)의 실측 게시일은 그대로 보존 — 기존 동작 불변."""
    payload = {"observations": [{"realtime_start": "2015-04-15", "date": "2015-03-01", "value": "600"}]}
    fred_env.setattr(ec, "_fetch", lambda *a, **k: payload)
    df = ec.fetch_fred_series("PPOILUSDM", "2015-03-01", "2015-03-31")
    assert df["release_time"].iloc[0] == pd.Timestamp("2015-04-15")


@pytest.mark.parametrize("code", EIA_CODES)
def test_eia_rule_lag_at_least_six_days(code: str) -> None:
    out = asof.attach_asof(_row(code, "2015-03-02"), source="FRED")
    assert out["available_at"].iloc[0] - out["event_time"].iloc[0] >= EIA_MIN_LAG


def test_vix_rule_unchanged() -> None:
    """VIXCLS: 장중 확정 시각 1일 지연(M-013) 그대로."""
    rule = asof.rule_for("VIXCLS")
    assert (rule.kind, rule.lag_days) == ("immediate", 1)
    out = asof.attach_asof(_row("VIXCLS", "2015-03-02"), source="FRED")
    assert out["available_at"].iloc[0] == pd.Timestamp("2015-03-03")


@pytest.mark.parametrize("code", ["DEXUSEU", "DEXCAUS", "DEXINUS", "DEXBZUS", "DEXKOUS"])
def test_dex_rule_covers_new_fx(code: str) -> None:
    assert asof.rule_for(code) is asof.RELEASE_RULES["DEX"]


def test_cpo_proxy_monthly_not_before_next_month_15th() -> None:
    """IMF 팜유 대리 계열: 10월 값은 11월 15일 전에는 쓸 수 없다(구 'CPO' 즉시 규칙은 10/1)."""
    out = asof.attach_asof(_row("CPO_GLOBAL_USD_MT_PROXY", "2026-10-01"), source="FRED")
    # 실측 게시 11/30보다 이르면 안 됨(구 '익월 15일' 추정은 2주 이른 가용 — Codex 2026-12-08)
    assert out["available_at"].iloc[0] >= pd.Timestamp("2026-11-30")
    assert out["period_end"].iloc[0] == pd.Timestamp("2026-10-31")


@pytest.mark.parametrize("code", ["CPO_MYR_MT", "CPO_USD_MT"])
def test_other_cpo_codes_still_immediate(code: str) -> None:
    assert asof.rule_for(code) is asof.RELEASE_RULES["CPO"]
    out = asof.attach_asof(_row(code, "2026-10-01"), source="COMMODITY")
    assert out["available_at"].iloc[0] == pd.Timestamp("2026-10-01")


def test_new_series_have_units() -> None:
    new = ["PPOILUSDM", "DDFUELNYH", "DHOILNYH", "DGASNYH", "DEXUSEU", "DEXCAUS", "DEXINUS"]
    assert all(ec.FRED_UNITS.get(s) for s in new)
