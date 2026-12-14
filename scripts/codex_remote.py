"""runner → Codex 검증 컨테이너 호출(SPEC §3.8).

    python scripts/codex_remote.py data|semantic|investigate|summarize|market|collect|process|analyze

검증 컨테이너가 없으면(노트북 개발 환경 등) 건너뜀(0). 보고서를 reports/ops/codex_verify_<단계>_<날짜>.md로 옮겨
실행 요약 메일·실행 보고가 기존 경로에서 읽게 한다.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import date
from pathlib import Path

import httpx

from codex_gate import no_link_file, valid_rel   # 게이트와 같은 경로 규칙(정규화 전 형식 검사·링크 불추적)

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(os.environ.get("CODEX_WORK_HOST", str(ROOT / "codex_work")))
URL = os.environ.get("CODEX_VERIFIER_URL", "http://codex-verifier:8000")
TIMEOUT_S = float(os.environ.get("CODEX_REMOTE_TIMEOUT_S", "3600"))
STAGES = ("data", "semantic", "investigate", "summarize", "market", "collect", "process", "analyze")
# 검증 증명(attestation) — 러너만 쓰는 위치(검증 컨테이너에는 마운트되지 않음: inputs·out·staging·logs만 마운트).
# 게이트는 표지 파일(.validated)이 아니라 이 증명을 본다 — Codex 자식 프로세스가 쓸 수 없는 곳이기 때문(12-13 3차 검토 2번).
ATTEST = WORK / "attest"
ATTEST_FILES = {"data": "proposals.json", "semantic": "proposals.yaml"}


def _sha(f: Path) -> str:
    h = hashlib.sha256()
    with f.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _attest(stage: str) -> None:
    """검증기가 성공을 돌려준 실행에 한해 이번 작업 실행 ID와 산출물·수정본 해시를 기록한다."""
    out = WORK / "out" / stage
    name = ATTEST_FILES.get(stage)
    if not name or not (out / ".validated").is_file() or not (out / name).is_file():
        return
    try:
        raw = (out / name).read_bytes()              # 한 번 읽은 바이트로 해시와 파싱을 함께(4차 검토 2번)
    except OSError:
        return
    rec = {"stage": stage, "run_id": os.environ.get("NEXUS_JOB_RUN_ID", ""), "date": str(date.today()),
           "restored": (out / ".restored").is_file(), "output_sha256": hashlib.sha256(raw).hexdigest(), "staged": {}}
    if stage == "data" and not rec["restored"]:     # 복원 실행은 수정본을 묶지 않음 — 게이트가 자동 적용하지 않음
        try:
            props = json.loads(raw.decode("utf-8"))
        except ValueError:
            return
        # staging/public은 같은 러너 작업의 준비 단계가 매번 새로 만든다(codex_prepare._fresh_dir) — 이전 실행 잔존 없음.
        stg = WORK / "staging" / "public"
        for x in props if isinstance(props, list) else []:
            rel = x.get("file") if isinstance(x, dict) else None
            f = no_link_file(stg, rel) if valid_rel(rel) and x.get("staging_written") is True else None
            if f is not None:
                rec["staged"][rel] = _sha(f)
    ATTEST.mkdir(parents=True, exist_ok=True)
    (ATTEST / f"{stage}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")


def _publish(src: Path, dst: Path) -> None:
    """마지막 경로 요소도 링크면 열지 않음(O_NOFOLLOW) — 읽은 바이트만 기록."""
    fd = os.open(src, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as fh:
        data = fh.read()
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    print(f"[완료] 보고서 → {dst.relative_to(ROOT)}")


def main(stage: str) -> int:
    headers = {"X-Runner-Token": os.environ.get("VERIFIER_TOKEN", "")}
    (ATTEST / f"{stage}.json").unlink(missing_ok=True)   # 이번 실행이 성공해야만 다시 생김(실패·미실행 = 증명 없음)
    try:
        r = httpx.post(f"{URL}/run/codex_verify_{stage}", headers=headers,
                       timeout=httpx.Timeout(TIMEOUT_S, connect=10))
    except httpx.ConnectError as e:                # 컨테이너 없음(개발 환경) — 검증 미실행, 증명 없음
        print(f"[경고] Codex 검증 컨테이너에 연결할 수 없음({type(e).__name__}) — {stage} 검증 미실행")
        return 0
    except httpx.TransportError as e:              # 시간 초과 등 — 원격 작업이 끝났는지 모르므로 실패(5차 검토 2번)
        print(f"[오류] 검증 컨테이너 응답을 받지 못함({type(e).__name__}) — {stage} 검증 결과 미확정")
        return 1
    if r.status_code in (401, 404):
        print(f"[오류] 검증 컨테이너 응답 {r.status_code}: {r.text[:200]}")
        return 1
    try:
        body = r.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        print(f"[오류] 검증 컨테이너 응답 형식 오류(HTTP {r.status_code}) — 성공으로 보지 않음")
        return 1
    for s in body.get("steps") if isinstance(body.get("steps"), list) else []:
        print(str(s.get("tail", "") if isinstance(s, dict) else "")[-3000:])
    # 성공은 명시적으로만: HTTP 200이고 failed가 빈 목록(필드 누락·다른 형식은 실패 — 4차 검토 2번).
    # 보고서는 성공 확인 뒤에만, 링크를 따라가지 않고 정규 파일만 옮긴다(5차 검토 1번).
    if r.status_code != 200 or not isinstance(body.get("failed"), list) or body["failed"]:
        return 1
    out = WORK / "out"
    if stage == "market":                        # 시장 보고서는 reports/market/ 정해진 이름으로(PC 자동화와 동일)
        market = no_link_file(out, "market/market_report.md")
        if market is None:
            print("[오류] 시장 보고서(market_report.md)가 없거나 정규 파일이 아님 — 실행 로그 확인")
            return 1
        _publish(market, ROOT / "reports" / "market" / f"{date.today():%Y-%m-%d}_soybean_oil_web_intelligence.md")
    report = no_link_file(out, f"{stage}/report.md")
    if report is not None:
        _publish(report, ROOT / "reports" / "ops" / f"codex_verify_{stage}_{date.today():%Y-%m-%d}.md")
    _attest(stage)
    return 0


if __name__ == "__main__":
    s = sys.argv[1] if len(sys.argv) > 1 else ""
    if s not in STAGES:
        raise SystemExit("[오류] 사용법: codex_remote.py " + "|".join(STAGES))
    sys.exit(main(s))
