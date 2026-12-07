"""
GDELT 2.0 원시 15분 파일 커넥터 — 프로토타입(일정 미등재, 2026-12-07 타당성 검토)

배경:
  GDELT DOC API(api.gdeltproject.org)가 서버 주소를 거부("5초에 1회로 제한… ngram으로 전환")해
  geointel_connector.fetch_gdelt_sbo_events()가 0/5 쿼리로 실패함. 원시 파일 피드
  (data.gdeltproject.org/gdeltv2/<YYYYMMDDHHMMSS>.<feed>.zip)는 서버에서 받을 수 있음.

처리:
  15분 슬롯 × 피드(events·mentions·gkg, 선택: 번역 피드)를 메모리로 받아 줄 단위 스트림 필터
  → 슬롯별 parquet(스테이징) → UTC 하루가 끝나면 일 단위로 합쳐 지표를 산출함.
  원시 zip은 디스크에 쓰지 않음(메모리에서 바로 필터 후 폐기).

원칙:
  - 비치명: 실패는 [경고] 로그 후 다음 슬롯으로 넘어감. 예외를 호출부로 올리지 않음.
  - 멱등: 슬롯×피드 단위 상태 파일(_state.json). 처리 완료 슬롯은 다시 받지 않음.
  - 디스크 가드: 여유 공간이 MIN_FREE_DISK_GB 미만이면 실행 중단.
  - as-of: 행 단위 산출물은 file_ts(파일 타임스탬프, UTC)를 보존. 일 지표는 price_date=UTC 일자,
    attach_asof의 'GDELT_' 규칙(lag_days=1)으로 available_at=익일 — 마감 후 정보 혼입 방지.

산출물(NEXUS_DATA_ROOT, 기본 data/):
  gdelt_raw/staging/<feed>/<ts>.parquet     슬롯별 필터 결과(일 합본 후 삭제)
  gdelt_raw/filtered/<feed>_<YYYYMMDD>.parquet  일 합본(행 단위, 마트 글로브 밖)
  gdelt_raw/_state.json                     슬롯·일 처리 상태
  raw/gdelt_raw_<YYYYMMDD>.parquet          일 지표(롱포맷, as-of 5필드)

실행 예:  python src/pipeline/connectors/gdelt_raw_connector.py 2026-12-06
"""

from __future__ import annotations

import html
import io
import json
import os
import re
import shutil
import sys
import time
import zipfile
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from src.pipeline.asof import attach_asof  # noqa: E402
from src.pipeline.http_limits import CircuitOpen, limited_get  # noqa: E402

BASE_URL = "https://data.gdeltproject.org/gdeltv2"
FEED_SUFFIX: dict[str, str] = {
    "events": "export.CSV.zip",
    "mentions": "mentions.CSV.zip",
    "gkg": "gkg.csv.zip",
    "events_tr": "translation.export.CSV.zip",
    "mentions_tr": "translation.mentions.CSV.zip",
    "gkg_tr": "translation.gkg.csv.zip",
}
DEFAULT_FEEDS: tuple[str, ...] = ("events", "gkg", "events_tr", "gkg_tr")
SLOT_MINUTES = 15
SLOTS_PER_DAY = 96
MIN_SLOTS_FOR_DAY = 92          # 96 중 GDELT가 가끔 빠뜨리는 슬롯 허용 — 미만이면 일 지표 보류
MISSING_AFTER_HOURS = 3         # 404가 이 시간 이상 지난 슬롯이면 '결측' 확정(재시도 중단)
PUBLISH_DELAY_MINUTES = 20      # 슬롯 시각 후 이만큼 지나야 받음(게시 지연 여유)
MIN_FREE_DISK_GB = 6.0
STATE_KEEP_DAYS = 3             # 상태 파일에 남길 슬롯 기록 일수
FILTERED_RETENTION_DAYS = 400   # 행 단위 일 합본 보존 일수(지표 파일은 영구)
ANALOG_CAP = 5                  # 구 DOC API maxrecords=5 — 호환 점수 상한
SOURCE_NAME = "GDELT_RAW"
DOC_UNIT, EVENT_UNIT, TONE_UNIT = "docs/day", "events/day", "tone(-100~100)"

DATA_ROOT = Path(os.environ.get("NEXUS_DATA_ROOT", "data"))

# GDELT 2.0 열 위치(코드북: Event 2.0 61열 · Mentions 16열 · GKG 2.1 27열)
EV_ID, EV_ROOT, EV_CODE, EV_QUAD, EV_GOLD = 0, 28, 26, 29, 30
EV_NMENT, EV_NSRC, EV_NART, EV_TONE = 31, 32, 33, 34
EV_GEO_NAME, EV_GEO_CC, EV_GEO_ADM1, EV_LAT, EV_LON = 52, 53, 54, 56, 57
EV_DATEADDED, EV_URL, EV_NCOLS = 59, 60, 61
MN_ID, MN_TIME, MN_SRC, MN_URL, MN_CONF, MN_TONE, MN_NCOLS = 0, 2, 4, 5, 11, 13, 16
GK_ID, GK_DATE, GK_SRC, GK_URL, GK_THEMES, GK_LOCS, GK_TONE, GK_EXTRAS, GK_NCOLS = (
    0, 1, 3, 4, 7, 9, 15, 26, 27)

# 관심 지역 — FIPS 국가코드 · ADM1 코드 · 지명 키워드(소문자)
REGIONS: dict[str, dict[str, Any]] = {
    "BLACK_SEA": {"cc": {"UP", "RS"}, "adm1": set(),
                  "names": ("black sea", "sea of azov", "kerch", "odesa", "odessa",
                            "novorossiysk")},
    "RED_SEA": {"cc": {"YM", "EG", "DJ", "ER", "SU"}, "adm1": set(),
                "names": ("red sea", "suez", "bab el mandeb", "bab-el-mandeb", "gulf of aden")},
    "GULF_HORMUZ": {"cc": {"IR"}, "adm1": set(),
                    "names": ("hormuz", "persian gulf", "gulf of oman")},
    "SOUTH_AMERICA": {"cc": {"AR", "BR", "PA"}, "adm1": set(),
                      "names": ("parana river", "rosario", "paranagua", "santos")},
    "SE_ASIA_PALM": {"cc": {"ID", "MY"}, "adm1": set(), "names": ("malacca",)},
    "PANAMA": {"cc": {"PM"}, "adm1": set(), "names": ("panama canal",)},   # FIPS PM=파나마(PA=파라과이)
    "US_GULF": {"cc": set(), "adm1": {"USLA", "USMS"},
                "names": ("mississippi river", "new orleans", "gulf of mexico", "gulf of america")},
}

# 위험 사건 CAMEO 루트: 14 시위 · 15 무력 시위 · 16 관계 축소(163 금수·제재) · 17 강압 · 18~20 폭력
RISK_EVENT_ROOTS = {"14", "15", "16", "17", "18", "19", "20"}
PROTEST_ROOTS = {"14"}
VIOLENCE_ROOTS = {"18", "19", "20"}

# GKG 테마 묶음 — 정확 일치 또는 접두사 일치(접두사는 '_'로 끝남).
# 이름은 GDELT LOOKUP-GKGTHEMES.TXT 실측 대조(2026-12-07) — GENERAL_STRIKE는 부재라 제외
THEME_GROUPS: dict[str, tuple[str, ...]] = {
    "AGRI_FOOD": ("AGRICULTURE", "FOOD_SECURITY", "WB_435_AGRICULTURE_AND_FOOD_SECURITY",
                  "WB_1967_AGRICULTURAL_RISK_AND_SECURITY", "WB_170_AGRICULTURAL_POLICIES",
                  "SHORTAGE", "WB_174_CROP_PRODUCTION", "NATURAL_DISASTER_DROUGHT",
                  "TAX_FOODSTAPLES_SOYBEAN", "TAX_FOODSTAPLES_SOYBEANS"),
    "TRADE_POLICY": ("SANCTIONS", "BAN", "WB_698_TRADE", "WB_772_TRADE_FACILITATION_AND_LOGISTICS",
                     "ECON_TAXATION", "ECON_FREETRADE", "ECON_TRADE_DISPUTE",
                     "WB_778_NON_TARIFF_MEASURES"),
    "MARITIME_PORTS": ("MARITIME", "MARITIME_INCIDENT", "WB_167_PORTS", "PIRACY", "BLOCKADE"),
    "LABOR_UNREST": ("STRIKE", "PROTEST"),
    "CONFLICT": ("ARMEDCONFLICT", "TERROR", "WB_2433_CONFLICT_AND_VIOLENCE"),
    "BIOFUEL": ("ENV_BIOFUEL", "WB_532_BIOFUELS_ENERGY"),
}
# 제목에 품목명이 없어도 대두 기사로 보는 테마
COMMODITY_THEMES = {"TAX_FOODSTAPLES_SOYBEAN", "TAX_FOODSTAPLES_SOYBEANS"}

# 대두 표기 — 단독 'soy'는 스페인어 '나는'(soy) 오탐이 많아 제외(2026-12-07 시험 실측)
SOY = r"soy ?beans?|soy ?oil|soymeal|soya\w*|soja\w*|kedelai"
# 제목·URL 키워드(영·서·포·인니) — 지역과 무관하게 보존하는 품목 기사
COMMODITY_RE = re.compile(
    rf"\b({SOY}|palm ?oil|sawit|vegetable oils?|edible oils?|cooking oil"
    r"|sunflower oil|minyak goreng|oilseeds?|biodiesel|biofuels?|renewable diesel)\b")
# 구 DOC API 5쿼리의 제목·URL 근사(모든 정규식이 일치해야 함)
QUERY_ANALOGS: dict[str, tuple[re.Pattern[str], ...]] = {
    "SBO_TRADE_EMBARGO": (re.compile(rf"\b({SOY})\b"),
                          re.compile(r"\b(trade|embargo\w*|tariff\w*|bans?|sanction\w*|exports?"
                                     r"|imports?|dut(y|ies)|arancel\w*|tax\w*)\b")),
    "ARG_EXPORT_TAX": (re.compile(r"\bargentin\w*\b"),
                       re.compile(r"\b(export tax\w*|retenciones|derechos de exportaci\w*|tax\w*"
                                  r"|impuest\w*|dut(y|ies))\b"),
                       re.compile(rf"\b({SOY}|grain\w*|granos|oilseeds?|cereales)\b")),
    "INDIA_PALM_DUTY": (re.compile(r"\bindia\w*\b"),
                        re.compile(r"\b(palm ?oil|edible oils?|vegetable oils?|soy ?oil|soyoil)\b"),
                        re.compile(r"\b(dut(y|ies)|tariff\w*|imports?|cess)\b")),
    "BIODIESEL_POLICY": (re.compile(r"\b(biodiesel|renewable diesel|biofuels?|b40|b50|rfs|rvo"
                                    r"|45z)\b"),
                         re.compile(r"\b(mandate\w*|polic\w*|blend\w*|quota\w*|credits?|rules?"
                                    r"|epa|subsid\w*)\b")),
    "PORT_STRIKE_GRAIN": (re.compile(r"\b(ports?|docks?|dockers|stevedor\w*|longshore\w*|terminals?"
                                     r"|puerto\w*|porto\w*|pelabuhan)\b"),
                          # 'blockade'는 해상 봉쇄 기사를 끌어와(시험 실측) 제외 — 원 쿼리는 파업
                          re.compile(r"\b(strikes?|walkouts?|lockouts?|huelga\w*|greve\w*"
                                     r"|paro|mogok)\b")),
}
TITLE_RE = re.compile(r"<PAGE_TITLE>(.*?)</PAGE_TITLE>", re.S)
TEXT_SPLIT_RE = re.compile(r"[-_/.+%=?&]")


# ── 경로·상태 ───────────────────────────────────────────────────────────────
def _paths(root: Path | None = None) -> dict[str, Path]:
    base = Path(root) if root is not None else DATA_ROOT
    work = base / "gdelt_raw"
    return {"root": base, "raw": base / "raw", "work": work, "staging": work / "staging",
            "filtered": work / "filtered", "state": work / "_state.json"}


def _load_state(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"slots": {}, "days": {}}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"[경고] GDELT 상태 파일 판독 실패 — 새로 시작: {type(e).__name__}")
        return {"slots": {}, "days": {}}


def _save_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=1)
    tmp.replace(path)


def free_disk_gb(path: Path) -> float:
    """경로가 속한 파일시스템의 여유 공간(GB)."""
    probe = path
    while not probe.exists():
        probe = probe.parent
    return shutil.disk_usage(probe).free / 1e9


def slot_timestamps(day: date) -> list[str]:
    """UTC 하루의 15분 슬롯 타임스탬프 96개(00:00:00 ~ 23:45:00)."""
    start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    return [(start + timedelta(minutes=SLOT_MINUTES * i)).strftime("%Y%m%d%H%M%S")
            for i in range(SLOTS_PER_DAY)]


def _ts_to_dt(ts: str) -> datetime:
    return datetime.strptime(ts, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)


def download(url: str) -> bytes | None:
    """원시 zip 다운로드 — 404면 None, 그 외 실패는 RuntimeError(호출부가 비치명 처리)."""
    r = limited_get(url, label="GDELT 원시", follow_redirects=True)
    if r.status_code == 404:
        return None
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}")
    return r.content


# ── 파싱·필터 ───────────────────────────────────────────────────────────────
def iter_zip_rows(content: bytes) -> Iterator[list[str]]:
    """zip 첫 멤버를 줄 단위로 풀어 탭 분리 — 전체를 메모리에 풀지 않음."""
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        name = zf.namelist()[0]
        with zf.open(name) as fh:
            for line in io.TextIOWrapper(fh, encoding="utf-8", errors="replace"):
                line = line.rstrip("\r\n")
                if line:
                    yield line.split("\t")


def _to_float(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def match_event_regions(cc: str, adm1: str, name: str) -> list[str]:
    lname = name.lower()
    return [reg for reg, spec in REGIONS.items()
            if cc in spec["cc"] or adm1 in spec["adm1"] or any(k in lname for k in spec["names"])]


def match_gkg_regions(locations: str) -> list[str]:
    """V1LOCATIONS(type#name#cc#adm1#lat#lon#fid;…) → 일치 지역 목록."""
    found: set[str] = set()
    for loc in locations.split(";"):
        parts = loc.split("#")
        if len(parts) < 4:
            continue
        found.update(match_event_regions(parts[2], parts[3], parts[1]))
    return sorted(found)


def match_theme_groups(themes: set[str]) -> list[str]:
    groups = []
    for group, keys in THEME_GROUPS.items():
        exact = {k for k in keys if not k.endswith("_")}
        prefixes = tuple(k for k in keys if k.endswith("_"))
        if themes & exact or (prefixes and any(t.startswith(prefixes) for t in themes)):
            groups.append(group)
    return groups


def _text_for_keywords(title: str, url: str) -> str:
    return TEXT_SPLIT_RE.sub(" ", f"{title} {url}".lower())


def filter_events(rows: Iterator[list[str]], file_ts: str, feed: str) -> tuple[int, list[dict]]:
    n_in, kept = 0, []
    for p in rows:
        n_in += 1
        if len(p) < EV_NCOLS or p[EV_ROOT] not in RISK_EVENT_ROOTS:
            continue
        regions = match_event_regions(p[EV_GEO_CC], p[EV_GEO_ADM1], p[EV_GEO_NAME])
        if not regions:
            continue
        kept.append({
            "file_ts": file_ts, "feed": feed, "global_event_id": p[EV_ID],
            "date_added": p[EV_DATEADDED], "event_code": p[EV_CODE], "event_root": p[EV_ROOT],
            "quad_class": p[EV_QUAD], "goldstein": _to_float(p[EV_GOLD]),
            "num_mentions": _to_float(p[EV_NMENT]), "num_sources": _to_float(p[EV_NSRC]),
            "num_articles": _to_float(p[EV_NART]), "avg_tone": _to_float(p[EV_TONE]),
            "geo_name": p[EV_GEO_NAME], "geo_cc": p[EV_GEO_CC], "geo_adm1": p[EV_GEO_ADM1],
            "lat": _to_float(p[EV_LAT]), "lon": _to_float(p[EV_LON]),
            "regions": ";".join(regions), "source_url": p[EV_URL],
        })
    return n_in, kept


def filter_mentions(rows: Iterator[list[str]], file_ts: str, feed: str,
                    event_ids: set[str]) -> tuple[int, list[dict]]:
    n_in, kept = 0, []
    for p in rows:
        n_in += 1
        if len(p) < MN_NCOLS or p[MN_ID] not in event_ids:
            continue
        kept.append({
            "file_ts": file_ts, "feed": feed, "global_event_id": p[MN_ID],
            "mention_time": p[MN_TIME], "source": p[MN_SRC], "url": p[MN_URL],
            "confidence": _to_float(p[MN_CONF]), "doc_tone": _to_float(p[MN_TONE]),
        })
    return n_in, kept


def filter_gkg(rows: Iterator[list[str]], file_ts: str, feed: str) -> tuple[int, list[dict]]:
    """보존 조건: (테마 묶음 ∧ 관심 지역) ∨ 제목·URL 품목 키워드."""
    n_in, kept = 0, []
    for p in rows:
        n_in += 1
        if len(p) < GK_NCOLS:
            continue
        themes = {t for t in p[GK_THEMES].split(";") if t}
        groups = match_theme_groups(themes)
        regions = match_gkg_regions(p[GK_LOCS]) if groups else []
        m = TITLE_RE.search(p[GK_EXTRAS])
        title = html.unescape(m.group(1)).strip() if m else ""
        text = _text_for_keywords(title, p[GK_URL])
        commodity = bool(COMMODITY_RE.search(text)) or bool(themes & COMMODITY_THEMES)
        if not (commodity or (groups and regions)):
            continue
        if commodity and not regions:
            regions = match_gkg_regions(p[GK_LOCS])
        analogs = [n for n, pats in QUERY_ANALOGS.items() if all(r.search(text) for r in pats)]
        tone = _to_float(p[GK_TONE].split(",")[0]) if p[GK_TONE] else None
        kept.append({
            "file_ts": file_ts, "feed": feed, "gkg_id": p[GK_ID], "date": p[GK_DATE],
            "source": p[GK_SRC], "url": p[GK_URL], "title": title[:300], "tone": tone,
            "theme_groups": ";".join(groups), "regions": ";".join(regions),
            "commodity": commodity, "analogs": ";".join(analogs),
        })
    return n_in, kept


# ── 슬롯 처리 ───────────────────────────────────────────────────────────────
def _known_event_ids(paths: dict[str, Path], days: set[str]) -> set[str]:
    """mentions 필터용 — 스테이징·합본에 있는 대상 사건 ID."""
    ids: set[str] = set()
    for feed in ("events", "events_tr"):
        files = [paths["filtered"] / f"{feed}_{d}.parquet" for d in days]
        files += [f for f in (paths["staging"] / feed).glob("*.parquet") if f.stem[:8] in days]
        for f in files:
            if f.is_file():
                ids.update(pd.read_parquet(f, columns=["global_event_id"])["global_event_id"])
    return ids


def process_slot(ts: str, feed: str, paths: dict[str, Path], state: dict[str, Any],
                 event_ids: set[str], now: datetime) -> dict[str, Any]:
    """슬롯×피드 1건 — 결과 기록을 state에 남기고 측정치 반환(비치명)."""
    url = f"{BASE_URL}/{ts}.{FEED_SUFFIX[feed]}"
    rec: dict[str, Any] = {"status": "error", "bytes": 0, "rows_in": 0, "rows": 0}
    try:
        content = download(url)
    except CircuitOpen as e:
        print(e)
        return rec
    except (RuntimeError, OSError) as e:      # httpx.RequestError는 OSError가 아니므로 아래에서
        print(f"[경고] GDELT {feed} {ts} 다운로드 실패: {e}")
        return rec
    except Exception as e:                    # noqa: BLE001 — 전송 오류 전반 비치명
        print(f"[경고] GDELT {feed} {ts} 다운로드 실패: {type(e).__name__}")
        return rec
    if content is None:
        if now - _ts_to_dt(ts) >= timedelta(hours=MISSING_AFTER_HOURS):
            rec["status"] = "missing"
            state["slots"].setdefault(ts, {})[feed] = rec
            print(f"[경고] GDELT {feed} {ts} 원천 결측(404) — 결측 확정")
        else:
            rec["status"] = "pending"
        return rec
    rec["bytes"] = len(content)
    kind = feed.split("_")[0]
    try:
        rows = iter_zip_rows(content)
        if kind == "events":
            n_in, kept = filter_events(rows, ts, feed)
            event_ids.update(r["global_event_id"] for r in kept)
        elif kind == "mentions":
            n_in, kept = filter_mentions(rows, ts, feed, event_ids)
        else:
            n_in, kept = filter_gkg(rows, ts, feed)
    except (zipfile.BadZipFile, OSError, UnicodeError, IndexError) as e:
        print(f"[경고] GDELT {feed} {ts} 파싱 실패: {type(e).__name__}")
        return rec
    del content
    if kept:
        out = paths["staging"] / feed / f"{ts}.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(kept).to_parquet(out, index=False)
    rec.update(status="ok", rows_in=n_in, rows=len(kept))
    state["slots"].setdefault(ts, {})[feed] = rec
    return rec


# ── 일 합본·지표 ────────────────────────────────────────────────────────────
def _row(code: str, value: float, unit: str, note: str) -> dict[str, Any]:
    return {"source_name": SOURCE_NAME, "indicator_code": code, "value": float(value),
            "unit": unit, "note": note}


def _dedupe_docs(gkg: pd.DataFrame) -> pd.DataFrame:
    """재배포 기사(같은 제목·다른 URL) 중복 제거 — 제목이 없으면 URL 기준(시험일 중복 18% 실측)."""
    key = gkg["title"].fillna("").str.lower().str.strip()
    key = key.where(key != "", gkg["url"])
    return gkg.assign(_key=key).drop_duplicates("_key").drop(columns="_key")


def _has(series: pd.Series, token: str) -> pd.Series:
    return series.fillna("").str.split(";").apply(lambda xs: token in xs)


def build_indicators(gkg: pd.DataFrame, events: pd.DataFrame, coverage: str) -> list[dict]:
    """일 지표 — 건수 0은 실제 0(커버리지 충족 시), 건수 0인 날의 톤은 발행하지 않음."""
    rows: list[dict] = []

    def add(code: str, value: float, unit: str, what: str) -> None:
        rows.append(_row(code, value, unit, f"{what} — {coverage}"))

    def add_tone(code: str, frame: pd.DataFrame, column: str, what: str) -> None:
        if len(frame):
            add(code, round(frame[column].mean(), 3), TONE_UNIT, what)

    if not gkg.empty:
        g = _dedupe_docs(gkg)
        for reg in REGIONS:
            sub = g[_has(g["regions"], reg)]
            add(f"GDELT_GKG_{reg}_COUNT", len(sub), DOC_UNIT, "GKG 지역 문서 수")
            add_tone(f"GDELT_GKG_{reg}_TONE", sub, "tone", "GKG 지역 평균 톤")
            for grp in THEME_GROUPS:
                n = int(_has(sub["theme_groups"], grp).sum())
                add(f"GDELT_GKG_{reg}_{grp}_COUNT", n, DOC_UNIT, "GKG 지역×테마 문서 수")
        com = g[g["commodity"]]
        add("GDELT_GKG_COMMODITY_COUNT", len(com), DOC_UNIT, "품목 키워드·테마 문서 수")
        add_tone("GDELT_GKG_COMMODITY_TONE", com, "tone", "품목 문서 평균 톤")
        score = 0
        for name in QUERY_ANALOGS:
            sub = g[_has(g["analogs"], name)]
            score += min(ANALOG_CAP, len(sub))
            add(f"GDELT_Q_{name}_COUNT", len(sub), DOC_UNIT, "구 DOC 쿼리 근사(제목·URL)")
            add_tone(f"GDELT_Q_{name}_TONE", sub, "tone", "구 DOC 쿼리 근사 톤")
        add("GDELT_QUERY_ANALOG_SCORE", score, "0~25 (5근사×최대5건)",
            "GDELT_EVENT_SCORE 호환 근사(제목·URL 기준 — 전문 검색 아님)")
    if not events.empty:
        e = events.drop_duplicates("global_event_id")
        for reg in REGIONS:
            sub = e[_has(e["regions"], reg)]
            roots = sub["event_root"]
            add(f"GDELT_EVT_{reg}_COUNT", len(sub), EVENT_UNIT, "위험 사건(CAMEO 14~20)")
            add(f"GDELT_EVT_{reg}_PROTEST_COUNT", int(roots.isin(PROTEST_ROOTS).sum()),
                EVENT_UNIT, "시위(CAMEO 14)")
            add(f"GDELT_EVT_{reg}_VIOLENCE_COUNT", int(roots.isin(VIOLENCE_ROOTS).sum()),
                EVENT_UNIT, "폭력(CAMEO 18~20)")
            if len(sub):
                add(f"GDELT_EVT_{reg}_ARTICLES", float(sub["num_articles"].sum()),
                    "articles/day", "위험 사건 기사 수")
            add_tone(f"GDELT_EVT_{reg}_TONE", sub, "avg_tone", "위험 사건 평균 톤")
            if len(sub):
                add(f"GDELT_EVT_{reg}_GOLDSTEIN", round(sub["goldstein"].mean(), 3),
                    "goldstein(-10~10)", "위험 사건 평균 골드스타인")
    return rows


def compact_day(day: str, feeds: tuple[str, ...], paths: dict[str, Path],
                state: dict[str, Any], now: datetime) -> Path | None:
    """하루의 모든 슬롯이 확정되면 합본·지표 산출 후 스테이징 삭제. 미확정이면 None."""
    slots = slot_timestamps(datetime.strptime(day, "%Y%m%d").date())
    ok_counts = {}
    for feed in feeds:
        recs = [state["slots"].get(ts, {}).get(feed, {}).get("status") for ts in slots]
        if any(s not in ("ok", "missing") for s in recs):
            return None
        ok_counts[feed] = sum(s == "ok" for s in recs)
    coverage = " · ".join(f"{f} {n}/{SLOTS_PER_DAY}" for f, n in ok_counts.items())
    frames: dict[str, pd.DataFrame] = {}
    paths["filtered"].mkdir(parents=True, exist_ok=True)
    for feed in feeds:
        files = sorted((paths["staging"] / feed).glob(f"{day}*.parquet"))
        df = (pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
              if files else pd.DataFrame())
        if not df.empty:
            df.to_parquet(paths["filtered"] / f"{feed}_{day}.parquet", index=False)
        frames[feed] = df
        for f in files:
            f.unlink()
    if min(ok_counts.values()) < MIN_SLOTS_FOR_DAY:
        print(f"[경고] GDELT {day} 슬롯 부족({coverage}) — 일 지표 보류")
        state["days"][day] = "incomplete"
        return None
    gkg = pd.concat([frames.get(f, pd.DataFrame()) for f in ("gkg", "gkg_tr")], ignore_index=True)
    events = pd.concat([frames.get(f, pd.DataFrame()) for f in ("events", "events_tr")],
                       ignore_index=True)
    rows = build_indicators(gkg, events, coverage)
    if not rows:
        print(f"[경고] GDELT {day} 지표 없음 — 발행 보류")
        state["days"][day] = "empty"
        return None
    out_df = pd.DataFrame(rows)
    out_df["price_date"] = pd.Timestamp(datetime.strptime(day, "%Y%m%d"))
    out_df["ingested_at"] = pd.Timestamp(now)
    out_df["last_file_ts"] = slots[-1]
    out_df = attach_asof(out_df, source=SOURCE_NAME)
    paths["raw"].mkdir(parents=True, exist_ok=True)
    out = paths["raw"] / f"gdelt_raw_{day}.parquet"
    out_df.to_parquet(out, index=False)
    state["days"][day] = "published"
    print(f"[완료] GDELT 원시 {day} 지표 {len(out_df)}행 → {out} ({coverage})")
    return out


def _prune(paths: dict[str, Path], state: dict[str, Any], today: date) -> None:
    keep_from = (today - timedelta(days=STATE_KEEP_DAYS)).strftime("%Y%m%d")
    state["slots"] = {ts: v for ts, v in state["slots"].items() if ts[:8] >= keep_from
                      or state["days"].get(ts[:8]) is None}
    cutoff = (today - timedelta(days=FILTERED_RETENTION_DAYS)).strftime("%Y%m%d")
    for f in paths["filtered"].glob("*.parquet") if paths["filtered"].is_dir() else []:
        if f.stem.rsplit("_", 1)[-1] < cutoff:
            f.unlink()


def run(days: list[date] | None = None, feeds: tuple[str, ...] = DEFAULT_FEEDS,
        root: Path | None = None, now: datetime | None = None) -> dict[str, Any]:
    """대상 UTC 일자의 미처리 슬롯을 받아 필터·합본. 기본 대상 = 어제·오늘. 측정치 dict 반환."""
    now = now or datetime.now(timezone.utc)
    days = days or [(now - timedelta(days=1)).date(), now.date()]
    paths = _paths(root)
    paths["work"].mkdir(parents=True, exist_ok=True)
    state = _load_state(paths["state"])
    stats: dict[str, Any] = {f: {"bytes": 0, "files_ok": 0, "files_missing": 0, "files_error": 0,
                                 "rows_in": 0, "rows": 0, "seconds": 0.0} for f in feeds}
    stats["aborted"] = ""
    day_keys = {d.strftime("%Y%m%d") for d in days}
    wants_mentions = any(f.startswith("mentions") for f in feeds)
    event_ids = _known_event_ids(paths, day_keys) if wants_mentions else set()
    # 사건 피드를 언급 피드보다 먼저 — mentions 필터가 같은 슬롯의 사건 ID를 써야 함
    order = sorted(feeds, key=lambda f: f.startswith("mentions"))
    ready_before = now - timedelta(minutes=PUBLISH_DELAY_MINUTES)
    for d in days:
        for ts in slot_timestamps(d):
            if _ts_to_dt(ts) > ready_before:
                break
            for feed in order:
                if state["slots"].get(ts, {}).get(feed, {}).get("status") in ("ok", "missing"):
                    continue
                if free_disk_gb(paths["work"]) < MIN_FREE_DISK_GB:
                    stats["aborted"] = f"디스크 여유 {MIN_FREE_DISK_GB}GB 미만"
                    print(f"[오류] GDELT 수집 중단 — {stats['aborted']}")
                    _save_state(paths["state"], state)
                    return stats
                t0 = time.perf_counter()
                rec = process_slot(ts, feed, paths, state, event_ids, now)
                s = stats[feed]
                s["seconds"] = round(s["seconds"] + time.perf_counter() - t0, 2)
                s["bytes"] += rec["bytes"]
                s["rows_in"] += rec["rows_in"]
                s["rows"] += rec["rows"]
                key = {"ok": "files_ok", "missing": "files_missing"}.get(rec["status"],
                                                                         "files_error")
                if rec["status"] != "pending":
                    s[key] += 1
            _save_state(paths["state"], state)
        if d.strftime("%Y%m%d") not in state["days"]:        # 확정(발행·보류)된 날은 재합본 안 함
            compact_day(d.strftime("%Y%m%d"), feeds, paths, state, now)
    _prune(paths, state, now.date())
    _save_state(paths["state"], state)
    return stats


def _feeds_from_env() -> tuple[str, ...]:
    """GDELT_RAW_FEEDS=events,gkg 형식 — 미지정·오기 시 기본 피드."""
    raw = os.environ.get("GDELT_RAW_FEEDS", "").strip()
    feeds = tuple(f.strip() for f in raw.split(",") if f.strip() in FEED_SUFFIX)
    if raw and not feeds:
        print(f"[경고] GDELT_RAW_FEEDS 값 인식 불가 — 기본 피드 사용: {DEFAULT_FEEDS}")
    return feeds or DEFAULT_FEEDS


if __name__ == "__main__":
    targets = [date.fromisoformat(a) for a in sys.argv[1:]] or None
    result = run(targets, feeds=_feeds_from_env())
    print(f"[정보] GDELT 원시 수집 요약: {json.dumps(result, ensure_ascii=False)}")
