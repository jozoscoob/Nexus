"""승인된 Codex 데이터 제안 적용(작업자 수동 실행 — SPEC §3.8). Codex는 이 스크립트를 실행할 수 없다.

    python scripts/codex_apply.py <제안ID>          # 예: 2026-11-27-D1
    python scripts/codex_apply.py <제안ID> --reject # 반려 기록만

순서: 게이트 통과 확인 → 실제 파일 백업(data/snapshots/codex_backup/<날짜>/, 14일 보관) → 수정본으로 교체 →
as-of 게이트(validate_asof) 재검사 → 실패 시 백업으로 즉시 복구.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(os.environ.get("CODEX_WORK_HOST", str(ROOT / "codex_work")))
KEEP_DAYS = yaml.safe_load((ROOT / "config" / "codex_data_access.yaml").read_text(encoding="utf-8"))[
    "snapshot_keep_days"]
BACKUP = ROOT / "data" / "snapshots" / "codex_backup"


def _sha(f: Path) -> str:
    h = hashlib.sha256()
    with f.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _prune() -> None:
    cutoff = date.today() - timedelta(days=KEEP_DAYS)
    for d in BACKUP.glob("*"):
        try:
            if datetime.strptime(d.name, "%Y-%m-%d").date() < cutoff:
                shutil.rmtree(d)
        except ValueError:
            continue


def main(pid: str, reject: bool) -> int:
    pending_p = WORK / "queue" / "pending.json"
    pending = json.loads(pending_p.read_text(encoding="utf-8")) if pending_p.is_file() else []
    item = next((x for x in pending if x["id"] == pid), None)
    if item is None or item.get("status") != "승인 대기":
        raise SystemExit(f"[오류] 승인 대기 중인 제안이 아님: {pid}")
    if reject:
        item.update(status="반려", decided_at=datetime.now().isoformat(timespec="seconds"))
    elif item["kind"] != "data":
        raise SystemExit("[오류] 시맨틱 제안은 YAML을 직접 편집해 반영(검증: validate_semantic_layer --strict)")
    else:
        src = WORK / "queue" / pid / item["file"]
        real = ROOT / "data" / "raw" / item["file"]
        bak = BACKUP / f"{date.today():%Y-%m-%d}" / pid / item["file"]
        staged, exp = item.get("staged_sha256"), item.get("expected_sha256")
        # 두 해시가 모두 있어야 적용 — 없는 옛 큐 항목은 게이트를 다시 거쳐야 함(5차 검토 4번)
        if not (isinstance(staged, str) and isinstance(exp, str)):
            raise SystemExit(f"[오류] 검사 기준 해시가 없는 제안 — 게이트를 다시 실행하세요: {pid}")
        if _sha(src) != staged:                 # 백업·검증 전에 먼저 큐 사본 확인(4차 검토 2번)
            raise SystemExit(f"[오류] 큐의 수정본이 게이트 검사 때와 다름 — 적용 중단: {item['file']}")
        bak.parent.mkdir(parents=True, exist_ok=True)

        def _asof() -> subprocess.CompletedProcess:
            return subprocess.run([sys.executable, "scripts/validate_asof.py"], cwd=ROOT, capture_output=True, text=True)

        # 동시 쓰기 배제: 자동 적용은 러너 작업 안에서만 실행되고, 러너는 작업을 전역 잠금으로 하나씩 돌린다
        # (docker/jobs.py _lock — 수집기도 같은 잠금 아래 작업으로 실행). 수동 실행은 러너 작업이 없을 때만 할 것.
        before = _asof().returncode            # 적용 전부터 실패하던 게이트는 이번 제안 탓으로 보지 않음
        shutil.copy2(real, bak)
        # 자동 적용은 규칙이 검사한 내용 그대로일 때만 — 백업(=교체 직전 실제 내용)의 해시로 확인(12-13 3차 검토 1번).
        # 읽기 실패·불일치는 아무것도 바꾸지 않고 중단(게이트가 승인 필요로 돌림).
        if _sha(bak) != exp:
            bak.unlink(missing_ok=True)
            raise SystemExit(f"[오류] 게이트 검사 뒤 실제 파일 내용이 바뀜 — 적용 중단: {item['file']}")
        # 교체본을 같은 폴더에 준비한 뒤 원자적으로 바꾼다 — 쓰는 도중의 불완전한 파일이 보이지 않게(4차 검토 1번).
        tmp = real.with_name(f".{real.name}.codex_tmp")
        shutil.copyfile(src, tmp)
        if _sha(tmp) != staged:      # 복사한 바이트 자체를 재확인(확인과 복사 사이 교체 차단)
            tmp.unlink(missing_ok=True)
            bak.unlink(missing_ok=True)
            raise SystemExit(f"[오류] 큐의 수정본이 복사 중 바뀜 — 적용 중단: {item['file']}")
        if _sha(real) != exp:           # 백업 확인과 교체 사이의 변경도 한 번 더 확인
            tmp.unlink(missing_ok=True)
            bak.unlink(missing_ok=True)
            raise SystemExit(f"[오류] 교체 직전 실제 파일 내용이 바뀜 — 적용 중단: {item['file']}")
        os.replace(tmp, real)
        chk = _asof()
        if chk.returncode and not before:
            rb = real.with_name(f".{real.name}.codex_rb")
            shutil.copyfile(bak, rb)
            os.replace(rb, real)
            print(chk.stdout[-1500:])
            raise SystemExit(f"[오류] 적용 후 as-of 게이트 실패 — 백업으로 복구함: {item['file']}")
        item.update(status="적용", decided_at=datetime.now().isoformat(timespec="seconds"),
                    backup=str(bak.relative_to(ROOT)))
        _prune()
    pending_p.write_text(json.dumps(pending, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[완료] {pid} → {item['status']}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("[오류] 사용법: codex_apply.py <제안ID> [--reject]")
    sys.exit(main(sys.argv[1], "--reject" in sys.argv))
