#!/usr/bin/env python3
"""
대두유 한국향 해상 운임 추정 v0 — 유료 운임 데이터 없이 보유 데이터만으로 (2026-12-07)

무엇을 하는가:
    ① 항해비 공식: MR 탱커(약 4.5~5만 dwt) 한 항차의 용선료(TCE)·벙커유·운하·항비를 더해 톤당 운임($/t)을 낸다.
       계수와 출처는 docs/operations/freight_basis_free_data_2026_12_07.md §3 표에 있다(코드 상수 = 문서 표).
    ② 통계 보정: 관세청 실측 CIF − FOB 상당가(미국: GATS 수출 단가)의 월별 잔차에 공식값을 선형 보정하고
       walk-forward(확장 창)로 오차(MAE·편향)를 잰다. 보정은 후방 자료만 쓴다(누수 없음).

거리: config/route_scenarios.yaml 의 normal_nm(평시 항로 근사)을 그대로 쓴다 — 단일 원천.
해석 규율: 공식값은 근사치(INFERENCE)다. 실측 탱커 운임(정답 계열)은 보유하지 않는다 — 보정 대상은
    'CIF − FOB 상당가' 잔차이며, 여기에는 운임 외에 보험·품질·계약 시점 차이가 섞여 있다.
보정 결과(2026-12-07 실측, 문서 §4): 미국 2010~2016 잔차 평균은 공식값(약 85$/t)보다 훨씬 작고(−7~+35$/t)
    잡음(표준편차 48~89$/t)이 커서, 보정식이 12개월 평균 기준선을 이기지 못했다 — 공식은 보정 없이 근사로 쓴다.
산출물은 parquet로 저장하지 않으므로 as-of 필드 부여 대상이 아니다(입력이 as-of 정합이어야 함).
스케줄 미연결(2026-12-07) — 분석·보고서 보조용.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
ROUTE_CONFIG = ROOT / "config" / "route_scenarios.yaml"

HOURS_PER_DAY = 24
ULSAN_TO_INCHEON_NM = 480        # 울산→인천 근사(대한해협·제주 남방 경유 대권 합 479해리, 문서 §3)
PNW_TO_KOREA_NM = 4_720          # 미 북서부(칼라마)→울산 근사 — route_scenarios.yaml 미등재라 상수(문서 §3)
MIN_CALIBRATION_MONTHS = 24      # walk-forward 보정 최소 학습 개월
# VLSFO($/t) ≈ Brent($/bbl) × 비율 — 2020-02~2026 월별 실측 중앙값(IQR 7.62~8.16, 문서 §3)
BRENT_TO_VLSFO_RATIO = 7.9


@dataclass(frozen=True)
class Vessel:
    """MR 탱커 기본값 — 출처는 문서 §3 표. 바꿀 땐 replace(DEFAULT_MR, ...)."""
    cargo_t: float = 40_000          # 화물량(톤). Fastmarkets 남미→인도 운임 기준 4만 톤
    speed_kn: float = 13.0           # 경제 속력(노트) — MAN ES 표준 14.5노트에서 감속 운항 가정
    cons_laden_t_day: float = 21.0   # 만재 항해 연료(톤/일) — MAN ES·Poten 13~14노트 범위
    cons_ballast_t_day: float = 19.0  # 공선 항해 연료(톤/일) — 만재 대비 약 10% 낮게(가정)
    cons_port_t_day: float = 5.0     # 정박 연료(톤/일) — 공개 출처 미발견, 가정
    port_days: float = 7.0           # 선적 2·양하 3·대기 2일 — 가정
    port_cost_usd: float = 100_000   # 선적·양하 항비 합계 — 공개 출처 미발견, 가정
    weather_margin: float = 0.05     # 항해일 기상 여유 5% — 가정
    insurance_pct: float = 0.002     # 적하보험 0.2%(CIF 대비) — 가정(0.1~0.6% 범위)


DEFAULT_MR = Vessel()


@dataclass(frozen=True)
class Route:
    code: str
    laden_nm: float
    ballast_nm: float
    canal_laden_usd: float = 0.0     # 파나마 만재 통과료(Super급 탱커 약 28만 달러, Argus 2024-12)
    canal_ballast_usd: float = 0.0   # 공선 통과료(용량 요금 85% — ACP 2025 요율표, 근사 25만 달러)
    canal_days: float = 0.0


PANAMA_LADEN_USD = 280_000
PANAMA_BALLAST_USD = 250_000
PANAMA_DAYS = 1.0


def load_routes(path: Path = ROUTE_CONFIG, to_incheon: bool = True) -> dict[str, Route]:
    """route_scenarios.yaml 평시 거리 → Route. 공선 귀항은 같은 거리로 둔다(ballast_share로 조정)."""
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    extra = ULSAN_TO_INCHEON_NM if to_incheon else 0
    out: dict[str, Route] = {}
    for code, r in cfg["routes"].items():
        nm = float(r["normal_nm"]) + extra
        panama = "PANAMA" in (r.get("normal_path") or [])
        out[code] = Route(code, nm, nm,
                          PANAMA_LADEN_USD if panama else 0.0,
                          PANAMA_BALLAST_USD if panama else 0.0,
                          PANAMA_DAYS if panama else 0.0)
    out["RT-PNW-KR"] = Route("RT-PNW-KR", PNW_TO_KOREA_NM + extra, PNW_TO_KOREA_NM + extra)
    return out


def sea_days(nm: float, vessel: Vessel = DEFAULT_MR) -> float:
    return nm / (vessel.speed_kn * HOURS_PER_DAY) * (1 + vessel.weather_margin)


def voyage_cost_per_t(route: Route, bunker_usd_t: float, tc_usd_day: float,
                      vessel: Vessel = DEFAULT_MR, ballast_share: float = 1.0) -> dict[str, float]:
    """톤당 운임 = (용선료×총일수 + 벙커 + 운하 + 항비) ÷ 화물량.

    ballast_share: 공선 귀항 부담 비율(1.0 = 왕복 전액 부담, 0 = 귀항 화물 확보). 보정의 주 조정값.
    """
    if vessel.cargo_t <= 0 or bunker_usd_t < 0 or tc_usd_day < 0 or not 0 <= ballast_share <= 1:
        raise ValueError(f"[오류] 운임 입력 범위 밖: cargo={vessel.cargo_t} bunker={bunker_usd_t} "
                         f"tc={tc_usd_day} ballast_share={ballast_share}")
    laden_d = sea_days(route.laden_nm, vessel)
    ballast_d = sea_days(route.ballast_nm, vessel) * ballast_share
    canal_d = route.canal_days * (1 + ballast_share)
    total_d = laden_d + ballast_d + vessel.port_days + canal_d
    fuel_t = (laden_d * vessel.cons_laden_t_day + ballast_d * vessel.cons_ballast_t_day
              + (vessel.port_days + canal_d) * vessel.cons_port_t_day)
    hire = tc_usd_day * total_d
    bunker = fuel_t * bunker_usd_t
    canal = route.canal_laden_usd + route.canal_ballast_usd * ballast_share
    total = hire + bunker + canal + vessel.port_cost_usd
    return {"days": total_d, "laden_days": laden_d, "hire_t": hire / vessel.cargo_t,
            "bunker_t": bunker / vessel.cargo_t, "canal_t": canal / vessel.cargo_t,
            "port_t": vessel.port_cost_usd / vessel.cargo_t, "freight_t": total / vessel.cargo_t}


def insurance_per_t(cfr_usd_t: float, vessel: Vessel = DEFAULT_MR) -> float:
    """CIF = CFR ÷ (1 − 보험률) 근사에서 보험료 톤당 값."""
    return cfr_usd_t * vessel.insurance_pct / (1 - vessel.insurance_pct)


def bunker_series(vlsfo: pd.Series, brent: pd.Series,
                  ratio: float = BRENT_TO_VLSFO_RATIO) -> pd.Series:
    """월별 벙커유($/t): 실측 VLSFO 우선, 없는 달은 Brent×비율 근사로 메운다."""
    proxy = brent * ratio
    return vlsfo.combine_first(proxy).rename("bunker_usd_t")


def walk_forward_calibration(target: pd.Series, formula: pd.Series,
                             min_train: int = MIN_CALIBRATION_MONTHS) -> pd.DataFrame:
    """target ≈ a + b·formula 를 확장 창으로 매월 재적합해 다음 관측을 예측(후방 자료만).

    비교 기준선: 직전 12개 관측 평균(landed_cost 내재층과 같은 방식). 반환: 월별 예측·오차 표.
    """
    df = pd.concat({"y": target, "x": formula}, axis=1).replace([np.inf, -np.inf], np.nan)
    df = df.dropna().sort_index()   # 0 물량 단가(inf)가 MAE를 무한대로 만드는 것 차단
    rows = []
    for i in range(min_train, len(df)):
        tr = df.iloc[:i]
        b, a = np.polyfit(tr["x"], tr["y"], 1) if tr["x"].std() > 0 else (0.0, tr["y"].mean())
        naive = tr["y"].tail(12).mean()
        y, x = df["y"].iloc[i], df["x"].iloc[i]
        rows.append({"month": df.index[i], "y": y, "formula": x, "pred_cal": a + b * x,
                     "pred_naive12": naive, "a": a, "b": b})
    return pd.DataFrame(rows).set_index("month") if rows else pd.DataFrame()


def error_summary(bt: pd.DataFrame) -> dict[str, float]:
    """MAE·편향(예측−실측 평균) — 보정식·원공식·12개월 평균 기준선."""
    if bt.empty:
        return {}
    out: dict[str, float] = {"n": float(len(bt))}
    for col in ("pred_cal", "formula", "pred_naive12"):
        err = bt[col] - bt["y"]
        out[f"mae_{col}"] = float(err.abs().mean())
        out[f"bias_{col}"] = float(err.mean())
    return out


__all__ = ["Vessel", "Route", "DEFAULT_MR", "load_routes", "sea_days", "voyage_cost_per_t",
           "insurance_per_t", "bunker_series", "walk_forward_calibration", "error_summary",
           "replace"]
