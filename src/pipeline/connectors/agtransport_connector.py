"""USDA AgTransport(Socrata) 운임·연료·곡물 basis 수집 — **저장 전용**(점수·경보·G1 순위·브리프 미사용).

근거: docs/operations/freight_basis_free_data_2026_12_07.md §5–§6(우선순위 1). 키 불필요, 엔드포인트
https://agtransport.usda.gov/resource/{id}.json — $limit/$offset 페이지 + $order=:id(안정 정렬).

| 데이터셋 | 내용 | 지표코드 | 단위 |
|---|---|---|---|
| ehs5-yac3 | 곡물 해상운임(월) 美 Gulf·PNW→일본 | AGT_VESSEL_GULF_JAPAN · _PNW_JAPAN · _GULF_PNW_SPREAD | USD/MT |
| 4v3x-mj86 | 벙커유 일별(주요 20개 항 평균) | AGT_BUNKER_VLSFO · _MGO · _IFO380 | USD/MT |
| b3w8-gxpm | Brent 현물(EIA, 일별) | AGT_BRENT | USD/bbl |
| j6ns-hzra | 브라질 항구→상하이·함부르크 대두 해상운임(분기) | AGT_SOY_OCEAN_BR_{CN|DE}_{항구} | USD/MT |
| v85y-3hep | 대두 basis(주) — Gulf·PNW 시장만(서버측 SoQL 필터) | AGT_BASIS_SOY_* · AGT_BID_SOY_* | USD/bu |

키 규칙: (price_date, indicator_code) 고유 — 시장·항로·연료·항구 축을 코드에 분리한다. 같은 키에 서로 다른
값이 오면 임의로 고르지 않고 해당 키를 제외한다(D-033 원칙). 분기 운임은 price_date=**달력 분기 말일**
(원천 quarter_ending_date는 분기 첫 달 말일로 찍혀 있어 의미가 불명확 — 더 늦은 달력 분기 말을 써서 보수적).

매 실행 전체 재수집(총 약 1.5만 행 — 증분 불필요). 전 구간이 과거 관측이라 BACKFILL_MODE와 무관하게 같은 동작.
출력: data/raw/agtransport_{YYYYMMDD}.parquet. feature mart는 EXCLUDE_PREFIXES로 이 파일을 제외한다.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable

import httpx
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from src.pipeline.asof import attach_asof  # noqa: E402
from src.pipeline.http_limits import CircuitOpen, limited_get  # noqa: E402
from src.pipeline.run_status import record, report_sources  # noqa: E402

BASE_URL = "https://agtransport.usda.gov/resource/{dataset}.json"
OUTPUT_DIR = "data/raw"
FILE_PREFIX = "agtransport"
SOURCE_NAME = "USDA_AGTRANSPORT"
PAGE_SIZE = 50_000                      # Socrata 2.1 페이지 상한
MAX_PAGES = 20                          # 무한 루프 방지(최대 100만 행)

DS_VESSEL = "ehs5-yac3"
DS_BUNKER = "4v3x-mj86"
DS_BRENT = "b3w8-gxpm"
DS_SOY_OCEAN = "j6ns-hzra"
DS_BASIS = "v85y-3hep"

VESSEL_FIELDS: dict[str, str] = {
    "gulf_to_japan": "AGT_VESSEL_GULF_JAPAN",
    "pnw_to_japan": "AGT_VESSEL_PNW_JAPAN",
    "gulf_pnw_spread": "AGT_VESSEL_GULF_PNW_SPREAD",
}
BUNKER_FIELDS: dict[str, str] = {
    "vlsfo_fuel_oil_imo_2020_grade_0_5": "AGT_BUNKER_VLSFO",
    "marine_gas_oil": "AGT_BUNKER_MGO",
    "intermdiate_fuel_oil_380cst": "AGT_BUNKER_IFO380",   # 원천 필드명 오타(intermdiate) 그대로
}
DEST_CODES: dict[str, str] = {"China (Shanghai)": "CN", "Germany (Hamburg)": "DE"}

# 대두 basis: Gulf·PNW 시장만. 서버측 $where로 걸러 받는다(전체 2.8만 행 중 약 1천 행).
BASIS_MARKETS: dict[str, str] = {
    "Gulf - Louisiana": "GULF_LA",
    "Gulf - Texas": "GULF_TX",          # 2026-12 실측 대두 행 없음 — 생기면 자동 수집
    "Portland": "PNW_PORTLAND",         # 대두는 2020-08~11 14주뿐(DATA GAP)
}
BASIS_COMMODITY = "Soybeans"
BASIS_FIELDS: dict[str, str] = {"basis": "AGT_BASIS_SOY", "bid": "AGT_BID_SOY"}

OUTPUT_COLUMNS = ["price_date", "source_name", "indicator_code", "value", "unit", "note"]


def basis_where() -> str:
    """대두 + Gulf/PNW 시장 SoQL 필터."""
    markets = ",".join(f"'{m}'" for m in BASIS_MARKETS)
    return f"commodity='{BASIS_COMMODITY}' AND market_name in({markets})"


# ── 호출 ────────────────────────────────────────────────────────────────────
def fetch_dataset(dataset: str, where: str | None = None,
                  page_size: int = PAGE_SIZE) -> list[dict]:
    """Socrata 전체 행 — $limit/$offset 페이지. 재시도·백오프는 limited_get(http_limits)이 담당."""
    url = BASE_URL.format(dataset=dataset)
    rows: list[dict] = []
    for page in range(MAX_PAGES):
        params: dict[str, str | int] = {"$limit": page_size, "$offset": page * page_size,
                                        "$order": ":id"}
        if where:
            params["$where"] = where
        r = limited_get(url, params=params, label=f"AgTransport {dataset}")
        if r.status_code != 200:
            raise RuntimeError(f"[오류] AgTransport {dataset} HTTP {r.status_code}")
        batch = r.json()
        if not isinstance(batch, list):
            raise RuntimeError(f"[오류] AgTransport {dataset}: 목록 응답 아님")
        rows.extend(batch)
        if len(batch) < page_size:
            return rows
    print(f"[경고] AgTransport {dataset}: {MAX_PAGES}페이지 상한 도달 — 잘림 가능")
    return rows


# ── 변환(원천 행 → 롱포맷) ──────────────────────────────────────────────────
def _num(value: object) -> float:
    return pd.to_numeric(value, errors="coerce")


def _day(value: object) -> pd.Timestamp:
    ts = pd.to_datetime(value, errors="coerce")
    return ts.normalize() if pd.notna(ts) else pd.NaT


def _slug(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z]+", "_", str(text)).strip("_").upper()


def _wide(rows: list[dict], date_field: str, fields: dict[str, str], unit: str,
          note: str) -> list[dict]:
    out = []
    for rec in rows:
        d = _day(rec.get(date_field))
        for field, code in fields.items():
            out.append({"price_date": d, "indicator_code": code, "value": _num(rec.get(field)),
                        "unit": unit, "note": note})
    return out


def parse_vessel(rows: list[dict]) -> list[dict]:
    return _wide(rows, "date", VESSEL_FIELDS, "USD/MT",
                 "[AgTransport ehs5-yac3] 곡물 해상운임(월) — 美 Gulf/PNW→일본")


def parse_bunker(rows: list[dict]) -> list[dict]:
    return _wide(rows, "day", BUNKER_FIELDS, "USD/MT",
                 "[AgTransport 4v3x-mj86] 벙커유 일별 — 주요 20개 급유항 평균")


def parse_brent(rows: list[dict]) -> list[dict]:
    return _wide(rows, "date", {"brent": "AGT_BRENT"}, "USD/bbl",
                 "[AgTransport b3w8-gxpm] Brent 현물 FOB(EIA)")


def _quarter_end(year: object, quarter: object) -> pd.Timestamp:
    try:
        y, q = int(year), int(quarter)
    except (TypeError, ValueError):
        return pd.NaT
    if not 1 <= q <= 4:
        return pd.NaT
    return pd.Timestamp(year=y, month=3 * q, day=1) + pd.offsets.MonthEnd(0)


def parse_soy_ocean(rows: list[dict]) -> list[dict]:
    out = []
    for rec in rows:
        dest = DEST_CODES.get(str(rec.get("destination", "")).strip())
        port = _slug(rec.get("port", ""))
        if not dest or not port:
            continue
        out.append({
            "price_date": _quarter_end(rec.get("year"), rec.get("quarter")),
            "indicator_code": f"AGT_SOY_OCEAN_BR_{dest}_{port}",
            "value": _num(rec.get("rate")), "unit": "USD/MT",
            "note": (f"[AgTransport j6ns-hzra] 브라질 {rec.get('port')}→{rec.get('destination')} "
                     f"대두 해상운임 {rec.get('year_quarter', '')} · 원천 quarter_ending_date="
                     f"{str(rec.get('quarter_ending_date', ''))[:10]}"),
        })
    return out


def parse_basis(rows: list[dict]) -> list[dict]:
    """Gulf/PNW 대두 행만(서버 필터가 바뀌어도 여기서 한 번 더 거른다)."""
    out = []
    for rec in rows:
        market = BASIS_MARKETS.get(str(rec.get("market_name", "")).strip())
        if not market or str(rec.get("commodity", "")).strip() != BASIS_COMMODITY:
            continue
        d = _day(rec.get("date"))
        for field, prefix in BASIS_FIELDS.items():
            out.append({
                "price_date": d, "indicator_code": f"{prefix}_{market}",
                "value": _num(rec.get(field)), "unit": "USD/bu",
                "note": (f"[AgTransport v85y-3hep] {rec.get('market_name')} {rec.get('market_type', '')} "
                         f"· 기준 선물 {rec.get('contract_month', '')} · {rec.get('source', '')}"),
            })
    return out


DATASETS: list[tuple[str, str, str | None, Callable[[list[dict]], list[dict]]]] = [
    ("AgTransport 선박운임(월)", DS_VESSEL, None, parse_vessel),
    ("AgTransport 벙커유(일)", DS_BUNKER, None, parse_bunker),
    ("AgTransport Brent(일)", DS_BRENT, None, parse_brent),
    ("AgTransport 브라질 대두 해상운임(분기)", DS_SOY_OCEAN, None, parse_soy_ocean),
    ("AgTransport 대두 basis Gulf/PNW(주)", DS_BASIS, basis_where(), parse_basis),
]


def to_frame(records: list[dict]) -> pd.DataFrame:
    """정리: 날짜·값 결측 제거 → 완전 중복 제거 → 값 충돌 키 제외(임의 선택 금지)."""
    df = pd.DataFrame(records, columns=[c for c in OUTPUT_COLUMNS if c != "source_name"])
    if df.empty:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df = df.dropna(subset=["price_date", "value"])
    df = df.drop_duplicates(["price_date", "indicator_code", "value"])
    dup = df.duplicated(["price_date", "indicator_code"], keep=False)
    if dup.any():
        bad = df[dup].groupby("indicator_code").size()
        print(f"[경고] AgTransport 값 충돌 {int(dup.sum())}행 제외(임의 선택 금지): "
              + ", ".join(f"{k} {v}" for k, v in bad.items()))
        df = df[~dup]
    df.insert(1, "source_name", SOURCE_NAME)
    return df.sort_values(["indicator_code", "price_date"]).reset_index(drop=True)


@report_sources("agtransport")
def run() -> Path | None:
    """5개 데이터셋 전체 수집 → as-of 부여 → parquet. 데이터셋별 실패는 비치명, 전부 실패면 종료 코드 1."""
    records: list[dict] = []
    failed: list[str] = []
    for label, dataset, where, parser in DATASETS:
        try:
            raw = fetch_dataset(dataset, where)
            parsed = parser(raw)
        except (CircuitOpen, httpx.RequestError, RuntimeError, ValueError) as e:
            print(f"[경고] {label} 수집 실패: {type(e).__name__}: {e}")
            record(label, error=f"{type(e).__name__}")
            failed.append(label)
            continue
        usable = len(to_frame(parsed))                          # 정리(결측·충돌 제외) 뒤 실제로 남는 건수
        record(label, rows=usable)
        print(f"[정보] {label}: 원천 {len(raw):,}행 → 파싱 {len(parsed):,}건 → 사용 가능 {usable:,}건")
        if usable == 0:                                        # 응답은 왔지만 쓸 행이 없으면 실패로 취급(기존 파일 보존)
            print(f"[경고] {label}: 정리 후 사용 가능한 행 0건 — 실패로 처리")
            failed.append(label)
            continue
        records.extend(parsed)

    df = to_frame(records)
    if df.empty:
        raise SystemExit("[오류] AgTransport 수집 0건 — 네트워크·데이터셋 ID 확인 필요")
    df["ingested_at"] = pd.Timestamp(datetime.now(timezone.utc)).tz_localize(None)
    df = attach_asof(df, source=SOURCE_NAME)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    out = Path(OUTPUT_DIR) / f"{FILE_PREFIX}_{date.today():%Y%m%d}.parquet"
    if failed and out.exists():
        # 같은 날 재실행이 일부 실패하면 그날의 완전한 스냅샷을 덮어쓰지 않는다
        print(f"[경고] AgTransport 일부 실패({', '.join(failed)}) — 기존 {out.name} 유지, 이번 결과 미저장")
        return out
    tmp = out.with_suffix(".parquet.tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, out)                                       # 원자적 교체(쓰기 도중 중단 시 반쪽 파일 방지)
    summary = df.groupby("indicator_code")["price_date"].agg(["size", "min", "max"])
    for code, r in summary.iterrows():
        print(f"[정보]   {code}: {int(r['size']):,}건 {r['min']:%Y-%m-%d}~{r['max']:%Y-%m-%d}")
    print(f"[완료] AgTransport {len(df):,}건 · {len(summary)}개 지표 저장 → {out} (저장 전용)")
    return out


if __name__ == "__main__":
    run()
