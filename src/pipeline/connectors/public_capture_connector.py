"""공개 일별 값 '캡처' 수집 — 동결된 BDI의 대체 확인값(승인자 지시 2026-12-12, 회신 8). **신선도 전용**.

TE 이용 종료(2026-11-19) 뒤 BDI가 멈춰 있다. 로그인 없이 공개된 일별 값을 원천의 공식 배포 경로(RSS)로 받아
'값 + 발표 시각 + 링크'만 저장한다. 본문 복제·차단 목록 사이트(config/crawl_sources.yaml block) 접근은 하지 않는다.

| 원천 | 방식 | 지표코드 | 검증 |
|---|---|---|---|
| Hellenic Shipping News 검색 RSS(Baltic Dry Index 일별 기사 제목 "falls to 3247 down 26 points") | Scrapy RSS(rss_transport — robots 확인, 링크 미추적) | CAP_BDI_HSN | 연속 두 날 `값(t) − 변동(t) = 값(t−1)` 산술 일치(불일치 행 제외) |
| Breakwave 건화물 운임 선물 ETF(BDRY) 종가 | yfinance | CAP_BDRY_CLOSE | 대리 지표(지수 아님) — 표기 분리 |

저장: data/raw/capture_public_{YYYYMMDD}.parquet. feature mart는 EXCLUDE_PREFIXES로 제외 — G1 점수·경보에
들어가지 않고 신선도 표에만 나온다(승인자 지시: 새 계열은 신선도 전용).
이용 조건: 원천 이용약관 페이지를 찾지 못함(2026-12-12 확인) — robots 허용·공개 RSS 제공만 근거로 사실값(숫자)만
저장한다. 약관 확인 전까지 재배포(화면·메일 노출)는 하지 않는다.
"""
from __future__ import annotations

import re
import sys
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from src.pipeline.asof import attach_asof  # noqa: E402
from src.pipeline.run_status import (keep_failed_from_same_day, prune_same_day_on_empty, record,
                                     report_sources)  # noqa: E402

OUTPUT_DIR = "data/raw"
FILE_PREFIX = "capture_public"
SOURCE_NAME = "public_capture"
BDI_FEED = "https://www.hellenicshippingnews.com/feed/?s=baltic+dry+index"
BDI_RE = re.compile(r"Baltic Dry Index\s+(?:climbs|rises|falls|eases|drops|gains|slips|jumps|edges\s+\w+)\s+to\s+"
                    r"([\d,]+)\s*,?\s+(up|down)\s+([\d,]+)\s+points?", re.I)
BDI_RANGE = (100, 20000)          # 역사적 범위(1985~ 최저 약 290·최고 약 11,800) 밖은 판독 오류로 봄
BDRY_SETTLE_MIN = 30              # 뉴욕 16:00 마감 후 30분이 지나야 그날 봉을 종가로 받음
LONDON, NEW_YORK = ZoneInfo("Europe/London"), ZoneInfo("America/New_York")
# 잉글랜드·웨일스 공휴일(gov.uk 공표) — Baltic Exchange는 이 날 BDI를 내지 않는다. 대체 공휴일 포함.
# 달력이 덮는 기간 밖 세션은 영업일을 확정할 수 없으므로 산술 검증을 '미검증'으로 둔다(12-13 4차 검토 8번).
UK_BANK_HOLIDAYS = np.array([
    "2025-01-01", "2025-04-18", "2025-04-21", "2025-05-05", "2025-05-26", "2025-08-25", "2025-12-25", "2025-12-26",
    "2026-01-01", "2026-04-03", "2026-04-06", "2026-05-04", "2026-05-25", "2026-08-31", "2026-12-25", "2026-12-28",
    "2027-01-01", "2027-03-26", "2027-03-29", "2027-05-03", "2027-05-31", "2027-08-30", "2027-12-27", "2027-12-28",
], dtype="datetime64[D]")
UK_CAL_RANGE = (date(2025, 1, 1), date(2027, 12, 31))
BDI_PUBLISH_LONDON = (12, 30)     # BDI는 런던 13:00 전후 확정 — 이보다 이른 게시 기사는 직전 세션 값으로 봄


def _bdi_session(rel_utc: datetime) -> date:
    """기사 게시 시각 → 그 값이 속한 BDI 세션(런던 영업일). 12-13 3차 검토 9번.

    런던 확정 시각 이전 게시·주말 게시는 직전 영업일 세션으로 돌린다(지연 게시·주말 기사의 날짜 오배정 방지).
    """
    lon = rel_utc.astimezone(LONDON)
    d = lon.date()
    if (lon.hour, lon.minute) < BDI_PUBLISH_LONDON:
        d = d.fromordinal(d.toordinal() - 1)
    return np.busday_offset(np.datetime64(d), 0, roll="backward", holidays=UK_BANK_HOLIDAYS).astype(object)


def parse_bdi_feed(body: bytes) -> pd.DataFrame:
    """RSS 원문 → (price_date, value, change, link, release_time). 제목이 값 형식이 아닌 기사는 건너뜀.

    price_date는 지수 발표지(런던) 날짜로 잡는다 — BDI는 런던 오후에 확정되고 기사는 그 뒤에 나온다.
    기사 한 건의 게시 시각이 깨져도 그 기사만 건너뛴다(피드 전체를 실패시키지 않음, 12-13 검토 10번).
    """
    rows, bad = [], 0
    for it in ElementTree.fromstring(body).iter("item"):
        m = BDI_RE.search(it.findtext("title") or "")
        pub = it.findtext("pubDate")
        if not m or not pub:
            continue
        try:
            dt = parsedate_to_datetime(pub)
            if dt.tzinfo is None:            # '-0000'·시간대 없음 = 모호한 게시 시각 → 세션을 정할 수 없어 건너뜀
                raise ValueError("시간대 모호")
            rel = dt.astimezone(timezone.utc)
            val = float(m.group(1).replace(",", ""))
            chg = float(m.group(3).replace(",", "")) * (1 if m.group(2).lower() == "up" else -1)
        except (TypeError, ValueError, IndexError):
            bad += 1
            continue
        session = _bdi_session(rel)
        rows.append({"price_date": pd.Timestamp(session), "value": val, "change": chg,
                     "link": it.findtext("link") or "", "release_time": pd.Timestamp(rel).tz_localize(None)})
    if bad:
        print(f"[경고] BDI 기사 {bad}건 게시 시각·값 판독 실패 — 그 기사만 건너뜀")
    # 같은 세션 후보는 모두 남긴다 — 고르기는 산술 검증 뒤(check_bdi_chain). 검증 전에 지우면 최신 후보가
    # 탈락할 때 앞선 정상 기사까지 잃는다(12-13 3차 검토 9번).
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.sort_values(["price_date", "release_time"]).reset_index(drop=True)


def check_bdi_chain(df: pd.DataFrame) -> pd.DataFrame:
    """산술 검증: 연속한 두 거래일에서 값(t) − 변동(t) = 값(t−1)이면 '일치'. 범위 밖 값은 제외한다.

    12-13 검토 10번: 비교 기준은 '직전에 받아들인 관측'이고, 그것이 바로 앞 거래일(영업일 1일 차)일 때만
    비교한다. 기사 누락·휴일로 간격이 있으면 '미검증'(값은 보존). 불일치 행은 제외하며, 제외된 값은 다음 행의
    비교 기준이 되지 않는다. 첫 행도 '미검증'.
    """
    if df.empty:
        return df.assign(chain_check=pd.Series(dtype=str))
    df = df[(df["value"] >= BDI_RANGE[0]) & (df["value"] <= BDI_RANGE[1])]
    sort_cols = ["price_date"] + (["release_time"] if "release_time" in df.columns else [])
    df = df.sort_values(sort_cols).reset_index(drop=True)
    out, bad, last = [], 0, None
    for d_ts, grp in df.groupby("price_date", sort=True):
        d = d_ts.date()
        # 두 끝점 모두 영업일이고 사이가 정확히 1영업일일 때만 비교(busday_count는 종료일 제외 — 금→토 같은 쌍 차단)
        hol = UK_BANK_HOLIDAYS
        in_cal = last is not None and all(UK_CAL_RANGE[0] <= x <= UK_CAL_RANGE[1] for x in (last[0], d))
        comparable = (in_cal and np.is_busday(last[0], holidays=hol) and np.is_busday(d, holidays=hol)
                      and np.busday_count(last[0], d, holidays=hol) == 1)
        chosen = None
        for r in grp.iloc[::-1].itertuples():        # 같은 세션은 최신 후보부터 검증, 통과한 첫 후보 채택
            verdict = ("일치" if abs(r.value - r.change - last[1]) < 0.5 else "불일치") if comparable else "미검증"
            if verdict == "불일치":
                bad += 1
                continue
            chosen = (r.Index, verdict)
            break
        if chosen is not None:
            out.append(chosen)
            last = (d, df.at[chosen[0], "value"])
    if bad:
        print(f"[경고] BDI 캡처 산술 불일치 {bad}건 제외(기사 오기·정정 가능성)")
    res = df.loc[[i for i, _ in out]].copy()
    res["chain_check"] = [v for _, v in out]
    return res.reset_index(drop=True)


def fetch_bdi_capture() -> pd.DataFrame:
    from src.pipeline.connectors.rss_transport import fetch_feeds
    res = fetch_feeds([BDI_FEED])[BDI_FEED]
    if res.status != "succeeded" or not res.body:
        raise RuntimeError(f"[오류] BDI RSS 수신 실패: {res.status} {res.detail[:120]}")
    df = check_bdi_chain(parse_bdi_feed(res.body))
    if df.empty:
        return df
    return df.assign(indicator_code="CAP_BDI_HSN", unit="index", release_time_estimated=False,
                     note=[f"BDI {v:,.0f} ({c:+,.0f}) · 산술 {k} · {l}" for v, c, k, l in
                           zip(df["value"], df["change"], df["chain_check"], df["link"])])


def _bdry_close_utc(d: pd.Timestamp) -> pd.Timestamp:
    """뉴욕 16:00 마감(서머타임 반영)을 UTC로. 조기 폐장은 반영하지 않으므로 공개 시각은 추정으로 표시한다."""
    local = datetime(d.year, d.month, d.day, 16, 0, tzinfo=NEW_YORK)
    return pd.Timestamp(local.astimezone(timezone.utc)).tz_localize(None)


def fetch_bdry(now: datetime | None = None) -> pd.DataFrame:
    import yfinance as yf
    h = yf.Ticker("BDRY").history(period="3mo", auto_adjust=False)
    if h.empty:
        return pd.DataFrame()
    d = pd.to_datetime(h.index).tz_localize(None).normalize()
    close = pd.Series([_bdry_close_utc(x) for x in d])
    now_utc = pd.Timestamp(now or datetime.now(timezone.utc)).tz_convert(None)
    final = (close + pd.Timedelta(minutes=BDRY_SETTLE_MIN)) <= now_utc     # 진행 중인 오늘 봉은 종가가 아님
    if (~final).any():
        print(f"[정보] BDRY 장중 봉 {int((~final).sum())}개 제외(마감 전)")
    return pd.DataFrame({"price_date": d[final.values], "value": h["Close"].round(4).values[final.values],
                         "release_time": close[final].values, "release_time_estimated": True,
                         "indicator_code": "CAP_BDRY_CLOSE", "unit": "USD/share",
                         "note": "BDRY 종가 — 건화물 운임 선물 ETF(지수 아닌 대리 지표)"})


@report_sources("public_capture")
def run() -> None:
    frames, failed_codes = [], set()
    for label, code, fn in (("BDI 공개 RSS 캡처", "CAP_BDI_HSN", fetch_bdi_capture),
                            ("BDRY ETF 종가(대리)", "CAP_BDRY_CLOSE", fetch_bdry)):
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
        print("[정보] 공개 캡처 0건 — 파일을 쓰지 않음")
        if len(failed_codes) < 2:            # 성공한 원천의 0건은 사실 — 그 원천의 묵은 행을 남기지 않음
            prune_same_day_on_empty(Path(OUTPUT_DIR) / f"{FILE_PREFIX}_{date.today():%Y%m%d}.parquet", failed_codes)
        return
    df = pd.concat(frames, ignore_index=True)
    df["source_name"] = SOURCE_NAME
    df["ingested_at"] = pd.Timestamp(datetime.now(timezone.utc)).tz_localize(None)
    rel, est = df.pop("release_time"), df.pop("release_time_estimated")
    df = attach_asof(df.drop(columns=["link", "change"], errors="ignore"), source=SOURCE_NAME,
                     release_series=rel)
    df["release_time_estimated"] = est.astype(bool).values   # BDRY 마감 시각은 달력 추정, BDI는 기사 게시 실측
    out = Path(OUTPUT_DIR) / f"{FILE_PREFIX}_{date.today():%Y%m%d}.parquet"
    df = keep_failed_from_same_day(df, out, failed_codes)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out, index=False)
    last = df[df["indicator_code"] == "CAP_BDI_HSN"].sort_values("price_date").tail(1)
    tail = f" · 최근 BDI {last['value'].iloc[0]:,.0f}({last['price_date'].iloc[0]:%Y-%m-%d})" if len(last) else ""
    print(f"[완료] {out} — {len(df)}행{tail} (신선도 전용·마트 제외)")


if __name__ == "__main__":
    run()
