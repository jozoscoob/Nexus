#!/usr/bin/env python3
"""USDA FAS GAIN 보고서 자동 수집 — Biofuels · Oilseeds and Products (승인자 승인 2026-12-07, 방식 a).

경로(비밀 값 미보관):
  ① 공개 웹앱(gain.fas.usda.gov)의 번들(main-es2018.js)에서 익명 사용자 토큰 요청 형식을 실행 시점에 읽어
     newgainapi 토큰을 받는다 — 값은 메모리에서만 쓰고 출력·파일·로그에 남기지 않는다.
  ② 검색: POST newgainapi/api/Search/GetSearchResults (토큰 필요, 분류 ID·발행일 범위).
  ③ 다운로드: GET newgainapi/api/Report/DownloadReportByFileName?fileName=… (공개 — 토큰 불필요).

저장: data/raw/USDA/FAS/GAIN/{Biofuels|Oilseeds}/YYYY/MM/YY.MM_Country_Title.pdf (YY.MM = 발행 연월)
중복 차단(D-038): GAIN 폴더 전체 PDF의 SHA-256 + 정규화 파일명 + 이미 받은 reportId. 중복은 저장하지 않는다.
상태: data/raw/USDA/FAS/GAIN/.fetch_state/ (gitignore) — 해시 캐시·수집 목록·후처리 대기 목록.
기준 해시 목록: data/raw/USDA/FAS/GAIN/gain_pdf_manifest.csv (커밋) — 서버는 sparse checkout으로 기존 PDF가
  디스크에 없으므로, PC 코퍼스 전체의 SHA-256·이름을 이 목록으로 대조한다(`--write-manifest`로 PC에서 갱신).
비치명: 네트워크·API 오류는 [경고]만 남기고 종료 코드 0 — 다음 실행이 같은 기간을 다시 본다(멱등).

사용:
  python scripts/fetch_gain_reports.py                       # 직전 실행일 -14일부터 오늘까지
  python scripts/fetch_gain_reports.py --since 2026-07-01    # 백필
  python scripts/fetch_gain_reports.py --dry-run             # 저장 없이 목록만
  python scripts/fetch_gain_reports.py --write-manifest      # 디스크 PDF 기준 해시 목록 갱신(PC)
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

try:
    import httpx
except ImportError:            # 해시 목록 갱신(--write-manifest)은 httpx 없이도 동작
    httpx = None  # type: ignore[assignment]

ROOT = Path(__file__).resolve().parents[1]
GAIN_DIR = ROOT / "data" / "raw" / "USDA" / "FAS" / "GAIN"
STATE_DIR = Path(os.environ.get("GAIN_STATE_DIR", str(GAIN_DIR / ".fetch_state")))
STATE_PATH = STATE_DIR / "state.json"
CATALOG_PATH = STATE_DIR / "catalog.csv"
MANIFEST_PATH = GAIN_DIR / "gain_pdf_manifest.csv"
GAIN_REL = "data/raw/USDA/FAS/GAIN"
MAX_REL_PATH = 190   # 저장소 기준 상대 경로 상한(PC 저장소 루트 약 55자 + 190 < Windows 260자)

SITE_BUNDLE = "https://gain.fas.usda.gov/main-es2018.js"
API_BASE = "https://apps.fas.usda.gov/newgainapi"
DOWNLOAD_URL = API_BASE + "/api/Report/DownloadReportByFileName?fileName={name}"
# GAIN 분류 ID → 저장 폴더 (Lookup/GetReportCategories 실측 2026-12-07)
CATEGORIES: dict[str, int] = {"Oilseeds": 29, "Biofuels": 34}
CATEGORY_LABELS: dict[str, str] = {"Oilseeds and Products": "Oilseeds", "Biofuels": "Biofuels"}

# 참고 카테고리(승인자 승인 2026-12-09) — Commodities/{폴더}/YYYY/MM/ 에 저장. 우선순위 순서(앞이 우선).
#   규칙: all = 전량 · countries = 한국·중국·주요 대두유 수입국만 · keyword = 제목이 대두유·무역조치 키워드일 때만.
#   한 보고서는 한 곳에만 둔다 — Oilseeds/Biofuels 분류가 붙은 보고서는 핵심 폴더 소관이라 여기서 받지 않는다.
#   선정 근거: docs/operations/gain_commodities_2026_12_09.md (2026-07-01~12-09 발행분 실측 스캔)
COMMODITY_CATEGORIES: list[tuple[str, str, int, str]] = [
    # (GAIN 분류명, 저장 폴더, 분류 ID, 선별 규칙)
    ("Trade Policy Monitoring", "Trade Policy Monitoring", 38, "all"),
    ("Country/Regional FTA's", "Country and Regional FTAs", 36, "all"),
    ("Grain and Feed", "Grain and Feed", 27, "countries"),
    ("Agricultural Situation", "Agricultural Situation", 46, "countries"),
    ("Agriculture in the News", "Agriculture in the News", 45, "keyword"),
    ("Policy and Program Announcements", "Policy and Program Announcements", 44, "keyword"),
    ("Trade Policy Incident Report", "Trade Policy Incident Report", 37, "keyword"),
    ("WTO Notifications", "WTO Notifications", 39, "keyword"),
]
# 주요 대두유 수입국: PSD 'Oil, Soybean' 수입량 2024/25~2026/27 평균 상위 10(Others 제외, 2026-12-09 실측)
IMPORTER_COUNTRIES: frozenset[str] = frozenset({
    "South Korea", "China", "India", "Bangladesh", "EU", "Morocco", "Peru", "Canada", "Algeria", "Colombia",
})
# keyword 규칙: 대두유·경쟁 유지·바이오연료·무역조치(관세·할당·세이프가드) 제목만
COMMODITY_KEYWORDS = re.compile(
    r"soy|vegetable oil|edible oil|oilseed|palm|rapeseed|canola|sunflower|biodiesel|biofuel|renewable diesel|"
    r"tariff|quota|\btrq\b|duty|duties|safeguard|retaliat|section 301|export ban|import ban|crush",
    re.I)
COMMODITY_ROOT = "Commodities"

HTTP_TIMEOUT_S = 90
MAX_RETRIES = 3
DEFAULT_BUDGET_S = 1200
OVERLAP_DAYS = 14
DEFAULT_SINCE = "2026-07-01"
MIN_PDF_BYTES = 1024
USER_AGENT = "Mozilla/5.0 (compatible; research-pipeline)"

# GAIN 국가명 → 기존 코퍼스 표기 (파일명 규칙 A-046/A-057과 일치시킴)
COUNTRY_ALIASES: dict[str, str] = {
    "European Union": "EU", "United Kingdom": "UK", "United States": "US",
    "Korea, Republic of": "South Korea", "Korea - Republic of": "South Korea",
    "China - Peoples Republic of": "China", "China, Peoples Republic of": "China",
    "China - People's Republic of": "China", "Turkey": "Turkiye", "Russian Federation": "Russia", "Taiwan, Province of China": "Taiwan",
    "Viet Nam": "Vietnam",
}
# 제목 앞에 붙는 국가 약칭(기존 코퍼스는 제거해 저장 — 예: 'ROK Increases ...' → 'Increases ...')
TITLE_PREFIXES: dict[str, tuple[str, ...]] = {
    "South Korea": ("ROK", "Korea"), "EU": ("EU",), "UK": ("UK",), "US": ("US", "U.S."),
    "China": ("PRC", "China"),
}
_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class Budget:
    """실행 시간 상한 — 넘으면 남은 다운로드를 다음 실행으로 미룬다."""

    def __init__(self, seconds: float) -> None:
        self.deadline = time.monotonic() + seconds

    def left(self) -> float:
        return self.deadline - time.monotonic()


def _request(client: httpx.Client, method: str, url: str, **kw: Any) -> httpx.Response:
    """지수 백오프 재시도(2→4→8초). 마지막 실패는 예외로 올린다."""
    delay = 2.0
    for attempt in range(MAX_RETRIES):
        try:
            r = client.request(method, url, **kw)
            if r.status_code >= 500:
                raise httpx.HTTPStatusError(f"{r.status_code}", request=r.request, response=r)
            return r
        except (httpx.HTTPStatusError, httpx.TransportError) as e:
            if attempt == MAX_RETRIES - 1:
                raise RuntimeError(f"[오류] GAIN 요청 실패({type(e).__name__}): {url.split('?')[0]}") from e
            time.sleep(delay)
            delay *= 2
    raise RuntimeError("[오류] 도달 불가")


def get_token(client: httpx.Client) -> str:
    """공개 번들에서 익명 토큰 요청 형식을 읽어 토큰을 받는다. 값은 반환만 하고 출력하지 않는다."""
    js = _request(client, "GET", SITE_BUNDLE).text
    tmpl = re.search(r"post\(tokenEndPoint,\s*`(client_id=[^`]+)`", js)
    fixed = re.search(r"function getFixedToken\(\)\s*\{[^}]*?return\s*'([^']+)'", js)
    if not tmpl or not fixed:
        raise RuntimeError("[오류] GAIN 번들에서 익명 토큰 요청 형식을 찾지 못함 — 웹앱 구조 변경 가능성")
    body = tmpl.group(1).replace("${tempToken}", fixed.group(1))
    r = _request(client, "POST", API_BASE + "/token", content=body,
                 headers={"content-type": "text/plain;charset=UTF-8"})
    if r.status_code != 200 or "access_token" not in r.text:
        raise RuntimeError(f"[오류] GAIN 익명 토큰 발급 실패(HTTP {r.status_code})")
    return r.json()["access_token"]


def search(client: httpx.Client, token: str, cat_id: int, since: date, until: date) -> list[dict]:
    """분류 1개 · 기간 검색. 응답 상한을 피하려고 월 단위로 나눠 조회한다."""
    out: list[dict] = []
    start = since
    headers = {"Authorization": f"Bearer {token}", "content-type": "application/json"}
    while start <= until:
        nxt = (start.replace(day=1) + timedelta(days=32)).replace(day=1)
        end = min(until, nxt - timedelta(days=1))
        body = {"categoryIds": [cat_id], "countryIds": [], "postIds": [], "postNames": [],
                "fromDate": f"{start}T00:00:00", "toDate": f"{end}T23:59:59"}
        r = _request(client, "POST", API_BASE + "/api/Search/GetSearchResults", json=body, headers=headers)
        if r.status_code != 200:
            raise RuntimeError(f"[오류] GAIN 검색 실패(HTTP {r.status_code}, 분류 {cat_id}, {start}~{end})")
        page = r.json() or []
        if not isinstance(page, list):
            raise ValueError(f"[오류] GAIN 검색 응답 형식 불일치(목록 아님: {type(page).__name__})")
        out += page
        start = nxt
    return out


def core_label(report: dict) -> str | None:
    """보고서 분류 목록에서 Biofuels/Oilseeds 중 먼저 나오는 쪽(없으면 None)."""
    for part in str(report.get("reportCategory") or "").split(";"):
        label = CATEGORY_LABELS.get(part.strip())
        if label:
            return label
    return None


def folder_for(report: dict, searched: str) -> str:
    """핵심 분류가 붙어 있으면 그 폴더 — 없으면 검색한 분류(참고 카테고리는 Commodities/…)."""
    return core_label(report) or searched


def commodity_accepts(rule: str, report: dict) -> bool:
    """참고 카테고리 선별 규칙 적용."""
    if rule == "all":
        return True
    if rule == "countries":
        return clean_country(str(report.get("countryName") or "")) in IMPORTER_COUNTRIES
    if rule == "keyword":
        return bool(COMMODITY_KEYWORDS.search(str(report.get("reportName") or "")))
    return False


def clean_country(name: str) -> str:
    name = (name or "Unknown").strip()
    return _ILLEGAL.sub("", COUNTRY_ALIASES.get(name, name)).strip() or "Unknown"


def clean_title(title: str, country: str, raw_country: str) -> str:
    """제목 정리 — 앞에 붙은 국가명 제거(기존 코퍼스 관행), Windows 금지 문자 치환, 길이 제한."""
    t = re.sub(r"\s+", " ", (title or "Report")).strip()
    for c in {country, raw_country, *TITLE_PREFIXES.get(country, ())}:
        if c and t.lower().startswith(c.lower() + " ") and len(t) > len(c) + 8:
            t = t[len(c):].strip()
    t = t.replace(":", " -")
    t = _ILLEGAL.sub("", t).strip(" .")
    return t[:150].rstrip(" .") or "Report"


def name_key(stem: str) -> str:
    """정규화 파일명 — 쉼표·대소문자·공백 차이를 무시한 중복 판정 키."""
    return re.sub(r"[^a-z0-9]", "", stem.lower())


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_state() -> dict:
    if STATE_PATH.is_file():
        try:
            return json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            print("[경고] 수집 상태 파일 손상 — 새로 시작함(중복은 해시로 계속 차단됨)")
    return {"hashes": {}, "reports": {}, "pending_post": []}


def save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(STATE_PATH)


def existing_index(state: dict) -> tuple[dict[str, str], dict[str, str]]:
    """GAIN 폴더 전체 PDF → (sha→경로, 이름키→경로). 크기·수정시각이 같으면 캐시된 해시를 재사용."""
    cache: dict[str, list] = state.setdefault("hashes", {})
    by_sha: dict[str, str] = {}
    by_name: dict[str, str] = {}
    seen: set[str] = set()
    for pdf in GAIN_DIR.rglob("*.pdf"):
        if "Summary" in pdf.parts or ".fetch_state" in pdf.parts:
            continue
        rel = pdf.relative_to(ROOT).as_posix()
        st = pdf.stat()
        hit = cache.get(rel)
        if hit and hit[0] == st.st_size and hit[1] == int(st.st_mtime):
            digest = hit[2]
        else:
            digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
            cache[rel] = [st.st_size, int(st.st_mtime), digest]
        seen.add(rel)
        by_sha.setdefault(digest, rel)
        by_name.setdefault(name_key(pdf.stem), rel)
    for rel in list(cache):   # 지워지거나 옮겨진 파일의 캐시 정리
        if rel not in seen:
            cache.pop(rel)
    if MANIFEST_PATH.is_file():   # 디스크에 없는 PC 코퍼스(서버 sparse checkout) 대조
        with MANIFEST_PATH.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                by_sha.setdefault(row["sha256"], row["path"])
                by_name.setdefault(name_key(Path(row["path"]).stem), row["path"])
    else:
        print(f"[경고] 기준 해시 목록 없음({MANIFEST_PATH.name}) — 디스크 PDF만으로 중복 판정")
    return by_sha, by_name


def write_manifest() -> int:
    """디스크의 GAIN PDF 전체 → 기준 해시 목록(path, sha256, bytes). PC에서 실행해 커밋한다."""
    rows = []
    for pdf in sorted(GAIN_DIR.rglob("*.pdf")):
        if "Summary" in pdf.parts or ".fetch_state" in pdf.parts:
            continue
        data = pdf.read_bytes()
        rows.append({"path": pdf.relative_to(ROOT).as_posix(), "sha256": sha256_bytes(data),
                     "bytes": len(data)})
    if not rows:
        print("[오류] GAIN PDF 없음 — 해시 목록을 만들지 않음(서버 sparse checkout에서는 실행 금지)")
        return 1
    with MANIFEST_PATH.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["path", "sha256", "bytes"])
        w.writeheader()
        w.writerows(rows)
    print(f"[완료] 기준 해시 목록 {len(rows)}건 → {MANIFEST_PATH.relative_to(ROOT).as_posix()}")
    return 0


def write_catalog(state: dict) -> None:
    rows = sorted(state.get("reports", {}).values(), key=lambda r: (r["publish_date"], r["path"]))
    if not rows:
        return
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with CATALOG_PATH.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def collect(client: httpx.Client, token: str, since: date, until: date,
            scope: str) -> tuple[dict[str, tuple[dict, str]], dict[str, int]]:
    """검색 → {reportId: (보고서, 저장 폴더)}. 참고 카테고리는 우선순위·선별 규칙·핵심 폴더 제외를 적용."""
    results: dict[str, tuple[dict, str]] = {}
    skipped = {"core": 0, "rule": 0}
    if scope in ("core", "all"):
        for folder, cat_id in CATEGORIES.items():
            for rep in search(client, token, cat_id, since, until):
                rid = rep.get("reportId") or rep.get("fileName")
                if rid and rid not in results:
                    results[rid] = (rep, folder)
    if scope in ("commodities", "all"):
        for _name, folder, cat_id, rule in COMMODITY_CATEGORIES:   # 우선순위 순 — 먼저 받은 쪽이 폴더 결정
            try:
                reps = list(search(client, token, cat_id, since, until))
            except (RuntimeError, ValueError, KeyError) as e:
                # 참고 카테고리 한 곳 실패가 핵심(Oilseeds·Biofuels) 결과를 버리지 않게 격리
                skipped["ref_error"] = skipped.get("ref_error", 0) + 1
                print(f"[경고] GAIN 참고 카테고리 '{_name}' 조회 실패 — 건너뜀(핵심 결과는 유지): {e}")
                continue
            for rep in reps:
                rid = rep.get("reportId") or rep.get("fileName")
                if not rid or rid in results:
                    continue
                if core_label(rep):          # Oilseeds/Biofuels 소관 — 핵심 수집이 받음
                    skipped["core"] += 1
                    continue
                if not commodity_accepts(rule, rep):
                    skipped["rule"] += 1
                    continue
                results[rid] = (rep, f"{COMMODITY_ROOT}/{folder}")
    return results, skipped


def run(since: date, until: date, budget_s: float, dry_run: bool, scope: str = "all") -> int:
    state = load_state()
    budget = Budget(budget_s)
    started = datetime.now().isoformat(timespec="seconds")
    counts = {"found": 0, "new": 0, "dup_sha": 0, "dup_name": 0, "known": 0, "failed": 0, "deferred": 0}
    per_month: dict[str, int] = {}
    if httpx is None:
        print("[경고] httpx 미설치 — GAIN 수집 건너뜀(runner 컨테이너에서 실행하세요)")
        return 0
    with httpx.Client(timeout=HTTP_TIMEOUT_S, follow_redirects=True,
                      headers={"User-Agent": USER_AGENT}) as client:
        try:
            token = get_token(client)
            results, skipped = collect(client, token, since, until, scope)
        except (RuntimeError, ValueError, KeyError) as e:
            print(f"[경고] GAIN 수집 건너뜀 — {e}. 다음 실행에서 같은 기간을 다시 조회함(비치명)")
            state["last_error"] = {"at": started, "error": str(e)}
            save_state(state)
            return 0
        print(f"[정보] GAIN 검색 {since}~{until}: {len(results)}건 (범위 {scope}) — 참고 카테고리 제외: "
              f"핵심 폴더 소관 {skipped['core']} · 선별 규칙 밖 {skipped['rule']}"
              + (f" · 조회 실패 {skipped['ref_error']}곳" if skipped.get("ref_error") else ""))
        by_sha, by_name = existing_index(state)
        known: dict[str, dict] = state.setdefault("reports", {})
        pending: list[str] = state.setdefault("pending_post", [])
        for rid, (rep, searched) in sorted(results.items(), key=lambda kv: kv[1][0].get("publishDate") or ""):
            counts["found"] += 1
            pub = datetime.fromisoformat(str(rep.get("publishDate"))[:19])
            folder = searched if searched.startswith(COMMODITY_ROOT) else folder_for(rep, searched)
            raw_country = str(rep.get("countryName") or "")
            country = clean_country(raw_country)
            title = clean_title(str(rep.get("reportName") or ""), country, raw_country)
            stem = f"{pub:%y.%m}_{country}_{title}"
            over = len(f"{GAIN_REL}/{folder}/{pub:%Y}/{pub:%m}/Summary/{stem}.codex.md") - MAX_REL_PATH
            if over > 0:      # PC(Windows) 경로 260자 상한 — 요약 파일 기준으로 제목만 줄임
                title = title[:max(20, len(title) - over)].rstrip(" .")
                stem = f"{pub:%y.%m}_{country}_{title}"
            rel = f"{GAIN_REL}/{folder}/{pub:%Y}/{pub:%m}/{stem}.pdf"
            url = DOWNLOAD_URL.format(name=quote(str(rep.get("fileName") or ""), safe=""))
            rec = {"report_id": rid, "report_number": rep.get("reportNumber") or "",
                   "publish_date": str(rep.get("publishDate"))[:19], "folder": folder,
                   "category": str(rep.get("reportCategory") or "").strip(), "country": raw_country,
                   "title": rep.get("reportName") or "", "url": url, "path": rel, "sha256": "",
                   "status": ""}
            if rid in known and known[rid].get("status") in ("new", "dup_sha", "dup_name"):
                counts["known"] += 1
                continue
            key = name_key(stem)
            if key in by_name:
                rec.update(status="dup_name", path=by_name[key])
                counts["dup_name"] += 1
                known[rid] = rec
                print(f"  [건너뜀-중복이름] {stem} ↔ {by_name[key]}")
                continue
            if budget.left() <= 0:
                counts["deferred"] += 1
                continue
            if dry_run:
                print(f"  [시험] 저장 예정 {rel}")
                continue
            try:
                r = _request(client, "GET", url)
            except RuntimeError as e:
                counts["failed"] += 1
                print(f"  [경고] 다운로드 실패 {stem}: {e}")
                continue
            data = r.content
            if r.status_code != 200 or not data.startswith(b"%PDF") or len(data) < MIN_PDF_BYTES:
                counts["failed"] += 1
                print(f"  [경고] PDF 아님(HTTP {r.status_code}, {len(data)}B) — {stem}")
                continue
            digest = sha256_bytes(data)
            rec["sha256"] = digest
            if digest in by_sha:
                rec.update(status="dup_sha", path=by_sha[digest])
                counts["dup_sha"] += 1
                known[rid] = rec
                print(f"  [건너뜀-중복해시] {stem} ↔ {by_sha[digest]}")
                continue
            dst = ROOT / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
            by_sha[digest] = rel
            by_name[key] = rel
            rec["status"] = "new"
            known[rid] = rec
            if rel not in pending:
                pending.append(rel)
            counts["new"] += 1
            per_month[f"{folder} {pub:%Y-%m}"] = per_month.get(f"{folder} {pub:%Y-%m}", 0) + 1
            print(f"  [저장] {rel}")
    if not dry_run:
        state["last_run"] = {"at": started, "since": str(since), "until": str(until), "counts": counts,
                             "per_month": per_month}
        # 범위별 기준일(2026-12-10) — 참고 카테고리 조회 실패·이월·다운로드 실패가 있으면 그 범위 기준일을 올리지 않음.
        #   일부 범위만 돌린 실행이 다른 범위의 기준일을 끌어올려 빠진 날짜가 재조회 창 밖으로 밀리는 것을 막음
        cur = state.setdefault("cursor", {})
        for k in ("core", "commodities"):
            cur.setdefault(k, state.get("last_success_until"))
        if not counts["deferred"] and not counts["failed"]:
            if scope in ("core", "all"):
                cur["core"] = str(until)
            if scope in ("commodities", "all") and not skipped.get("ref_error"):
                cur["commodities"] = str(until)
        marks = [v for v in cur.values() if v]
        if marks:
            state["last_success_until"] = min(marks)
        state.pop("last_error", None)
        save_state(state)
        write_catalog(state)
    print(f"[완료] GAIN 수집 — 검색 {counts['found']} · 신규 {counts['new']} · 중복(해시) {counts['dup_sha']} · "
          f"중복(이름) {counts['dup_name']} · 기수집 {counts['known']} · 실패 {counts['failed']} · "
          f"시간상한 이월 {counts['deferred']}")
    for k in sorted(per_month):
        print(f"  {k}: {per_month[k]}건")
    if counts["deferred"]:
        print("[경고] 시간 상한 도달 — 남은 보고서는 다음 실행에서 받음")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="USDA FAS GAIN 보고서 수집(Biofuels·Oilseeds + 참고 카테고리)")
    ap.add_argument("--since", help="발행일 시작(YYYY-MM-DD). 생략 시 직전 성공일 -14일")
    ap.add_argument("--until", help="발행일 끝(YYYY-MM-DD). 생략 시 오늘")
    ap.add_argument("--budget-s", type=float, default=float(os.environ.get("GAIN_BUDGET_S", DEFAULT_BUDGET_S)))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--scope", choices=("all", "core", "commodities"),
                    default=os.environ.get("GAIN_SCOPE", "all"),
                    help="all=핵심+참고(기본) · core=Biofuels·Oilseeds만 · commodities=참고 카테고리만")
    ap.add_argument("--write-manifest", action="store_true",
                    help="디스크 GAIN PDF 해시 목록만 생성(PC 전용)")
    a = ap.parse_args()
    if a.write_manifest:
        return write_manifest()
    state = load_state()
    until = date.fromisoformat(a.until) if a.until else date.today()
    keys = {"all": ("core", "commodities"), "core": ("core",), "commodities": ("commodities",)}[a.scope]
    marks = [(state.get("cursor") or {}).get(k) or state.get("last_success_until") for k in keys]
    marks = [m for m in marks if m]
    if a.since:
        since = date.fromisoformat(a.since)
    elif marks:                                        # 돌릴 범위 중 가장 늦은 쪽 기준일부터 다시 조회
        since = min(date.fromisoformat(m) for m in marks) - timedelta(days=OVERLAP_DAYS)
    else:
        since = date.fromisoformat(DEFAULT_SINCE)
    return run(since, until, a.budget_s, a.dry_run, a.scope)


if __name__ == "__main__":
    sys.exit(main())
