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
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(os.environ.get("CODEX_WORK_HOST", str(ROOT / "codex_work")))
KEEP_DAYS = yaml.safe_load((ROOT / "config" / "codex_data_access.yaml").read_text(encoding="utf-8"))[
    "snapshot_keep_days"]
BACKUP = ROOT / "data" / "snapshots" / "codex_backup"
# 진행 중 적용 기록 — 교체 후 큐 기록 전에 중단되면 다음 실행이 이 기록으로 백업 복구(5차 검토 6번)
RECORD_NAME = "apply_record.json"


def _sha(f: Path) -> str:
    h = hashlib.sha256()
    with f.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _exclusive_copy(src: Path, dst_dir: Path, name: str, mode_from: Path | None) -> Path:
    """대상과 같은 폴더에 배타적으로 새 임시 파일을 만들어 복사(이름 예측·기존 항목 재사용 차단).
    mode_from이 있으면 그 파일의 권한을 그대로 옮긴다(교체 후 권한 소실 방지)."""
    fd, tmp_name = tempfile.mkstemp(dir=dst_dir, prefix=f".{name}.", suffix=".codex_tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out, src.open("rb") as inp:
            shutil.copyfileobj(inp, out)
            out.flush()
            os.fsync(out.fileno())
        if mode_from is not None and mode_from.exists():
            shutil.copymode(mode_from, tmp)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return tmp


def _write_json_atomic(path: Path, data: object) -> None:
    """JSON을 같은 폴더 임시 파일에 다 쓴 뒤 원자적으로 교체(쓰다 만 큐 파일이 남지 않게)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(data, ensure_ascii=False, indent=1))
            fh.flush()
            os.fsync(fh.fileno())
        if path.exists():
            shutil.copymode(path, tmp_name)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def _fsync_dir(d: Path) -> None:
    """폴더 항목(이름 바꾸기·새 파일)을 디스크에 고정 — POSIX만(윈도는 폴더 열기 불가, 생략)."""
    if os.name != "posix":
        return
    fd = os.open(d, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _lock(queue: Path):
    """적용 거래 전체(복구 → 교체 → 큐 기록)를 하나씩만 — 수동 실행끼리도 기록을 덮지 않게(6차 검토).
    프로세스가 죽으면 잠금도 풀린다(flock). flock이 없는 환경(윈도 개발 PC)은 잠금 없이 진행."""
    try:
        import fcntl
    except ImportError:
        return None
    queue.mkdir(parents=True, exist_ok=True)
    fh = open(queue / ".apply.lock", "a")  # noqa: SIM115 — 프로세스 끝까지 잠금 유지
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        fh.close()
        raise SystemExit("[오류] 다른 적용이 진행 중 — 끝난 뒤 다시 실행하세요") from e
    return fh


def _committed(pending_p: Path, pid: str) -> bool | None:
    """큐에 이 제안이 '적용'으로 기록됐는지. 큐를 읽을 수 없으면 None(판단 불가 — 되돌리지 않음)."""
    try:
        pend = json.loads(pending_p.read_text(encoding="utf-8")) if pending_p.is_file() else []
    except (OSError, ValueError):
        return None
    if not isinstance(pend, list):
        return None
    st = [x.get("status") for x in pend if isinstance(x, dict) and x.get("id") == pid]
    if st == ["적용"]:
        return True
    if st == ["승인 대기"]:
        return False
    return None                              # 항목 없음·중복·알 수 없는 상태 — 판단 불가(7차 검토)


def _restore(bak: Path, real: Path) -> None:
    """백업을 배타적 임시 파일로 복사한 뒤 원자적으로 되돌림(권한 유지)."""
    rb = _exclusive_copy(bak, real.parent, real.name, real)
    os.replace(rb, real)
    _fsync_dir(real.parent)                   # 되돌림을 디스크에 고정한 뒤에만 기록을 지움(7차 검토)


def _recover_unfinished(record_p: Path) -> None:
    """직전 적용이 교체와 큐 기록 사이에서 멈췄으면 백업으로 되돌리고 기록을 지운다.
    큐 항목은 '승인 대기'로 남아 있으므로 다시 적용할 수 있다."""
    if not record_p.is_file():
        return
    try:
        rec = json.loads(record_p.read_text(encoding="utf-8"))
        real, bak = ROOT / rec["real"], ROOT / rec["backup"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise SystemExit(f"[오류] 적용 기록 손상 — 수동 확인 필요({record_p}): {e}") from e
    done = _committed(record_p.parent / "pending.json", rec.get("id"))
    if done is None:                         # 큐를 못 읽으면 커밋 여부를 모름 — 기록을 남기고 중단
        raise SystemExit(f"[오류] 큐(pending.json)를 읽을 수 없어 중단된 적용({rec.get('id')})의 상태 판단 불가 — 수동 확인")
    if done:
        record_p.unlink(missing_ok=True)     # 큐 기록까지 끝난 뒤 기록 삭제 전에 멈춘 경우 — 되돌리지 않음
        return
    if real.is_file() and _sha(real) == rec.get("staged_sha256"):
        if not (bak.is_file() and _sha(bak) == rec.get("expected_sha256")):
            raise SystemExit(f"[오류] 중단된 적용 복구 불가 — 백업이 검사 기준과 다름: {rec.get('id')}")
        _restore(bak, real)
        print(f"[경고] 직전 적용({rec.get('id')})이 완료 기록 전에 중단됨 — 백업으로 복구함")
    record_p.unlink(missing_ok=True)


def _violations(out: str) -> set[str]:
    """as-of 게이트 출력의 차단 위반 줄(🚨) 집합."""
    return {ln.strip() for ln in out.splitlines() if ln.strip().startswith("🚨")}


def _completed(chk: subprocess.CompletedProcess | None) -> bool:
    """검사기가 끝까지 실행됐는지 — 결과 줄과 종료코드에 맞는 최종 판정 줄이 모두 있어야 함(6·7차 검토).
    validate_asof는 '[결과] …' 다음에 통과면 '[통과] …'(0), 차단이면 '[차단] …'(1)을 낸다."""
    if chk is None or chk.returncode not in (0, 1):
        return False
    lines = [ln.strip() for ln in (chk.stdout or "").splitlines() if ln.strip()]
    res = [i for i, ln in enumerate(lines) if ln.startswith("[결과]")]
    verdict = "[통과]" if chk.returncode == 0 else "[차단]"
    # 결과 줄 다음에 종료코드와 맞는 최종 판정 줄이 와야 함(8차 검토)
    return bool(res) and any(ln.startswith(verdict) for ln in lines[res[-1] + 1:])


def _prune() -> None:
    cutoff = date.today() - timedelta(days=KEEP_DAYS)
    for d in BACKUP.glob("*"):
        try:
            if datetime.strptime(d.name, "%Y-%m-%d").date() < cutoff:
                shutil.rmtree(d)
        except ValueError:
            continue


def main(pid: str, reject: bool) -> int:
    lock = _lock(WORK / "queue")
    try:
        return _main(pid, reject)
    finally:
        if lock is not None:
            lock.close()


def _main(pid: str, reject: bool) -> int:
    pending_p = WORK / "queue" / "pending.json"
    record_p = WORK / "queue" / RECORD_NAME
    _recover_unfinished(record_p)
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

        def _asof() -> subprocess.CompletedProcess | None:
            try:
                return subprocess.run([sys.executable, "scripts/validate_asof.py"], cwd=ROOT,
                                      capture_output=True, text=True)
            except (OSError, subprocess.SubprocessError) as e:
                print(f"[경고] as-of 게이트 실행 실패: {e}")
                return None

        # 동시 쓰기 배제: 자동 적용은 러너 작업 안에서만 실행되고, 러너는 작업을 전역 잠금으로 하나씩 돌린다
        # (docker/jobs.py _lock — 수집기도 같은 잠금 아래 작업으로 실행). 수동 실행은 러너 작업이 없을 때만 할 것.
        pre = _asof()
        if not _completed(pre):
            # 사전 검사를 못 했거나 중간에 죽었으면 적용 후 비교 근거가 없음 — 바꾸기 전에 중단
            raise SystemExit("[오류] 적용 전 as-of 게이트가 끝까지 실행되지 않음 — 적용 중단")
        # 적용 전부터 있던 위반 줄 — 적용 후 '새로 생긴' 위반만 이번 제안 탓으로 본다(종료코드만으로는 구분 불가)
        pre_bad = _violations(pre.stdout) if pre.returncode else set()
        shutil.copy2(real, bak)
        with bak.open("rb") as fh:                # 백업을 디스크에 고정한 뒤에만 교체(정전 시 복구 근거 보존)
            os.fsync(fh.fileno())
        d = bak.parent                            # 새로 만든 백업 폴더 항목도 상위까지 고정(7차 검토)
        while True:
            _fsync_dir(d)
            if d == BACKUP.parent or BACKUP.parent not in d.parents:
                break
            d = d.parent
        # 자동 적용은 규칙이 검사한 내용 그대로일 때만 — 백업(=교체 직전 실제 내용)의 해시로 확인(12-13 3차 검토 1번).
        # 읽기 실패·불일치는 아무것도 바꾸지 않고 중단(게이트가 승인 필요로 돌림).
        if _sha(bak) != exp:
            bak.unlink(missing_ok=True)
            raise SystemExit(f"[오류] 게이트 검사 뒤 실제 파일 내용이 바뀜 — 적용 중단: {item['file']}")
        # 교체본을 같은 폴더에 준비한 뒤 원자적으로 바꾼다 — 쓰는 도중의 불완전한 파일이 보이지 않게(4차 검토 1번).
        tmp = _exclusive_copy(src, real.parent, real.name, real)
        try:                              # 해시 확인 중 중단돼도 임시 파일이 남지 않게(7차 검토)
            if _sha(tmp) != staged:      # 복사한 바이트 자체를 재확인(확인과 복사 사이 교체 차단)
                raise SystemExit(f"[오류] 큐의 수정본이 복사 중 바뀜 — 적용 중단: {item['file']}")
            if _sha(real) != exp:           # 백업 확인과 교체 사이의 변경도 한 번 더 확인
                raise SystemExit(f"[오류] 교체 직전 실제 파일 내용이 바뀜 — 적용 중단: {item['file']}")
        except BaseException:
            tmp.unlink(missing_ok=True)
            bak.unlink(missing_ok=True)
            raise
        try:
            _write_json_atomic(record_p, {"id": pid, "real": str(real.relative_to(ROOT)),
                                          "backup": str(bak.relative_to(ROOT)), "staged_sha256": staged,
                                          "expected_sha256": exp,
                                          "started": datetime.now().isoformat(timespec="seconds")})
            _fsync_dir(record_p.parent)
            os.replace(tmp, real)
            _fsync_dir(real.parent)
            chk = _asof()
            new_bad = (_violations(chk.stdout) - pre_bad) if _completed(chk) else {"게이트 실행 실패·중단"}
            # 끝까지 실행되지 않은 사후 검사는 실패로 봄(비교 근거 없음) — 종료코드 0이어도 결과 줄이 있어야 함
            failed = not _completed(chk) or (chk.returncode != 0 and (not pre.returncode or bool(new_bad)))
            if failed:
                _restore(bak, real)
                if chk is not None:
                    print(chk.stdout[-1500:])
                record_p.unlink(missing_ok=True)
                raise SystemExit(f"[오류] 적용 후 as-of 게이트 실패(새 위반 {len(new_bad)}건) — 백업으로 복구함: "
                                 f"{item['file']}")
            item.update(status="적용", decided_at=datetime.now().isoformat(timespec="seconds"),
                        backup=str(bak.relative_to(ROOT)))
            _write_json_atomic(pending_p, pending)
            _fsync_dir(pending_p.parent)
        except SystemExit:
            raise
        except BaseException:
            tmp.unlink(missing_ok=True)
            done = _committed(pending_p, pid)   # 큐 교체가 끝난 뒤의 예외면 되돌리지 않음(6차 검토)
            if done is False:
                try:
                    replaced = real.is_file() and _sha(real) == staged
                except OSError:
                    replaced = True             # 확인 불가 — 백업으로 되돌리는 쪽이 안전
                if replaced:                    # 교체가 실제로 일어났을 때만 되돌림(7차 검토)
                    _restore(bak, real)         # 검사기·큐 기록 예외도 되돌림
                record_p.unlink(missing_ok=True)
            elif done:
                record_p.unlink(missing_ok=True)
            # None(큐 판독 불가): 기록을 남겨 다음 실행의 복구가 판단하게 함
            raise
        record_p.unlink(missing_ok=True)
        _prune()
        print(f"[완료] {pid} → {item['status']}")
        return 0
    _write_json_atomic(pending_p, pending)
    print(f"[완료] {pid} → {item['status']}")
    return 0


def recover_only() -> int:
    """러너가 모든 작업 전에 부르는 복구 — 중단된 적용의 교체본을 다른 작업이 읽지 않게(7차 검토)."""
    lock = _lock(WORK / "queue")
    try:
        _recover_unfinished(WORK / "queue" / RECORD_NAME)
    finally:
        if lock is not None:
            lock.close()
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--recover"]:
        sys.exit(recover_only())
    if len(sys.argv) < 2:
        raise SystemExit("[오류] 사용법: codex_apply.py <제안ID> [--reject]")
    sys.exit(main(sys.argv[1], "--reject" in sys.argv))
