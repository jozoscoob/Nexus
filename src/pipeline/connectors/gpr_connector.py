"""
지정학 리스크 지수 커넥터 — WBS 1.1.6
수집 대상: Caldara & Iacoviello GPR Index (공개 — 월별 GPR + 일별 GPR_DAILY)
2026-12-11 Perplexity 제거: 실시간 프록시(GPR_REALTIME·HORMUZ_*·정책 뉴스·지정학 이벤트) 삭제.
  일별 지정학 수준은 GPR_DAILY, 해협 위험은 AIS·PortWatch 커넥터, 정책·사건 서술은 RSS 전문 매체 다이제스트가 담당.
실행 환경: 로컬 Docker(n8n → runner 컨테이너) 또는 GitHub Actions
"""

from __future__ import annotations

import io
import os
from datetime import date

import httpx
import pandas as pd

# as-of 헬퍼 로드 — 스크립트 직접 실행 시 저장소 루트를 경로에 추가
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[3]))
from src.pipeline.asof import attach_asof  # noqa: E402
from src.pipeline.run_status import record, report_sources  # noqa: E402

OUTPUT_DIR = "data/raw"
# A-138: 구 policyuncertainty.com 미러 404 — GPR(Caldara-Iacoviello)의 원 호스트는
#        matteoiacoviello.com이며 policyuncertainty.com은 EPU 사이트라 미러가 사라짐.
#        → 원 호스트 우선 후보 체인으로 교체 + 성공 URL 명시 로깅.
GPR_URL_CANDIDATES: list[tuple[str, str]] = [
    # (URL, 지표코드) — 순서대로 시도. daily 파일은 GPR_DAILY로 별도 적재.
    ("https://www.matteoiacoviello.com/gpr_files/data_gpr_export.xls",       "GPR"),
    ("https://www.matteoiacoviello.com/gpr_files/data_gpr_daily_recent.xls", "GPR_DAILY"),
    ("https://www.policyuncertainty.com/media/GPR_Web_latest.xlsx",          "GPR"),  # 최후 폴백
]


def _read_gpr_excel(content: bytes, url: str) -> pd.DataFrame | None:
    """GPR 엑셀 바이트 판독 — .xls는 xlrd가 필요할 수 있어 실패 시 명시 오류 (A-138)."""
    try:
        # engine 미지정: pandas가 콘텐츠·확장자로 추론 (.xlsx=openpyxl, .xls=xlrd)
        return pd.read_excel(io.BytesIO(content))
    except ImportError as e:
        print(f"[오류] GPR 엑셀 판독 실패 — .xls 엔진(xlrd) 미설치 추정: {e} "
              f"(pip install xlrd 필요, URL: {url})")
        return None
    except Exception as e:
        print(f"[경고] GPR 엑셀 판독 실패 ({url}): {e}")
        return None


def _parse_gpr_frame(df_raw: pd.DataFrame, indicator: str, url: str) -> pd.DataFrame:
    """GPR 원본 프레임 → 표준 롱포맷. 컬럼명은 소스별로 달라 유연 탐지 (A-138).

    날짜: Year+Month 조합 또는 date/day/month 단일 날짜 컬럼 모두 지원.
    값:   'GPR' 포함 컬럼 자동 탐지(대소문자 무시) — 정확 일치(GPR/GPRD) 우선.
    """
    df_raw = df_raw.copy()
    df_raw.columns = [str(c).strip() for c in df_raw.columns]
    cols = list(df_raw.columns)

    # ── 값 컬럼: 정확 일치 우선 → 'GPR' 포함(파생 GPRT/GPRA/GPRH 제외 우선) ──
    gpr_col = next((c for c in cols if c.upper() in ("GPR", "GPRD")), None)
    if gpr_col is None:
        gpr_col = next((c for c in cols if "GPR" in c.upper()), None)
    if gpr_col is None:
        print(f"[경고] GPR 값 컬럼 탐지 실패 ({url}). 실제 컬럼: {cols}")
        return pd.DataFrame()

    # ── 날짜: Year+Month 조합 우선, 없으면 단일 날짜형 컬럼 ──
    year_col  = next((c for c in cols if "year"  in c.lower()), None)
    month_col = next((c for c in cols if "month" in c.lower()), None)
    if year_col and month_col and pd.api.types.is_numeric_dtype(df_raw[month_col]):
        df = df_raw[[year_col, month_col, gpr_col]].dropna()
        price_date = pd.to_datetime(
            df[year_col].astype(int).astype(str) + "-" +
            df[month_col].astype(int).astype(str).str.zfill(2) + "-01",
            errors="coerce",
        )
    else:
        # 'date'(날짜형)를 'DAY'(정수 YYYYMMDD)보다 먼저 고른다 — 정수를 그대로 변환하면 1970년(ns)이 되어
        # 일별 파일 전량이 기간 필터에서 사라졌음(GPR_DAILY 0건, 2026-12-08 진단)
        date_col = next((c for c in cols if c.lower() == "date"), None) or next(
            (c for c in cols
             if any(k in c.lower() for k in ("date", "day", "month"))), None)
        if date_col is None:
            print(f"[경고] GPR 날짜 컬럼 탐지 실패 ({url}). 실제 컬럼: {cols}")
            return pd.DataFrame()
        df = df_raw[[date_col, gpr_col]].dropna()
        if pd.api.types.is_numeric_dtype(df[date_col]):
            price_date = pd.to_datetime(df[date_col].astype("int64").astype(str), format="%Y%m%d", errors="coerce")
        else:
            price_date = pd.to_datetime(df[date_col], errors="coerce")

    out = pd.DataFrame({
        "price_date": price_date,
        "value":      pd.to_numeric(df[gpr_col], errors="coerce"),
    }).dropna()
    out["source_name"]    = "Caldara_Iacoviello"
    out["indicator_code"] = indicator
    out["unit"]           = "index (baseline≈100)"
    out["ingested_at"]    = pd.Timestamp.utcnow()
    # 수집 범위 표준화: 2017-01-01 이후 (다른 커넥터와 통일)
    return out[out["price_date"] >= pd.Timestamp("2017-01-01")].reset_index(drop=True)


def _fetch_gpr_index() -> pd.DataFrame:
    """Caldara & Iacoviello GPR Index 다운로드 — 후보 URL 체인 (A-138, API 키 불필요).

    월별 지수(GPR)는 첫 성공 URL을 채택하고, 일별 파일(data_gpr_daily_recent.xls)은
    가용하면 GPR_DAILY 지표로 **추가** 적재한다.
    """
    frames: list[pd.DataFrame] = []
    succeeded: set[str] = set()
    for url, indicator in GPR_URL_CANDIDATES:
        if indicator in succeeded:
            continue  # 월별은 첫 성공 URL만 사용 (폴백 중복 방지)
        try:
            r = httpx.get(url, timeout=60, follow_redirects=True)
            r.raise_for_status()
        except Exception as e:
            print(f"[경고] GPR 다운로드 실패 ({url}): {e} — 다음 후보 시도")
            continue
        df_raw = _read_gpr_excel(r.content, url)
        if df_raw is None or df_raw.empty:
            continue
        parsed = _parse_gpr_frame(df_raw, indicator, url)
        if parsed.empty:
            continue
        print(f"[완료] GPR({indicator}) {len(parsed)}건 수집 — 성공 URL: {url}")
        frames.append(parsed)
        succeeded.add(indicator)                               # 성공 기록은 저장 뒤 run()에서(Codex 12-12)
    for indicator in sorted({indicator for _, indicator in GPR_URL_CANDIDATES} - succeeded):
        record(indicator, error="No candidate yielded usable observations")

    if not frames:
        print("[경고] GPR 인덱스: 전 후보 URL 실패")
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


@report_sources("gpr")
def run() -> None:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    today = date.today().strftime("%Y%m%d")

    # 2026-12-11 Perplexity 제거 — 백필·일별 모두 C&I 공개 파일(월별 GPR + 일별 GPR_DAILY)만 수집
    frames = [_fetch_gpr_index()]

    frames = [f for f in frames if not f.empty]
    if not frames:
        print("[경고] GPR 데이터: 수집된 항목 없음")
        return

    combined = pd.concat(frames, ignore_index=True)
    out = f"{OUTPUT_DIR}/geopolitical_indices_{today}.parquet"
    # D-023: 저장 직전 as-of 5필드 부여 — 규칙은 src/pipeline/asof.py 단일 관리
    try:
        combined = attach_asof(combined, source="GPR")
        combined.to_parquet(out, index=False)
    except Exception as e:
        for ind in combined["indicator_code"].unique():
            record(ind, error=f"저장 실패: {type(e).__name__}: {str(e)[:120]}")
        raise
    for ind, n in combined["indicator_code"].value_counts().items():
        record(ind, rows=int(n))
    print(f"[완료] 지정학 리스크 데이터 {len(combined)}건 저장 → {out}")


if __name__ == "__main__":
    run()
