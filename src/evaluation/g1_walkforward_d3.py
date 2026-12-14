"""G1 구간별 검증 보고(회신 8 · D3, 2026-12-13) — 보고 전용, 운영 산출물·모델 승격 없음.

질문: G1 핵심 변인으로 만든 단순 선형 모형이 '마지막 값 유지'(수익률 0) 기준선보다
과거 위기 구간(2012·2018·2020·2022·2025)에서 나았는가, 그리고 검증 방식에 따라 결론이 바뀌는가.

검증 방식(사전 등록 — 결과를 보고 바꾸지 않음):
  A 누적형 walk-forward(anchored)  — 시험 연도마다 그 전 전체로 학습
  R 고정창 walk-forward(rolling)   — 직전 5년만 학습
  C CPCV(조합 정화 교차검증)        — 6구간 중 2구간 시험, 정화(purge)=h거래일 · 금지(embargo)=20거래일
  G 국면 조건부(변동성 3분위)        — 학습 구간의 분위 경계로 표본을 나눠 분위별 모형, 시험 시점의 과거 변동성으로 선택
  O 온라인 변화점(CUSUM)             — 과거 자료만으로 변동성 급변 경보 시점·지연 측정(예측 아님)
2026은 학습·집계에서 빼고 '그림자 구간'으로만 따로 표기(미완결 사건).

누수 차단: 전처리·변수 선택·정규화 강도 선택은 모두 각 학습 구간 안에서만 적합한다.
라벨 겹침(h거래일 전방 수익률)은 정화·금지로 차단. 통계 검정은 Diebold–Mariano(HAC, h−1 시차) 1종만.

실행: python -m src.evaluation.g1_walkforward_d3 [--mart PATH] [--out DIR]
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import ElasticNetCV
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

_ROOT = Path(__file__).resolve().parents[2]
HORIZONS = (20, 60)
SLICES = {"2012": 2012, "2018": 2018, "2020": 2020, "2022": 2022, "2025": 2025}
TEST_YEARS = range(2012, 2026)
ROLL_YEARS = 5
CPCV_GROUPS, CPCV_TEST = 6, 2
EMBARGO = 20
COVERAGE_MIN = 0.90
CUSUM_K, CUSUM_H, EWMA_LAMBDA = 0.5, 8.0, 0.94
SEED = 20261213


def load(mart: Path) -> tuple[pd.DataFrame, list[str]]:
    m = pd.read_parquet(mart)
    m["price_date"] = pd.to_datetime(m["price_date"])
    m = m.sort_values("price_date").reset_index(drop=True)
    base = m[m["price_date"] <= "2025-12-31"]
    pool = [c for c in m.columns if c.startswith("feat_") and c.endswith("__z90")]
    feats = [c for c in pool if base[c].notna().mean() >= COVERAGE_MIN]
    if not feats:
        raise SystemExit("[오류] 사용 가능한 __z90 변수가 없음 — 마트를 확인하세요.")
    return m, feats


def _model(h: int):
    cv = TimeSeriesSplit(n_splits=3, gap=h)
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                         ElasticNetCV(l1_ratio=0.5, alphas=20, cv=cv, max_iter=5000,
                                      random_state=SEED, selection="random"))


def _purge(train: np.ndarray, test: np.ndarray, h: int, n: int) -> np.ndarray:
    """시험 구간과 라벨이 겹치는 학습 표본(정화)과 시험 직후 금지 구간을 뺀다."""
    keep = np.ones(n, bool)
    for blk in _blocks(test):
        lo, hi = blk[0], blk[-1]
        keep[max(0, lo - h):lo] = False                  # 라벨 t..t+h가 시험 구간에 걸침
        keep[hi + 1:min(n, hi + 1 + EMBARGO)] = False    # 시험 직후 금지(자기상관 누수)
    return train[keep[train]]


def _blocks(idx: np.ndarray) -> list[np.ndarray]:
    if len(idx) == 0:
        return []
    cut = np.where(np.diff(idx) > 1)[0] + 1
    return np.split(idx, cut)


def fit_predict(df: pd.DataFrame, feats: list[str], y: str, tr: np.ndarray, te: np.ndarray,
                h: int) -> np.ndarray:
    tr = tr[df[y].values[tr] == df[y].values[tr]]        # 라벨 결측 제외
    mdl = _model(h).fit(df[feats].values[tr], df[y].values[tr])
    return mdl.predict(df[feats].values[te])


def _realized_vol(df: pd.DataFrame) -> pd.Series:
    r = np.log(df["target_close"]).diff()
    return r.rolling(60, min_periods=40).std()            # t까지의 과거 자료만


def run_schemes(df: pd.DataFrame, feats: list[str]) -> pd.DataFrame:
    yrs = df["price_date"].dt.year.values
    n = len(df)
    allidx = np.arange(n)
    rows = []
    vol = _realized_vol(df).values
    for h in HORIZONS:
        y = f"target_ret{h}"
        lab = df[y].notna().values
        for ty in TEST_YEARS:
            te = allidx[(yrs == ty) & lab]
            if len(te) == 0:
                continue
            # A 누적형
            tr = _purge(allidx[yrs < ty], te, h, n)
            rows.append(_rec("A", h, te, fit_predict(df, feats, y, tr, te, h)))
            # R 고정창
            tr = _purge(allidx[(yrs < ty) & (yrs >= ty - ROLL_YEARS)], te, h, n)
            rows.append(_rec("R", h, te, fit_predict(df, feats, y, tr, te, h)))
            # G 국면 조건부 — 학습 구간 분위 경계, 시험 시점 과거 변동성으로 선택
            tr = _purge(allidx[yrs < ty], te, h, n)
            tr = tr[~np.isnan(vol[tr])]
            q1, q2 = np.nanquantile(vol[tr], [1 / 3, 2 / 3])
            def tier(v: np.ndarray) -> np.ndarray:
                return np.where(np.isnan(v), 1, np.digitize(v, [q1, q2]))
            pred = np.full(len(te), np.nan)
            tt, ttr = tier(vol[te]), tier(vol[tr])
            for k in (0, 1, 2):
                sel = tt == k
                if sel.any():
                    sub = tr[ttr == k]
                    pred[sel] = fit_predict(df, feats, y, sub if len(sub) > 250 else tr, te[sel], h)
            rows.append(_rec("G", h, te, pred))
        # C CPCV (2010~2025)
        base = allidx[(yrs <= 2025) & lab]
        groups = np.array_split(base, CPCV_GROUPS)
        for comb in itertools.combinations(range(CPCV_GROUPS), CPCV_TEST):
            te = np.concatenate([groups[g] for g in comb])
            tr = _purge(np.setdiff1d(base, te), te, h, n)
            rows.append(_rec("C", h, te, fit_predict(df, feats, y, tr, te, h), split="-".join(map(str, comb))))
        # 2026 그림자
        te = allidx[(yrs == 2026) & lab]
        if len(te):
            tr = _purge(allidx[yrs <= 2025], te, h, n)
            rows.append(_rec("A", h, te, fit_predict(df, feats, y, tr, te, h), split="2026그림자"))
    return pd.concat(rows, ignore_index=True)


def _rec(scheme: str, h: int, te: np.ndarray, pred: np.ndarray, split: str = "") -> pd.DataFrame:
    return pd.DataFrame({"scheme": scheme, "h": h, "i": te, "pred": pred, "split": split})


def _dm(e_m: np.ndarray, e_b: np.ndarray, h: int) -> float | None:
    """Diebold–Mariano(제곱오차, Newey–West h−1 시차) 양측 p값."""
    d = e_m ** 2 - e_b ** 2
    n = len(d)
    if n < 30:
        return None
    dc = d - d.mean()
    lr = dc @ dc / n
    for k in range(1, min(h, n - 1)):
        lr += 2 * (1 - k / h) * (dc[k:] @ dc[:-k]) / n
    if lr <= 0:
        return None
    stat = d.mean() / math.sqrt(lr / n)
    return float(math.erfc(abs(stat) / math.sqrt(2)))


def score(y: np.ndarray, p: np.ndarray, h: int) -> dict:
    ok = ~np.isnan(y) & ~np.isnan(p)
    y, p = y[ok], p[ok]
    if len(y) == 0:
        return {"n": 0}
    sse_b, sse_m = float((y ** 2).sum()), float(((y - p) ** 2).sum())
    nz = y != 0
    return {"n": int(len(y)),
            "r2_oos": round(1 - sse_m / sse_b, 4) if sse_b > 0 else None,
            "mae_ratio": round(float(np.abs(y - p).mean() / np.abs(y).mean()), 4),
            "hit": round(float((np.sign(p[nz]) == np.sign(y[nz])).mean()), 4) if nz.any() else None,
            "dm_p": (lambda v: None if v is None else round(v, 4))(_dm(y - p, y, h))}


def summarize(df: pd.DataFrame, res: pd.DataFrame) -> dict:
    yrs = df["price_date"].dt.year.values
    out: dict = {"overall": {}, "slices": {}, "cpcv": {}, "shadow_2026": {}}
    for h in HORIZONS:
        y = df[f"target_ret{h}"].values
        for sch in ("A", "R", "G"):
            r = res[(res.scheme == sch) & (res.h == h) & (res.split == "")]
            out["overall"][f"{sch}_h{h}"] = score(y[r.i.values], r.pred.values, h)
            for name, yr in SLICES.items():
                rr = r[yrs[r.i.values] == yr]
                out["slices"][f"{sch}_h{h}_{name}"] = score(y[rr.i.values], rr.pred.values, h)
            calm = r[~np.isin(yrs[r.i.values], list(SLICES.values()))]
            out["slices"][f"{sch}_h{h}_평시"] = score(y[calm.i.values], calm.pred.values, h)
        c = res[(res.scheme == "C") & (res.h == h)]
        per = [score(y[g.i.values], g.pred.values, h)["r2_oos"] for _, g in c.groupby("split")]
        per = [v for v in per if v is not None]
        out["cpcv"][f"h{h}"] = {"splits": len(per), "r2_oos_median": round(float(np.median(per)), 4),
                                 "r2_oos_min": round(float(min(per)), 4), "r2_oos_max": round(float(max(per)), 4),
                                 "share_positive": round(float(np.mean([v > 0 for v in per])), 4)}
        s = res[(res.split == "2026그림자") & (res.h == h)]
        out["shadow_2026"][f"h{h}"] = score(y[s.i.values], s.pred.values, h)
    return out


def online_changepoints(df: pd.DataFrame) -> dict:
    """양측 아님 — 변동성 '상승' 급변만 감지하는 CUSUM(Page 1954). 과거 자료만 사용."""
    r = np.log(df["target_close"]).diff().values
    dates = df["price_date"].values
    var = np.nanvar(r[1:61])
    s, alarms = 0.0, []
    for t in range(61, len(r)):
        if np.isnan(r[t]):
            continue
        z = r[t] ** 2 / var - 1
        s = max(0.0, s + z - CUSUM_K)
        if s > CUSUM_H:
            alarms.append(pd.Timestamp(dates[t]))
            s = 0.0
        var = EWMA_LAMBDA * var + (1 - EWMA_LAMBDA) * r[t] ** 2     # 경보 판정 뒤 갱신(당일 미포함)
    al = pd.Series(alarms)
    per_year = al.dt.year.value_counts().sort_index().to_dict() if len(al) else {}
    first = {}
    for name, yr in SLICES.items():
        a = al[al.dt.year == yr]
        first[name] = None if a.empty else str(a.iloc[0].date())
    return {"params": {"k": CUSUM_K, "h": CUSUM_H, "ewma_lambda": EWMA_LAMBDA},
            "alarms_total": int(len(al)), "alarms_per_year": {int(k): int(v) for k, v in per_year.items()},
            "first_alarm_in_slice": first}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mart", default=str(_ROOT / "data" / "gold" / "feature_mart.parquet"))
    ap.add_argument("--out", default=str(_ROOT / "data" / "processed"))
    a = ap.parse_args(argv)
    df, feats = load(Path(a.mart))
    res = run_schemes(df, feats)
    summ = summarize(df, res)
    summ["changepoint"] = online_changepoints(df)
    summ["meta"] = {"run_date": str(date.today()), "features": len(feats),
                    "rows": int(len(df)), "first": str(df.price_date.min().date()),
                    "last": str(df.price_date.max().date()), "horizons": list(HORIZONS),
                    "baseline": "마지막 값 유지(전방 수익률 0)", "rolling_years": ROLL_YEARS,
                    "cpcv": f"{CPCV_GROUPS}구간·시험 {CPCV_TEST} · 정화 h · 금지 {EMBARGO}거래일"}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    p = out / "g1_walkforward_d3.json"
    p.write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[완료] {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
