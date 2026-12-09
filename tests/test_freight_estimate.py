"""freight_estimate 단위 테스트 — 네트워크 호출 없음(합성 입력·저장소 config만 사용)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.forecasting import freight_estimate as fe

TC_USD_DAY = 25_000.0
BUNKER_USD_T = 600.0


@pytest.fixture
def simple_route() -> fe.Route:
    return fe.Route("RT-TEST", laden_nm=10_000.0, ballast_nm=10_000.0)


@pytest.fixture
def panama_route() -> fe.Route:
    return fe.Route("RT-PAN", 10_000.0, 10_000.0, fe.PANAMA_LADEN_USD, fe.PANAMA_BALLAST_USD,
                    fe.PANAMA_DAYS)


@pytest.fixture
def monthly_panel() -> tuple[pd.Series, pd.Series]:
    idx = pd.date_range("2015-01-01", periods=48, freq="MS")
    rng = np.random.default_rng(7)
    x = pd.Series(80 + 10 * np.sin(np.arange(48) / 6), index=idx)
    y = pd.Series(5 + 0.5 * x.values + rng.normal(0, 2, 48), index=idx)
    return y, x


class TestVoyageCost:
    def test_components_sum_to_total(self, simple_route: fe.Route) -> None:
        r = fe.voyage_cost_per_t(simple_route, BUNKER_USD_T, TC_USD_DAY)
        parts = r["hire_t"] + r["bunker_t"] + r["canal_t"] + r["port_t"]
        assert r["freight_t"] == pytest.approx(parts)

    def test_hand_computed_value(self, simple_route: fe.Route) -> None:
        v = fe.DEFAULT_MR
        sea = 10_000 / (v.speed_kn * 24) * (1 + v.weather_margin)
        days = 2 * sea + v.port_days
        fuel = sea * v.cons_laden_t_day + sea * v.cons_ballast_t_day + v.port_days * v.cons_port_t_day
        expected = (TC_USD_DAY * days + fuel * BUNKER_USD_T + v.port_cost_usd) / v.cargo_t
        r = fe.voyage_cost_per_t(simple_route, BUNKER_USD_T, TC_USD_DAY)
        assert r["freight_t"] == pytest.approx(expected)

    def test_ballast_share_lowers_cost(self, simple_route: fe.Route) -> None:
        full = fe.voyage_cost_per_t(simple_route, BUNKER_USD_T, TC_USD_DAY, ballast_share=1.0)
        none = fe.voyage_cost_per_t(simple_route, BUNKER_USD_T, TC_USD_DAY, ballast_share=0.0)
        assert none["freight_t"] < full["freight_t"]
        assert none["days"] == pytest.approx(full["laden_days"] + fe.DEFAULT_MR.port_days)

    def test_panama_toll_and_days(self, simple_route: fe.Route, panama_route: fe.Route) -> None:
        base = fe.voyage_cost_per_t(simple_route, BUNKER_USD_T, TC_USD_DAY)
        pan = fe.voyage_cost_per_t(panama_route, BUNKER_USD_T, TC_USD_DAY)
        toll_t = (fe.PANAMA_LADEN_USD + fe.PANAMA_BALLAST_USD) / fe.DEFAULT_MR.cargo_t
        assert pan["canal_t"] == pytest.approx(toll_t)
        assert pan["days"] == pytest.approx(base["days"] + 2 * fe.PANAMA_DAYS)

    @pytest.mark.parametrize("kwargs", [{"bunker_usd_t": -1.0}, {"tc_usd_day": -1.0},
                                        {"ballast_share": 1.5}])
    def test_invalid_inputs_raise(self, simple_route: fe.Route, kwargs: dict) -> None:
        args = {"bunker_usd_t": BUNKER_USD_T, "tc_usd_day": TC_USD_DAY} | kwargs
        with pytest.raises(ValueError, match=r"\[오류\]"):
            fe.voyage_cost_per_t(simple_route, **args)

    def test_insurance(self) -> None:
        assert fe.insurance_per_t(1_000.0) == pytest.approx(1_000 * 0.002 / 0.998)


class TestRoutesAndBunker:
    def test_load_routes_from_repo_config(self) -> None:
        routes = fe.load_routes()
        assert {"RT-USG-KR", "RT-PNW-KR"} <= set(routes)
        assert routes["RT-USG-KR"].canal_laden_usd == fe.PANAMA_LADEN_USD
        direct = fe.load_routes(to_incheon=False)
        assert routes["RT-USG-KR"].laden_nm - direct["RT-USG-KR"].laden_nm == fe.ULSAN_TO_INCHEON_NM

    def test_bunker_fallback_prefers_vlsfo(self) -> None:
        idx = pd.date_range("2019-11-01", periods=4, freq="MS")
        vlsfo = pd.Series([np.nan, np.nan, 600.0, 610.0], index=idx)
        brent = pd.Series([60.0, 62.0, 64.0, 66.0], index=idx)
        out = fe.bunker_series(vlsfo, brent, ratio=8.0)
        assert out.tolist() == [480.0, 496.0, 600.0, 610.0]


class TestWalkForward:
    def test_no_future_data_leakage(self, monthly_panel: tuple[pd.Series, pd.Series]) -> None:
        """각 달의 예측은 그 달 이전 자료만으로 만든다 — 미래 y를 바꿔도 과거 예측은 불변."""
        y, x = monthly_panel
        bt = fe.walk_forward_calibration(y, x, min_train=12)
        y2 = y.copy()
        y2.iloc[30:] += 1_000.0
        bt2 = fe.walk_forward_calibration(y2, x, min_train=12)
        cut = y.index[30]
        pd.testing.assert_series_equal(bt.loc[:cut, "pred_cal"], bt2.loc[:cut, "pred_cal"])
        pd.testing.assert_series_equal(bt.loc[:cut, "pred_naive12"], bt2.loc[:cut, "pred_naive12"])
        assert bt.index.min() == y.index[12]

    def test_recovers_linear_relation(self, monthly_panel: tuple[pd.Series, pd.Series]) -> None:
        y, x = monthly_panel
        bt = fe.walk_forward_calibration(y, x, min_train=12)
        assert bt["b"].iloc[-1] == pytest.approx(0.5, abs=0.15)
        s = fe.error_summary(bt)
        assert s["n"] == len(bt)
        assert s["mae_pred_cal"] < s["mae_formula"]

    def test_non_finite_rows_dropped(self, monthly_panel: tuple[pd.Series, pd.Series]) -> None:
        y, x = monthly_panel
        y = y.copy()
        y.iloc[20] = -np.inf
        s = fe.error_summary(fe.walk_forward_calibration(y, x, min_train=12))
        assert np.isfinite(s["mae_pred_cal"]) and s["n"] == 35

    def test_empty_summary(self) -> None:
        assert fe.error_summary(pd.DataFrame()) == {}
