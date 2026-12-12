"""G2 밴드 백테스트 — 기준선 분위 밴드의 워크포워드 성적 (2026-09-14 · R-038).

목적: G2 Preview(동결 하 백테스트 전용)의 **기대 정확도 하한**을 실측으로 잡는다.
Champion 스택(SARIMAX + Quantile LightGBM + EGARCH-X → EnCQR)은 미구현이므로, 여기서는
기준선 3종만 산출하고 Champion의 기대 개선은 문헌 근거로 INFERENCE 표기한다(문서 참조).

기준선
  B1 최근값(last value): 분포 폭 0 — 점 예측 기준선(pinball 비교용)
  B2 롤링 경험 분위(직전 250거래일 h일 로그수익률의 P10/P25/P50/P75/P90) — 브리프 참고 범위와 동형
  B3 계절 naive: 1년 전 같은 시점의 h일 수익률을 중앙으로, 폭은 B2와 동일
지표(모델 방법론 §Validation Protocol): pinball(P10/P50/P90)·경험 포함률(50/80%)·평균 폭·
  스트레스 슬라이스별 포함률·락박스(2025-07~12) 별도. 방향 적중률은 산출하지 않는다.
누수 차단: t 시점 분위는 t까지 확정된 수익률(r[t] = t−h→t)만 사용. 실측 = t→t+h.

실행: python -m src.evaluation.band_backtest  → reports/market/g2_band_backtest_{date}.md + JSON
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.evaluation.g1_reliability import HORIZONS, STRESS_SLICES, WINDOW_END, WINDOW_START, load_inputs  # noqa: E402

QUANTILES = (0.10, 0.25, 0.50, 0.75, 0.90)
ROLL = 250
# 락박스(2026-11-20 개정): 구 2025-07-01~12-31은 방식 선택(B4a′, 2026-11-19 동결) 과정에서 이미 열람돼
# '손대지 않은 구간' 자격을 잃음 → 본 평가에 편입하고, 동결 이후부터 전향 락박스로 새로 쌓는다.
LOCKBOX = ("2026-11-20", "2099-12-31")
PRIOR_LOCKBOX = ("2025-07-01", "2025-12-31")   # 편입한 구 락박스(1회 결과 보고용 표기)
B4A_LAMBDA = {1: 0.94, 5: 0.94, 20: 0.97, 60: 0.97}
B4A_Z = {0.10: -1.2816, 0.25: -0.6745, 0.50: 0.0, 0.75: 0.6745, 0.90: 1.2816}
EWMA_SEED_DAILY_VOL = 0.015


def pinball(y: pd.Series, q_pred: pd.Series, q: float) -> float:
    d = y - q_pred
    return float(np.mean(np.maximum(q * d, (q - 1) * d)))


def _baseline_bands(logc: pd.Series, h: int) -> dict[str, pd.DataFrame]:
    """각 기준선의 t 시점 분위 예측(로그수익률 단위) — 인덱스 t, 열 q."""
    r_past = logc - logc.shift(h)                     # t에 확정된 t−h→t 수익률
    roll = {q: r_past.rolling(ROLL, min_periods=120).quantile(q) for q in QUANTILES}
    b2 = pd.DataFrame(roll)
    b1 = pd.DataFrame({q: 0.0 for q in QUANTILES}, index=logc.index)      # 최근값 유지 = 수익률 0
    seasonal_center = r_past.shift(252 - h).fillna(0.0)                   # 1년 전 같은 시점의 h일 수익률
    b3 = b2.sub(b2[0.50], axis=0).add(seasonal_center, axis=0)
    # B4a′(적용 방식): 중심 0, 폭 = EWMA 일변동성(t 종가까지) × √h × 정규 분위 — 화면과 같은 산식
    r = logc.diff().to_numpy()
    lam = B4A_LAMBDA.get(h, 0.97)
    s2 = np.empty(len(r))
    s2[0] = EWMA_SEED_DAILY_VOL ** 2
    for t in range(1, len(r)):
        rt = r[t] if not np.isnan(r[t]) else 0.0
        s2[t] = lam * s2[t - 1] + (1 - lam) * rt ** 2
    sd = pd.Series(np.sqrt(s2) * np.sqrt(h), index=logc.index)
    b4 = pd.DataFrame({q: sd * z for q, z in B4A_Z.items()})
    return {"B1 최근값": b1, "B2 롤링 경험 분위(250일)": b2, "B3 계절 naive": b3, "B4a′ EWMA 지평별 λ(적용)": b4}


def run_backtest(close: pd.Series) -> dict[str, Any]:
    logc = np.log(close.astype(float).sort_index())
    out: dict[str, Any] = {"quantiles": list(QUANTILES), "roll": ROLL, "window": [WINDOW_START, WINDOW_END],
                           "lockbox": list(LOCKBOX), "prior_lockbox": list(PRIOR_LOCKBOX), "horizons": {}}
    for h in HORIZONS:
        realized = logc.shift(-h) - logc
        outcome_date = pd.Series(logc.index, index=logc.index).shift(-h)   # t 예측의 채점일(t+h)
        bands = _baseline_bands(logc, h)
        res_h: dict[str, Any] = {}
        for name, bd in bands.items():
            j_all = pd.concat([realized.rename("y"), bd], axis=1).dropna()
            j = j_all[(j_all.index >= pd.Timestamp(WINDOW_START)) & (j_all.index <= pd.Timestamp(WINDOW_END))]
            if len(j) < 300:
                res_h[name] = {"status": "표본 부족"}
                continue
            # 전향 락박스는 분석창 밖(동결 이후)이므로 전체 실현 쌍에서 따로 뽑음
            lock_df = j_all[(j_all.index >= pd.Timestamp(LOCKBOX[0])) & (j_all.index <= pd.Timestamp(LOCKBOX[1]))]
            # 본 평가는 채점일까지 락박스 이전이어야 함 — 경계 h일을 비워 락박스 실측이 섞이지 않게(정화)
            main = j[(outcome_date.reindex(j.index) < pd.Timestamp(LOCKBOX[0])).to_numpy()]
            prior = main[(main.index >= pd.Timestamp(PRIOR_LOCKBOX[0])) & (main.index <= pd.Timestamp(PRIOR_LOCKBOX[1]))]
            def _score(sub: pd.DataFrame) -> dict[str, Any]:
                y = sub["y"]
                return {
                    "n": int(len(sub)),
                    "pinball_p10": round(pinball(y, sub[0.10], 0.10), 5),
                    "pinball_p50": round(pinball(y, sub[0.50], 0.50), 5),
                    "pinball_p90": round(pinball(y, sub[0.90], 0.90), 5),
                    "coverage_50": round(float(((y >= sub[0.25]) & (y <= sub[0.75])).mean()), 3),
                    "coverage_80": round(float(((y >= sub[0.10]) & (y <= sub[0.90])).mean()), 3),
                    "width_80_pct": round(float((sub[0.90] - sub[0.10]).mean() * 100), 2),
                    "mae_p50_pct": round(float((y - sub[0.50]).abs().mean() * 100), 2)}
            entry = {"walk_forward": _score(main),
                     "lockbox": _score(lock_df) if len(lock_df) >= 20 else {"status": f"축적 중({len(lock_df)}건)"},
                     "prior_lockbox": _score(prior) if len(prior) >= 20 else {"status": "표본 부족"},
                     "by_slice": {}}
            for sname, (s, e) in STRESS_SLICES.items():
                m = (main.index >= pd.Timestamp(s)) & (main.index <= pd.Timestamp(e))
                if m.sum() >= 20:
                    entry["by_slice"][sname] = {"n": int(m.sum()),
                                                "coverage_80": round(float(((main["y"] >= main[0.10]) & (main["y"] <= main[0.90]))[m].mean()), 3)}
            res_h[name] = entry
        out["horizons"][str(h)] = res_h
    return out


def render_markdown(res: dict[str, Any], basis: str) -> str:
    L = [f"# G2 밴드 백테스트 — 기준선 3종 (기대 정확도 하한) — {date.today().isoformat()}", "",
         f"> 입력 기반: **{basis}** · 분석창 {res['window'][0]}~{res['window'][1]} · 전향 락박스 {res['lockbox'][0]}~(동결 이후 축적) · 구 락박스 {res['prior_lockbox'][0]}~{res['prior_lockbox'][1]}는 방식 선택에 이미 쓰여 본 평가에 편입 · 롤링 창 {res['roll']}거래일",
         "> 산출은 기준선의 과거 표본 성적이며 Champion 스택 성적이 아니다. 방향 판단·오를 가능성 같은 확률 주장은 산출하지 않는다.", ""]
    for h in HORIZONS:
        L.append(f"## 지평 {h}거래일")
        L.append("")
        L.append("| 기준선 | 표본 | pinball P10 | pinball P50 | pinball P90 | 포함률 50% | 포함률 80% | 80% 폭 | 중앙 MAE | 락박스 80% 포함률 |")
        L.append("|---|---|---|---|---|---|---|---|---|---|")
        for name, e in res["horizons"][str(h)].items():
            if e.get("status"):
                L.append(f"| {name} | {e['status']} | | | | | | | | |")
                continue
            w, lk = e["walk_forward"], e["lockbox"]
            L.append(f"| {name} | {w['n']:,} | {w['pinball_p10']} | {w['pinball_p50']} | {w['pinball_p90']} | "
                     f"{w['coverage_50']*100:.0f}% | {w['coverage_80']*100:.0f}% | {w['width_80_pct']:.1f}%(로그) | {w['mae_p50_pct']:.2f}% | "
                     f"{(str(round(lk['coverage_80']*100)) + '%') if lk.get('coverage_80') is not None else lk.get('status')} |")
        L.append("")
        b2 = res["horizons"][str(h)].get("B2 롤링 경험 분위(250일)", {})
        if b2.get("by_slice"):
            L.append("스트레스 구간 80% 포함률(롤링 경험 분위): " +
                     " · ".join(f"{k} {v['coverage_80']*100:.0f}%" for k, v in b2["by_slice"].items()))
            L.append("")
    return "\n".join(L) + "\n"


SETTLEMENT_PATH = _ROOT / "data" / "raw" / "cbot_session_close.parquet"


def _extend_with_settlement(close: pd.Series, path: Path = SETTLEMENT_PATH) -> tuple[pd.Series, str]:
    """마트 종가 뒤에 정산가 정본(CBOT_BO_CLOSE)의 이후 구간을 잇는다.

    2026-12-12: 마트 기본 종료일(2025-12-31)이 전향 락박스(2026-11-20~)보다 앞서 락박스 채점이 늘 0건이었다.
    겹치는 날은 마트 값을 그대로 두고, 마트 마지막 날 **이후** 정산가만 붙인다(과거 구간은 바꾸지 않음).
    """
    if not path.is_file():
        return close, ""
    d = pd.read_parquet(path)
    d = d[d["indicator_code"] == "CBOT_BO_CLOSE"].copy()
    d["price_date"] = pd.to_datetime(d["price_date"], errors="coerce")
    d["value"] = pd.to_numeric(d["value"], errors="coerce")
    # 날짜·가격이 유효하고 **가용 시각이 확인된** 행만, 아직 가용하지 않은 행은 제외(Codex 12-12 검토).
    #   가용 시각 열이 없거나 판독되지 않는 행은 쓰지 않는다 — 언제 알 수 있었는지 모르면 예측 시점에 섞일 수 있음.
    d = d[d["price_date"].notna() & np.isfinite(d["value"]) & (d["value"] > 0)]
    if "available_at" not in d.columns:
        print("[경고] 정산가 정본에 available_at 없음 — 락박스 연장 보류")
        return close, ""
    av = pd.to_datetime(d["available_at"], errors="coerce", utc=True).dt.tz_localize(None)
    d = d.assign(_av=av)[av.notna() & (av <= pd.Timestamp.now("UTC").tz_localize(None))]
    # 백테스트는 예측 시점 t에 t일 종가까지 쓴다 → **그날 안에 가용했던** 정산가만 잇는다. 늦게 도착한 행은
    #   그 날짜를 예측 시점으로 쓰면 미래 정보가 되므로 제외(실측 2026-12-12: 4,261행 전부 당일 가용).
    # 같은 날 가용이어야 함 — 관측일 뒤에 도착한 행(늦은 도착)과 관측일보다 앞선 가용 시각(날짜 오류)을 모두 뺀다.
    #   이 백테스트의 예측 시점은 't일 정산 확정 이후'로 정의된다(마트의 target_close와 같은 계약).
    d = d[d["price_date"] > close.index.max()]              # 연장 구간만 본다(겹치는 과거 구간은 마트 값 유지)
    # 한 날짜에 값이 다른 판이 둘 이상이면(정정) 단일 계열로는 예측 시점의 판과 채점 시점의 판을 구분할 수 없다
    #   → 첫 정정일 **전날까지만** 잇는다(누수 대신 표본을 줄임). 정정은 늦게 도착한 판까지 **모두** 보고 찾는다
    #   (당일 규칙보다 먼저 — 당일 판과 늦은 정정이 공존하는 날을 놓치지 않게, Codex 12-12 5차).
    conflict = d.groupby("price_date")["value"].nunique()
    conflict = conflict[conflict > 1].index
    cut_note = ""
    if len(conflict):
        first = conflict.min()
        d = d[d["price_date"] < first]
        cut_note = f" (정정 판 발견 {first:%Y-%m-%d} — 그 전날까지만 연장)"
        print(f"[경고] 정산가 정본 {len(conflict)}일에 값이 다른 판 — {first:%Y-%m-%d} 이전까지만 연장")
    off = d["_av"].dt.normalize() != d["price_date"].dt.normalize()
    if off.any():
        print(f"[경고] 정산가 정본 {int(off.sum())}행의 가용일이 관측일과 다름 — 락박스 연장에서 제외")
        d = d[~off]
    s = d.drop_duplicates("price_date").set_index("price_date")["value"].astype(float).sort_index()
    tail = s[s.index > close.index.max()]
    if tail.empty:
        return close, ""
    return (pd.concat([close.astype(float), tail]).sort_index(),
            f" + 정산가 정본 {tail.index.min():%Y-%m-%d}~{tail.index.max():%Y-%m-%d} {len(tail)}일{cut_note}")


def main() -> int:
    inp = load_inputs()
    close, ext = _extend_with_settlement(inp.close)
    res = run_backtest(close)
    res["basis"] = inp.basis + ext
    Path("data/processed").mkdir(exist_ok=True, parents=True)
    Path("data/processed/g2_band_backtest_latest.json").write_text(
        json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    out = Path("reports/market") / f"g2_band_backtest_{date.today().isoformat()}.md"
    out.write_text(render_markdown(res, res["basis"]), encoding="utf-8")
    print(f"[완료] G2 밴드 백테스트 → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
