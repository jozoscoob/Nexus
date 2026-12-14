"""Codex 검증 '입력 무변경 건너뛰기'(2026-12-12) — 같은 입력은 재실행 없이 직전 결과 복원, 바뀌면 재실행."""
from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def verifier(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_WORK", str(tmp_path))
    sys.path.insert(0, str(ROOT / "scripts"))
    mod = importlib.reload(importlib.import_module("codex_verifier"))
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        (tmp_path / "out" / "process" / "findings.json").write_text("[]", encoding="utf-8")

        class P:
            returncode, stdout, stderr = 0, "표 없음", ""
        return P()
    monkeypatch.setattr(mod, "_codex_ready", lambda: True)
    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    code = tmp_path / "code.py"
    code.write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "inputs" / "stage" / "process").mkdir(parents=True)
    (tmp_path / "inputs" / "stage" / "process" / "a.md").write_text("v1", encoding="utf-8")
    mf = {"stage": "process", "date": "2026-12-12", "checks": "c", "code": [str(code)]}
    (tmp_path / "inputs" / "manifest_process.json").write_text(json.dumps(mf), encoding="utf-8")
    return mod, calls, tmp_path, code, mf


def test_same_input_skips_and_restores(verifier):
    mod, calls, work, _code, mf = verifier
    assert mod.run("process") == 0 and len(calls) == 1
    assert "all (no earlier review)" in calls[0][-1]
    mf["date"] = "2026-12-13"                       # 날짜만 바뀜 → 무변경
    (work / "inputs" / "manifest_process.json").write_text(json.dumps(mf), encoding="utf-8")
    assert mod.run("process") == 0 and len(calls) == 1
    rep = (work / "out" / "process" / "report.md").read_text(encoding="utf-8")
    assert "재검토 생략" in rep and (work / "out" / "process" / "findings.json").is_file()


def test_changed_input_or_code_reruns(verifier, monkeypatch):
    mod, calls, work, code, _mf = verifier
    mod.run("process")
    (work / "inputs" / "stage" / "process" / "a.md").write_text("v2", encoding="utf-8")
    mod.run("process")
    assert len(calls) == 2 and "CODE CHANGED since the last successful review of this stage: none" in calls[1][-1]
    code.write_text("x = 2\n", encoding="utf-8")
    mod.run("process")
    assert len(calls) == 3 and str(code) in calls[2][-1]
    monkeypatch.setenv("CODEX_FORCE_PROCESS", "1")
    mod.run("process")
    assert len(calls) == 4


def test_failed_run_is_not_remembered(verifier, monkeypatch):
    mod, calls, work, _code, _mf = verifier

    def fail(cmd, **kw):
        calls.append(cmd)

        class P:
            returncode, stdout, stderr = 1, "", "오류"
        return P()
    monkeypatch.setattr(mod.subprocess, "run", fail)
    assert mod.run("process") == 1
    assert mod.run("process") == 1 and len(calls) == 2   # 실패는 기억하지 않아 다시 실행


def test_incomplete_output_is_not_remembered(verifier, monkeypatch):
    mod, calls, work, _code, _mf = verifier

    def no_findings(cmd, **kw):                       # 종료 코드 0이지만 필수 산출물 없음
        calls.append(cmd)

        class P:
            returncode, stdout, stderr = 0, "", ""
        return P()
    monkeypatch.setattr(mod.subprocess, "run", no_findings)
    mod.run("process")
    mod.run("process")
    assert len(calls) == 2


def test_forced_run_refreshes_cache(verifier, monkeypatch):
    mod, calls, work, _code, _mf = verifier
    mod.run("process")
    monkeypatch.setenv("CODEX_FORCE_PROCESS", "1")
    mod.run("process")
    monkeypatch.delenv("CODEX_FORCE_PROCESS")
    mod.run("process")                                # 강제 실행 결과가 기억돼 복원
    assert len(calls) == 2
    meta = json.loads((work / "out" / "_state" / "process" / "meta.json").read_text(encoding="utf-8"))
    assert meta["fingerprint"]


def test_empty_summarize_never_calls_codex_even_forced(verifier, monkeypatch):
    mod, calls, work, _code, _mf = verifier
    (work / "inputs" / "manifest_summarize.json").write_text(json.dumps({"documents": []}), encoding="utf-8")
    monkeypatch.setenv("CODEX_FORCE_SUMMARIZE", "1")
    monkeypatch.setattr(mod, "_codex_ready", lambda: False)    # CLI 확인보다 빈 요약 처리가 먼저
    assert mod.run("summarize") == 0 and calls == []


def test_valid_run_marks_validated_and_invalid_run_fails(verifier, monkeypatch):
    """12-13 검토 3번: 산출물 확인을 통과한 실행만 .validated 표지 — 깨진 산출물은 종료 코드 1."""
    mod, calls, work, _code, _mf = verifier
    assert mod.run("process") == 0 and (work / "out" / "process" / ".validated").is_file()

    def scalar(cmd, **kw):
        calls.append(cmd)
        (work / "out" / "process" / "findings.json").write_text("null", encoding="utf-8")

        class P:
            returncode, stdout, stderr = 0, "", ""
        return P()
    monkeypatch.setattr(mod.subprocess, "run", scalar)
    monkeypatch.setenv("CODEX_FORCE_PROCESS", "1")
    assert mod.run("process") == 1
    assert not (work / "out" / "process" / ".validated").exists()


def test_stale_output_is_not_reused_when_codex_writes_nothing(verifier, monkeypatch):
    mod, calls, work, _code, _mf = verifier
    mod.run("process")                                    # findings.json 남음

    def nothing(cmd, **kw):
        calls.append(cmd)

        class P:
            returncode, stdout, stderr = 0, "", ""
        return P()
    monkeypatch.setattr(mod.subprocess, "run", nothing)
    monkeypatch.setenv("CODEX_FORCE_PROCESS", "1")
    assert mod.run("process") == 1                        # 묵은 findings.json으로 통과하지 않음


def test_interrupted_state_swap_recovers_previous_generation(verifier):
    mod, calls, work, _code, _mf = verifier
    mod.run("process")
    st = work / "out" / "_state"
    (st / "process").rename(st / "process.old")          # 교체 도중 끊긴 상태 재현
    assert mod._load_state("process").get("fingerprint")


def test_corrupt_cache_is_not_restored(verifier):
    mod, calls, work, _code, _mf = verifier
    mod.run("process")
    (work / "out" / "_state" / "process" / "out" / "findings.json").write_text("{bad", encoding="utf-8")
    mod.run("process")
    assert len(calls) == 2                                # 손상 캐시는 복원하지 않고 재실행


def test_output_schema_rejects_null_items_and_dict_findings(tmp_path):
    """12-13 3차 검토 5번: [null]·{}는 '제안 없음'으로 통과하지 않음, 시맨틱은 세 목록 키 필수."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import codex_verifier as v
    out = tmp_path / "o"
    out.mkdir()
    (out / "proposals.json").write_text("[null]", encoding="utf-8")
    assert v._outputs_valid("data", out, {})[0] is False
    (out / "proposals.json").write_text('[{"file": "a.parquet"}]', encoding="utf-8")       # 필수 필드 누락
    assert v._outputs_valid("data", out, {})[0] is False
    ok = [{"file": "a.parquet", "problem": "p", "severity": "참고", "staging_written": False}]
    (out / "proposals.json").write_text(json.dumps(ok, ensure_ascii=False), encoding="utf-8")
    assert v._outputs_valid("data", out, {})[0] is False          # fix·reason_ko·purpose_ko 누락(5차 검토 9번)
    ok = [{**ok[0], "fix": "f", "reason_ko": "이유", "purpose_ko": "목적"}]
    (out / "proposals.json").write_text(json.dumps(ok, ensure_ascii=False), encoding="utf-8")
    assert v._outputs_valid("data", out, {})[0] is True
    code = [{**ok[0], "kind": "code", "file": "src/pipeline/x.py"}]   # 코드 지적 형식(5차 검토 10번)
    (out / "proposals.json").write_text(json.dumps(code, ensure_ascii=False), encoding="utf-8")
    assert v._outputs_valid("data", out, {})[0] is True
    (out / "proposals.json").write_text(json.dumps([{**code[0], "staging_written": True}], ensure_ascii=False),
                                        encoding="utf-8")
    assert v._outputs_valid("data", out, {})[0] is False          # 코드 지적은 수정본을 쓸 수 없음
    (out / "findings.json").write_text("{}", encoding="utf-8")
    assert v._outputs_valid("process", out, {})[0] is False
    (out / "findings.json").write_text("[{}]", encoding="utf-8")                              # 빈 객체 항목
    assert v._outputs_valid("process", out, {})[0] is False
    f1 = [{"check": "a", "file": "x", "severity": "높음", "finding": "f", "evidence": "x:1"}]
    (out / "findings.json").write_text(json.dumps(f1, ensure_ascii=False), encoding="utf-8")
    assert v._outputs_valid("process", out, {})[0] is True
    (out / "proposals.yaml").write_text("{}", encoding="utf-8")
    assert v._outputs_valid("semantic", out, {})[0] is False
    (out / "proposals.yaml").write_text("entity_proposals: []\ncausal_chain_proposals: []\nmapping_gaps: []\n",
                                        encoding="utf-8")
    assert v._outputs_valid("semantic", out, {})[0] is True
    (out / "proposals.yaml").write_text("entity_proposals: [null]\ncausal_chain_proposals: []\nmapping_gaps: []\n",
                                        encoding="utf-8")
    assert v._outputs_valid("semantic", out, {})[0] is False
    for bad_id in ("true", "'  '", "[1]"):                          # id·근거는 비어 있지 않은 문자열만
        (out / "proposals.yaml").write_text(
            f"entity_proposals: [{{id: {bad_id}, proposal: p, evidence_file: f, evidence_quote: q}}]\n"
            "causal_chain_proposals: []\nmapping_gaps: []\n", encoding="utf-8")
        assert v._outputs_valid("semantic", out, {})[0] is False, bad_id
    (out / "proposals.yaml").write_bytes(b"entity_proposals: [\xff]\n")   # 잘못된 UTF-8 → 예외 없이 무효
    assert v._outputs_valid("semantic", out, {})[0] is False


def test_undecodable_cache_is_cache_miss(verifier):
    """캐시 판독·디코딩 오류는 예외가 아니라 재검토(5차 검토 9번)."""
    mod, calls, work, _code, _mf = verifier
    mod.run("process")
    (work / "out" / "_state" / "process" / "out" / "report.md").write_bytes(b"\xff\xfe\xfa")
    mod.run("process")
    assert len(calls) == 2


def test_wrong_type_cache_meta_is_cache_miss(verifier):
    mod, calls, work, _code, _mf = verifier
    mod.run("process")
    (work / "out" / "_state" / "process" / "meta.json").write_text('{"fingerprint": 1, "code": []}',
                                                                    encoding="utf-8")
    assert mod._load_state("process") == {}


def test_summarize_manifest_without_documents_key_fails(verifier):
    mod, calls, work, _code, _mf = verifier
    (work / "inputs" / "manifest_summarize.json").write_text("{}", encoding="utf-8")
    assert mod.run("summarize") == 1 and calls == []


def test_fingerprint_ignores_rule_run_id(verifier):
    """같은 판정이면 실행 ID만 달라도 같은 지문(3차 검토 13번) — 같은 날 재사용 가능."""
    mod, calls, work, _code, mf = verifier
    (work / "inputs" / "public").mkdir(parents=True)
    rr = work / "inputs" / "rule_results.json"
    rr.write_text(json.dumps({"valid": True, "run_id": "a", "connectors": []}), encoding="utf-8")
    f1 = mod._fingerprint("data", mf, "p")
    rr.write_text(json.dumps({"valid": True, "run_id": "b", "connectors": []}), encoding="utf-8")
    assert mod._fingerprint("data", mf, "p") == f1
    rr.write_text(json.dumps({"valid": False, "run_id": "b", "connectors": []}), encoding="utf-8")
    assert mod._fingerprint("data", mf, "p") != f1


def test_remote_attests_only_successful_run(tmp_path, monkeypatch):
    """증명은 러너(codex_remote)가 검증기 성공 응답 뒤에만 쓴다 — 실패·연결 불가면 이전 증명도 지운다."""
    import hashlib
    import types
    monkeypatch.setenv("CODEX_WORK_HOST", str(tmp_path))
    monkeypatch.setenv("NEXUS_JOB_RUN_ID", "job_9")
    sys.path.insert(0, str(ROOT / "scripts"))
    cr = importlib.reload(importlib.import_module("codex_remote"))
    out = tmp_path / "out" / "data"
    out.mkdir(parents=True)
    (tmp_path / "staging" / "public").mkdir(parents=True)
    (tmp_path / "staging" / "public" / "a.parquet").write_bytes(b"fix")
    (out / "proposals.json").write_text(json.dumps([{"file": "a.parquet", "staging_written": True},
                                                    {"file": "/a.parquet", "staging_written": True},
                                                    {"file": "b.parquet", "staging_written": False}]),
                                        encoding="utf-8")
    (tmp_path / "staging" / "public" / "b.parquet").write_bytes(b"old")   # 이번 실행이 쓰지 않은 파일
    (out / ".validated").write_text("x", encoding="utf-8")
    body = {"failed": [], "steps": []}
    resp = {"code": 200}
    monkeypatch.setattr(cr.httpx, "post",
                        lambda *a, **k: types.SimpleNamespace(status_code=resp["code"], json=lambda: body))
    assert cr.main("data") == 0
    att = json.loads((tmp_path / "attest" / "data.json").read_text(encoding="utf-8"))
    # 선행 '/' 경로·staging_written=False 파일은 증명에 묶이지 않음(4차 검토 3번)
    assert att["run_id"] == "job_9" and att["staged"] == {"a.parquet": hashlib.sha256(b"fix").hexdigest()}
    for bad in ({"steps": []}, {"failed": False, "steps": []}, {"failed": "", "steps": []}):   # 필드 누락·형식 상이
        body.clear()
        body.update(bad)
        assert cr.main("data") == 1, bad
        assert not (tmp_path / "attest" / "data.json").exists()
    body.clear()
    body.update({"failed": [], "steps": []})
    resp["code"] = 202                                        # 200이 아닌 응답은 성공 아님
    assert cr.main("data") == 1
    resp["code"] = 200
    assert cr.main("data") == 0
    body["failed"] = ["x"]
    assert cr.main("data") == 1 and not (tmp_path / "attest" / "data.json").exists()
