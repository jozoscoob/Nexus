"""Trading Economics(TE) 동결 이후 구간을 FRED/EIA 쌍둥이 계열로 잇는 비율 보정 (2026-12-07 TE 해지 대응).

TE 수동 xlsx는 마지막 업로드(대부분 2026-11-19) 이후 갱신되지 않는다. 그 **이후 날짜에만** 같은 상품의
FRED 계열(EIA 현물)에 중앙값 비율(TE/FRED, 최근 250거래일)을 곱해 이어 붙인다.
근거: docs/operations/te_to_fred_impact_2026_12_07.md §5 항목 7.

규칙
- TE 마지막 날짜(데이터에서 산출 — 하드코딩 금지) **이하**의 값은 바꾸지 않는다. 분석창(2010~2025) 이력도 불변.
- 쌍둥이 값은 `available_at`이 있는 행만 쓰고, `asof`를 주면 `available_at ≤ asof`인 행만 쓴다(시점 정합).
- 같은 상품끼리만 잇는다. 금지 조합(유채씨→유채유, 팜유→대두유, BDI→BDRY)은 표에 넣지 않으며 import 시 검사한다.

난방유 쌍둥이는 DDFUELNYH(뉴욕항 초저유황 경유 현물)를 쓴다 — TE 난방유는 NYMEX HO 선물이고 HO는 2013년부터
초저유황 경유 규격이라 같은 상품이며, 수준 차이도 더 작다(비율 0.984 vs DHOILNYH 1.025).
"""
from __future__ import annotations

import pandas as pd

TWIN_LABEL = "EIA 대체(비율 보정)"
HISTORY_FREEZE_END = pd.Timestamp("2025-12-31")   # 분석창 끝 — 이 날짜 이하는 어떤 경우에도 잇지 않음

# TE 코드 → (FRED 쌍둥이 코드, TE/FRED 중앙값 비율)
TE_TWINS: dict[str, tuple[str, float]] = {
    "TE_BRENT_CRUDE_OIL": ("DCOILBRENTEU", 0.969),
    "TE_WTI_CRUDE_OIL": ("DCOILWTICO", 0.985),
    "TE_HEATING_OIL": ("DDFUELNYH", 0.984),
    "TE_GASOLINE": ("DGASNYH", 0.993),
}

# 같은 상품이 아니므로 절대 잇지 않는 조합(TE 코드 → 금지 쌍둥이)
FORBIDDEN_SPLICES: frozenset[tuple[str, str]] = frozenset({
    ("TE_RAPESEED", "PROILUSDM"),   # 유채씨(종자) ≠ 유채유
    ("TE_PALM_OIL", "PSOILUSDM"),   # PSOILUSDM은 IMF 대두유
    ("TE_BDI", "BDRY"),             # 해운 ETF ≠ 지수
})

assert not FORBIDDEN_SPLICES & {(k, v[0]) for k, v in TE_TWINS.items()}, "[오류] 금지된 비율 보정 조합이 등록됨"


def splice_after_te(te: pd.DataFrame, twin: pd.DataFrame, ratio: float,
                    asof: pd.Timestamp | None = None) -> pd.DataFrame:
    """TE 계열 뒤에 `쌍둥이 × ratio`를 잇는다. 입력·출력 열: price_date, value[, available_at] + source.

    TE 행은 그대로 두고, `price_date > max(TE 마지막 날짜, 2025-12-31)`인 쌍둥이 행만 추가한다.
    TE가 비어 있으면 기준 수준이 없으므로 잇지 않는다.
    """
    out = te.copy()
    out["source"] = "TE"
    if te.empty or twin.empty or "available_at" not in twin.columns:
        return out
    cut = max(pd.Timestamp(te["price_date"].max()), HISTORY_FREEZE_END)
    t = twin[(twin["price_date"] > cut) & twin["available_at"].notna()]
    if asof is not None:
        t = t[t["available_at"] <= pd.Timestamp(asof)]
    if t.empty:
        return out
    t = t.assign(value=t["value"] * ratio, source=TWIN_LABEL)
    return pd.concat([out, t[[c for c in out.columns if c in t.columns]]], ignore_index=True)
