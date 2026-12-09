"""USDA ERS 생산비·농가재무 커넥터 — ARMS Data API + Commodity Costs and Returns(CCR) CSV.

수집 대상(문서: docs/operations/usda_arms_2026_12_07.md):
  ① ARMS 농가재무(api.ers.usda.gov/data/arms/surveydata, GET, 헤더 X-Api-Key)
     — 대두 전문 농가(Production Specialty=Soybean)·전체 농업경영체(All Farms=TOTAL)의
       손익·재무비율·대차·상환여력·구조 지표 중 선별 변수(연간, 1996~)
  ② ERS Commodity Costs and Returns — 대두 에이커당 생산비·수익(U.S. total·Heartland, 1997~)
  ③ ERS Cost-of-Production Forecasts — 대두 차년도·차차년도 생산비 전망(U.S. total)

2026-12-07 원인 규명: 구 엔드포인트 data.ers.usda.gov/api/Data는 폐기 — 302로 http 오류 페이지
(원시 IP:80)로 보내며 follow_redirects=True가 그 주소에 연결하다 ConnectTimeout(60초)×재시도로
매 실행 수 분을 소모했다. 문서상 정식 엔드포인트(https://api.ers.usda.gov/data/arms/)는 1~2초 응답.

주간 갱신: 연간 자료이므로 마지막 완전 수집(3개 소스 모두 포함)이 7일 이내면 호출하지 않는다.
키: USDA_ARM_API_KEY(api.data.gov). URL에 키를 싣지 않는다(헤더 전달 — 예외 메시지·로그 노출 방지).
"""
from __future__ import annotations

import glob
import io
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from src.pipeline.asof import attach_asof  # noqa: E402
from src.pipeline.http_limits import CircuitOpen, limited_get  # noqa: E402

OUTPUT_DIR = "data/raw"
FILE_PREFIX = "usda_ers_costs"
REFRESH_DAYS = 7                                   # 주간 갱신 주기
FORCE_ENV = "ERS_COSTS_FORCE"                      # "1"이면 주간 가드 무시

ARMS_SURVEY_URL = "https://api.ers.usda.gov/data/arms/surveydata"
ARMS_FIRST_YEAR = 1996
ARMS_ROW_CAP = 10_000                              # API 응답 상한(실측: 초과 시 10,000행에서 잘림)
ARMS_FARMTYPE = "farm businesses"
ARMS_REPORTS = ("farm business income statement", "farm business balance sheet",
                "farm business financial ratios", "farm business debt repayment capacity",
                "structural characteristics")
# 그룹 접미사 → (category, category_value)
ARMS_GROUPS: dict[str, tuple[str, str]] = {
    "SOY_FB": ("production specialty", "soybean"),
    "ALL_FB": ("all farms", "total"),
}
# (report_Num, variableId) — 공급반응·재무스트레스·투입비 비중 판단용 선별 변수
ARMS_VARIABLES: frozenset[tuple[int, str]] = frozenset({
    (2, "igcfi"), (2, "icrop"), (2, "igovt"), (2, "etot"), (2, "evtot"), (2, "evseedp"),
    (2, "evfertc"), (2, "evfuelo"), (2, "evlabor"), (2, "evmainr"), (2, "evcwork"),
    (2, "eftot"), (2, "efint"), (2, "efrent"), (2, "incfi"), (2, "infi"),
    (3, "frcrnum"), (3, "frwcnum"), (3, "frdanum"), (3, "frroanum"), (3, "frroenum"),
    (3, "fropmnum"), (3, "froenum"), (3, "freconum"),
    (1, "atot"), (1, "dtot"), (1, "netw"),
    (5, "drcnum10"),
    (4, "acres"), (4, "kount"),
})

CCR_PAGE_URL = "https://www.ers.usda.gov/data-products/commodity-costs-and-returns"
CCR_SOY_FALLBACK = "https://www.ers.usda.gov/media/4976/soybeans.csv"
COPF_FALLBACK = ("https://www.ers.usda.gov/media/4923/"
                 "cost-of-production-forecasts-for-major-us-field-crops-2026f-2027f.csv")
CCR_REGIONS: dict[str, str] = {"U.S. total": "US", "Heartland": "HEARTLAND"}

SRC_ARMS = "USDA_ERS_ARMS"
SRC_CCR = "USDA_ERS_CCR"
SRC_COPF = "USDA_ERS_COPF"
EXPECTED_SOURCES = frozenset({SRC_ARMS, SRC_CCR, SRC_COPF})


def _slug(text: str) -> str:
    """지표코드용 대문자 슬러그."""
    return re.sub(r"[^0-9A-Za-z]+", "_", str(text)).strip("_").upper()


# ── 주간 가드 ────────────────────────────────────────────────────────────────
def _latest_snapshot(out_dir: str) -> tuple[date, Path] | None:
    best: tuple[date, Path] | None = None
    for f in glob.glob(os.path.join(out_dir, f"{FILE_PREFIX}_*.parquet")):
        m = re.search(r"_(\d{8})\.parquet$", f)
        if not m:
            continue
        d = datetime.strptime(m.group(1), "%Y%m%d").date()
        if best is None or d > best[0]:
            best = (d, Path(f))
    return best


def should_refresh(out_dir: str = OUTPUT_DIR, today: date | None = None) -> bool:
    """최근 완전 수집이 REFRESH_DAYS 이내면 False(건너뜀). 일부 소스 누락 파일은 재수집 대상."""
    if os.environ.get(FORCE_ENV, "") == "1":
        return True
    today = today or date.today()
    latest = _latest_snapshot(out_dir)
    if latest is None:
        return True
    snap_date, path = latest
    if (today - snap_date).days >= REFRESH_DAYS:
        return True
    try:
        have = set(pd.read_parquet(path, columns=["source_name"])["source_name"].unique())
    except Exception:
        return True
    missing = EXPECTED_SOURCES - have
    if missing:
        print(f"[정보] USDA ERS: {snap_date} 수집분에 {sorted(missing)} 누락 — 재수집")
        return True
    print(f"[정보] USDA ERS 생산비: 최근 수집 {snap_date} — {REFRESH_DAYS}일 미경과로 건너뜀")
    return False


# ── ① ARMS ──────────────────────────────────────────────────────────────────
def parse_arms(records: list[dict], group: str) -> pd.DataFrame:
    """ARMS surveydata 레코드 → 롱포맷(선별 변수만)."""
    rows = []
    for rec in records:
        var = str(rec.get("variableId", "")).lower()
        rep = rec.get("report_Num")
        if (rep, var) not in ARMS_VARIABLES:
            continue
        year = rec.get("stat_Year")
        val = rec.get("estimate")
        if year is None or val is None:
            continue
        flag = " [신뢰도 낮음]" if rec.get("unreliable_Est") else ""
        rows.append({
            "price_date": pd.Timestamp(year=int(year), month=1, day=1),
            "source_name": SRC_ARMS,
            "indicator_code": f"ARMS_{group}_{_slug(var)}",
            "country": "US",
            "value": pd.to_numeric(val, errors="coerce"),
            "unit": str(rec.get("variableUnit") or ""),
            "note": (f"[ARMS {rec.get('reportName', '')} · {rec.get('variableName', '')} · "
                     f"{rec.get('statistic', '')} · RSE {rec.get('rse')}]{flag}"),
        })
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.dropna(subset=["value"]).drop_duplicates(["indicator_code", "price_date"])


def fetch_arms(api_key: str, last_year: int | None = None) -> pd.DataFrame:
    """ARMS 그룹별 1회 GET(연도·리포트 콤마 나열). 실패는 경고 후 빈 프레임."""
    if not api_key:
        print("[경고] USDA ARMS: USDA_ARM_API_KEY 미설정 — 건너뜀")
        return pd.DataFrame()
    last_year = last_year or date.today().year - 1
    years = ",".join(str(y) for y in range(ARMS_FIRST_YEAR, last_year + 1))
    frames = []
    for group, (category, value) in ARMS_GROUPS.items():
        params = {"year": years, "state": "all", "report": ",".join(ARMS_REPORTS),
                  "farmtype": ARMS_FARMTYPE, "category": category, "category_value": value}
        try:
            r = limited_get(ARMS_SURVEY_URL, params=params, headers={"X-Api-Key": api_key},
                            label="USDA ARMS")
        except CircuitOpen as e:
            print(e)
            return pd.DataFrame()
        except httpx.RequestError as e:
            print(f"[경고] USDA ARMS {group} 호출 실패: {type(e).__name__}")
            continue
        if r.status_code != 200:
            print(f"[경고] USDA ARMS {group} HTTP {r.status_code} — 건너뜀")
            continue
        try:
            data = r.json().get("data") or []
        except ValueError:
            print(f"[경고] USDA ARMS {group}: JSON 아님 — 건너뜀")
            continue
        if len(data) >= ARMS_ROW_CAP:
            print(f"[경고] USDA ARMS {group}: 응답 {len(data):,}행 = 상한 — 잘림 가능, 질의 축소 필요")
        df = parse_arms(data, group)
        print(f"[정보] USDA ARMS {group}: 원본 {len(data):,}행 → 선별 {len(df):,}행 "
              f"({df['indicator_code'].nunique() if not df.empty else 0}개 지표)")
        if not df.empty:
            frames.append(df)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


# ── ②③ Commodity Costs and Returns ─────────────────────────────────────────
def find_ccr_links(html: str) -> tuple[str, str]:
    """데이터 상품 페이지에서 대두 CSV·생산비 전망 CSV 링크를 찾는다(없으면 고정 주소)."""
    base = "https://www.ers.usda.gov"

    def pick(pattern: str, fallback: str) -> str:
        m = re.search(r'href="(/media/\d+/' + pattern + r'\.csv)[^"]*"', html or "")
        return base + m.group(1) if m else fallback

    return (pick(r"soybeans", CCR_SOY_FALLBACK),
            pick(r"cost-of-production-forecasts[^\"?]*", COPF_FALLBACK))


def parse_ccr(raw: pd.DataFrame) -> pd.DataFrame:
    """CCR 대두 CSV → 롱포맷(U.S. total·Heartland, 전 항목)."""
    need = {"Item", "Units", "Region", "Year", "Value"}
    if not need.issubset(raw.columns):
        print(f"[경고] ERS CCR: 컬럼 변경 감지 {sorted(need - set(raw.columns))} — 건너뜀")
        return pd.DataFrame()
    sub = raw[raw["Region"].isin(CCR_REGIONS)].copy()
    sub["Item"] = sub["Item"].astype(str).str.strip()
    out = pd.DataFrame({
        "price_date": pd.to_datetime(sub["Year"].astype(int).astype(str) + "-01-01"),
        "source_name": SRC_CCR,
        "indicator_code": ("ERS_CCR_SOY_" + sub["Region"].map(CCR_REGIONS) + "_"
                           + sub["Item"].map(_slug)),
        "country": "US",
        "value": pd.to_numeric(sub["Value"], errors="coerce"),
        "unit": sub["Units"].astype(str).str.strip(),
        "note": "[ERS CCR · " + sub.get("Survey base year", pd.Series("", index=sub.index))
                .astype(str) + "]",
    })
    return out.dropna(subset=["value"]).drop_duplicates(["indicator_code", "price_date"])


def parse_copf(raw: pd.DataFrame, ingested: pd.Timestamp, vintage: str) -> pd.DataFrame:
    """생산비 전망 CSV → 대두 U.S. total 행. 발표일 = 수집 시점(실제 공표일 미제공)."""
    need = {"Commodity", "Item", "Units", "Year", "Value"}
    if not need.issubset(raw.columns):
        print(f"[경고] ERS 생산비 전망: 컬럼 변경 감지 {sorted(need - set(raw.columns))} — 건너뜀")
        return pd.DataFrame()
    sub = raw[raw["Commodity"].astype(str).str.startswith("Soybean")].copy()
    year = sub["Year"].astype(str).str.extract(r"(\d{4})")[0]
    out = pd.DataFrame({
        "price_date": pd.to_datetime(year + "-01-01", errors="coerce"),
        "source_name": SRC_COPF,
        "indicator_code": "ERS_COPF_SOY_US_" + sub["Item"].astype(str).str.strip().map(_slug),
        "country": "US",
        "value": pd.to_numeric(sub["Value"], errors="coerce"),
        "unit": sub["Units"].astype(str).str.strip().str.lower(),
        "note": "[ERS 생산비 전망 " + sub["Year"].astype(str) + "]",
        "release_time": ingested.normalize(),
        "source_vintage": vintage,
    })
    return out.dropna(subset=["price_date", "value"]).drop_duplicates(
        ["indicator_code", "price_date"])


def _get_csv(url: str, label: str) -> pd.DataFrame | None:
    try:
        r = limited_get(url, label=label, follow_redirects=True)
    except (CircuitOpen, httpx.RequestError) as e:
        print(f"[경고] {label} 다운로드 실패: {type(e).__name__}")
        return None
    if r.status_code != 200:
        print(f"[경고] {label} HTTP {r.status_code} — 건너뜀")
        return None
    try:
        return pd.read_csv(io.BytesIO(r.content))
    except Exception as e:                      # 형식 변경이 수집 전체를 막지 않게
        print(f"[경고] {label} CSV 파싱 실패: {type(e).__name__}")
        return None


def fetch_ccr(ingested: pd.Timestamp) -> list[pd.DataFrame]:
    """CCR 대두 추정치 + 생산비 전망. 각각 독립적으로 실패 허용."""
    html = ""
    try:
        r = limited_get(CCR_PAGE_URL, label="ERS CCR 페이지", follow_redirects=True)
        html = r.text if r.status_code == 200 else ""
    except (CircuitOpen, httpx.RequestError) as e:
        print(f"[경고] ERS CCR 페이지 조회 실패({type(e).__name__}) — 고정 주소 사용")
    soy_url, copf_url = find_ccr_links(html)
    frames = []
    raw = _get_csv(soy_url, "ERS CCR 대두")
    if raw is not None:
        df = parse_ccr(raw)
        print(f"[정보] ERS CCR 대두: {len(df):,}행 · {df['price_date'].dt.year.min() if len(df) else '-'}"
              f"~{df['price_date'].dt.year.max() if len(df) else '-'}년")
        if not df.empty:
            frames.append(df)
    raw = _get_csv(copf_url, "ERS 생산비 전망")
    if raw is not None:
        vintage = Path(copf_url).stem + "@" + ingested.strftime("%Y-%m-%d")
        df = parse_copf(raw, ingested, vintage)
        print(f"[정보] ERS 생산비 전망(대두): {len(df):,}행")
        if not df.empty:
            frames.append(df)
    return frames


def run(force: bool = False) -> Path | None:
    """주간 가드 → 3개 소스 수집 → as-of 부여 → parquet 저장. 전부 비치명."""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    if not force and not should_refresh(OUTPUT_DIR):
        return None
    ingested = pd.Timestamp(datetime.now(timezone.utc)).tz_localize(None)
    frames: list[pd.DataFrame] = []
    try:
        arms = fetch_arms(os.environ.get("USDA_ARM_API_KEY", ""))
        if not arms.empty:
            frames.append(arms)
    except Exception as e:                       # 보조 지표 — 수집 잡을 멈추지 않음
        print(f"[경고] USDA ARMS 처리 실패: {type(e).__name__}")
    try:
        frames.extend(fetch_ccr(ingested))
    except Exception as e:
        print(f"[경고] ERS CCR 처리 실패: {type(e).__name__}")
    if not frames:
        print("[경고] USDA ERS 생산비: 수집 0건 — 직전 파일 유지(다음 실행에서 재시도)")
        return None
    df = pd.concat(frames, ignore_index=True)
    df["ingested_at"] = ingested
    df = attach_asof(df, source="USDA_ERS")
    out = Path(OUTPUT_DIR) / f"{FILE_PREFIX}_{date.today():%Y%m%d}.parquet"
    df.to_parquet(out, index=False)
    by_src = df.groupby("source_name")["indicator_code"].agg(["size", "nunique"])
    detail = ", ".join(f"{s} {int(r['size']):,}행/{int(r['nunique'])}지표" for s, r in by_src.iterrows())
    print(f"[완료] USDA ERS 생산비·농가재무 {len(df):,}건 저장 → {out} ({detail})")
    return out


if __name__ == "__main__":
    run(force=os.environ.get(FORCE_ENV, "") == "1")
