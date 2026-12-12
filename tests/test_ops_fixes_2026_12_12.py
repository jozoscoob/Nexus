"""2026-12-12 운영 수정 회귀 테스트 — ACLED 파일명·AIS 복합 지수·G1 신선도 표기·메일 분류·백테스트·G2 계산기."""
from __future__ import annotations

import importlib.util
import json
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def de():
    spec = importlib.util.spec_from_file_location("daily_email_t", ROOT / "scripts" / "daily_email.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ── ACLED: Drupal 중복 접미(_0) 파일명 ─────────────────────────────────────────────────
def test_acled_file_with_duplicate_suffix() -> None:
    from src.pipeline.connectors import acled_connector as ac
    html = ('<a href="https://acleddata.com/system/files/2026-12/'
            'Africa_aggregated_data_up_to_week_of-2026-12-05_0.xlsx">x</a>')
    found = ac.find_file_url(html)
    assert found is not None and found[1] == "2026-12-05"


# ── AIS 복합 지수: 관측 없는 해협은 0척이 아니라 제외 ──────────────────────────────────────
@pytest.fixture
def ais_hist() -> pd.DataFrame:
    days = pd.date_range("2026-11-01", periods=31)
    rows = []
    for d in days:
        rows.append((d, "AIS_MALACCA_TANKERS_UNIQUE", 500.0 if d < days[-1] else 250.0))
        rows.append((d, "AIS_HORMUZ_TANKERS_UNIQUE", np.nan))       # 수신 범위 밖
    return pd.DataFrame(rows, columns=["price_date", "indicator_code", "value"])


def test_ais_composite_excludes_no_coverage(ais_hist: pd.DataFrame) -> None:
    from src.pipeline.connectors.ais_connector import _compute_risk_composite
    out = _compute_risk_composite(ais_hist)
    assert len(out) == 1
    assert out[0]["value"] == 50.0                    # 말라카만 반영: 절반 감소 → 50점
    assert "HORMUZ 관측 없음(no coverage)" in out[0]["note"]


def test_ais_composite_empty_when_nothing_observed(ais_hist: pd.DataFrame) -> None:
    from src.pipeline.connectors.ais_connector import _compute_risk_composite
    only_nan = ais_hist[ais_hist["indicator_code"] == "AIS_HORMUZ_TANKERS_UNIQUE"]
    assert _compute_risk_composite(only_nan) == []    # 0점 위장 금지


def test_ais_composite_holds_on_short_baseline(ais_hist: pd.DataFrame) -> None:
    from src.pipeline.connectors.ais_connector import _compute_risk_composite
    short = ais_hist[ais_hist["price_date"] >= ais_hist["price_date"].max() - pd.Timedelta(days=3)]
    assert _compute_risk_composite(short) == []


# ── G1 신선도: 자동 계열 대체·설계상 동결 ────────────────────────────────────────────────
def _frame(code: str, last: str) -> pd.DataFrame:
    return pd.DataFrame({"price_date": pd.to_datetime(["2026-01-01", last]), "indicator_code": code, "value": 1.0})


def test_superseded_upload_note() -> None:
    from src.forecasting import variable_importance_g1 as g1
    recent = (pd.Timestamp.now().normalize() - pd.offsets.BDay(3)).strftime("%Y-%m-%d")
    older = (pd.Timestamp.now().normalize() - pd.offsets.BDay(8)).strftime("%Y-%m-%d")
    frames = {"fx_brl_usd_historical": _frame("FX_BRL_USD", older),
              "economic_indicators": _frame("DEXBZUS", recent)}
    note = g1._superseded_note("fx_brl_usd_historical", frames)
    assert note and note.startswith("🔁") and recent in note
    frames["economic_indicators"] = _frame("DEXBZUS", "2026-01-02")     # 자동 계열이 더 오래되면 표기 안 함
    assert g1._superseded_note("fx_brl_usd_historical", frames) is None


def test_frozen_note_clears_when_new_data_arrives() -> None:
    from src.forecasting import variable_importance_g1 as g1
    assert g1._frozen_note("shipping_indices", {"shipping_indices": _frame("TE_BDI", "2026-11-19")}).startswith("🧊")
    assert g1._frozen_note("shipping_indices", {"shipping_indices": _frame("TE_BDI", "2026-12-01")}) is None
    assert g1._frozen_note("economic_indicators", {}) is None


def test_nass_crop_progress_kept_out_of_mart() -> None:
    from src.features.build_feature_mart import EXCLUDE_PREFIXES
    assert any("nass_crop_progress".startswith(p) for p in EXCLUDE_PREFIXES)


# ── 메일: 건너뜀 분류·중복 제거·시작 시각·변경 기록 원장 ──────────────────────────────────
def _res(lines: list[str], finished: str = "2026-12-12T05:50:00", secs: float = 900) -> dict:
    return {"collect": {"finished_at": finished, "steps": [{"seconds": secs, "tail": "\n".join(lines)}]}}


def test_skipped_classified_and_deduped(de) -> None:
    lines = [
        "[경고] GDELT 'soybean oil export' 비JSON 응답(요청 제한 안내문 추정: '') — 나머지 쿼리 중단",
        "[경고] GDELT 'palm oil' 재시도 후 실패: ValueError",
        "[경고] NASS 작황 진척·등급: USDA_NASS_QUICKSTATS_API_KEY / USDA_API_KEY 미등록 — 건너뜀",
        "[경고] production 원천 요약: 7개 — 행 없음: NASS 작황 진척·등급, INDEC",
        "[경고] GDELT 응답 확인 0/5개 — 일 합산 보류",
        "[경고] GeoIntel 구성 신호 확인 불완전 — 복합 지수 발행 보류",
        "[경고] geointel 원천 요약: 4개 — 행 없음: GDELT 이벤트, USDM 가뭄",
        "[경고] ACLED Africa 집계 파일 링크 없음",
        "[경고] ACLED Asia 집계 파일 링크 없음",
    ]
    out = dict((s, f) for s, f in de._skipped(_res(lines)))
    names = [n for s in out for n in s.split(", ")]
    assert names.count("GDELT") == 1 and names.count("ACLED") == 1
    assert not any(n.lower() == "geointel" for n in names if n != "GeoIntel")    # 대소문자 중복 없음
    assert "USDM drought" in names                                              # 요약 줄의 '행 없음' 원천
    assert names.count("NASS crop progress") == 1                               # 경고 줄과 요약 줄이 한 원천
    gdelt_fix = next(f for s, f in out.items() if "GDELT" in s.split(", "))
    assert "Rate-limited" in gdelt_fix                                           # 비JSON 안내문 → 요청 제한
    assert not any("not classified" in f for f in out.values())


def test_run_span_starts_at_step_start(de) -> None:
    res = _res(["ok"], finished="2026-12-12T05:50:00", secs=15 * 60)     # 시작 기록이 없던 시기 — 추정
    assert f"{min(de._run_starts(res)):%H:%M}" == "05:35"
    res["collect"]["started_at"] = "2026-12-12T05:34:10"                   # 기록된 시작 시각 우선
    res["report"] = {"started_at": "2026-12-12T06:00:00", "finished_at": "2026-12-12T06:10:00", "steps": []}
    assert f"{min(de._run_starts(res)):%H:%M}" == "05:34"


def test_change_log_ledger_reports_same_day_deploys_once(de, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(de, "ROOT", tmp_path)
    (tmp_path / "reports" / "ops").mkdir(parents=True)
    rows = [{"date": "2026-12-11", "category": "code", "text": "12-11 배포"},
            {"date": "2026-12-01", "category": "code", "text": "오래된 항목"}]
    first = de._unreported(rows, date(2026, 12, 12), date(2026, 12, 11))
    assert [r["text"] for r in first] == ["12-11 배포"]                       # 직전 보고일 당일 배포분 포함
    again = de._unreported(rows, date(2026, 12, 12), date(2026, 12, 11))
    assert [r["text"] for r in again] == ["12-11 배포"]                       # 같은 날 재생성 멱등
    nxt = de._unreported(rows, date(2026, 12, 13), date(2026, 12, 12))
    assert nxt == []                                                          # 다음 날엔 다시 싣지 않음
    ledger = json.loads((tmp_path / "reports" / "ops" / "change_log_reported.json").read_text(encoding="utf-8"))
    assert ledger[de._change_key(rows[0])] == "2026-12-12"                   # 첫 보고일 기록
    assert ledger[de._change_key(rows[1])] == "2026-12-11"                   # 원장 초기화: 이미 보고된 항목


# ── 백테스트: 마트 종료 뒤 정산가로 전향 락박스 채점 ───────────────────────────────────────
def test_backtest_extends_past_mart_cutoff(tmp_path) -> None:
    from src.evaluation import band_backtest as bb
    mart = pd.Series(50.0, index=pd.bdate_range("2025-12-01", "2025-12-31"))
    settle_idx = pd.bdate_range("2025-12-15", "2026-12-11")
    pd.DataFrame({"price_date": settle_idx, "indicator_code": "CBOT_BO_CLOSE",
                  "value": 99.0, "available_at": settle_idx + pd.Timedelta(hours=20)}).to_parquet(tmp_path / "s.parquet")
    out, note = bb._extend_with_settlement(mart, tmp_path / "s.parquet")
    assert out.loc["2025-12-31"] == 50.0                       # 겹치는 과거 구간은 마트 값 유지
    assert out.index.max() == pd.Timestamp("2026-12-11") and "정산가 정본" in note
    assert out.index.is_unique and out.index.is_monotonic_increasing
    same, empty = bb._extend_with_settlement(mart, tmp_path / "missing.parquet")
    assert same is mart and empty == ""
    pd.DataFrame({"price_date": settle_idx, "indicator_code": "CBOT_BO_CLOSE",
                  "value": 99.0}).to_parquet(tmp_path / "noav.parquet")
    same, empty = bb._extend_with_settlement(mart, tmp_path / "noav.parquet")
    assert same is mart and empty == ""                        # 가용 시각을 모르면 연장하지 않음


# ── G2 미리보기: 달러 금액은 달러 분위수로 ────────────────────────────────────────────────
def test_g2_usd_calculator_uses_usd_quantiles() -> None:
    tpl = (ROOT / "src" / "reporting" / "templates" / "g2_preview.html").read_text(encoding="utf-8")
    assert "H.usd.map(" in tpl
    assert "v * vol / (fx || 1)" not in tpl                    # 원화 분위수 ÷ 현재 환율 금지
    assert "fix === 0 || okFx" in tpl and "산출 불가" in tpl     # 환율 없이 원화 비용을 조용히 빼지 않음


def test_codex_summary_mart_exclusion_follows_feature_mart():
    """Codex 요약의 마트 제외 표기가 build_feature_mart.EXCLUDE_PREFIXES와 같아야 함(12-12 D15)."""
    import importlib
    import sys as _sys
    _sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    cp = importlib.import_module("codex_prepare")
    from src.features.build_feature_mart import EXCLUDE_PREFIXES
    assert cp.MART_EXCLUDED == tuple(EXCLUDE_PREFIXES)
    assert "agtransport_20261212".startswith(cp.MART_EXCLUDED)
    assert "te_commodities_usd_mt".startswith(cp.MART_EXCLUDED)
    assert not "crop_data_20261212".startswith(cp.MART_EXCLUDED)


# ── Codex 12-12 검토 반영 ───────────────────────────────────────────────────────────────
def test_ais_listener_history_keeps_latest_vintage_and_composite_inherits_it(tmp_path) -> None:
    from src.pipeline.connectors import ais_connector as ais
    days = pd.date_range("2026-11-01", periods=31)
    base = pd.DataFrame({"price_date": days, "indicator_code": "AIS_MALACCA_TANKERS_UNIQUE", "value": 500.0,
                         "available_at": days + pd.Timedelta(days=1)})
    base.to_parquet(tmp_path / "ais_strait_risk_20261201.parquet")
    late = pd.DataFrame({"price_date": [days[-1]], "indicator_code": ["AIS_MALACCA_TANKERS_UNIQUE"],
                         "value": [250.0], "available_at": [pd.Timestamp("2026-12-10")]})   # 늦게 도착한 정정값
    late.to_parquet(tmp_path / "ais_strait_risk_20260101.parquet")    # 파일 순서상 앞이어도 최신 판이 선택돼야 함
    hist = ais._listener_history(str(tmp_path))
    assert hist[hist["price_date"] == days[-1]]["value"].tolist() == [250.0]
    out = ais._compute_risk_composite(hist)
    assert out[0]["inputs_available_at"] == pd.Timestamp("2026-12-10")   # 지수 가용 시각 하한 = 사용 입력의 최신 가용
    # 다른 해협 값이 정정으로 비어 제외된 경우에도 그 정정 시각이 하한에 들어가야 함
    gone = pd.DataFrame({"price_date": [days[-1]], "indicator_code": ["AIS_PANAMA_TANKERS_UNIQUE"],
                         "value": [np.nan], "available_at": [pd.Timestamp("2026-12-11")]})
    out2 = ais._compute_risk_composite(pd.concat([hist, gone], ignore_index=True))
    assert out2[0]["inputs_available_at"] == pd.Timestamp("2026-12-11")
    unknown = gone.assign(available_at=pd.NaT)
    r3 = ais._compute_risk_composite(pd.concat([hist, unknown], ignore_index=True))[0]
    assert r3["inputs_unknown_asof"] is True and r3["inputs_available_at"] == pd.Timestamp("2026-12-10")


def test_settlement_extension_skips_future_invalid_and_revised_rows(tmp_path) -> None:
    from src.evaluation import band_backtest as bb
    mart = pd.Series(50.0, index=pd.bdate_range("2025-12-01", "2025-12-31"))
    now = pd.Timestamp.now("UTC").tz_localize(None)
    d = pd.to_datetime(["2026-01-01", "2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07", "2026-01-07",
                        "2026-01-08"])
    T = pd.Timestamp
    pd.DataFrame({"price_date": d, "indicator_code": "CBOT_BO_CLOSE",
                  "value": [59.0, 60.0, np.nan, 61.0, 62.0, 62.5, 63.0],
                  "available_at": [T("2026-01-04"), T("2026-01-02 20:00"), T("2026-01-05 20:00"), pd.NaT,
                                   T("2026-01-07 20:00"), T("2026-01-07 22:00"), now + pd.Timedelta(days=5)]}
                 ).to_parquet(tmp_path / "s.parquet")
    out, note = bb._extend_with_settlement(mart, tmp_path / "s.parquet")
    assert out.loc["2026-01-02"] == 60.0
    assert pd.Timestamp("2026-01-01") not in out.index           # 관측일 뒤에 가용(늦은 도착) 제외
    assert pd.Timestamp("2026-01-05") not in out.index           # 값 없음 제외
    assert pd.Timestamp("2026-01-06") not in out.index           # 가용 시각 불명 제외
    assert pd.Timestamp("2026-01-07") not in out.index           # 정정 판(값 다름) — 그 전날까지만
    assert out.index.max() == pd.Timestamp("2026-01-02") and "정정 판" in note


def test_change_log_ledger_handles_bad_json_and_long_texts(de, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(de, "ROOT", tmp_path)
    ops = tmp_path / "reports" / "ops"
    ops.mkdir(parents=True)
    (ops / "change_log_reported.json").write_text("null", encoding="utf-8")      # 형식 오류 원장
    same_head = "가" * 130
    rows = [{"date": "2026-12-12", "category": "code", "text": same_head + "A"},
            {"date": "2026-12-12", "category": "code", "text": same_head + "B"}]
    out = de._unreported(rows, date(2026, 12, 12), date(2026, 12, 11))
    assert len(out) == 2                                                     # 앞 120자가 같아도 다른 항목
    assert de._change_key(rows[0]) != de._change_key(rows[1])


def test_production_get_hides_query_key(monkeypatch) -> None:
    import httpx
    from src.pipeline.connectors import production_connector as pc
    req = httpx.Request("GET", "https://quickstats.nass.usda.gov/api/api_GET/?key=SECRET123&x=1")
    resp = httpx.Response(403, request=req)
    monkeypatch.setattr(pc, "limited_get", lambda url, params=None, **k: resp)
    with pytest.raises(RuntimeError) as ei:
        pc._get("https://quickstats.nass.usda.gov/api/api_GET/", {"key": "SECRET123"})
    assert "SECRET123" not in str(ei.value) and "HTTP 403" in str(ei.value)
    assert ei.value.__cause__ is None                             # 원 예외(URL 포함)를 연결하지 않음


def test_faostat_empty_refresh_keeps_cache(tmp_path, monkeypatch) -> None:
    import os
    from src.pipeline.connectors import production_connector as pc
    cache = tmp_path / "fao.parquet"
    base = pd.DataFrame({c: ["x", "x"] for c in pc._FAO_CACHE_COLS})
    base["price_date"], base["value"] = pd.to_datetime(["2009-10-01", "2024-10-01"]), [1.0, 2.0]
    base.to_parquet(cache)
    os.utime(cache, (0, 0))                                        # 오래된 캐시 → 갱신 시도
    monkeypatch.setattr(pc, "FAOSTAT_CACHE", cache)
    monkeypatch.setattr(pc, "_faostat_from_bulk", lambda y: pd.DataFrame())
    out = pc.fetch_faostat_soybeans(year_start=2010)
    assert out["value"].tolist() == [2.0]                          # 캐시 유지 + year_start 필터
    assert len(pd.read_parquet(cache)) == 2                        # 빈 결과로 덮어쓰지 않음
    cache.write_bytes(b"not parquet")                              # 손상 캐시 → 예외 없이 갱신 시도
    monkeypatch.setattr(pc, "_faostat_from_bulk",
                        lambda y: pd.DataFrame({"price_date": pd.to_datetime(["2020-10-01"]), "value": [3.0]}))
    assert pc.fetch_faostat_soybeans(year_start=2010)["value"].tolist() == [3.0]


def test_portwatch_rejects_feature_without_attributes(monkeypatch) -> None:
    from src.pipeline.connectors import portwatch_connector as pw
    monkeypatch.setattr(pw, "_get", lambda params: {"features": [{"attributes": {}}]})   # 필수 필드 없음
    monkeypatch.setattr(pw.time, "sleep", lambda s: None)
    with pytest.raises(ValueError, match="Invalid PortWatch feature"):
        pw.fetch_portwatch("2026-12-01")


def test_eligible_rows_require_finite_value_and_known_availability() -> None:
    from src.forecasting.variable_importance_g1 import _eligible_rows, _latest_date
    now = pd.Timestamp.now("UTC").tz_localize(None)
    f = pd.DataFrame({"price_date": pd.to_datetime(["2026-09-01", "2026-10-01", "2026-11-01", "2026-12-01"]),
                      "indicator_code": "ONI", "value": [0.4, np.inf, 0.6, 0.7],
                      "available_at": [now - pd.Timedelta(days=60), now - pd.Timedelta(days=30), pd.NaT,
                                       now + pd.Timedelta(days=3)]})
    assert _latest_date(f, ("ONI",)) == pd.Timestamp("2026-09-01")
    assert len(_eligible_rows(f, ("ONI",))) == 1
    assert _latest_date(f.drop(columns="value")) is None
    assert _latest_date(f.drop(columns="indicator_code"), ("ONI",)) is None


def test_faostat_invalid_schema_cache_is_refetched(tmp_path, monkeypatch) -> None:
    from src.pipeline.connectors import production_connector as pc
    cache = tmp_path / "fao.parquet"
    pd.DataFrame({"price_date": pd.to_datetime(["2024-10-01"]), "value": [1.0]}).to_parquet(cache)  # 열 부족
    monkeypatch.setattr(pc, "FAOSTAT_CACHE", cache)
    full = pd.DataFrame({c: ["x"] for c in pc._FAO_CACHE_COLS})
    full["price_date"], full["value"] = pd.to_datetime(["2020-10-01"]), [3.0]
    monkeypatch.setattr(pc, "_faostat_from_bulk", lambda y: full)
    out = pc.fetch_faostat_soybeans(year_start=2010)
    assert out["value"].tolist() == [3.0] and set(pc._FAO_CACHE_COLS) <= set(pd.read_parquet(cache).columns)


class _FakeResp:
    def __init__(self, status: int, text: str) -> None:
        self.status_code, self.text = status, text

    def json(self):
        import json as _j
        return _j.loads(self.text)

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            import httpx
            req = httpx.Request("GET", "https://example.invalid")
            raise httpx.HTTPStatusError("err", request=req, response=httpx.Response(self.status_code, request=req))


def test_gdelt_nonjson_without_throttle_mark_tries_every_query(monkeypatch) -> None:
    from src.pipeline.connectors import geointel_connector as gc
    calls: list[str] = []

    def fake_get(url, params=None, label=""):
        calls.append(label)
        return _FakeResp(200, "<html>temporarily unavailable</html>")
    monkeypatch.setattr(gc, "limited_get", fake_get)
    monkeypatch.setattr(gc, "GDELT_NONJSON_RETRY_S", 0)
    assert gc.fetch_gdelt_sbo_events().empty
    assert len(calls) == 2 * len(gc.GDELT_QUERIES)          # 쿼리마다 1회 재요청, 중단 없음


def test_gdelt_throttle_text_or_429_stops_loop(monkeypatch) -> None:
    from src.pipeline.connectors import geointel_connector as gc
    for resp in (_FakeResp(200, "Please limit requests to one every 5 seconds"), _FakeResp(429, "{}")):
        calls: list[str] = []
        first = [True]

        def fake_get(url, params=None, label="", _r=resp):
            calls.append(label)
            if first[0]:                                  # 첫 응답은 비JSON → 재요청이 제한 응답
                first[0] = False
                return _FakeResp(200, "")
            return _r
        monkeypatch.setattr(gc, "limited_get", fake_get)
        monkeypatch.setattr(gc, "GDELT_NONJSON_RETRY_S", 0)
        assert gc.fetch_gdelt_sbo_events().empty and len(calls) == 2


def test_nass_cadence_is_weekly_in_season() -> None:
    from datetime import date as _d
    from src.forecasting.variable_importance_g1 import _cadence_bdays
    assert _cadence_bdays("nass_crop_progress", _d(2026, 7, 1)) == 10
    assert _cadence_bdays("nass_crop_progress", _d(2026, 1, 15)) == 110


def test_superseded_note_requires_fresh_replacement() -> None:
    from src.forecasting import variable_importance_g1 as g1
    frames = {"fx_brl_usd_historical": _frame("FX_BRL_USD", "2026-01-05"),
              "economic_indicators": _frame("DEXBZUS", "2026-03-02")}     # 대체 계열도 멈춤
    assert g1._superseded_note("fx_brl_usd_historical", frames) is None


def test_ais_composite_marked_without_revision_history() -> None:
    from src.pipeline.asof import revision_status
    assert revision_status("SBO_STRAIT_RISK_COMPOSITE") == "none"    # G1 투입 제외·면책 대상
    assert revision_status("AIS_HORMUZ_TANKERS_UNIQUE") == "n/a"


def test_ais_unreadable_input_holds_publication(tmp_path, monkeypatch) -> None:
    from src.pipeline.connectors import ais_connector as ais
    (tmp_path / "ais_strait_risk_20261210.parquet").write_bytes(b"not parquet")
    with pytest.raises(ValueError):
        ais._listener_history(str(tmp_path))


def test_nass_response_without_data_list_raises(monkeypatch) -> None:
    from src.pipeline.connectors import production_connector as pc

    class R:
        def json(self):
            return {"error": ["exceeds limit"]}
    monkeypatch.setenv("USDA_API_KEY", "k")
    monkeypatch.setattr(pc, "_get", lambda url, params: R())
    with pytest.raises(ValueError):
        pc.fetch_usda_nass_crop_progress(2026)


def test_faostat_refresh_losing_country_keeps_cache(tmp_path, monkeypatch) -> None:
    from src.pipeline.connectors import production_connector as pc
    cache = tmp_path / "fao.parquet"
    base = pd.DataFrame({c: ["x", "x"] for c in pc._FAO_CACHE_COLS})
    base["price_date"], base["value"], base["country"] = pd.to_datetime(["2009-10-01", "2024-10-01"]), [1.0, 2.0], ["BR", "US"]
    base.to_parquet(cache)
    import os as _os, time as _t
    old = _t.time() - 30 * 86400
    _os.utime(cache, (old, old))                                  # 갱신 주기 경과
    fresh = base.copy()
    fresh["country"] = ["BR", "BR"]                               # US 누락
    monkeypatch.setattr(pc, "FAOSTAT_CACHE", cache)
    monkeypatch.setattr(pc, "_faostat_from_bulk", lambda y: fresh)
    out = pc.fetch_faostat_soybeans(year_start=2009)
    assert set(out["country"]) == {"BR", "US"}                    # 캐시 유지
    assert set(pd.read_parquet(cache)["country"]) == {"BR", "US"}


def test_eligible_rows_drop_future_observations() -> None:
    from src.forecasting.variable_importance_g1 import _latest_date
    now = pd.Timestamp.now("UTC").tz_localize(None).normalize()
    f = pd.DataFrame({"price_date": [now - pd.Timedelta(days=40), now + pd.Timedelta(days=20)],
                      "indicator_code": "ONI", "value": [0.5, 0.9]})
    assert _latest_date(f, ("ONI",)) == now - pd.Timedelta(days=40)


def test_gdelt_nonjson_log_gets_nonjson_remedy(de) -> None:
    line = "[경고] GDELT 'soybean oil export' 재시도 후 실패: GDELT 비JSON 응답(제한 표지 없음, 본문 200자)"
    assert "page instead of data" in (de._remedy(line) or "")


def test_settlement_late_correction_still_cuts_extension(tmp_path) -> None:
    from src.evaluation import band_backtest as bb
    mart = pd.Series(50.0, index=pd.bdate_range("2025-12-01", "2025-12-31"))
    T = pd.Timestamp
    pd.DataFrame({"price_date": pd.to_datetime(["2026-01-02", "2026-01-05", "2026-01-05", "2026-01-06"]),
                  "indicator_code": "CBOT_BO_CLOSE", "value": [60.0, 61.0, 61.5, 62.0],
                  "available_at": [T("2026-01-02 20:00"), T("2026-01-05 20:00"), T("2026-01-07 10:00"),
                                   T("2026-01-06 20:00")]}).to_parquet(tmp_path / "s.parquet")
    out, note = bb._extend_with_settlement(mart, tmp_path / "s.parquet")
    assert out.index.max() == T("2026-01-02") and "정정 판" in note


def test_nass_one_statistic_empty_raises(monkeypatch) -> None:
    from src.pipeline.connectors import production_connector as pc
    good = {"data": [{"unit_desc": "PCT PLANTED", "week_ending": "2026-05-03", "Value": "10"}]}

    class R:
        def __init__(self, b):
            self.b = b

        def json(self):
            return self.b
    seq = iter([R(good), R({"data": []})])
    monkeypatch.setenv("USDA_API_KEY", "k")
    monkeypatch.setattr(pc, "_get", lambda url, params: next(seq))
    with pytest.raises(ValueError):
        pc.fetch_usda_nass_crop_progress(2026)


def test_faostat_refresh_losing_interior_year_keeps_cache(tmp_path, monkeypatch) -> None:
    from src.pipeline.connectors import production_connector as pc
    cache = tmp_path / "fao.parquet"
    base = pd.DataFrame({c: ["x"] * 3 for c in pc._FAO_CACHE_COLS})
    base["price_date"] = pd.to_datetime(["2010-10-01", "2015-10-01", "2024-10-01"])
    base["value"], base["country"] = [1.0, 2.0, 3.0], ["BR"] * 3
    base.to_parquet(cache)
    import os as _os, time as _t
    old = _t.time() - 30 * 86400
    _os.utime(cache, (old, old))
    asked: list[int] = []
    monkeypatch.setattr(pc, "FAOSTAT_CACHE", cache)
    monkeypatch.setattr(pc, "_faostat_from_bulk", lambda y: asked.append(y) or base.drop(index=1))
    out = pc.fetch_faostat_soybeans(year_start=2010)
    assert len(out) == 3 and len(pd.read_parquet(cache)) == 3


def test_nass_statistic_with_only_invalid_rows_raises(monkeypatch) -> None:
    from src.pipeline.connectors import production_connector as pc
    good = {"data": [{"unit_desc": "PCT PLANTED", "week_ending": "2026-05-03", "Value": "10"}]}
    bad = {"data": [{"unit_desc": "PCT GOOD", "week_ending": "2026-05-03", "Value": "nan"},
                    {"unit_desc": "PCT GOOD", "week_ending": "not-a-date", "Value": "60"}]}

    class R:
        def __init__(self, b):
            self.b = b

        def json(self):
            return self.b
    seq = iter([R(good), R(bad)])
    monkeypatch.setenv("USDA_API_KEY", "k")
    monkeypatch.setattr(pc, "_get", lambda url, params: next(seq))
    with pytest.raises(ValueError):
        pc.fetch_usda_nass_crop_progress(2026)


def test_nass_mixed_date_formats_keep_every_row(monkeypatch) -> None:
    from src.pipeline.connectors import production_connector as pc
    a = {"data": [{"unit_desc": "PCT PLANTED", "week_ending": "2026-06-07", "Value": "90"}]}
    b = {"data": [{"unit_desc": "PCT GOOD", "week_ending": "06/14/2026", "Value": "60"}]}

    class R:
        def __init__(self, x):
            self.x = x

        def json(self):
            return self.x
    seq = iter([R(a), R(b)])
    monkeypatch.setenv("USDA_API_KEY", "k")
    monkeypatch.setattr(pc, "_get", lambda url, params: next(seq))
    df = pc.fetch_usda_nass_crop_progress(2026)
    assert df["price_date"].notna().all() and len(df) == 2
