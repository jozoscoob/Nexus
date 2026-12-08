"""메일 요약 줄 보존 — 긴 요약이 tail 절단으로 '요약 생성 실패' 메일이 되던 결함(2026-12-08) 회귀 방지."""
import importlib.util
import json
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def jobs():
    path = Path(__file__).resolve().parents[1] / "docker" / "jobs.py"
    spec = importlib.util.spec_from_file_location("nexus_jobs", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _n8n_parse(tail: str) -> dict:
    """n8n '요약 파싱' 노드(build_n8n_workflows.SUMMARY_PARSE)와 같은 규칙."""
    line = next((l for l in reversed(tail.split("\n")) if l.startswith("__SUMMARY__")), None)
    return json.loads(line[11:]) if line else {"subject": "[Nexus] ⚠️ 요약 생성 실패", "failed": True}


def test_long_summary_survives_tail(jobs):
    body = "\n".join(f"- 항목 {i}: " + "가" * 80 for i in range(120))   # 본문 > TAIL_CHARS
    summary = {"subject": "[Nexus] Daily report", "body": body, "failed": False, "steps": 15}
    out = body + "\n__SUMMARY__" + json.dumps(summary, ensure_ascii=False) + "\n"
    assert len(out) > 2 * jobs.TAIL_CHARS
    parsed = _n8n_parse(jobs._tail(out))
    assert parsed["subject"] == "[Nexus] Daily report"
    assert parsed["body"] == body


def test_plain_output_keeps_last_chars(jobs):
    out = "x" * (jobs.TAIL_CHARS + 500) + "끝"
    assert jobs._tail(out) == out[-jobs.TAIL_CHARS:]
