"""Codex 제안 자동 적용 판정(승인자 상시 규칙 2026-12-07) — 설명용 열만 바뀐 수정본만 자동 적용."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import codex_gate  # noqa: E402


@pytest.fixture
def base_frame() -> pd.DataFrame:
    t = pd.Timestamp("2026-12-01", tz="UTC")
    return pd.DataFrame({"price_date": pd.to_datetime(["2026-11-28", "2026-11-29"]),
                         "indicator_code": ["DEXKOUS", "DEXKOUS"], "value": [1400.0, 1401.0],
                         "unit": ["", ""], "event_time": [t, t], "available_at": [t, t],
                         "release_time": [t, t], "source_vintage": [None, None]})


def _item(tmp_path: Path, real: pd.DataFrame, new: pd.DataFrame) -> dict:
    rp, np_ = tmp_path / "real.parquet", tmp_path / "new.parquet"
    real.to_parquet(rp)
    new.to_parquet(np_)
    fails, info = codex_gate._check(rp, np_)
    return {"gate": "불통과" if fails else "통과", **info}


def test_unit_only_change_is_auto(tmp_path: Path, base_frame: pd.DataFrame) -> None:
    new = base_frame.copy()
    new["unit"] = "KRW per USD"
    item = _item(tmp_path, base_frame, new)
    assert item["columns_changed"] == ["unit"]
    assert codex_gate._auto_ok(item)


def test_value_change_needs_approval(tmp_path: Path, base_frame: pd.DataFrame) -> None:
    new = base_frame.copy()
    new.loc[0, "value"] = 1399.0
    assert not codex_gate._auto_ok(_item(tmp_path, base_frame, new))


def test_asof_change_needs_approval(tmp_path: Path, base_frame: pd.DataFrame) -> None:
    """available_at 변경은 시점 정합(누수)에 영향 — 자동 적용 금지."""
    new = base_frame.copy()
    new["available_at"] = pd.Timestamp("2026-12-02", tz="UTC")
    assert not codex_gate._auto_ok(_item(tmp_path, base_frame, new))


def test_semantic_dedupe_drops_known_quotes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """등록부·이전 큐와 같은 근거 발췌(공백·따옴표 차이 무시)는 빼고, 같은 묶음 안의 짝은 유지."""
    reg = tmp_path / "register.yaml"
    reg.write_text("items:\n- kind: entity_proposals\n  evidence_quote: 'Romania says two ships   collided'\n",
                   encoding="utf-8")
    monkeypatch.setattr(codex_gate, "REGISTER", reg)
    queue = tmp_path / "queue"
    (queue / "2026-12-07-S").mkdir(parents=True)
    (queue / "2026-12-07-S" / "proposals.yaml").write_text(
        "causal_chain_proposals:\n- id: M-1\n  evidence_quote: 'Old quote'\n", encoding="utf-8")
    (queue / "2026-12-09-S").mkdir()
    (queue / "2026-12-09-S" / "proposals.yaml").write_text(   # 오늘 큐는 비교 대상 아님
        "entity_proposals:\n- id: X\n  evidence_quote: 'Fresh quote'\n", encoding="utf-8")
    sem = {"entity_proposals": [{"id": "E-1", "evidence_quote": "Romania says two ships\ncollided"},
                                {"id": "E-2", "evidence_quote": "Fresh quote"}],
           "causal_chain_proposals": [{"id": "C-1", "evidence_quote": "Fresh quote"},
                                      {"id": "C-2", "evidence_quote": "old QUOTE"}],
           "mapping_gaps": [{"id": "G-1", "evidence_quote": "Old quote"}]}   # 종류가 다르면 같은 발췌라도 유지
    kept, dropped = codex_gate.drop_known_quotes(sem, codex_gate.known_quotes(queue, "2026-12-09-S"))
    assert [r["id"] for r in kept["entity_proposals"]] == ["E-2"]
    assert [r["id"] for r in kept["causal_chain_proposals"]] == ["C-1"]
    assert [r["id"] for r in kept["mapping_gaps"]] == ["G-1"]
    assert sorted(d["id"] for d in dropped) == ["C-2", "E-1"]


def _gate_run(tmp_path, monkeypatch, base_frame, *, sha_ok=True, validated=True, file="x_20261212.parquet",
              att_run="job_1", staged_ok=True, restored=False, rule_run="job_1", swap_before_apply=False):
    """게이트 main() 끝까지 — 실행 ID·내용 해시·러너 증명이 모두 맞을 때만 자동 적용(12-13 검토 1·3번, 3차 1·2번)."""
    import hashlib
    import json
    import types
    monkeypatch.setenv("NEXUS_JOB_RUN_ID", "job_1")
    root, work = tmp_path / "root", tmp_path / "work"
    (root / "data" / "raw").mkdir(parents=True)
    (work / "staging" / "public").mkdir(parents=True)
    (work / "out" / "data").mkdir(parents=True)
    (work / "attest").mkdir(parents=True)
    real = root / "data" / "raw" / "x_20261212.parquet"
    base_frame.to_parquet(real)
    new = base_frame.copy()
    new["unit"] = "KRW per USD"
    stg = work / "staging" / "public" / "x_20261212.parquet"
    new.to_parquet(stg)
    sha = hashlib.sha256(real.read_bytes()).hexdigest() if sha_ok else "0" * 64
    (work / "attest" / "rule_digests.json").write_text(json.dumps({"valid": True, "run_id": rule_run, "connectors": [
        {"file": "x_20261212.parquet", "status": "PASS", "sha256": sha}]}), encoding="utf-8")
    prop = work / "out" / "data" / "proposals.json"
    prop.write_text(json.dumps([
        {"file": file, "problem": "p", "fix": "f", "severity": "참고", "staging_written": True}]),
        encoding="utf-8")
    if validated:
        staged = {"x_20261212.parquet": hashlib.sha256(stg.read_bytes()).hexdigest() if staged_ok else "1" * 64}
        (work / "attest" / "data.json").write_text(json.dumps({
            "stage": "data", "run_id": att_run, "restored": restored, "staged": {} if restored else staged,
            "output_sha256": hashlib.sha256(prop.read_bytes()).hexdigest()}), encoding="utf-8")
    applied = []
    monkeypatch.setitem(sys.modules, "codex_apply",
                        types.SimpleNamespace(main=lambda pid, dry: applied.append(pid)))
    monkeypatch.setattr(codex_gate, "ROOT", root)
    monkeypatch.setattr(codex_gate, "WORK", work)
    monkeypatch.setattr(codex_gate, "OPS", tmp_path / "ops")
    codex_gate.main()
    res = json.loads(next((tmp_path / "ops").glob("codex_proposals_*.json")).read_text(encoding="utf-8"))
    return res, applied


def test_gate_auto_applies_only_with_matching_digest(tmp_path, monkeypatch, base_frame):
    res, applied = _gate_run(tmp_path, monkeypatch, base_frame)
    assert res[0]["decision"] == "자동 적용" and applied and len(res[0]["expected_sha256"]) == 64
    assert len(res[0]["staged_sha256"]) == 64                     # 적용 시 큐 사본 재확인용(4차 검토 2번)


@pytest.mark.parametrize("bad", ["/x_20261212.parquet", "public/x_20261212.parquet", "x_20261212.parquet/",
                                 "./x_20261212.parquet", "a\\x_20261212.parquet", " x_20261212.parquet"])
def test_gate_rejects_unnormalized_paths(tmp_path, monkeypatch, base_frame, bad):
    """정규화(lstrip 등) 전에 형식을 검사 — 선행 '/'·public/ 접두사·역슬래시·공백 구간은 거부(4차 검토 3번)."""
    res, applied = _gate_run(tmp_path, monkeypatch, base_frame, file=bad)
    assert res[0]["gate"] == "불통과" and not applied


def test_no_link_file_refuses_symlinked_parent(tmp_path):
    """staging 상위 폴더가 링크면 따라가지 않음 — 링크 판정을 resolve 전 경로로(4차 검토 3번)."""
    import os
    sub = tmp_path / "elsewhere"
    sub.mkdir()
    (sub / "x.parquet").write_bytes(b"x")
    stg = tmp_path / "stg"
    stg.mkdir()
    (stg / "real").mkdir()
    (stg / "real" / "x.parquet").write_bytes(b"x")
    try:
        os.symlink(sub, stg / "d")
        os.symlink(sub / "x.parquet", stg / "f.parquet")
    except OSError:
        pytest.skip("심볼릭 링크 생성 불가")
    assert codex_gate.no_link_file(stg, "d/x.parquet") is None
    assert codex_gate.no_link_file(stg, "f.parquet") is None
    assert codex_gate.no_link_file(stg, "real/x.parquet") == stg / "real" / "x.parquet"
    assert codex_gate.no_link_file(stg, "real/none.parquet") is None


def test_gate_digest_mismatch_needs_approval(tmp_path, monkeypatch, base_frame):
    res, applied = _gate_run(tmp_path, monkeypatch, base_frame, sha_ok=False)
    assert res[0]["decision"] == "승인 필요" and not applied and "내용" in res[0]["rule_note"]


def test_gate_ignores_unattested_output(tmp_path, monkeypatch, base_frame):
    """표지 파일이 아니라 러너 증명이 기준 — 증명이 없으면 Codex 산출물을 쓰지 않음(3차 검토 2번)."""
    res, applied = _gate_run(tmp_path, monkeypatch, base_frame, validated=False)
    assert res == [] and not applied


def test_gate_ignores_attestation_from_other_run(tmp_path, monkeypatch, base_frame):
    res, applied = _gate_run(tmp_path, monkeypatch, base_frame, att_run="job_old")
    assert res == [] and not applied


def test_gate_rule_digests_from_other_run_fail_closed(tmp_path, monkeypatch, base_frame):
    res, applied = _gate_run(tmp_path, monkeypatch, base_frame, rule_run="job_old")
    assert res[0]["decision"] == "승인 필요" and not applied


def test_gate_rejects_unattested_staged_file(tmp_path, monkeypatch, base_frame):
    """공유 staging의 묵은·교체된 수정본은 증명 해시와 달라 불통과."""
    res, applied = _gate_run(tmp_path, monkeypatch, base_frame, staged_ok=False)
    assert res[0]["gate"] == "불통과" and not applied


def test_gate_restored_run_never_auto_applies(tmp_path, monkeypatch, base_frame):
    res, applied = _gate_run(tmp_path, monkeypatch, base_frame, restored=True)
    assert not applied and res[0].get("decision") != "자동 적용"


def test_gate_rejects_path_escape(tmp_path, monkeypatch, base_frame):
    res, applied = _gate_run(tmp_path, monkeypatch, base_frame, file="../../etc/passwd")
    assert res[0]["gate"] == "불통과" and not applied


def test_gate_rejects_noncanonical_path(tmp_path, monkeypatch, base_frame):
    res, applied = _gate_run(tmp_path, monkeypatch, base_frame, file="sub/../x_20261212.parquet")
    assert res[0]["gate"] == "불통과" and not applied


def test_apply_aborts_when_real_file_changed_after_rule_check(tmp_path, monkeypatch):
    """적용 직전 실제 파일 해시가 규칙이 본 해시와 다르면 아무것도 바꾸지 않고 중단(3차 검토 1번)."""
    import importlib
    import json
    monkeypatch.setenv("CODEX_WORK_HOST", str(tmp_path / "work"))
    import codex_apply
    ca = importlib.reload(codex_apply)
    root = tmp_path / "root"
    (root / "data" / "raw").mkdir(parents=True)
    real = root / "data" / "raw" / "a.parquet"
    real.write_bytes(b"swapped")
    q = tmp_path / "work" / "queue"
    (q / "P1").mkdir(parents=True)
    (q / "P1" / "a.parquet").write_bytes(b"fixed")
    (q / "pending.json").write_text(json.dumps([{"id": "P1", "kind": "data", "file": "a.parquet",
                                                 "status": "승인 대기", "expected_sha256": "0" * 64}]),
                                    encoding="utf-8")
    monkeypatch.setattr(ca, "ROOT", root)
    monkeypatch.setattr(ca, "BACKUP", tmp_path / "bak")
    monkeypatch.setattr(ca.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 0, "stdout": "[결과] 통과\n[통과] ok"})())
    with pytest.raises(SystemExit):
        ca.main("P1", False)
    assert real.read_bytes() == b"swapped"


def test_apply_aborts_when_queued_copy_differs_from_gate_check(tmp_path, monkeypatch):
    """큐 사본이 게이트가 검사한 바이트와 다르면 적용하지 않음(4차 검토 2번)."""
    import hashlib
    import importlib
    import json
    monkeypatch.setenv("CODEX_WORK_HOST", str(tmp_path / "work"))
    import codex_apply
    ca = importlib.reload(codex_apply)
    root = tmp_path / "root"
    (root / "data" / "raw").mkdir(parents=True)
    real = root / "data" / "raw" / "a.parquet"
    real.write_bytes(b"orig")
    q = tmp_path / "work" / "queue"
    (q / "P1").mkdir(parents=True)
    (q / "P1" / "a.parquet").write_bytes(b"tampered")
    (q / "pending.json").write_text(json.dumps([{
        "id": "P1", "kind": "data", "file": "a.parquet", "status": "승인 대기",
        "expected_sha256": hashlib.sha256(b"orig").hexdigest(),
        "staged_sha256": hashlib.sha256(b"fixed").hexdigest()}]), encoding="utf-8")
    monkeypatch.setattr(ca, "ROOT", root)
    monkeypatch.setattr(ca, "BACKUP", root / "bak")
    monkeypatch.setattr(ca.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 0, "stdout": "[결과] 통과\n[통과] ok"})())
    with pytest.raises(SystemExit):
        ca.main("P1", False)
    assert real.read_bytes() == b"orig"
    (q / "P1" / "a.parquet").write_bytes(b"fixed")                # 같은 바이트면 원자 교체로 적용
    ca.main("P1", False)
    assert real.read_bytes() == b"fixed" and not list(real.parent.glob(".*codex_tmp"))


def test_null_to_sentinel_string_counts_as_change(tmp_path, base_frame):
    """결측 ↔ 문자열 '<NA>'도 변경으로 잡음 — 보호 열 변경이 사라져 자동 적용되지 않게(5차 검토 3번)."""
    base = base_frame.copy()
    base["source_vintage"] = ["v1", None]                         # 같은 자료형에서 결측 → '<NA>'만 바뀜
    new = base.copy()
    new["source_vintage"] = ["v1", "<NA>"]
    item = _item(tmp_path, base, new)
    assert item["gate"] == "통과" and item["columns_changed"] == ["source_vintage"]
    assert not codex_gate._auto_ok(item)


def test_apply_requires_both_digests(tmp_path, monkeypatch):
    """기준·수정본 해시가 모두 있어야 적용 — 옛 큐 항목은 백업·검증 전에 중단(5차 검토 4번)."""
    import importlib
    import json
    monkeypatch.setenv("CODEX_WORK_HOST", str(tmp_path / "work"))
    import codex_apply
    ca = importlib.reload(codex_apply)
    root = tmp_path / "root"
    (root / "data" / "raw").mkdir(parents=True)
    (root / "data" / "raw" / "a.parquet").write_bytes(b"orig")
    q = tmp_path / "work" / "queue"
    (q / "P1").mkdir(parents=True)
    (q / "P1" / "a.parquet").write_bytes(b"fixed")
    (q / "pending.json").write_text(json.dumps([{"id": "P1", "kind": "data", "file": "a.parquet",
                                                 "status": "승인 대기"}]), encoding="utf-8")
    calls = []
    monkeypatch.setattr(ca, "ROOT", root)
    monkeypatch.setattr(ca, "BACKUP", root / "bak")
    monkeypatch.setattr(ca.subprocess, "run", lambda *a, **k: calls.append(1))
    with pytest.raises(SystemExit):
        ca.main("P1", False)
    assert not calls and not (root / "bak").exists()


def test_remote_timeout_is_failure(tmp_path, monkeypatch):
    """응답 시간 초과는 성공이 아님(원격 작업 종료 미확인) — 연결 불가만 미실행 0(5차 검토 2번)."""
    import httpx
    monkeypatch.setenv("CODEX_WORK_HOST", str(tmp_path / "work"))
    import importlib

    import codex_remote
    cr = importlib.reload(codex_remote)

    def boom(exc):
        def _post(*a, **k):
            raise exc
        return _post
    monkeypatch.setattr(cr.httpx, "post", boom(httpx.ReadTimeout("t")))
    assert cr.main("data") == 1
    monkeypatch.setattr(cr.httpx, "post", boom(httpx.ConnectError("c")))
    assert cr.main("data") == 0
