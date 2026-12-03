"""외부 API 공용 호출 — 레이트리밋·타임아웃 대응(제안서 docs/operations/rate_limit_timeout_proposal_2026_12_01.md,
승인자 2026-12-03 '먼저 시도').

    from src.pipeline.http_limits import limited_get
    r = limited_get(url, params=..., label="GDELT")   # httpx.Response — 상태 코드 판정은 호출부

- 호스트별 최소 간격: 같은 실행의 여러 프로세스(GeoIntel·다이제스트가 모두 GDELT 호출)가 상태 파일로 간격을 공유.
- 429·409·502·503·504: Retry-After가 있으면 그만큼, 없으면 5→10→20초(+지터, 최대 120초) 후 재시도(최대 3회).
- 연결 10초 / 읽기 30초(느린 호스트 60초)로 분리.
- 회로 차단: 마지막 성공 이후 서로 다른 3일 이상 실패했고 오늘 이미 실패했으면 그날 남은 호출을 건너뜀
  (다음 날 첫 호출은 다시 시도 — 복구 감지). 상태는 data/raw/http_health.json, 아침 메일이 읽음.
- NEXUS_LIMITER=0 이면 종전 동작(단순 GET, 60초)으로 되돌림.
"""
from __future__ import annotations

import json
import os
import random
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import httpx

ROOT = Path(__file__).resolve().parents[2]
STATE = Path(os.environ.get("NEXUS_HTTP_STATE", str(ROOT / "data" / "raw" / "http_health.json")))
ENABLED = os.environ.get("NEXUS_LIMITER", "1") != "0"
MIN_INTERVAL_S = {"api.gdeltproject.org": 6.0}           # GDELT 무료 API — 쿼리 간 6초
DEFAULT_INTERVAL_S = 0.5
SLOW_HOSTS = {"api.gdeltproject.org", "api.ers.usda.gov", "quickstats.nass.usda.gov",
              "fenixservices.fao.org", "api.eia.gov", "apps.fas.usda.gov", "api.fas.usda.gov"}
RETRY_STATUS = {409, 429, 502, 503, 504}
MAX_RETRIES = 3
BREAKER_DAYS = 3


class CircuitOpen(RuntimeError):
    """연속 실패로 오늘 남은 호출을 건너뜀."""


@contextmanager
def _locked():
    STATE.parent.mkdir(parents=True, exist_ok=True)
    lock = open(STATE.with_suffix(".lock"), "a+")
    try:
        try:
            import fcntl                     # 컨테이너(리눅스) — 프로세스 간 직렬화
            fcntl.flock(lock, fcntl.LOCK_EX)
        except ImportError:                  # 노트북(윈도) 개발 환경 — 단일 프로세스 가정
            pass
        state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.is_file() else {}
        yield state
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        lock.close()


def _wait_turn(host: str) -> None:
    gap = MIN_INTERVAL_S.get(host, DEFAULT_INTERVAL_S)
    with _locked() as st:
        h = st.setdefault(host, {})
        wait = h.get("next_at", 0) - time.time()
        h["next_at"] = max(time.time(), h.get("next_at", 0)) + gap
    if wait > 0:
        time.sleep(wait)


def _record(host: str, ok: bool, note: str = "") -> None:
    today = date.today().isoformat()
    with _locked() as st:
        h = st.setdefault(host, {})
        if ok:
            h.update(last_ok=today, fail_days=[], last_error="")
        else:
            days = h.setdefault("fail_days", [])
            if today not in days:
                days.append(today)
            h["last_error"] = note[:200]


def _breaker_open(host: str) -> bool:
    if not STATE.is_file():
        return False
    h = json.loads(STATE.read_text(encoding="utf-8")).get(host, {})
    days = h.get("fail_days", [])
    return len(days) >= BREAKER_DAYS and date.today().isoformat() in days


def down_sources() -> list[dict]:
    """메일용 — 마지막 성공 이후 3일 이상 실패한 호스트."""
    if not STATE.is_file():
        return []
    st = json.loads(STATE.read_text(encoding="utf-8"))
    return [{"host": k, "runs": len(v.get("fail_days", [])), "since": v["fail_days"][0],
             "last_ok": v.get("last_ok", ""), "error": v.get("last_error", "")}
            for k, v in st.items() if len(v.get("fail_days", [])) >= BREAKER_DAYS]


def limited_get(url: str, params: dict | None = None, headers: dict | None = None, label: str = "",
                follow_redirects: bool = False) -> httpx.Response:
    """GET — 실패는 예외(httpx.RequestError·CircuitOpen), 재시도 후에도 남은 429 등은 응답 그대로 반환."""
    if not ENABLED:
        return httpx.get(url, params=params, headers=headers, timeout=60, follow_redirects=follow_redirects)
    host = urlparse(url).hostname or ""
    if _breaker_open(host):
        raise CircuitOpen(f"[정보] {label or host}: {BREAKER_DAYS}일 이상 연속 실패 — 오늘 남은 호출 건너뜀")
    timeout = httpx.Timeout(60 if host in SLOW_HOSTS else 30, connect=10)
    for attempt in range(MAX_RETRIES + 1):
        _wait_turn(host)
        try:
            with httpx.Client(timeout=timeout, follow_redirects=follow_redirects) as c:   # 매 시도 새 연결
                r = c.get(url, params=params, headers=headers)
        except httpx.RequestError as e:
            if attempt < MAX_RETRIES:
                time.sleep(min(120, 5 * 2 ** attempt) + random.uniform(0, 2))
                continue
            _record(host, False, f"{type(e).__name__}")
            raise
        if r.status_code in RETRY_STATUS and attempt < MAX_RETRIES:
            ra = r.headers.get("Retry-After", "")
            wait = float(ra) if ra.replace(".", "", 1).isdigit() else min(120, 5 * 2 ** attempt)
            print(f"[정보] {label or host} HTTP {r.status_code} — {wait + 1:.0f}초 후 재시도({attempt + 1}/{MAX_RETRIES})")
            time.sleep(min(wait, 120) + random.uniform(0, 2))
            continue
        _record(host, r.status_code < 500 and r.status_code not in RETRY_STATUS, f"HTTP {r.status_code}")
        return r
    raise RuntimeError("unreachable")
