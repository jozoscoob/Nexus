"""ACLED 분쟁 사건 — 지정학 보조 지표(승인자 등록 2026-12-01). 주별 지역 사건 수·사망자 수.

인증: myACLED 계정 OAuth(password grant) → 24시간 액세스 토큰. 필요 환경 변수(서버 /opt/nexus/.env, 승인자 입력):
    ACLED_EMAIL, ACLED_PASSWORD
둘 중 하나라도 없으면 건너뜀(정보 메시지). 비밀번호·토큰은 출력하지 않는다.

지역(대두유 물류·공급 위험 경로): BLACK_SEA(우크라이나·러시아), RED_SEA(예멘·에리트레아·지부티·소말리아),
GULF(이란·오만·UAE·이라크), SOUTH_AMERICA(아르헨티나·브라질·파라과이), SE_ASIA_PALM(인도네시아·말레이시아).
출력: data/raw/acled_YYYYMMDD.parquet — ACLED_{지역}_EVENTS / _FATALITIES, price_date = 주 시작일(월요일).
매 실행 최근 8주를 다시 집계(ACLED는 지난 사건을 보강·수정함). 첫 실행은 2018-01부터 백필(ACLED_BACKFILL_START).
"""
from __future__ import annotations

import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import httpx
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from src.pipeline.asof import attach_asof  # noqa: E402

TOKEN_URL = "https://acleddata.com/oauth/token"
READ_URL = "https://acleddata.com/api/acled/read"
OUTPUT_DIR = "data/raw"
REGIONS = {
    "BLACK_SEA": ["Ukraine", "Russia"],
    "RED_SEA": ["Yemen", "Eritrea", "Djibouti", "Somalia"],
    "GULF": ["Iran", "Oman", "United Arab Emirates", "Iraq"],
    "SOUTH_AMERICA": ["Argentina", "Brazil", "Paraguay"],
    "SE_ASIA_PALM": ["Indonesia", "Malaysia"],
}
PAGE = 5000
RECENT_WEEKS = 8


def _token() -> str | None:
    email, pw = os.environ.get("ACLED_EMAIL", "").strip(), os.environ.get("ACLED_PASSWORD", "")
    if not email or not pw:
        print("[정보] ACLED_EMAIL·ACLED_PASSWORD 미등록 — ACLED 수집 건너뜀(승인자 입력 대기)")
        return None
    r = httpx.post(TOKEN_URL, data={"username": email, "password": pw, "grant_type": "password",
                                    "client_id": "acled", "scope": "authenticated"}, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"[오류] ACLED 토큰 발급 실패 HTTP {r.status_code} — 계정·비밀번호 확인")
    return r.json()["access_token"]


def _fetch(token: str, countries: list[str], start: date, end: date) -> list[dict]:
    rows, page = [], 1
    params = {"_format": "json", "country": ":OR:country=".join(countries),
              "event_date": f"{start}|{end}", "event_date_where": "BETWEEN",
              "fields": "event_date|country|event_type|fatalities", "limit": PAGE}
    while True:
        r = httpx.get(READ_URL, params={**params, "page": page}, timeout=60,
                      headers={"Authorization": f"Bearer {token}"})
        if r.status_code == 403:   # 로그인은 되지만 계정에 API 데이터 접근 권한이 없음(2026-12-03 실측)
            raise PermissionError("[경고] ACLED 데이터 접근 거부(403 Access denied) — 로그인은 성공. "
                                  "myACLED 계정의 API 데이터 접근 등급 확인 필요(승인자 조치)")
        r.raise_for_status()
        data = r.json().get("data", [])
        rows += data
        if len(data) < PAGE:
            return rows
        page += 1
        time.sleep(1)


def run() -> None:
    token = _token()
    if not token:
        return
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    have = sorted(Path(OUTPUT_DIR).glob("acled_*.parquet"))
    start = (date.today() - timedelta(weeks=RECENT_WEEKS)) if have else \
        date.fromisoformat(os.environ.get("ACLED_BACKFILL_START", "2018-01-01"))
    start -= timedelta(days=start.weekday())   # 주 시작(월요일)으로 맞춤
    end = date.today()
    frames = []
    for region, countries in REGIONS.items():
        try:
            ev = pd.DataFrame(_fetch(token, countries, start, end))
        except PermissionError as e:
            print(e)   # 권한 문제는 전 지역 공통 — 수집 단계를 실패시키지 않고 종료
            return
        if ev.empty:
            print(f"[정보] ACLED {region}: {start}~{end} 사건 0건")
            continue
        ev["event_date"] = pd.to_datetime(ev["event_date"])
        ev["fatalities"] = pd.to_numeric(ev["fatalities"], errors="coerce").fillna(0)
        wk = ev.groupby(ev["event_date"].dt.to_period("W-SUN").dt.start_time).agg(
            events=("event_date", "size"), fatalities=("fatalities", "sum")).reset_index()
        for col, code in (("events", "EVENTS"), ("fatalities", "FATALITIES")):
            f = wk.rename(columns={"event_date": "price_date", col: "value"})[["price_date", "value"]]
            f["indicator_code"] = f"ACLED_{region}_{code}"
            f["unit"] = "events/week" if code == "EVENTS" else "deaths/week"
            frames.append(f)
        print(f"[수집] ACLED {region}: 사건 {len(ev):,}건 → {len(wk)}주")
    if not frames:
        print("[경고] ACLED: 수집된 주별 집계 없음")
        return
    df = pd.concat(frames, ignore_index=True)
    df["source_name"] = "ACLED"
    df["ingested_at"] = pd.Timestamp.now("UTC")
    df = attach_asof(df, source="ACLED")
    out = f"{OUTPUT_DIR}/acled_{date.today():%Y%m%d}.parquet"
    df.to_parquet(out, index=False)
    print(f"[완료] ACLED {df['indicator_code'].nunique()}지표 · {len(df)}건 → {out}")


if __name__ == "__main__":
    run()
