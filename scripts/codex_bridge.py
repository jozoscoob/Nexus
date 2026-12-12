"""Codex 연동 다리 — 승인자가 Codex로 만드는 비정형 크롤러·교차검증 도구를 n8n 파이프라인에 끼우는 계약.

사용(runner 작업 codex_crawl이 호출):
  python scripts/codex_bridge.py crawl    # 크롤러 실행 → 산출물 계약 검증(LLM 없음)

LLM 교차검증은 이 파일에 없다(승인자 결정 2026-12-11 — Codex 단계 통합 A안 'verifier 일원화'):
수집·정제·분석 단계 검토를 포함한 모든 Codex 실행은 격리 검증 컨테이너(scripts/codex_verifier.py)에서만 한다.
runner의 Codex 읽기 전용 샌드박스는 서버에서 파일을 열지 못해(사용자 네임스페이스 생성 불가) 판독 불가였기 때문.
입력 준비는 scripts/codex_prepare.py <stage>, 호출은 scripts/codex_remote.py <stage>.

설정(로컬 .env — 값은 커밋하지 않음):
  CODEX_CRAWLER_CMD   크롤러 실행 명령(예: "python tools/crawler/run.py"). 비어 있으면 crawl은 건너뜀.

크롤러 산출물 계약(data/processed/unstructured_crawl_*.parquet — 최신 파일 1개 검증):
  - as-of 필드: event_time, release_time, available_at, ingested_at, source_vintage (D-023)
  - 출처 필드: source_name, source_url, retrieved_at, content_sha256 (출처 추적·중복 판별)
  - available_at ≥ event_time, 미래 available_at 금지
건너뜀은 성공(0)으로 끝내고 사유를 남긴다. 계약 위반·실행 실패는 1 — n8n이 실패 알림을 보낸다.
외부 도구 실행(오케스트레이션)에만 subprocess를 쓰며, 데이터 읽기는 pandas로 한다.
"""
from __future__ import annotations

import glob
import os
import shlex
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CRAWL_GLOB = str(ROOT / "data" / "processed" / "unstructured_crawl_*.parquet")
ASOF_FIELDS = ["event_time", "release_time", "available_at", "ingested_at", "source_vintage"]
PROVENANCE_FIELDS = ["source_name", "source_url", "retrieved_at", "content_sha256"]
TIMEOUT_S = int(os.environ.get("CODEX_TIMEOUT_S", "1800"))


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=TIMEOUT_S)


def check_contract(path: str) -> list[str]:
    df = pd.read_parquet(path)
    problems = [f"필드 누락: {c}" for c in ASOF_FIELDS + PROVENANCE_FIELDS if c not in df.columns]
    if problems:
        return problems
    ev, av = pd.to_datetime(df["event_time"]), pd.to_datetime(df["available_at"])
    if (av < ev).any():
        problems.append(f"available_at < event_time {int((av < ev).sum())}행")
    if (av > pd.Timestamp.now() + pd.Timedelta(days=1)).any():
        problems.append("미래 available_at 존재")
    if df["source_url"].isna().any():
        problems.append(f"source_url 결측 {int(df['source_url'].isna().sum())}행")
    return problems


def crawl() -> int:
    cmd = os.environ.get("CODEX_CRAWLER_CMD", "").strip()
    if not cmd:
        print("[정보] CODEX_CRAWLER_CMD 미설정 — 크롤러 단계 건너뜀(도구 완성 후 .env에 등록)")
        return 0
    proc = _run(shlex.split(cmd))
    print(proc.stdout[-3000:], proc.stderr[-2000:])
    if proc.returncode != 0:
        print(f"[오류] 크롤러 종료 코드 {proc.returncode}")
        return 1
    files = sorted(glob.glob(CRAWL_GLOB))
    if not files:
        print("[오류] 크롤러 산출물 없음 — data/processed/unstructured_crawl_*.parquet 계약 확인")
        return 1
    problems = check_contract(files[-1])
    if problems:
        print(f"[오류] 산출물 계약 위반({Path(files[-1]).name}): " + " · ".join(problems))
        return 1
    print(f"[완료] 크롤러 산출물 계약 통과 — {Path(files[-1]).name}")
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "crawl":
        sys.exit(crawl())
    if mode == "verify":
        raise SystemExit("[오류] Codex 교차검증은 격리 검증 컨테이너로 옮김(2026-12-11) — "
                         "codex_prepare.py <stage> 후 codex_remote.py <stage> 사용")
    raise SystemExit("[오류] 사용법: codex_bridge.py crawl")
