"""GDELT 원시 파일 병행 수집(섀도) — 승인자 지시 2026-12-07 "먼저 시도".

- 일별: 어제·오늘(UTC) 미처리 슬롯 수집. 산출은 data/shadow/ 아래에만 둠 — data/raw 밖이라
  마트·G1·경보·점수 어디에도 들어가지 않음(병행 비교 전용).
- 백필: --backfill N 이면 최근 N일을 하루씩 처리. 마감 시각(--until HH:MM KST)·디스크 여유·
  연속 오류 한도에서 깨끗이 멈추고 다음 실행이 이어서 처리(슬롯 상태 파일 기반).
병행 기간: 2026-12-08 ~ 2026-12-21(14일). 2026-12-22에 기존 GDELT 점수와 비교 보고 — 그 전에는
실시간 GeoIntel 원천 전환·시간별 수집을 하지 않음.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.pipeline.connectors import gdelt_raw_connector as g  # noqa: E402

SHADOW_ROOT = ROOT / "data" / "shadow"
KST = timezone(timedelta(hours=9))
MAX_ERROR_DAYS = 3          # 하루 오류 파일이 많은 날이 연속 3일이면 중단
ERROR_FILES_PER_DAY = 20    # 96슬롯×피드 중 오류 20개 이상이면 '오류 많은 날'


def _deadline(hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    now = datetime.now(KST)
    dl = now.replace(hour=h, minute=m, second=0, microsecond=0)
    return dl if dl > now else dl + timedelta(days=1)


def backfill(n_days: int, until: str) -> int:
    dl = _deadline(until)
    today = datetime.now(timezone.utc).date()
    days = [today - timedelta(days=i) for i in range(n_days, 1, -1)]   # 오래된 날부터, 어제·오늘 제외
    bad_streak = 0
    for d in days:
        if datetime.now(KST) >= dl:
            print(f"[정보] 마감 {until} KST 도달 — {d}부터는 다음 실행에서 이어서 처리")
            return 0
        if g.free_disk_gb(SHADOW_ROOT) < g.MIN_FREE_DISK_GB + 2:
            print(f"[오류] 디스크 여유 부족 — 백필 중단({d})")
            return 1
        stats = g.run([d], feeds=g.DEFAULT_FEEDS, root=SHADOW_ROOT)
        errors = sum(v.get("files_error", 0) for k, v in stats.items() if isinstance(v, dict))
        ok = sum(v.get("files_ok", 0) for k, v in stats.items() if isinstance(v, dict))
        print(f"[정보] 백필 {d}: 정상 {ok} · 오류 {errors}{' · 중단: ' + stats['aborted'] if stats['aborted'] else ''}")
        if stats["aborted"]:
            return 1
        bad_streak = bad_streak + 1 if errors >= ERROR_FILES_PER_DAY else 0
        if bad_streak >= MAX_ERROR_DAYS:
            print(f"[오류] 오류 많은 날 {MAX_ERROR_DAYS}일 연속 — 백필 중단, 원인 확인 필요")
            return 1
    print(f"[완료] GDELT 백필 {len(days)}일 처리")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backfill", type=int, default=0, help="최근 N일 백필")
    ap.add_argument("--until", default="04:30", help="백필 마감 시각(KST HH:MM)")
    a = ap.parse_args()
    SHADOW_ROOT.mkdir(parents=True, exist_ok=True)
    if a.backfill:
        return backfill(a.backfill, a.until)
    stats = g.run(None, feeds=g.DEFAULT_FEEDS, root=SHADOW_ROOT)
    print(f"[정보] GDELT 병행 수집(섀도) 요약: {json.dumps(stats, ensure_ascii=False)}")
    return 0   # 비치명 — 병행 수집 실패가 일일 흐름을 막지 않음


if __name__ == "__main__":
    sys.exit(main())
