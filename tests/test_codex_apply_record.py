"""승인 제안 적용의 복구 가능성(5차 검토 6번) — 배타적 임시 파일·권한 유지·적용 기록·새 위반만 되돌림."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import codex_apply  # noqa: E402

PID = "2026-12-14-D1"
NAME = "x.parquet"


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    root, work = tmp_path / "root", tmp_path / "work"
    (root / "data" / "raw").mkdir(parents=True)
    (work / "queue" / PID).mkdir(parents=True)
    real = root / "data" / "raw" / NAME
    real.write_bytes(b"OLD")
    if os.name == "posix":
        os.chmod(real, 0o640)
    (work / "queue" / PID / NAME).write_bytes(b"NEW")
    pending = [{"id": PID, "kind": "data", "file": NAME, "status": "승인 대기",
                "staged_sha256": _sha(b"NEW"), "expected_sha256": _sha(b"OLD")}]
    (work / "queue" / "pending.json").write_text(json.dumps(pending), encoding="utf-8")
    monkeypatch.setattr(codex_apply, "ROOT", root)
    monkeypatch.setattr(codex_apply, "WORK", work)
    monkeypatch.setattr(codex_apply, "BACKUP", root / "data" / "snapshots" / "codex_backup")
    return {"root": root, "work": work, "real": real}


def _fake_asof(monkeypatch: pytest.MonkeyPatch, outputs: list) -> None:
    """validate_asof 호출 순서대로 (종료코드, 출력) 또는 예외를 돌려줌."""
    seq = iter(outputs)

    def run(*_a, **_k):
        o = next(seq)
        if isinstance(o, BaseException):
            raise o
        out = o[1] if len(o) > 2 and o[2] == "raw" else o[1] + "\n[결과] 끝\n" + ("[통과] ok" if o[0] == 0 else "[차단] 위반")  # 완주 실행 출력
        return subprocess.CompletedProcess(args=[], returncode=o[0], stdout=out, stderr="")
    monkeypatch.setattr(codex_apply.subprocess, "run", run)


def _status(env: dict) -> str:
    return json.loads((env["work"] / "queue" / "pending.json").read_text(encoding="utf-8"))[0]["status"]


def _leftovers(env: dict) -> list[str]:
    return [p.name for p in (env["root"] / "data" / "raw").iterdir() if p.name != NAME]


def test_apply_success_keeps_mode_and_clears_record(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_asof(monkeypatch, [(0, "ok"), (0, "ok")])
    assert codex_apply.main(PID, False) == 0
    assert env["real"].read_bytes() == b"NEW"
    assert _status(env) == "적용"
    assert not (env["work"] / "queue" / codex_apply.RECORD_NAME).exists()
    assert _leftovers(env) == []
    if os.name == "posix":
        assert (env["real"].stat().st_mode & 0o777) == 0o640


def test_new_violation_rolls_back_even_if_precheck_failed(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_asof(monkeypatch, [(1, "  🚨 a.parquet: 위반"), (1, "  🚨 a.parquet: 위반\n  🚨 x.parquet: 새 위반")])
    with pytest.raises(SystemExit):
        codex_apply.main(PID, False)
    assert env["real"].read_bytes() == b"OLD"
    assert _status(env) == "승인 대기"
    assert not (env["work"] / "queue" / codex_apply.RECORD_NAME).exists()


def test_preexisting_violations_only_do_not_block(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_asof(monkeypatch, [(1, "  🚨 a.parquet: 위반"), (1, "  🚨 a.parquet: 위반")])
    assert codex_apply.main(PID, False) == 0
    assert env["real"].read_bytes() == b"NEW"


def test_crashed_postcheck_rolls_back_even_if_precheck_failed(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    """사후 검사가 결과 줄 없이 죽으면(위반 줄 비교 근거 없음) 되돌림(6차 검토)."""
    _fake_asof(monkeypatch, [(1, "  🚨 a.parquet: 위반"), (1, "Traceback ...", "raw")])
    with pytest.raises(SystemExit):
        codex_apply.main(PID, False)
    assert env["real"].read_bytes() == b"OLD"


def test_crashed_precheck_changes_nothing(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_asof(monkeypatch, [(1, "Traceback ...", "raw")])
    with pytest.raises(SystemExit):
        codex_apply.main(PID, False)
    assert env["real"].read_bytes() == b"OLD" and _leftovers(env) == []


def test_validator_error_after_replace_rolls_back(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_asof(monkeypatch, [(0, "ok"), OSError("검사기 없음")])
    with pytest.raises(SystemExit):
        codex_apply.main(PID, False)
    assert env["real"].read_bytes() == b"OLD"
    assert _status(env) == "승인 대기"


def test_precheck_error_changes_nothing(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_asof(monkeypatch, [OSError("검사기 없음")])
    with pytest.raises(SystemExit):
        codex_apply.main(PID, False)
    assert env["real"].read_bytes() == b"OLD"
    assert _leftovers(env) == []


def _interrupted(env: dict, status: str) -> None:
    """교체는 끝났으나 기록 삭제 전에 멈춘 상태를 재현."""
    bak = env["root"] / "data" / "snapshots" / "codex_backup" / "2026-12-14" / PID / NAME
    bak.parent.mkdir(parents=True)
    bak.write_bytes(b"OLD")
    env["real"].write_bytes(b"NEW")
    rec = {"id": PID, "real": f"data/raw/{NAME}", "backup": str(bak.relative_to(env["root"])),
           "staged_sha256": _sha(b"NEW"), "expected_sha256": _sha(b"OLD")}
    (env["work"] / "queue" / codex_apply.RECORD_NAME).write_text(json.dumps(rec), encoding="utf-8")
    p = env["work"] / "queue" / "pending.json"
    pend = json.loads(p.read_text(encoding="utf-8"))
    pend[0]["status"] = status
    p.write_text(json.dumps(pend), encoding="utf-8")


def test_recovery_restores_unrecorded_apply(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    _interrupted(env, "승인 대기")
    _fake_asof(monkeypatch, [])
    with pytest.raises(SystemExit):       # 복구 뒤 '반려'가 아니라 일반 실행 — 승인 대기라 다시 진행 가능
        codex_apply.main("없는-ID", False)
    assert env["real"].read_bytes() == b"OLD"
    assert not (env["work"] / "queue" / codex_apply.RECORD_NAME).exists()


def test_recovery_with_unreadable_queue_keeps_record(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    _interrupted(env, "적용")
    (env["work"] / "queue" / "pending.json").write_text("{깨짐", encoding="utf-8")
    with pytest.raises(SystemExit):
        codex_apply.main(PID, False)
    assert env["real"].read_bytes() == b"NEW"                     # 판단 불가 — 되돌리지 않음
    assert (env["work"] / "queue" / codex_apply.RECORD_NAME).exists()


def test_recovery_keeps_completed_apply(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    _interrupted(env, "적용")
    _fake_asof(monkeypatch, [])
    with pytest.raises(SystemExit):
        codex_apply.main("없는-ID", False)
    assert env["real"].read_bytes() == b"NEW"
    assert not (env["work"] / "queue" / codex_apply.RECORD_NAME).exists()


def test_recover_only_restores_and_noops(env: dict) -> None:
    """러너 작업 전 복구 — 기록이 없으면 아무것도 안 하고, 중단 기록이 있으면 되돌린다(7차 검토)."""
    assert codex_apply.recover_only() == 0 and env["real"].read_bytes() == b"OLD"
    _interrupted(env, "승인 대기")
    assert codex_apply.recover_only() == 0
    assert env["real"].read_bytes() == b"OLD"
    assert not (env["work"] / "queue" / codex_apply.RECORD_NAME).exists()
