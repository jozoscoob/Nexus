"""공개 정책 원천(키 불필요 API·공개 파일) — 검색 LLM 기능 대체(승인자 지시 2026-12-12, 회신 8). **신선도 전용**.

| 원천 | 방식 | 지표코드 | as-of |
|---|---|---|---|
| 미국 경제정책 불확실성 일별(policyuncertainty.com All_Daily_Policy_Data.csv) | 공개 CSV(robots 허용) | EPU_US_DAILY | 신문 집계 → 관측 익일 공개(+1일) |
| 세계 경제정책 불확실성 월별(Global_Policy_Uncertainty_Data.xlsx, GEPU_current) | 공개 xlsx | EPU_GLOBAL | 대상월 익월 말 공개로 보수 추정(추정 표시) |
| 미 연방관보 API — EPA 재생연료(RFS)·바이오디젤 문서 | federalregister.gov/api/v1(키 불필요) | FR_RFS_DOCS | 게재일 = 공개일(시각은 추정 표시). 시행일은 effective_on 별도 열(발표·시행 분리) |
| 미 연방관보 API — USTR 중국 관세 문서 | 같은 API | FR_US_CN_TARIFF_DOCS | 같음 |

값: EPU는 지수, 연방관보는 그날 게재된 문서 중 검색어·기관 조건에 맞은 건수(문서별 주제 판정 아님 — 질의는 note에 기록)(제목·시행일·링크는 note에 보존). 저장: data/raw/policy_sources_{YYYYMMDD}.parquet.
feature mart는 EXCLUDE_PREFIXES로 제외 — G1 점수·경보에 들어가지 않고 신선도 표에만 나온다(승인자 지시: 새 계열은 신선도 전용).
"""
from __future__ import annotations

import io
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from src.pipeline.asof import attach_asof  # noqa: E402
from src.pipeline.run_status import (keep_failed_from_same_day, prune_same_day_on_empty, record,
                                     report_sources)  # noqa: E402

OUTPUT_DIR = "data/raw"
FILE_PREFIX = "policy_sources"
SOURCE_NAME = "policy_sources"
UA = {"User-Agent": "NexusFeedCollector/1.0"}
EPU_DAILY = "https://www.policyuncertainty.com/media/All_Daily_Policy_Data.csv"
EPU_GLOBAL = "https://www.policyuncertainty.com/media/Global_Policy_Uncertainty_Data.xlsx"
FR_API = "https://www.federalregister.gov/api/v1/documents.json"
FR_QUERIES = {   # 지표코드 → (검색어, 기관)
    "FR_RFS_DOCS": ("renewable fuel standard OR biodiesel OR biomass-based diesel", "environmental-protection-agency"),
    "FR_US_CN_TARIFF_DOCS": ("China tariff OR section 301", "trade-representative-office-of-united-states"),
}
FR_LOOKBACK_DAYS = 400          # 매일 전체 재수집해도 수십 건 — 증분 불필요
FR_RELEASE_UTC_HOUR = 11        # 연방관보 게재는 동부 06:00 전후 — 보수적으로 11:00 UTC(날짜는 실측, 시각은 추정)
FR_PER_PAGE, FR_MAX_PAGES = 200, 10   # 페이지를 끝까지 넘김 — 상한을 넘으면 집계가 잘리므로 원천 실패로 처리
ALLOWED_HOSTS = {"www.policyuncertainty.com", "policyuncertainty.com", "www.federalregister.gov",
                 "federalregister.gov"}


def _check_host(request: httpx.Request) -> None:
    """리디렉션 포함 모든 요청이 승인된 HTTPS 원천으로만 가게 한다(Codex 12-13 검토 14번)."""
    if request.url.scheme != "https" or request.url.host not in ALLOWED_HOSTS:
        raise httpx.RequestError(f"[오류] 승인 범위 밖 주소로 이동 차단: {request.url.scheme}://{request.url.host}",
                                 request=request)
EPU_START = "2010-01-01"


def _get(c: httpx.Client, url: str, **kw) -> httpx.Response:
    r = c.get(url, **kw)
    r.raise_for_status()
    return r


def fetch_epu_daily(c: httpx.Client) -> pd.DataFrame:
    d = pd.read_csv(io.StringIO(_get(c, EPU_DAILY).text))
    d.columns = [x.strip().lower() for x in d.columns]
    if not {"day", "month", "year", "daily_policy_index"} <= set(d.columns):
        raise ValueError(f"[오류] EPU 일별 열 구성 변경: {list(d.columns)[:6]}")
    pdate = pd.to_datetime(d[["year", "month", "day"]], errors="coerce")
    out = pd.DataFrame({"price_date": pdate, "value": pd.to_numeric(d["daily_policy_index"], errors="coerce")})
    out = out.dropna()
    out = out[out["price_date"] >= EPU_START]
    out["release_time"] = out["price_date"] + pd.Timedelta(days=1)
    out["release_time_estimated"] = True
    return out.assign(indicator_code="EPU_US_DAILY", unit="index", note="미국 EPU 일별(신문 집계)")


def fetch_epu_global(c: httpx.Client) -> pd.DataFrame:
    d = pd.read_excel(io.BytesIO(_get(c, EPU_GLOBAL).content))
    if not {"Year", "Month", "GEPU_current"} <= set(d.columns):
        raise ValueError(f"[오류] 세계 EPU 열 구성 변경: {list(d.columns)[:6]}")
    d = d[pd.to_numeric(d["Year"], errors="coerce").notna() & d["Month"].notna()]
    pdate = pd.to_datetime(dict(year=d["Year"].astype(int), month=d["Month"].astype(int), day=1))
    out = pd.DataFrame({"price_date": pdate.values, "value": pd.to_numeric(d["GEPU_current"], errors="coerce").values})
    out = out.dropna()
    out = out[out["price_date"] >= EPU_START]
    out["release_time"] = out["price_date"] + pd.offsets.MonthEnd(2)      # 대상월 익월 말 — 보수 추정
    out["release_time_estimated"] = True
    return out.assign(indicator_code="EPU_GLOBAL", unit="index", note="세계 EPU 월별(GEPU_current)")


def fetch_federal_register(c: httpx.Client, code: str, term: str, agency: str) -> pd.DataFrame:
    """검색어·기관 조건에 맞은 연방관보 문서를 게재일별로 센다 — 값은 '검색 결과 건수'(문서별 주제 판정 아님).

    12-13 검토 12번: 페이지를 끝까지 넘기고(상한 초과 시 원천 실패), 문서 번호로 중복을 지운 뒤 센다.
    게재일은 원천 실측, 공개 시각(11:00 UTC)은 추정으로 표시한다.
    """
    since = (date.today() - timedelta(days=FR_LOOKBACK_DAYS)).isoformat()
    params = {"conditions[term]": term, "conditions[agencies][]": agency,
              "conditions[publication_date][gte]": since, "per_page": FR_PER_PAGE, "order": "newest",
              "fields[]": ["document_number", "title", "publication_date", "type", "html_url", "effective_on"]}
    rows, total = [], None
    for page in range(1, FR_MAX_PAGES + 1):
        js = _get(c, FR_API, params={**params, "page": page}).json()
        cnt = js.get("count")
        # 건수는 매 쪽 정수여야 하고 쪽마다 같아야 함 — 누락·비정수·불일치는 원천 실패(12-13 3차 검토 10번)
        if isinstance(cnt, bool) or not isinstance(cnt, int) or cnt < 0 or (total is not None and cnt != total):
            raise RuntimeError(f"[오류] 연방관보 {code}: 쪽 {page}의 건수 메타데이터 이상({cnt!r}) — 원천 실패 처리")
        total = cnt
        res = js.get("results", [] if cnt == 0 else None)   # 키 누락은 건수 0일 때만 허용(4차 검토 9번)
        if not isinstance(res, list) or not all(isinstance(r, dict) for r in res):
            raise RuntimeError(f"[오류] 연방관보 {code}: 쪽 {page} 결과 형식 오류 — 원천 실패 처리")
        rows += res
        if not js.get("next_page_url"):
            break
    else:
        raise RuntimeError(f"[오류] 연방관보 {code}: {FR_MAX_PAGES}쪽을 넘어 집계가 잘림(총 {total}건) — 원천 실패 처리")
    bad = [r for r in rows if not isinstance(r.get("document_number"), str) or not r["document_number"].strip()
           or not isinstance(r.get("publication_date"), str)
           or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["publication_date"])]
    if bad:
        raise RuntimeError(f"[오류] 연방관보 {code}: 문서 번호·게재일(YYYY-MM-DD) 형식 이상 {len(bad)}건 — 원천 실패 처리")
    # 같은 문서 번호가 다른 게재일로 오면 어느 날짜로 셀지 정할 수 없음 — 원천 실패(4차 검토 9번)
    dates_by_doc: dict[str, set[str]] = {}
    for r in rows:
        dates_by_doc.setdefault(r["document_number"], set()).add(r["publication_date"])
    conflict = [d for d, v in dates_by_doc.items() if len(v) > 1]
    if conflict:
        raise RuntimeError(f"[오류] 연방관보 {code}: 같은 문서 번호의 게재일 불일치 {len(conflict)}건 — 원천 실패 처리")
    n_docs = len({r["document_number"] for r in rows})
    if n_docs != total:          # 빈 결과 처리보다 먼저 — 건수 양수인데 행이 없으면 실패
        raise RuntimeError(f"[오류] 연방관보 {code}: 받은 문서 {n_docs}건 ≠ 보고된 총 {total}건 — 원천 실패 처리")
    if not rows:
        return pd.DataFrame()
    docs = pd.DataFrame(rows).drop_duplicates("document_number")
    docs["price_date"] = pd.to_datetime(docs["publication_date"], format="%Y-%m-%d", errors="raise")
    g = docs.groupby("price_date")
    out = pd.DataFrame({
        "value": g.size().astype(float),
        "effective_on": g["effective_on"].apply(lambda s: "; ".join(sorted({str(x) for x in s if pd.notna(x) and x})) or None),
        "note": g.apply(lambda x: (f"검색 결과 건수(질의: '{term}' · 기관 {agency}) | " + " | ".join(
            f"[{t}] {ti[:120]} — {u}" for t, ti, u in zip(x["type"], x["title"], x["html_url"])))[:900],
                        include_groups=False),
    }).reset_index()
    out["release_time"] = out["price_date"] + pd.Timedelta(hours=FR_RELEASE_UTC_HOUR)
    out["release_time_estimated"] = True        # 게재일은 실측이지만 시각은 추정
    return out.assign(indicator_code=code, unit="documents")


@report_sources("policy_sources")
def run() -> None:
    frames = []
    with httpx.Client(timeout=60, headers=UA, follow_redirects=True, event_hooks={"request": [_check_host]}) as c:
        # (표시명, 이 원천이 내는 지표코드, 수집 함수) — 실패한 원천의 지표만 같은 날 앞선 값으로 유지
        jobs = [("미국 EPU 일별", "EPU_US_DAILY", lambda: fetch_epu_daily(c)),
                ("세계 EPU 월별", "EPU_GLOBAL", lambda: fetch_epu_global(c))]
        jobs += [(f"연방관보 {code}", code, (lambda code=code, t=t, a=a: fetch_federal_register(c, code, t, a)))
                 for code, (t, a) in FR_QUERIES.items()]
        failed_codes: set[str] = set()
        for label, code, fn in jobs:
            try:
                f = fn()
                record(label, rows=len(f))
                if not f.empty:
                    frames.append(f)
            except Exception as e:  # noqa: BLE001 — 원천 하나의 실패가 다른 원천을 막지 않음(비치명)
                print(f"[경고] {label} 실패: {type(e).__name__}: {str(e)[:160]}")
                record(label, error=type(e).__name__)
                failed_codes.add(code)
    if not frames:
        print("[정보] 정책 원천 0건 — 파일을 쓰지 않음")
        if len(failed_codes) < len(jobs):            # 성공한 원천의 0건은 사실 — 그 원천의 묵은 행을 남기지 않음
            prune_same_day_on_empty(Path(OUTPUT_DIR) / f"{FILE_PREFIX}_{date.today():%Y%m%d}.parquet", failed_codes)
        return
    df = pd.concat(frames, ignore_index=True)
    df["source_name"] = SOURCE_NAME
    df["ingested_at"] = pd.Timestamp(datetime.now(timezone.utc)).tz_localize(None)
    rel, est = df.pop("release_time"), df.pop("release_time_estimated")
    df = attach_asof(df, source=SOURCE_NAME, release_series=rel)
    df["release_time_estimated"] = est.values          # 추정 공개일은 추정으로 표시(attach_asof는 전달값을 실측으로 봄)
    out = Path(OUTPUT_DIR) / f"{FILE_PREFIX}_{date.today():%Y%m%d}.parquet"
    df = keep_failed_from_same_day(df, out, failed_codes)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out, index=False)
    last = df.groupby("indicator_code")["price_date"].max()
    print(f"[완료] {out} — {len(df)}행 · " + ", ".join(f"{k} {v:%Y-%m-%d}" for k, v in last.items())
          + " (신선도 전용·마트 제외)")


if __name__ == "__main__":
    run()
