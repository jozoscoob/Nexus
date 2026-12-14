"""규칙 먼저·LLM 보조(2026-12-12) — 규칙 실패 파일은 LLM 수정본을 자동 적용하지 않고, 반복 제안만 규칙 후보가 된다."""
from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


@pytest.fixture()
def gate(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_WORK_HOST", str(tmp_path))
    monkeypatch.setenv("NEXUS_JOB_RUN_ID", "job_1")
    import codex_gate
    return importlib.reload(codex_gate)


def _write_rules(tmp_path, body, run_id="job_1"):
    """게이트는 러너 전용 attest/rule_digests.json을 읽는다(3차 검토 7번 — Codex 입력에는 해시 없음)."""
    (tmp_path / "attest").mkdir(exist_ok=True)
    if isinstance(body, dict):
        body = {"run_id": run_id, **body}
    (tmp_path / "attest" / "rule_digests.json").write_text(
        body if isinstance(body, str) else json.dumps(body), encoding="utf-8")


def test_rule_state_uses_relative_paths(gate, tmp_path):
    _write_rules(tmp_path, {"valid": True, "connectors": [
        {"file": "a_20261212.parquet", "status": "REJECTED"},
        {"file": "sub/b.parquet", "status": "PASS", "sha256": "h1"},
        {"file": "c.parquet", "status": "READ_ERROR"},
        {"file": "d.parquet", "status": "WARNING", "sha256": "h2"},
        {"file": "e.parquet", "status": "PASS"},             # 해시 없는 PASS는 확인 불가 — checked에서 빠짐
        {"file": "f.parquet", "status": "FAIL"},             # 알 수 없는 상태는 실패로
        {"file": "g.parquet", "status": "PASS", "sha256": "h3"},
        {"file": "g.parquet", "status": "REJECTED", "sha256": "h3"}]})   # 상충 판정 → 실패
    st = gate._rule_state()
    assert st["valid"] and st["failed"] == {"a_20261212.parquet", "c.parquet", "f.parquet", "g.parquet"}
    assert st["checked"] == {"sub/b.parquet": "h1", "d.parquet": "h2"}
    assert "b.parquet" not in st["checked"]          # 이름만 같은 다른 폴더 파일과 구분


def test_missing_broken_or_invalid_rule_results_fail_closed(gate, tmp_path):
    assert gate._rule_state() == {"valid": False, "failed": set(), "checked": {}}
    _write_rules(tmp_path, "{broken")
    assert gate._rule_state()["valid"] is False
    _write_rules(tmp_path, {"valid": False, "connectors": [{"file": "x.parquet", "status": "PASS"}]})
    assert gate._rule_state() == {"valid": False, "failed": set(), "checked": {}}
    _write_rules(tmp_path, {"valid": True, "connectors": None})          # 목록이 아니면 닫힘
    assert gate._rule_state()["valid"] is False
    _write_rules(tmp_path, {"valid": True, "connectors": []}, run_id="job_old")   # 다른 실행의 기록 → 닫힘
    assert gate._rule_state()["valid"] is False


def test_prepare_rule_results_rejects_stale_report(tmp_path, monkeypatch):
    import os
    import codex_prepare as cp
    monkeypatch.setattr(cp, "ROOT", tmp_path)
    d = tmp_path / "reports" / "data_quality"
    d.mkdir(parents=True)
    from datetime import date
    f = d / f"dq_report_{date.today()}.json"
    (tmp_path / "data" / "raw").mkdir(parents=True)
    rep = {"overall_status": "PASS", "run_id": "job_1", "connectors": [
        {"connector": "x", "file": "data/raw/x_20261212.parquet", "status": "PASS", "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
         "dimensions": {"accuracy": 1.0}, "checks_done": ["value_range"]},
        {"connector": "y", "file": "metadata/raw/y.parquet", "status": "PASS", "dimensions": {}, "checks_done": []}]}
    f.write_text(json.dumps(rep), encoding="utf-8")
    monkeypatch.setattr(cp, "_restricted", lambda p: False)
    monkeypatch.setenv("NEXUS_JOB_RUN_ID", "job_1")
    r = cp._rule_results()
    assert r["valid"] and r["connectors"][0]["file"] == "x_20261212.parquet"
    assert r["connectors"][0]["checks_done"] == ["value_range"] and r["connectors"][0]["sha256"] == "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    r2 = cp._rule_results({"x_20261212.parquet": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"})          # Codex에 넘긴 사본이 다르면 해시 무효
    assert r2["connectors"][0]["sha256"] is None and r2["connectors"][0]["checks_done"] == []   # 범위도 비움
    r3 = cp._rule_results({})                                       # 사본 해시가 없으면(미복사·제한) 범위도 비움
    assert r3["connectors"][0]["sha256"] is None and r3["connectors"][0]["checks_done"] == []
    assert r["connectors"][1]["file"] is None                       # data/raw 밖 경로는 매핑 불가(부분 문자열 아님)
    monkeypatch.setenv("NEXUS_JOB_RUN_ID", "job_2")                  # 다른 실행의 보고서 → 무효
    assert cp._rule_results()["valid"] is False
    monkeypatch.setenv("NEXUS_JOB_RUN_ID", "job_1")
    f.write_text(json.dumps({**rep, "connectors": [None]}), encoding="utf-8")   # 형식 오류 → 예외 없이 무효
    assert cp._rule_results()["valid"] is False
    for bad in ({"status": "PASSED"}, {"dimensions": None}, {"sha256": "abc"},   # 상태 enum·차원·해시 형식
                {"checks_done": ["dimension_x"]}, {"checks_done": "value_range"},
                {"checks_done": None}, {"value_range_columns": "value"}, {"value_range_columns": 5}):
        c0 = {**rep["connectors"][0], **bad}
        f.write_text(json.dumps({**rep, "connectors": [c0]}), encoding="utf-8")
        assert cp._rule_results()["valid"] is False, bad
    agg = {"connector": "EXPECTED_ARTIFACTS", "status": "REJECTED", "dimensions": ["x"]}   # 파일 없는 집계 행도 형식 검사
    f.write_text(json.dumps({**rep, "connectors": [agg]}), encoding="utf-8")
    assert cp._rule_results()["valid"] is False
    f.write_text(json.dumps(rep), encoding="utf-8")
    old = f.stat().st_mtime - cp.RULES_MAX_AGE_S - 60
    os.utime(f, (old, old))
    assert cp._rule_results()["valid"] is False


def test_rule_proposal_becomes_candidate_only_after_three_distinct_days(gate, tmp_path):
    q = tmp_path / "queue"
    q.mkdir()
    prop = [{"file": "x.parquet", "rule_proposal": {"name": "Max_Jump", "logic": "abs(pct) > 0.3",
                                                     "threshold": 0.3, "families": ["x"]}}]
    assert gate.track_rule_proposals(prop, "2026-12-10", q) == []
    assert gate.track_rule_proposals(prop, "2026-12-10", q) == []      # 같은 날 재실행은 1회로 셈
    assert gate.track_rule_proposals(prop, "2026-12-11", q) == []
    cands = gate.track_rule_proposals(prop, "2026-12-12", q)
    assert [c["name"] for c in cands] == ["max_jump"]
    assert cands[0]["days"] == ["2026-12-10", "2026-12-11", "2026-12-12"]


def test_old_proposals_fall_out_of_window(gate, tmp_path):
    q = tmp_path / "queue"
    q.mkdir()
    prop = [{"rule_proposal": {"name": "r"}}]
    for d in ("2026-11-28", "2026-11-29"):                              # 14일 창(오늘 포함) 밖
        gate.track_rule_proposals(prop, d, q)
    assert gate.track_rule_proposals(prop, "2026-12-12", q) == []
    for d in ("2026-11-30", "2026-12-01"):                              # 창 안(오늘 포함 14개 날짜)
        gate.track_rule_proposals(prop, d, q)
    assert len(gate.track_rule_proposals(prop, "2026-12-12", q)) == 1


def test_restored_and_different_definitions_do_not_count(gate, tmp_path):
    q = tmp_path / "queue"
    q.mkdir()
    a = [{"rule_proposal": {"name": "jump", "logic": "x > 1", "threshold": 1}}]
    b = [{"rule_proposal": {"name": "jump", "logic": "x > 5", "threshold": 5}}]
    gate.track_rule_proposals(a, "2026-12-10", q)
    gate.track_rule_proposals(b, "2026-12-11", q)                       # 이름만 같고 정의가 다름
    assert gate.track_rule_proposals(a, "2026-12-12", q, record=False) == []   # 복원된 날은 세지 않음
    assert gate.track_rule_proposals(a, "2026-12-12", q) == []


def test_c08_latest_only_keeps_newest_file_per_family():
    from src.pipeline.validators.c08_dq_validator import _latest_per_family
    files = ["data/raw/geointel_20261210.parquet", "data/raw/geointel_20261212.parquet",
             "data/raw/geointel.parquet", "data/raw/wasde_historical.parquet",
             "data/raw/sub/geointel_20261201.parquet"]
    assert _latest_per_family(files) == sorted(["data/raw/geointel_20261212.parquet",
                                                "data/raw/geointel.parquet",          # 날짜 없는 파일은 독립
                                                "data/raw/wasde_historical.parquet",
                                                "data/raw/sub/geointel_20261201.parquet"])


def test_c08_records_checks_only_where_they_ran(tmp_path):
    """검사 ID·범위 열은 검사가 실제 실행된 자리에서만 기록(5차 검토 8번) — 값이 전부 결측인 범위 열은 미실행."""
    import pandas as pd
    from src.pipeline.validators.c08_dq_validator import _validate_connector
    f = tmp_path / "economic_indicators_20261214.parquet"
    pd.DataFrame({"indicator_code": ["A"] * 3, "value": [float("nan")] * 3,
                  "other": [1.0, 2.0, 3.0]}).to_parquet(f)
    r = _validate_connector(str(f))
    assert "value_range" not in r["checks_done"] and r["value_range_columns"] == []
    assert "date_order" not in r["checks_done"] and "ingest_freshness" not in r["checks_done"]
    pd.DataFrame({"indicator_code": ["A"] * 3, "value": [1.0, 2.0, 3.0],
                  "price_date": pd.to_datetime(["2026-12-01", "2026-12-02", "2026-12-03"])}).to_parquet(f)
    r = _validate_connector(str(f))
    assert {"value_range", "date_order", "null_ratio", "full_row_duplicates"} <= set(r["checks_done"])
    assert r["value_range_columns"] == ["value"]
