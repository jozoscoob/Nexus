"""ACLED 분쟁 사건 — 지정학 보조 지표(승인자 등록 2026-12-01). 주별 지역 사건 수·사망자 수.

경로(2026-12-07 재설계 — docs/operations/acled_access_2026_12_07.md):
    개인 Gmail 계정은 myACLED **Open** 등급 → 이벤트 API(/api/acled/read·cast·deleted)는 전부
    403 Access denied(실측). 대신 Open 등급도 받는 **지역별 주간 집계 파일**(주·Admin1 단위
    EVENTS·FATALITIES, 매주 월/화 갱신)을 OAuth 토큰으로 자동 내려받아 지역별로 합산한다.

인증: myACLED 계정 OAuth(password grant) → 24시간 액세스 토큰. 필요 환경 변수(서버 /opt/nexus/.env):
    ACLED_EMAIL, ACLED_PASSWORD
둘 중 하나라도 없으면 건너뜀(정보 메시지). 비밀번호·토큰은 출력하지 않는다.
Cloudflare가 기본 User-Agent(urllib 등)를 차단하므로 일반 브라우저 UA로 httpx 호출.

지역(대두유 물류·공급 위험 경로): BLACK_SEA(우크라이나·러시아), RED_SEA(예멘·에리트레아·지부티·소말리아),
GULF(이란·오만·UAE·이라크), SOUTH_AMERICA(아르헨티나·브라질·파라과이), SE_ASIA_PALM(인도네시아·말레이시아),
해상 구역 MARITIME_BLACK_SEA(ACLED 'Wider Black Sea Region'),
MARITIME_N_INDIAN_OCEAN('North Indian Ocean' — 홍해·아덴만·아라비아해 해상 사건 포함, 해상 구역은 여러 지역 파일에 중복 수록되므로 파일 하나만 사용).
출력: data/raw/acled_YYYYMMDD.parquet — ACLED_{지역}_EVENTS / _FATALITIES,
price_date = ACLED 주 시작일(토요일).
사건이 없는 주는 0으로 채운다. 매 실행 전체 이력(2018-01~)을 다시 집계(ACLED는 지난 사건을 보강·수정함).
신규 주간 파일이 없으면(파일명 동일) 내려받기를 건너뛴다.
"""
from __future__ import annotations

import io
import os
import re
import sys
from datetime import date
from pathlib import Path

import httpx
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from src.pipeline.asof import attach_asof  # noqa: E402
from src.pipeline.run_status import record, report_sources  # noqa: E402

TOKEN_URL = "https://acleddata.com/oauth/token"
PAGE_URL = "https://acleddata.com/aggregated/aggregated-data-{slug}"
FILE_RE = re.compile(r"https://acleddata\.com/system/files/[^\"'\s]+?"
                     r"_aggregated_data_up_to_week_of-(\d{4}-\d{2}-\d{2})(?:_\d+)?\.xlsx")
# 2026-12-12: ACLED가 같은 주 파일을 다시 올리면 Drupal이 '_0'·'_1' 접미를 붙임 — 접미 허용
USER_AGENT = ("Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/120.0 Safari/537.36")
OUTPUT_DIR = "data/raw"
BACKFILL_START = "2018-01-01"   # 유럽·중남미 파일 커버리지 시작(2017-12-30)에 맞춘 공통 시작
WEEK_FREQ = "W-SAT"             # ACLED 주 = 토요일 시작
HTTP_TIMEOUT = 120
COLS = ["WEEK", "COUNTRY", "ADMIN1", "EVENTS", "FATALITIES"]

# 지역 → [(지역 파일 slug, COUNTRY, ADMIN1 또는 None=국가 전체)]
REGIONS: dict[str, list[tuple[str, str, str | None]]] = {
    "BLACK_SEA": [("europe-and-central-asia", c, None) for c in ("Ukraine", "Russia")],
    "RED_SEA": [("middle-east", "Yemen", None)]
               + [("africa", c, None) for c in ("Eritrea", "Djibouti", "Somalia")],
    "GULF": [("middle-east", c, None) for c in ("Iran", "Oman", "United Arab Emirates", "Iraq")],
    "SOUTH_AMERICA": [("latin-america-caribbean", c, None)
                      for c in ("Argentina", "Brazil", "Paraguay")],
    "SE_ASIA_PALM": [("asia-pacific", c, None) for c in ("Indonesia", "Malaysia")],
    "MARITIME_BLACK_SEA": [("europe-and-central-asia", "Mediterranean Sea",
                            "Wider Black Sea Region")],
    "MARITIME_N_INDIAN_OCEAN": [("middle-east", "Indian Ocean", "North Indian Ocean")],
}


def _token(client: httpx.Client) -> str | None:
    email, pw = os.environ.get("ACLED_EMAIL", "").strip(), os.environ.get("ACLED_PASSWORD", "")
    if not email or not pw:
        print("[정보] ACLED_EMAIL·ACLED_PASSWORD 미등록 — ACLED 수집 건너뜀(승인자 입력 대기)")
        record("ACLED authentication", optional=True)
        return None
    try:
        r = client.post(TOKEN_URL, data={"username": email, "password": pw, "grant_type": "password",
                                         "client_id": "acled", "scope": "authenticated"})
    except httpx.HTTPError as e:                              # 전송 오류도 인증 상태로 남김(Codex 12-12 검토)
        print(f"[경고] ACLED 토큰 요청 실패({type(e).__name__}) — 수집 건너뜀")
        record("ACLED authentication", error=type(e).__name__)
        return None
    if r.status_code != 200:
        print(f"[경고] ACLED 토큰 발급 실패 HTTP {r.status_code} — 계정·비밀번호 확인(수집 건너뜀)")
        record("ACLED authentication", error=f"HTTP {r.status_code}")
        return None
    try:
        body = r.json()
    except ValueError:
        body = None
    token = body.get("access_token") if isinstance(body, dict) else None
    if not isinstance(token, str) or not token:
        print("[경고] ACLED 토큰 응답에 access_token 없음 — 수집 건너뜀")
        record("ACLED authentication", error="Missing access token in response")
        return None
    return token


def find_file_url(html: str) -> tuple[str, str] | None:
    """지역 집계 페이지 HTML → (xlsx URL, 'up to week of' 날짜). 로그인 상태에서만 링크가 보인다."""
    m = FILE_RE.search(html)
    return (m.group(0), m.group(1)) if m else None


def aggregate_regions(raw: dict[str, pd.DataFrame], latest: dict[str, str]) -> pd.DataFrame:
    """지역 파일별 원본(WEEK·COUNTRY·ADMIN1·EVENTS·FATALITIES) → 지역·주별 롱포맷.

    지역의 마지막 주 = 구성 파일들의 'up to week of' 중 가장 이른 날(부분 주 방지).
    사건 없는 주는 0으로 채운다.
    """
    frames = []
    for region, parts in REGIONS.items():
        slugs = {s for s, _, _ in parts}
        if not slugs <= raw.keys():
            print(f"[경고] ACLED {region}: 지역 파일 누락({sorted(slugs - raw.keys())}) — 건너뜀")
            continue
        sel = []
        for slug, country, admin1 in parts:
            d = raw[slug]
            m = d["COUNTRY"] == country
            if admin1 is not None:
                m &= d["ADMIN1"] == admin1
            sel.append(d.loc[m, ["WEEK", "EVENTS", "FATALITIES"]])
        ev = pd.concat(sel, ignore_index=True)
        ev["WEEK"] = pd.to_datetime(ev["WEEK"])
        end = min(pd.Timestamp(latest[s]) for s in slugs)
        weeks = pd.date_range(BACKFILL_START, end, freq=WEEK_FREQ, name="price_date")
        wk = (ev.groupby("WEEK")[["EVENTS", "FATALITIES"]].sum()
              .reindex(weeks, fill_value=0).reset_index())
        vintage = f"up_to_week_of-{end.date()}"
        for col, code, unit in (("EVENTS", "EVENTS", "events/week"),
                                ("FATALITIES", "FATALITIES", "deaths/week")):
            f = wk[["price_date", col]].rename(columns={col: "value"})
            f["value"] = pd.to_numeric(f["value"], errors="coerce").fillna(0).astype(float)
            f["indicator_code"] = f"ACLED_{region}_{code}"
            f["unit"] = unit
            f["source_vintage"] = vintage
            frames.append(f)
        last = wk.iloc[-1]
        print(f"[수집] ACLED {region}: {len(wk)}주 (최근 주 {end.date()} 사건 "
              f"{int(last['EVENTS'])}·사망 {int(last['FATALITIES'])})")
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def release_times(df: pd.DataFrame, published: dict[str, pd.Timestamp]) -> pd.Series:
    """주 시작일 + 실측 게시 지연(파일 Last-Modified − 최근 주 시작일). 지역별로 계산.

    예) 2026-11-21 주(토) 파일 → 12-01 04:48 UTC 게시 = 10일+. 과거 주에도 같은 지연을 적용.
    """
    out = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
    for region, parts in REGIONS.items():
        m = df["indicator_code"].str.startswith(f"ACLED_{region}_")
        if not m.any():
            continue
        pub = max(published[s] for s, _, _ in parts)
        lag = pub - pd.to_datetime(df.loc[m, "price_date"]).max()
        out[m] = pd.to_datetime(df.loc[m, "price_date"]) + lag
    return out


def _last_vintages() -> set[str]:
    have = sorted(Path(OUTPUT_DIR).glob("acled_*.parquet"))
    if not have:
        return set()
    try:
        joined = pd.read_parquet(have[-1], columns=["source_file"])["source_file"].dropna().unique()
        return {name for j in joined for name in str(j).split("|")}
    except Exception:   # 구 스키마(source_file 없음) — 새로 받는다
        return set()


@report_sources("acled")
def run() -> None:
    client = httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=HTTP_TIMEOUT)
    token = _token(client)
    if not token:
        return
    auth = {"Authorization": f"Bearer {token}"}
    slugs = sorted({s for parts in REGIONS.values() for s, _, _ in parts})
    links: dict[str, tuple[str, str]] = {}
    for slug in slugs:
        r = client.get(PAGE_URL.format(slug=slug), headers=auth)
        found = find_file_url(r.text) if r.status_code == 200 else None
        if not found:
            print(f"[경고] ACLED {slug} 집계 파일 링크 없음(HTTP {r.status_code}) — 계정 접근 확인")
            record(f"ACLED {slug}", error=f"링크 없음 HTTP {r.status_code}")
            continue
        links[slug] = found
    if not links:
        print("[경고] ACLED: 내려받을 집계 파일 없음 — 수집 건너뜀")
        return
    names = {u.rsplit("/", 1)[-1] for u, _ in links.values()}
    if names <= _last_vintages():
        print(f"[정보] ACLED 신규 주간 파일 없음(최근 주 {min(w for _, w in links.values())}) — 건너뜀")
        return
    raw, latest, published, files = {}, {}, {}, {}
    for slug, (url, week) in links.items():
        r = client.get(url, headers=auth)
        if r.status_code != 200 or r.content[:2] != b"PK":
            print(f"[경고] ACLED {slug} 파일 다운로드 실패 HTTP {r.status_code}")
            record(f"ACLED {slug}", error=f"다운로드 실패 HTTP {r.status_code}")
            continue
        raw[slug] = pd.read_excel(io.BytesIO(r.content), usecols=COLS)
        latest[slug] = week
        record(f"ACLED {slug}", rows=len(raw[slug]))
        lm = r.headers.get("last-modified")
        published[slug] = (pd.to_datetime(lm, utc=True).tz_localize(None) if lm
                           else pd.Timestamp.now("UTC").tz_localize(None))
        files[slug] = url.rsplit("/", 1)[-1]
        print(f"[정보] ACLED {slug}: {len(raw[slug]):,}행 "
              f"(주 {week}까지, 게시 {published[slug]:%Y-%m-%d %H:%M} UTC)")
    df = aggregate_regions(raw, latest)
    if df.empty:
        print("[경고] ACLED: 수집된 주별 집계 없음")
        return
    df["release_time"] = release_times(df, published)
    df["source_file"] = df["indicator_code"].map(
        {f"ACLED_{reg}_{k}": "|".join(sorted({files[s] for s, _, _ in parts}))
         for reg, parts in REGIONS.items() for k in ("EVENTS", "FATALITIES")
         if {s for s, _, _ in parts} <= files.keys()})
    df["source_name"] = "ACLED"
    df["ingested_at"] = pd.Timestamp.now("UTC")
    df = attach_asof(df, source="ACLED")
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    out = f"{OUTPUT_DIR}/acled_{date.today():%Y%m%d}.parquet"
    df.to_parquet(out, index=False)
    print(f"[완료] ACLED {df['indicator_code'].nunique()}지표 · {len(df):,}건 → {out}")


if __name__ == "__main__":
    try:
        run()
    except Exception as e:   # 보조 지표 — 수집 단계를 실패시키지 않는다
        print(f"[경고] ACLED 수집 실패(비치명): {type(e).__name__}: {e}")
