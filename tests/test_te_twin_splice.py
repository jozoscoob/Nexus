"""TE 동결 대응 회귀 테스트 — G1 글로브 중복·BDI 내용 날짜 신선도·TE 이후 비율 보정·금지 조합·카놀라 제외."""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from src.forecasting import variable_importance_g1 as g1
from src.forecasting.te_twin_splice import (FORBIDDEN_SPLICES, TE_TWINS, TWIN_LABEL,
                                            splice_after_te)

TE_LAST = pd.Timestamp("2026-11-19")


@pytest.fixture
def te_and_twin() -> tuple[pd.DataFrame, pd.DataFrame]:
    te_idx = pd.bdate_range("2026-10-01", TE_LAST)
    tw_idx = pd.bdate_range("2026-10-15", "2026-12-04")
    te = pd.DataFrame({"price_date": te_idx, "value": np.linspace(2.0, 2.5, len(te_idx))})
    twin = pd.DataFrame({"price_date": tw_idx, "value": np.linspace(2.1, 2.6, len(tw_idx)),
                         "available_at": tw_idx + pd.Timedelta(days=5)})      # EIA 약 5일 지연
    return te, twin


def test_glob_loads_top_level_file_once(tmp_path, monkeypatch) -> None:
    now = pd.Timestamp.now("UTC")
    top = pd.DataFrame({"indicator_code": "TE_BDI", "price_date": pd.bdate_range("2026-01-01", periods=10),
                        "value": 1.0, "ingested_at": now})
    top.to_parquet(tmp_path / "te_commodities_historical.parquet", index=False)
    (tmp_path / "sub").mkdir()
    top.assign(indicator_code="BDI").to_parquet(tmp_path / "sub" / "shipping_indices_x.parquet", index=False)
    monkeypatch.setattr(g1, "OUTPUT_DIR", str(tmp_path))
    frames = g1._load_all_parquets(days=7)
    assert len(frames["te_commodities_historical"]) == 10          # 최상위 파일 1회만
    assert len(frames["shipping_indices"]) == 10


def _bdi_frames(end: pd.Timestamp) -> dict[str, pd.DataFrame]:
    idx = pd.bdate_range(end=end, periods=120)
    df = pd.DataFrame({"indicator_code": "TE_BDI", "price_date": idx,
                       "value": 1500 + np.arange(120) % 7, "ingested_at": pd.Timestamp.now("UTC")})
    return {"te_commodities_historical": df}


def test_bdi_freshness_uses_content_date_not_ingested_at() -> None:
    stale_end = pd.Timestamp(date.today()) - pd.offsets.BDay(12)
    row = next(a for a in g1._check_structural_breaks(_bdi_frames(stale_end)) if a["변수"] == "BDI_ZSCORE")
    asof = f"{stale_end:%Y-%m-%d} 기준"
    assert "갱신 중단" in row["데이터신선도"] and asof in row["데이터신선도"]   # 재파싱(ingested_at=오늘)과 무관
    assert row["상태"].startswith("⚠️ 갱신 중단") and asof in row["현재값"]
    fresh_end = pd.Timestamp(date.today()) - pd.offsets.BDay(1)
    row = next(a for a in g1._check_structural_breaks(_bdi_frames(fresh_end)) if a["변수"] == "BDI_ZSCORE")
    assert row["데이터신선도"].startswith("✅ 최신")


def test_splice_only_after_te_last_date(te_and_twin) -> None:
    te, twin = te_and_twin
    ratio = TE_TWINS["TE_HEATING_OIL"][1]
    asof = pd.Timestamp("2026-12-07")
    out = splice_after_te(te, twin, ratio, asof=asof)
    pre = out[out["price_date"] <= TE_LAST]
    assert (pre["source"] == "TE").all()
    pd.testing.assert_frame_equal(pre[["price_date", "value"]].reset_index(drop=True), te)   # 이전 값 불변
    post = out[out["price_date"] > TE_LAST].merge(twin, on="price_date", suffixes=("", "_tw"))
    assert (post["source"] == TWIN_LABEL).all() and len(post) > 0
    assert np.allclose(post["value"], post["value_tw"] * ratio)
    assert (post["available_at"] <= asof).all()                                    # as-of: 공표된 값만
    assert out["price_date"].max() == twin.loc[twin["available_at"] <= asof, "price_date"].max()


def test_splice_never_touches_2010_2025_history(te_and_twin) -> None:
    _, twin = te_and_twin
    early_te = pd.DataFrame({"price_date": pd.bdate_range("2025-01-01", "2025-06-30"), "value": 1.0})
    early_twin = pd.DataFrame({"price_date": pd.bdate_range("2025-01-01", "2026-01-30"), "value": 2.0})
    early_twin["available_at"] = early_twin["price_date"]
    out = splice_after_te(early_te, early_twin, 0.9)
    assert (out.loc[out["price_date"] <= pd.Timestamp("2025-12-31"), "source"] == "TE").all()
    assert len(splice_after_te(early_te.iloc[:0], twin, 0.9)) == 0                  # TE 없으면 잇지 않음


def test_forbidden_splices_absent() -> None:
    pairs = {(k, v[0]) for k, v in TE_TWINS.items()}
    assert not pairs & FORBIDDEN_SPLICES
    assert {"TE_RAPESEED", "TE_PALM_OIL", "TE_BDI"}.isdisjoint(TE_TWINS)
    assert not {v[0] for v in TE_TWINS.values()} & {"PROILUSDM", "PSOILUSDM", "BDRY"}


def test_boho_spread_uses_twin_only_after_te() -> None:
    from src.features.structural_indicators import BIODIESEL_LB_PER_GAL, build
    idx = pd.bdate_range("2026-10-01", "2026-12-04")
    te_idx = idx[idx <= TE_LAST]
    rows = ([("CBOT_BO_CLOSE", d, 50.0, d) for d in idx]
            + [("TE_HEATING_OIL", d, 2.5, d + pd.Timedelta(days=1)) for d in te_idx]
            + [("DDFUELNYH", d, 2.0, d + pd.Timedelta(days=5)) for d in idx])
    long = pd.DataFrame(rows, columns=["indicator_code", "price_date", "value", "available_at"])
    boho = build(long).query("indicator_code == 'STR_BOHO_SPREAD'").set_index("price_date")
    base = 50.0 / 100 * BIODIESEL_LB_PER_GAL
    assert np.allclose(boho.loc[boho.index <= TE_LAST, "value"], base - 2.5)        # TE 구간 불변
    post = boho[boho.index > TE_LAST]
    assert len(post) > 0 and np.allclose(post["value"], base - 2.0 * TE_TWINS["TE_HEATING_OIL"][1])
    assert post["note"].str.contains(TWIN_LABEL, regex=False).all()
    assert (post["available_at"] >= post.index + pd.Timedelta(days=5)).all()       # 쌍둥이 공표일 반영


def test_canola_dropped_when_no_data_and_twin_labelled() -> None:
    from src.reporting.move_attribution import attribute_move, render_attribution_items
    rng = np.random.default_rng(3)
    idx = pd.bdate_range("2025-06-02", periods=320)
    walk = {k: 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 320))) for k in ("ho", "palm", "soy", "can", "tw")}
    zl = 60 * np.exp(np.cumsum(rng.normal(0, 0.01, 320)))
    te_end = 290                                                  # TE(난방유·카놀라) 동결 지점
    frames = {"x": pd.concat([
        pd.DataFrame({"price_date": idx, "indicator_code": "CBOT_BO_CLOSE", "value": zl}),
        pd.DataFrame({"price_date": idx[:te_end], "indicator_code": "TE_HEATING_OIL", "value": walk["ho"][:te_end]}),
        pd.DataFrame({"price_date": idx, "indicator_code": "TE_PALM_OIL", "value": walk["palm"]}),
        pd.DataFrame({"price_date": idx, "indicator_code": "TE_SOYBEANS", "value": walk["soy"]}),
        pd.DataFrame({"price_date": idx[:te_end], "indicator_code": "TE_CANOLA", "value": walk["can"][:te_end]}),
        pd.DataFrame({"price_date": idx, "indicator_code": "DDFUELNYH", "value": walk["tw"],
                      "available_at": idx + pd.Timedelta(days=5)})])}
    d = idx[300]
    att = attribute_move(frames, d, 1.0, [], asof=idx[-1] + pd.Timedelta(days=10))
    assert any("카놀라" in x for x in att.dropped)
    assert "카놀라" not in att.contributions
    assert {"팜유", "난방유(경유 계열)", "대두"} <= set(att.contributions)
    txt = "\n".join(render_attribution_items(att))
    assert "회귀 제외" in txt and TWIN_LABEL in txt and "DDFUELNYH" in txt
    # TE 동결 이전 날짜는 쌍둥이를 쓰지 않음 — 출처 문구 없음
    early = attribute_move(frames, idx[200], 1.0, [], asof=idx[-1])
    assert not early.sources and not early.dropped
