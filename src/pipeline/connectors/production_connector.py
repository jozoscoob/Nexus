"""
대두유 원산지별 생산량·농업기상 커넥터 — WBS 1.1.7
수집 대상:
  - 미국 주별 대두 생산량: USDA NASS QuickStats (API 키)
  - 국가별 대두 생산 시계열: FAOSTAT (공개) — AgML-CY-Bench 데이터소스
  - 아르헨티나 지역 농업통계: datos.gob.ar / INDEC (공개)
  - 원산지 농업기상 (6개 지역): NASA POWER API (공개, 키 불필요) — 기온·강수·습도
  (2026-12-11 Perplexity 산지 컨텍스트 제거 — 산지 기상은 NASA POWER·Open-Meteo가 담당)
범위 제외: USDA FAS PSD 글로벌 수급 → wasde_connector.py 담당 (중복 방지)
실행 환경: 로컬 Docker(n8n → runner 컨테이너) 또는 GitHub Actions
참고: github.com/kdmayer/nasa-power-api, github.com/datosgobar, github.com/WUR-AI/AgML-CY-Bench
"""

from __future__ import annotations

import json
import math
import os
import time
from datetime import date, timedelta

import httpx
import pandas as pd

# as-of 헬퍼 로드 — 스크립트 직접 실행 시 저장소 루트를 경로에 추가
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[3]))
from src.pipeline.asof import attach_asof  # noqa: E402
from src.pipeline.run_status import record, report_sources, track  # noqa: E402
from src.pipeline.http_limits import CircuitOpen, limited_get  # noqa: E402

OUTPUT_DIR = "data/raw"

# 주요 원산지 좌표 (NASA POWER / 기상 공통)
# 정본 좌표 표와 정합 — 2026-09-13 (docs/research_desk/_reference/soybean_oil_production_climate.md
#   §3.2 · config/production_regions.yaml tier1). 구: Illinois -89.2 · Mato Grosso -12.6/-55.7 ·
#   Parana -24.7/-51.7 · Santa Fe -31.7/-60.7 — 기후 커넥터 좌표와 어긋나 있었음.
ORIGIN_COORDS = {
    "US_Iowa":        {"lat": 42.0,  "lon": -93.5,  "country": "US"},
    "US_Illinois":    {"lat": 40.0,  "lon": -89.0,  "country": "US"},
    "BR_Mato_Grosso": {"lat": -13.0, "lon": -56.0,  "country": "BR"},
    "BR_Parana":      {"lat": -24.5, "lon": -51.5,  "country": "BR"},
    "AR_Cordoba":     {"lat": -31.4, "lon": -64.2,  "country": "AR"},
    "AR_Santa_Fe":    {"lat": -33.0, "lon": -60.6,  "country": "AR"},
}

NASS_BASE    = "https://quickstats.nass.usda.gov/api/api_GET/"
INDEC_API    = "https://apis.datos.gob.ar/series/api/series/"
NASA_POWER   = "https://power.larc.nasa.gov/api/temporal/monthly/point"


def _get(url: str, params: dict | None = None, max_retries: int = 4) -> httpx.Response:
    """2026-12-03: 공용 리미터(재시도·타임아웃 분리·연속 실패 차단)로 교체 — max_retries는 하위 호환용."""
    try:
        r = limited_get(url, params=params or {})
        r.raise_for_status()
        return r
    except httpx.HTTPStatusError as e:
        # 오류 문구에 요청 URL(쿼리의 키 포함)이 들어가므로 상태 코드만 남긴다(Codex 12-12 검토)
        raise RuntimeError(f"[오류] API 호출 실패 ({url.split('?')[0]}): HTTP {e.response.status_code}") from None
    except (httpx.RequestError, CircuitOpen) as e:
        raise RuntimeError(f"[오류] API 호출 실패 ({url.split('?')[0]}): {type(e).__name__}") from None


def fetch_usda_nass_soybeans(year: int | None = None) -> pd.DataFrame:
    """USDA NASS QuickStats — 미국 주별 대두 생산량.
    키 이름: USDA_NASS_QUICKSTATS_API_KEY 또는 USDA_API_KEY (하위 호환 fallback).
    """
    api_key = (
        os.environ.get("USDA_NASS_QUICKSTATS_API_KEY", "")
        or os.environ.get("USDA_API_KEY", "")
    )
    if not api_key:
        print("[경고] USDA_NASS_QUICKSTATS_API_KEY / USDA_API_KEY 미등록 — NASS 수집 건너뜀")
        return pd.DataFrame()
    start_year = year or int(os.environ.get("HISTORICAL_START_YEAR", "2010"))
    try:
        # A-172: 축 미분리 키 붕괴 수정 — 구 코드는 STATE 전 행(주×통계원천×기준기간×
        #   도메인)을 SOYBEAN_PROD_BU 하나에 적재해 동일 event_time에 3,000여 값이 충돌
        #   (mart 하드 실패의 예시 항목). ①서버측 필터로 확정 연간치(SURVEY·ANNUAL·
        #   YEAR·TOTAL)만 수집 ②NATIONAL=기본 코드, STATE는 _ST_{주} 접미 분리.
        common = {
            "key": api_key,
            "commodity_desc": "SOYBEANS",
            "statisticcat_desc": "PRODUCTION",
            "source_desc": "SURVEY",
            "freq_desc": "ANNUAL",
            "reference_period_desc": "YEAR",
            "domain_desc": "TOTAL",
            # A-174: 관개 주(AR·NE·KS 등)는 IRRIGATED/NON-IRRIGATED/ALL 3계열 반환
            #   (12차 잔존 32건 — 주·연도당 정확히 3개 값). 합계 계열만 고정.
            "prodn_practice_desc": "ALL PRODUCTION PRACTICES",
            "util_practice_desc": "ALL UTILIZATION PRACTICES",
            # 2010 기준선(조정자 지시) — HISTORICAL_START_YEAR 우선
            "year__GE": start_year,
            "unit_desc": "BU",
            "format": "JSON",
        }
        rows = []
        for agg in ("NATIONAL", "STATE"):
            r = _get(NASS_BASE, {**common, "agg_level_desc": agg})
            for it in r.json().get("data", []):
                try:
                    state = it.get("state_alpha", "") or "UNKNOWN"
                    code = ("SOYBEAN_PROD_BU" if agg == "NATIONAL"
                            else f"SOYBEAN_PROD_BU_ST_{state}")
                    rows.append({
                        "price_date": f"{it['year']}-10-01",
                        "source_name": "USDA_NASS",
                        "indicator_code": code,
                        "region": f"US_{state}" if agg == "STATE" else "US",
                        "country": "US",
                        "value": float(it["Value"].replace(",", "")),
                        "unit": "Bushels",
                    })
                except (ValueError, KeyError):
                    continue
        if not rows:
            return pd.DataFrame()
        df = pd.DataFrame(rows)
        df["price_date"] = pd.to_datetime(df["price_date"])
        df["ingested_at"] = pd.Timestamp.utcnow()
        return df
    except Exception as e:
        print(f"[경고] USDA NASS 수집 실패: {e}")
        return pd.DataFrame()


# 2026-12-12: USDA NASS 주간 작황 진척(PROGRESS)·작황 등급(CONDITION) — 미국 전국, 4~11월 매주 월요일 16:00 ET 발표.
#   저장·신선도 표기 전용(승인자 지시: G1 점수 미투입) → 별도 파일 nass_crop_progress_*.parquet로 쓰고
#   피처 마트는 파일 접두사로 제외한다(build_feature_mart.EXCLUDE_PREFIXES).
NASS_WEEKLY_STATS = {"PROGRESS": "NASS_SOY_PROGRESS", "CONDITION": "NASS_SOY_COND"}


def fetch_usda_nass_crop_progress(year: int | None = None) -> pd.DataFrame:
    """미국 대두 주간 작황 진척률(파종·출현·개화·착협·낙엽·수확 %)과 작황 등급 분포(매우 나쁨~매우 좋음 %)."""
    api_key = os.environ.get("USDA_NASS_QUICKSTATS_API_KEY", "") or os.environ.get("USDA_API_KEY", "")
    if not api_key:
        print("[경고] NASS 작황 진척·등급: USDA_NASS_QUICKSTATS_API_KEY / USDA_API_KEY 미등록 — 건너뜀")
        return pd.DataFrame()
    start_year = year or int(os.environ.get("HISTORICAL_START_YEAR", "2010"))
    rows = []
    for stat, prefix in NASS_WEEKLY_STATS.items():
        r = _get(NASS_BASE, {"key": api_key, "commodity_desc": "SOYBEANS", "statisticcat_desc": stat,
                             "agg_level_desc": "NATIONAL", "freq_desc": "WEEKLY", "source_desc": "SURVEY",
                             "year__GE": start_year, "format": "JSON"})
        body = r.json()
        if not isinstance(body, dict) or not isinstance(body.get("data"), list):
            raise ValueError(f"NASS {stat} 응답에 data 목록 없음")  # 한쪽만 빈 부분 저장 방지(Codex 12-12 4차)
        before = len(rows)
        for it in body["data"]:
            unit = str(it.get("unit_desc", ""))            # 'PCT PLANTED' · 'PCT GOOD' …
            if not unit.startswith("PCT ") or not it.get("week_ending"):
                continue
            try:
                value = float(str(it["Value"]).replace(",", ""))
            except (ValueError, KeyError):
                continue                                    # '(D)'·'(NA)' 비공개·미집계
            week = pd.to_datetime(it["week_ending"], errors="coerce")   # 행마다 해석해 그대로 저장(재해석 없음)
            if not math.isfinite(value) or pd.isna(week):
                continue                                    # 날짜·값이 유효한 행만 '사용 가능'으로 셈
            rows.append({"price_date": week, "source_name": "USDA_NASS_WEEKLY",
                         "indicator_code": f"{prefix}_{unit[4:].replace(' ', '_')}",
                         "country": "US", "region": "US", "value": value, "unit": "pct"})
        if len(rows) == before:                             # 한 통계만 비면 부분 저장이 됨 — 전체 실패로 처리
            raise ValueError(f"NASS {stat} 사용 가능한 행 없음")
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["price_date"] = pd.to_datetime(df["price_date"])                # 이미 Timestamp — 형식 추론 없음
    df["ingested_at"] = pd.Timestamp.utcnow()
    return df.drop_duplicates(["price_date", "indicator_code"], keep="last")


# 2026-12-12: FAOSTAT API(fenixservices)는 9회 연속 521(최근 성공 기록 없음) — 연간 자료를 매일 부를 이유도 없다.
#   주 1회 벌크 파일(bulks-faostat, 키 불필요·약 34MB)을 받아 대두 생산 5개국만 캐시에 남기고, 그 사이 날은 캐시를 쓴다.
FAOSTAT_BULK = ("https://bulks-faostat.fao.org/production/"
                "Production_Crops_Livestock_E_All_Data_(Normalized).zip")
FAOSTAT_CACHE = _Path(os.environ.get("NEXUS_CACHE_ROOT", "data/cache")) / "faostat_soybean_production.parquet"
FAOSTAT_REFRESH_DAYS = 7
FAOSTAT_CACHE_FROM = 2010   # 캐시는 이 해부터 전체 보관, 호출별 year_start로 거름
_FAO_AREA_SUFFIX = {"Argentina": "AR", "Brazil": "BR", "China, mainland": "CN", "Paraguay": "PY",
                    "United States of America": "US"}
_FAO_SOYBEAN_ITEM = 236          # QCL 'Soya beans'(구 API 인자 2555는 식품수급표 코드)
_FAO_PRODUCTION_ELEMENT = 5510   # Production (t)


def _faostat_from_bulk(year_start: int) -> pd.DataFrame:
    """벌크 zip → 대두 생산(5개국, year_start~) 행. 실패는 예외로 올린다."""
    import io
    import zipfile
    with httpx.Client(timeout=httpx.Timeout(30.0, read=180.0), follow_redirects=True) as c:
        r = c.get(FAOSTAT_BULK)
        r.raise_for_status()
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    name = next(n for n in zf.namelist() if n.endswith("(Normalized).csv"))
    keep = []
    with zf.open(name) as fh:
        for chunk in pd.read_csv(fh, encoding="latin-1", chunksize=200_000,
                                 usecols=["Area", "Item Code", "Element Code", "Year", "Unit", "Value"]):
            m = ((chunk["Item Code"] == _FAO_SOYBEAN_ITEM) & (chunk["Element Code"] == _FAO_PRODUCTION_ELEMENT)
                 & chunk["Area"].isin(_FAO_AREA_SUFFIX) & (chunk["Year"] >= year_start))
            keep.append(chunk[m])
    raw = pd.concat(keep, ignore_index=True)
    if raw.empty:
        raise ValueError("벌크 파일에 대두 생산 행 없음 — 품목·요소 코드 확인 필요")
    return pd.DataFrame({
        "price_date": pd.to_datetime(raw["Year"].astype(int).astype(str) + "-10-01"),
        "source_name": "FAOSTAT",
        "indicator_code": "SOYBEAN_PROD_TONNE_" + raw["Area"].map(_FAO_AREA_SUFFIX),
        "country": raw["Area"],
        "value": pd.to_numeric(raw["Value"], errors="coerce"),
        "unit": "Tonnes",
        "ingested_at": pd.Timestamp.utcnow(),
    }).dropna(subset=["value"])


_FAO_CACHE_COLS = {"price_date", "source_name", "indicator_code", "country", "value", "unit", "ingested_at"}


def _atomic_parquet(df: pd.DataFrame, path) -> None:
    """같은 폴더의 고유 임시 파일에 쓴 뒤 교체 — 동시에 쓰는 실행끼리 임시 파일이 겹치지 않음."""
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    os.close(fd)
    try:
        df.to_parquet(tmp, index=False)
        os.chmod(tmp, 0o644)                                    # mkstemp 0600 → 일반 산출물 권한
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _fao_clean(df: pd.DataFrame) -> pd.DataFrame:
    """price_date를 한 번만 판독하고, 판독되지 않는 날짜 행은 버린다(이후 연도 필터가 예외를 내지 않게)."""
    out = df.copy()
    out["price_date"] = pd.to_datetime(out["price_date"], errors="coerce")
    return out.dropna(subset=["price_date"])


def fetch_faostat_soybeans(year_start: int = 2010) -> pd.DataFrame:
    """FAOSTAT 국가별 대두 생산(연간) — 주 1회 벌크 갱신, 그 사이 날은 캐시(ingested_at은 받은 시각 유지).

    캐시는 min(year_start, FAOSTAT_CACHE_FROM)년 이후 전체를 담고 반환 때 year_start로 거른다. 열 구성이 다르거나
    요청 시작 연도를 덮지 못하는 캐시는 정기 사용하지 않고 다시 받는다. 빈 결과·기존 캐시보다 범위가 좁은 결과는
    캐시를 덮어쓰지 않으며, 갱신 실패로 지난 캐시를 쓸 때는 실행 상태에 '갱신 실패'를 남긴다(Codex 12-12 검토).
    """
    def _since(df: pd.DataFrame) -> pd.DataFrame:
        return df[df["price_date"].dt.year >= year_start] if not df.empty else df

    want_from = min(year_start, FAOSTAT_CACHE_FROM)
    cached, age_days, covers = pd.DataFrame(), None, False
    if FAOSTAT_CACHE.is_file():
        try:
            raw = pd.read_parquet(FAOSTAT_CACHE)
            missing = _FAO_CACHE_COLS - set(raw.columns)
            if missing:
                raise ValueError(f"열 없음: {sorted(missing)}")
            cached = _fao_clean(raw)
            if cached.empty:
                raise ValueError("판독 가능한 price_date 없음")
            age_days = (time.time() - FAOSTAT_CACHE.stat().st_mtime) / 86400
            covers = int(cached["price_date"].dt.year.min()) <= max(year_start, 1961)
        except Exception as e:                                # noqa: BLE001 — 손상·형식 오류 캐시는 갱신으로 대체
            print(f"[경고] FAOSTAT 캐시 사용 불가({type(e).__name__}: {str(e)[:80]}) — 벌크 재수신")
            cached, age_days, covers = pd.DataFrame(), None, False
    if covers and age_days is not None and age_days < FAOSTAT_REFRESH_DAYS:
        print(f"[정보] FAOSTAT: 주 1회 갱신 — 캐시 사용({age_days:.1f}일 전 수신, {len(cached)}행)")
        return _since(cached)
    try:
        if not cached.empty:                                  # 과거 백필로 더 이른 연도가 캐시에 있으면 그 연도부터 받음
            want_from = min(want_from, int(cached["price_date"].dt.year.min()))
        df = _fao_clean(_faostat_from_bulk(want_from))
        if df.empty:
            raise ValueError("벌크 파일에 숫자 값이 있는 대두 생산 행 없음")
        if not cached.empty:                                  # 국가·연도 범위가 줄면 캐시를 덮지 않음(Codex 12-12 4차)
            if df["price_date"].min() > cached["price_date"].min() or df["price_date"].max() < cached["price_date"].max():
                raise ValueError(f"받은 연도 범위({df['price_date'].min():%Y}~{df['price_date'].max():%Y})가 "
                                 f"캐시({cached['price_date'].min():%Y}~{cached['price_date'].max():%Y})보다 좁음")
            keys = lambda f: set(zip(f["country"], f["price_date"].dt.year))   # noqa: E731
            lost = keys(cached) - keys(df)                    # 국가·연도 단위로 비교(중간 연도 누락도 잡음)
            if lost:
                raise ValueError(f"캐시에 있던 국가·연도 {len(lost)}건 누락(예: {sorted(lost)[:3]})")
    except Exception as e:                                    # noqa: BLE001 — 비치명, 캐시가 있으면 그대로 사용
        msg = f"{type(e).__name__}: {str(e)[:160]}"
        print(f"[경고] FAOSTAT 벌크 갱신 실패: {msg}"
              + (f" — 지난 캐시 {len(cached)}행 계속 사용(갱신 실패)" if not cached.empty else ""))
        if not cached.empty:                                  # 캐시로 행은 나가도 갱신 실패는 상태에 남김
            record("FAOSTAT 벌크 갱신", error=f"{msg} — 캐시 {age_days or 0:.0f}일 전 수신분 사용"
                                          + ("" if covers else f"(요청 {year_start}년부터를 다 덮지 못함)"))
        return _since(cached)
    try:
        FAOSTAT_CACHE.parent.mkdir(parents=True, exist_ok=True)
        _atomic_parquet(df, FAOSTAT_CACHE)
    except OSError as e:
        print(f"[경고] FAOSTAT 캐시 저장 실패({type(e).__name__}) — 이번 결과만 사용")
    print(f"[정보] FAOSTAT 벌크 갱신 {len(df)}행 ({df['price_date'].min():%Y}~{df['price_date'].max():%Y})")
    return _since(df)


def fetch_argentina_indec() -> pd.DataFrame:
    """Argentina INDEC 대두 생산 시계열 — datos.gob.ar 공개 API.
    참고: github.com/datosgobar (Argentina Open Data)
    """
    # INDEC 농업통계 시계열 ID (대두 생산량 및 재배면적)
    SERIES_IDS = {
        # A-172: FAOSTAT 국가 접미(_AR)와의 코드 충돌 방지 — 원천 접미로 분리
        "170.1_SOJA_PRODUCCI_0_A_20": ("SOYBEAN_PROD_TONNE_AR_INDEC", "Tonnes"),
        "170.1_SOJA_SUPERFICI_0_A_20": ("SOYBEAN_AREA_HA_AR", "Hectares"),
    }
    rows = []
    for series_id, (code, unit) in SERIES_IDS.items():
        try:
            r = _get(INDEC_API, {
                "ids": series_id,
                "limit": 100,
                "sort": "desc",
                "format": "json",
            })
            data = r.json()
            for entry in data.get("data", []):
                try:
                    rows.append({
                        "price_date": entry[0],
                        "source_name": "INDEC_AR",
                        "indicator_code": code,
                        "country": "Argentina",
                        "value": float(entry[1]),
                        "unit": unit,
                    })
                except (ValueError, IndexError):
                    continue
        except Exception as e:
            # A-149: INDEC 400은 시리즈 ID 폐기 추정 — 아르헨 생산량은 PSD로 확보됨(INDEC은 보조).
            #        치명 아님 → [경고]에서 [정보]로 강등.
            print(f"[정보] INDEC {series_id} 수집 실패 (보조 소스 — PSD가 아르헨 생산량 커버): {e}")
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["price_date"] = pd.to_datetime(df["price_date"])
    df["ingested_at"] = pd.Timestamp.utcnow()
    return df


# NASA POWER 파라미터 선별 (Standard Resolution · community=AG · A-065)
# C-03·P1-01·P1-03 협의: 대두 수율 구동 인자(열스트레스·수분·일사·토양수분)만 선별.
# High Resolution은 2024년만 제공 → 9개년 히스토리 부적합. Standard(월별, ~현재)로 확정.
# 근거 문서: docs/research_desk/realtime_data_acquisition/nasa_power_selection_2026_07_10.md
NASA_POWER_PARAMS: dict[str, tuple[str, str]] = {
    "T2M":               ("°C",          "기온(2m)"),
    "T2M_MAX":           ("°C",          "최고기온(열스트레스)"),
    "T2M_MIN":           ("°C",          "최저기온(냉해)"),
    "PRECTOTCORR":       ("mm/day",      "강수(수분 공급)"),
    "RH2M":              ("%",           "상대습도(병해·증산)"),
    "ALLSKY_SFC_SW_DWN": ("MJ/m^2/day",  "전천 일사(광합성 에너지)"),
    # AG 커뮤니티 월간 PAR은 MJ/m^2/day(값 2~13 — W/m^2이면 수십~수백). 아카이브·Codex D1(2026-12-08)과 일치
    "ALLSKY_SFC_PAR_TOT":("MJ/m^2/day",  "광합성유효복사 PAR"),
    "GWETROOT":          ("0-1",         "근권 토양수분(가뭄)"),
    "GWETTOP":           ("0-1",         "표층 토양수분"),
}


# A-143: 422 재시도 1회용 핵심 6종 (PAR·토양수분 2종 제외) — 파라미터 조합 문제 절연
NASA_POWER_CORE_PARAMS: tuple[str, ...] = (
    "T2M", "T2M_MAX", "T2M_MIN", "PRECTOTCORR", "RH2M", "ALLSKY_SFC_SW_DWN",
)


def _last_complete_month(today: date | None = None) -> date:
    """직전 완결 월의 1일 반환 — 미완결 월(end=당월) 요청이 422의 유력 원인 (A-143)."""
    d = today or date.today()
    first_of_month = d.replace(day=1)
    prev_month_last_day = first_of_month - timedelta(days=1)
    return prev_month_last_day.replace(day=1)


def _fetch_power_monthly(query: dict) -> dict | None:
    """NASA POWER monthly point 호출 — 422면 응답 본문 로그 후 None (A-143)."""
    r = httpx.get(NASA_POWER, params=query, timeout=60)
    if r.status_code == 422:
        print(f"[경고] NASA POWER 422 — 요청 파라미터: {query} · 응답 본문: {r.text[:600]}")  # A-160: 원인 확정용 전문 로그
        return None
    r.raise_for_status()
    return r.json()


def fetch_nasa_power_agromet(start_date: date | None = None) -> pd.DataFrame:
    """NASA POWER API — 원산지별 월별 농업기상 (선별 9종 파라미터).
    참고: github.com/kdmayer/nasa-power-api | 키 불필요 | community=AG (Agroclimatology)
    수집 범위: start_date(기본 2017-01-01)부터 **직전 완결 월**까지 (A-143).
    선별 근거: 대두 수율 구동 = 열(T2M/MAX/MIN)·수분(강수/토양수분)·일사(SW/PAR)·습도(A-065).

    A-143: monthly point 422 원인 = end에 미완결 월(당월) 지정 추정 → 직전 완결 월로
           클램프. 잔여 422는 파라미터 조합 문제 절연을 위해 핵심 6종 축소 재시도 1회.
    A-149: 422 진짜 원인 = monthly/annual API의 start/end는 **연도 4자리(YYYY)** 형식
           (YYYYMMDD는 daily 전용 — power.larc.nasa.gov/docs). 기존 YYYYMM(예: 201701)
           전달이 422 유발 → 연도 정수로 수정. A-143 축소 재시도는 유지.
    """
    end   = _last_complete_month()          # A-143: 미완결 월 제외
    start = start_date if start_date else date(2017, 1, 1)
    param_csv = ",".join(NASA_POWER_PARAMS)
    rows = []
    for location, coord in ORIGIN_COORDS.items():
        base_query = {
            # A-149: monthly API는 연도(YYYY)만 허용 — end는 직전 완결 월이 속한 연도
            "start":      start.year,
            "end":        end.year,
            "latitude":   coord["lat"],
            "longitude":  coord["lon"],
            "community":  "AG",
            "format":     "JSON",
            # A-277: POWER API가 밑줄 포함 user를 422로 거부("alphanumeric user") — 영숫자만 사용
            "user":       "nexusproject",
            "header":     "true",
        }
        try:
            payload = _fetch_power_monthly({**base_query, "parameters": param_csv})
            if payload is None:
                # A-143: 422 → 핵심 6종(PAR·GWETROOT·GWETTOP 제거)으로 1회 축소 재시도
                print(f"[정보] NASA POWER {location}: 핵심 6종으로 축소 재시도")
                payload = _fetch_power_monthly(
                    {**base_query, "parameters": ",".join(NASA_POWER_CORE_PARAMS)})
            if payload is None:
                print(f"[경고] NASA POWER {location}: 축소 재시도도 422 — 건너뜀")
                continue
            props   = payload.get("properties", {}).get("parameter", {})
            for param, (unit, _desc) in NASA_POWER_PARAMS.items():
                series = props.get(param, {})
                for ym, val in series.items():
                    if val is None or float(val) <= -999:   # POWER 결측 센티넬
                        continue
                    # A-277: monthly API는 연간 집계를 월 '13'(YYYY13) 키로 함께 반환 —
                    # "2017-13-01"이 to_datetime을 중단시킨 원인(런 #111). 1~12월만 적재.
                    month = _power_month(ym)
                    if month is None:
                        continue
                    try:
                        rows.append({
                            "price_date":     f"{ym[:4]}-{month:02d}-01",
                            "source_name":    "NASA_POWER",
                            "indicator_code": f"{param}_{location}",
                            "region":         location,
                            "country":        coord["country"],
                            "value":          float(val),
                            "unit":           unit,
                        })
                    except (ValueError, TypeError):
                        continue
        except Exception as e:
            print(f"[경고] NASA POWER {location} 수집 실패: {e}")
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["price_date"] = pd.to_datetime(df["price_date"], errors="coerce")
    df["ingested_at"] = pd.Timestamp.now("UTC")
    return df


def _power_month(ym: str) -> int | None:
    """NASA POWER monthly 키(YYYYMM)에서 월을 추출 — 연간 집계(월 13)·비정형 키는 None."""
    s = str(ym)
    if len(s) != 6 or not s.isdigit():
        return None
    month = int(s[4:])
    return month if 1 <= month <= 12 else None


# A-148: ESR 403 대응 — 같은 실행에서 WASDE/PSD는 "X-Api-Key 헤더"로 성공했으나 ESR은 403.
#        호스트·시기별 인증 헤더 이름이 혼재하므로 wasde_connector의 3방식 체인(A-141a)과
#        동일 패턴 적용: ①X-Api-Key 헤더 ②API_KEY 헤더 ③?api_key= 쿼리. 성공 방식 1회 로그.
_FAS_ESR_AUTH_SUCCESS_LOGGED = False


def _fetch_fas_esr(url: str, api_key: str = "", max_retries: int = 2) -> list | dict | None:
    """USDA FAS ESR API — 인증 3방식 시도 체인 (A-148, 패턴은 A-141a 동일).

    ① 헤더 X-Api-Key (ESR 문서 방식, A-019)
    ② 헤더 API_KEY   (구 OpenData 방식, A-007)
    ③ 쿼리 ?api_key= (최초 방식 폴백)
    성공한 방식은 1회 로그. 401/403이면 다음 방식으로 즉시 전환.
    404는 None 반환(해당 연도·상품 데이터 없음 — 인증 문제 아님).
    """
    global _FAS_ESR_AUTH_SUCCESS_LOGGED
    if api_key:
        auth_styles: list[tuple[str, dict, dict]] = [
            ("X-Api-Key 헤더", {"X-Api-Key": api_key}, {}),
            ("API_KEY 헤더",   {"API_KEY": api_key},   {}),
            ("api_key 쿼리",   {},                     {"api_key": api_key}),
        ]
    else:
        auth_styles = [("무인증", {}, {})]

    last_error: Exception | None = None
    for style_name, headers, params in auth_styles:
        delay = 2
        for attempt in range(max_retries):
            try:
                r = httpx.get(
                    url,
                    headers={"accept": "application/json", **headers},
                    params=params,
                    timeout=30,
                )
                if r.status_code == 404:
                    return None  # 해당 연도 데이터 없음 — 인증 방식 전환 불필요
                if r.status_code in (401, 403):
                    print(f"[정보] FAS ESR {r.status_code} ({style_name}) — 다음 인증 방식 시도")
                    last_error = httpx.HTTPStatusError(
                        f"{r.status_code}", request=r.request, response=r)
                    break  # 인증 방식 전환 (재시도 무의미)
                r.raise_for_status()
                if not _FAS_ESR_AUTH_SUCCESS_LOGGED:
                    print(f"[정보] FAS ESR 인증 성공 방식: {style_name}")
                    _FAS_ESR_AUTH_SUCCESS_LOGGED = True
                return r.json()
            except (httpx.HTTPStatusError, httpx.RequestError) as e:
                last_error = e
                if attempt == max_retries - 1:
                    break
                time.sleep(delay)
                delay *= 2
    raise RuntimeError(f"[오류] FAS ESR API 호출 실패 (인증 3방식 모두): {last_error}")


# A-277: ESR v2 응답 실필드(공식 문서 — weekEndingDate·weeklyExports·outstandingSales·
# currentMYNetSales·accumulatedExports). 구 코드의 weeklyExportSalesDate/weekSales는 존재하지 않는
# 키라 1,058행 전량이 날짜 결측·값 0으로 폐기돼 왔다(A-175의 '1,048행 결측'이 이 결함).
_ESR_DATE_KEYS = ("weekEndingDate", "weeklyExportSalesDate", "weekEnding", "date")
_ESR_VALUE_KEYS = {
    "WEEKLY_EXPORTS": ("weeklyExports", "weekSales"),
    "OUTSTANDING_SALES": ("outstandingSales",),
    "NET_SALES": ("currentMYNetSales", "netSales"),
    "ACCUM_EXPORTS": ("accumulatedExports",),
}


def _esr_rows(entry: dict, indicator_prefix: str, yr: int) -> list[dict]:
    """ESR 레코드 1건 → 지표별 행. 날짜 키 부재 시 빈 목록(상위에서 필드명 자기발견 로그)."""
    wk_date = next((str(entry[k])[:10] for k in _ESR_DATE_KEYS if entry.get(k)), "")
    if not wk_date:
        return []
    # 지표코드는 'ESR_' 접두 — asof.py RELEASE_RULES["ESR_"](대상주 다음 목요일 발표) 적용 대상.
    # 마케팅연도별 코드 분리는 시계열을 조각내므로 폐기 — market_year 컬럼으로 보존.
    base = f"ESR_{indicator_prefix.replace('_EXPORT', '')}_KR"
    out: list[dict] = []
    for suffix, keys in _ESR_VALUE_KEYS.items():
        raw = next((entry[k] for k in keys if entry.get(k) is not None), None)
        if raw is None:
            continue
        try:
            val = float(raw)
        except (ValueError, TypeError):
            continue
        out.append({
            "price_date":     wk_date,
            "source_name":    "USDA_FAS_ESR",
            "indicator_code": f"{base}_{suffix}",
            "country":        "KOR",
            "value":          val,
            "unit":           str(entry.get("unitName") or "MT"),
            "market_year":    yr,
        })
    return out


def fetch_fas_esr_soybean_oil(start_year: int = 2017) -> pd.DataFrame:
    """USDA FAS Export Sales Reporting (ESR) — 대두유 수출 판매량 (국가별·마케팅연도별).

    검증된 엔드포인트 (2026-05-13 사용자 확인):
      GET https://api.fas.usda.gov/api/esr/exports/commodityCode/{code}/countryCode/{cc}/marketYear/{yr}
      Header: X-Api-Key: {USDA_FAS_API_KEY}

    수집 대상:
      상품: 902(대두유), 801(대두) — 한국 수입 관련 주요 국가
      국가: 미국(5800=Korea 수출국 관점이 아닌 수입국으로 한국 조회 방식과 상이)
            → 대두유 주요 수출국: 아르헨티나(3570), 브라질(3510), 미국(5700=미국→한국X)

    주의: FAS ESR의 countryCode는 수입국 기준 (수출 목적지).
          한국으로의 수출: countryCode=5800 (Kor, Rep).
    """
    # 올바른 v2 API (api.fas.usda.gov — 사용자 확인)
    FAS_ESR_V2_BASE = "https://api.fas.usda.gov/api/esr/exports"
    api_key = (
        os.environ.get("USDA_FAS_API_KEY", "")
        or os.environ.get("USDA_FAS_PSD_API_KEY", "")
    )

    # 한국(5800)으로 수출하는 주요 대두유 관련 상품
    COMMODITY_CODES = {
        "902":  "SBO_EXPORT",      # Soybean Oil
        "801":  "SOYBEAN_EXPORT",  # Soybeans (원료 수급 맥락)
    }
    # 한국으로의 대두유 주요 수출국 → FAS ESR countryCode=5800(한국)으로 조회
    # 또는 대두유 주요 원산지 국가 코드로 수출 현황 파악
    DEST_KOREA = "5800"

    rows: list[dict] = []
    schema_logged = False
    kr_empty: set[tuple[str, int]] = set()

    # FAS ESR의 marketYear는 '끝나는 해' 기준(902 대두유 MY2026 = 2025-10~2026-09). 10월부터는 다음 해 라벨의
    # 신 마케팅연도가 시작되므로 올해+1까지 조회한다 — 구 코드는 올해까지만 조회해 2026-10-01 이후가 비었음(2026-11-27 확인)
    for yr in range(start_year, date.today().year + 2):
        for cmd_code, indicator_prefix in COMMODITY_CODES.items():
            url = f"{FAS_ESR_V2_BASE}/commodityCode/{cmd_code}/countryCode/{DEST_KOREA}/marketYear/{yr}"
            try:
                # A-148: 단일 X-Api-Key 고정 → 인증 3방식 체인(_fetch_fas_esr)으로 교체
                data = _fetch_fas_esr(url, api_key=api_key)
                if data is not None and not (data if isinstance(data, list) else data.get("data", [])):
                    kr_empty.add((cmd_code, yr))   # HTTP 정상 + 빈 목록 — 0 채우기 후보(오류·404와 구분)
                if not data:
                    continue
                entries = data if isinstance(data, list) else data.get("data", [])
                n_before = len(rows)
                for entry in entries:
                    rows.extend(_esr_rows(entry, indicator_prefix, yr))
                if entries and len(rows) == n_before and not schema_logged:
                    # A-277 자기발견: 필드명 불일치 시 실제 키를 노출(추측 교정 금지 — A-106 패턴)
                    print(f"[경고] FAS ESR 응답 필드 불일치 — 첫 레코드 키: {sorted(entries[0].keys())}")
                    schema_logged = True
                print(f"[정보] FAS ESR {cmd_code} → 한국 {yr}: {len(entries)}건")
            except Exception as e:
                print(f"[경고] FAS ESR {cmd_code}/{yr}: {e}")
            time.sleep(0.3)  # API 레이트 리밋 준수

    if not rows:
        print("[경고] FAS ESR: 수집된 데이터 없음 — USDA_FAS_API_KEY 등록 또는 엔드포인트 확인")
        return pd.DataFrame()
    cur_my = date.today().year + (1 if date.today().month >= 10 else 0)
    for cmd_code, indicator_prefix in COMMODITY_CODES.items():
        if (cmd_code, cur_my) not in kr_empty:
            continue
        try:
            world = _fetch_fas_esr(f"{FAS_ESR_V2_BASE}/commodityCode/{cmd_code}/allCountries/marketYear/{cur_my}",
                                   api_key=api_key)
        except Exception as e:
            print(f"[경고] FAS ESR 한국 0 채우기 보류 — {cmd_code}/{cur_my} 전 국가 조회 실패: {e}")
            continue
        rows.extend(esr_kr_zero_fill(rows, world, cmd_code, indicator_prefix, cur_my))
    df = pd.DataFrame(rows)
    df["price_date"] = pd.to_datetime(df["price_date"], errors="coerce")
    df["ingested_at"] = pd.Timestamp.now("UTC")
    return dedupe_esr_marketing_year_boundary(df.dropna(subset=["value"]))


# 승인자 결정 2026-12-10 + Codex(gpt-6.2-sol high) 교차검증 반영: ESR은 한 마케팅연도에 약정이 없는 목적지를
# 응답에서 아예 뺀다. 한국 조회가 'HTTP 정상 + 빈 목록'이고, 같은 상품·연도의 전 국가 조회가 정상이며 한국이
# 없을 때만, 전 국가 조회에 실제로 공표된 주에 한해 0을 넣는다. 오류·404·스키마 불일치·전 국가 조회에 한국이
# 있는 불일치는 채우지 않고 경고(API 장애를 0으로 가리지 않음). 공식 한국 행이 있는 주(경계 주 포함)는 건드리지 않음.
# release_time = 이 공백을 처음 확인한 시각(원장에 고정) → available_at이 확인 시각보다 이르지 않음(누수 방지).
ESR_ZERO_NOTE = "ESR 한국 미등재 → 잠정 0(공표 약정 없음, 도착 없음 아님 — 도착은 관세청 기준)"
ESR_ZERO_LEDGER = _Path(__file__).resolve().parents[3] / "data" / "processed" / "esr_kr_zero_fill_ledger.json"


def esr_kr_zero_fill(official: list[dict], world: list | dict | None, cmd_code: str, indicator_prefix: str,
                     my: int, now: pd.Timestamp | None = None, ledger_path: _Path | None = None) -> list[dict]:
    entries = world if isinstance(world, list) else (world.get("data", []) if isinstance(world, dict) else [])
    if not entries:
        print(f"[경고] FAS ESR 한국 0 채우기 보류 — {cmd_code}/MY{my} 전 국가 응답이 비어 있음")
        return []
    if any(str(e.get("countryCode")) == "5800" for e in entries):
        print(f"[경고] FAS ESR 한국 0 채우기 보류 — {cmd_code}/MY{my} 전 국가 응답에는 한국이 있음(조회 불일치)")
        return []
    weeks = sorted({str(e.get(k))[:10] for e in entries for k in ("weekEndingDate",) if e.get(k)})
    if not weeks:
        print(f"[경고] FAS ESR 한국 0 채우기 보류 — {cmd_code}/MY{my} 전 국가 응답에 주 날짜 없음(스키마 확인)")
        return []
    base = f"ESR_{indicator_prefix.replace('_EXPORT', '')}_KR"
    have = {(r["indicator_code"], str(r["price_date"])[:10]) for r in official}
    lp = ledger_path or ESR_ZERO_LEDGER
    ledger = json.loads(lp.read_text(encoding="utf-8")) if lp.is_file() else {}
    now = pd.Timestamp(now if now is not None else pd.Timestamp.now("UTC"))
    stamp = (now.tz_convert("UTC").tz_localize(None) if now.tzinfo else now).isoformat(timespec="seconds")
    out, changed = [], False
    for wk in weeks:
        key = f"{cmd_code}|{my}|{wk}"
        if key not in ledger:
            ledger[key] = stamp
            changed = True
        for suffix in _ESR_VALUE_KEYS:
            code = f"{base}_{suffix}"
            if (code, wk) in have:
                continue
            out.append({"price_date": wk, "source_name": "USDA_FAS_ESR", "indicator_code": code, "country": "KOR",
                        "value": 0.0, "unit": "MT", "market_year": my, "note": ESR_ZERO_NOTE,
                        "release_time": pd.Timestamp(ledger[key])})
    if changed:
        lp.parent.mkdir(parents=True, exist_ok=True)
        lp.write_text(json.dumps(ledger, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    if out:
        print(f"[정보] FAS ESR {cmd_code} 한국 MY{my}: 전 국가 공표 {len(weeks)}주 중 미등재 주를 잠정 0으로 채움 "
              f"({len(out)}행, {min(r['price_date'] for r in out)}~{max(r['price_date'] for r in out)}) — {ESR_ZERO_NOTE}")
    return out


# 승인자 요청 2026-12-03 — Codex가 정한 9개 계열(reports/ops/codex_verify_investigate_2026-12-03.md).
# (상품코드, 목적지, ESR 필드, 지표 접미) — 목적지 WORLD = 전 목적지 합(EU 27은 단일 코드 1, 9990 Unknown 포함).
# 한국행 대두유 weeklyExports·outstandingSales는 기존 fetch_fas_esr_soybean_oil(ESR_SBO_KR_*)이 이미 수집.
ESR_WORLD_SERIES = [
    ("902", "WORLD", "currentMYNetSales", "NET_SALES"),        # G2 주간 계약 서프라이즈
    ("902", "WORLD", "weeklyExports", "WEEKLY_EXPORTS"),        # G1 선적 가속·둔화 주
    ("902", "WORLD", "accumulatedExports", "ACCUM_EXPORTS"),    # G1 같은 MY 주차 대비 진도(진도 지표 분자)
    ("902", "WORLD", "outstandingSales", "OUTSTANDING_SALES"),  # G3 미선적 잔량
    ("801", "WORLD", "currentMYNetSales", "NET_SALES"),        # G1 원료콩 수출 수요(국내 압착과 경합)
    ("801", "5700", "currentMYNetSales", "NET_SALES"),         # G1 중국발 수요 충격
    ("901", "WORLD", "currentMYNetSales", "NET_SALES"),        # G1 박 수출 수요(압착 유인)
]
_ESR_NAME = {"902": "SBO", "801": "SOYBEAN", "901": "MEAL"}
_ESR_DEST = {"WORLD": "WORLD", "5700": "CN"}


def esr_world_rows(entries: list[dict], cmd: str, yr: int) -> list[dict]:
    """allCountries 응답(목적지×주) → ESR_WORLD_SERIES 행. 단위가 MT(unitId=1)가 아니면 그 주를 버림."""
    by_week: dict[str, list[dict]] = {}
    for e in entries:
        wk = str(e.get("weekEndingDate") or "")[:10]
        if wk:
            by_week.setdefault(wk, []).append(e)
    out: list[dict] = []
    for wk, recs in by_week.items():
        if any(r.get("unitId") not in (1, None) for r in recs):
            print(f"[경고] FAS ESR {cmd} {wk}: 단위가 MT가 아닌 레코드 — 그 주 제외")
            continue
        for c, dest, field, suffix in ESR_WORLD_SERIES:
            if c != cmd:
                continue
            pick = recs if dest == "WORLD" else [r for r in recs if str(r.get("countryCode")) == dest]
            vals = [r.get(field) for r in pick if r.get(field) is not None]
            if not vals:
                continue
            out.append({"price_date": wk, "source_name": "USDA_FAS_ESR",
                        "indicator_code": f"ESR_{_ESR_NAME[cmd]}_{_ESR_DEST[dest]}_{suffix}",
                        "country": "ALL" if dest == "WORLD" else "CHN",
                        "value": float(sum(vals)), "unit": "MT", "market_year": yr,
                        "note": f"목적지 {len(pick)}곳 합계" if dest == "WORLD" else ""})
    return out


def fetch_fas_esr_world(start_year: int = 2010) -> pd.DataFrame:
    """USDA FAS ESR — 미국 수출 판매 세계 합계·중국 (allCountries 엔드포인트, MY2010~)."""
    api_key = os.environ.get("USDA_FAS_API_KEY", "") or os.environ.get("USDA_FAS_PSD_API_KEY", "")
    base = "https://api.fas.usda.gov/api/esr/exports"
    rows: list[dict] = []
    for cmd in sorted({c for c, *_ in ESR_WORLD_SERIES}):
        for yr in range(start_year, date.today().year + 2):
            try:
                data = _fetch_fas_esr(f"{base}/commodityCode/{cmd}/allCountries/marketYear/{yr}", api_key=api_key)
            except Exception as e:
                print(f"[경고] FAS ESR 세계 {cmd}/{yr}: {e}")
                continue
            entries = data if isinstance(data, list) else (data or {}).get("data", [])
            rows.extend(esr_world_rows(entries, cmd, yr))
            time.sleep(0.3)
    if not rows:
        print("[경고] FAS ESR 세계 합계: 수집된 데이터 없음")
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["price_date"] = pd.to_datetime(df["price_date"], errors="coerce")
    df["ingested_at"] = pd.Timestamp.now("UTC")
    # MY{start_year}는 전년 9월 주부터 보고됨 — 분석창(start_year-01-01) 이전 주는 제외(품질검사 date_range)
    df = df[df["price_date"] >= pd.Timestamp(f"{start_year}-01-01")]
    print(f"[정보] FAS ESR 세계 합계·중국: {len(df)}행 · {df['indicator_code'].nunique()}개 계열")
    return dedupe_esr_marketing_year_boundary(df.dropna(subset=["value"]))


def dedupe_esr_marketing_year_boundary(df: pd.DataFrame) -> pd.DataFrame:
    """마케팅연도 경계 주 중복 제거 — 신 마케팅연도 보고를 채택한다.

    A-280: ESR은 MY 경계 주(10월 첫 주)를 구 MY 조회(구곡 마감분)와 신 MY 조회(신곡 첫 주)
    양쪽에서 반환하며 누적치가 MY마다 리셋되므로 값이 다르다. 코드에 MY 축이 없으면
    (지표, event_time) 값충돌로 feature mart 게이트(D-033)가 차단된다(런 #113, 46건).
    규칙: 같은 (indicator_code, price_date)면 market_year가 큰 행(신 MY)만 남긴다.
    """
    if df.empty or "market_year" not in df.columns:
        return df
    before = len(df)
    out = (df.sort_values(["indicator_code", "price_date", "market_year"], kind="stable")
             .drop_duplicates(subset=["indicator_code", "price_date"], keep="last")
             .reset_index(drop=True))
    dropped = before - len(out)
    if dropped:
        print(f"[정보] FAS ESR 마케팅연도 경계 주 중복 {dropped}건 제거 — 신 마케팅연도 보고 채택")
    return out


def normalize_price_dates(frames: list[pd.DataFrame]) -> pd.DataFrame:
    """원천 프레임의 price_date를 tz 없는 datetime으로 통일한 뒤 결합한다.

    A-277: naive·tz-aware price_date 프레임을 그대로 concat하면 object dtype이 되고
    이후 to_datetime(errors="coerce")가 aware 원소를 NaT로 만든다 — 원천별 파싱 실패와
    겹치면 event_time 전량 결측(런 #110)으로 fail-loud 중단. 프레임별 정규화 + 원천별
    NaT 건수 로그로 원인을 드러낸다.
    """
    normalized: list[pd.DataFrame] = []
    for f in frames:
        f = f.copy()
        src = str(f["source_name"].iloc[0]) if "source_name" in f.columns and len(f) else "?"
        if "price_date" not in f.columns:
            print(f"[경고] {src}: price_date 컬럼 없음 — 전 행 NaT 처리")
            f["price_date"] = pd.NaT
        pd_col = pd.to_datetime(f["price_date"], errors="coerce", utc=True)
        f["price_date"] = pd_col.dt.tz_localize(None)
        n_nat = int(f["price_date"].isna().sum())
        if n_nat:
            print(f"[경고] {src}: price_date 파싱 실패 {n_nat}/{len(f)}건")
        normalized.append(f)
    return pd.concat(normalized, ignore_index=True)


@report_sources("production")
def run() -> None:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    today = date.today().strftime("%Y%m%d")
    # 2026-12-12: 주간 작황 진척·등급 — 저장·신선도 전용 별도 파일(피처 마트 제외 접두사).
    # 본 생산량 원천이 모두 비어도 독립적으로 돌도록 앞쪽에 둔다. 수집·as-of 부여·저장을 한 오류 경계 안에서
    # 처리하고, 저장까지 끝난 뒤에만 성공으로 센다 — 실패해도 나머지 생산량 수집은 계속(Codex 12-12 검토).
    try:
        cp = fetch_usda_nass_crop_progress()
        if not cp.empty:
            cp_out = f"{OUTPUT_DIR}/nass_crop_progress_{today}.parquet"
            _atomic_parquet(attach_asof(cp, source="USDA_NASS_WEEKLY"), _Path(cp_out))
            print(f"[완료] NASS 작황 진척·등급 {len(cp)}건 → {cp_out}")
        track("NASS 작황 진척·등급", cp)
    except Exception as e:                                    # noqa: BLE001 — 비치명
        msg = f"{type(e).__name__}: {str(e)[:160]}"            # _get이 키 없는 문구만 만든다
        print(f"[경고] NASS 작황 진척·등급 수집 실패: {msg}")
        record("NASS 작황 진척·등급", error=msg)
    frames = [
        track("USDA NASS", fetch_usda_nass_soybeans()),  # year__GE=2010 (A-080)
        track("FAOSTAT", fetch_faostat_soybeans()),  # 주 1회 벌크(2026-12-12)
        track("INDEC", fetch_argentina_indec()),
        track("NASA POWER", fetch_nasa_power_agromet()),  # start_date=2020-01-01
        track("FAS ESR 대두유", fetch_fas_esr_soybean_oil()),
        track("FAS ESR 세계", fetch_fas_esr_world()),  # MY2010~ 세계 합계·중국(승인자 2026-12-03)
    ]
    frames = [f for f in frames if not f.empty]
    if not frames:
        print("[경고] 생산량 데이터: 수집된 항목 없음")
        return
    combined = normalize_price_dates(frames)
    out = f"{OUTPUT_DIR}/production_data_{today}.parquet"
    # D-023: 저장 직전 as-of 5필드 부여 — 규칙은 src/pipeline/asof.py 단일 관리
    combined = attach_asof(combined, source="PRODUCTION")
    # A-175: 13차 런에서 1,048/1,580행 as-of 결측(ESR 등 날짜 미파싱 행) — 날짜 없는
    # 관측은 시계열 투입이 불가하므로 원인 로그 후 제외(전량 결측이면 결함으로 중단).
    if combined["event_time"].isna().all():
        diag = combined["source_name"].value_counts().to_dict()
        raise RuntimeError(
            f"[오류] production event_time 전량 결측 — price_date 파생 결함. 원천별 행 수: {diag}")
    n_nat = int(combined["event_time"].isna().sum())
    if n_nat:
        bad_src = combined.loc[combined["event_time"].isna(), "source_name"].value_counts()
        print(f"[경고] event_time 결측 {n_nat}건 제외 — 원천별: {bad_src.to_dict()}")
        combined = combined[combined["event_time"].notna()]
    combined.to_parquet(out, index=False)
    print(f"[완료] 원산지 생산량 데이터 {len(combined)}건 저장 → {out}")


if __name__ == "__main__":
    run()
