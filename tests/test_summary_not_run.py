"""05:35 일별 파이프라인이 통째로 건너뛰어진 날(2026-12-13) — 메일이 '정상 가동'으로 나가지 않아야 함."""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import date, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pipeline_summary as ps  # noqa: E402


@pytest.fixture()
def logs(tmp_path, monkeypatch):
    monkeypatch.setattr(ps, "LOGS", tmp_path)
    return tmp_path


def _log(d: Path, job: str) -> None:
    f = d / f"{job}_{time.strftime('%Y%m%d_%H%M%S')}.json"
    f.write_text(json.dumps({"job": job, "failed": [], "steps": [{"step": job, "returncode": 0, "seconds": 1}]}))
    os.utime(f, None)


def test_market_job_logs_do_not_count_when_pipeline_never_started(logs):
    _log(logs, "digest")             # 05:00 시장 작업이 같은 이름으로 남긴 로그
    _log(logs, "drive_upload")
    res = ps._fresh_results(datetime.now())
    assert set(res) == set(ps.PIPELINE_JOBS)
    assert all(d.get("not_run") for d in res.values())


def test_missing_later_steps_are_flagged(logs):
    _log(logs, "collect_free")
    res = ps._fresh_results(datetime.now())
    assert not res["collect_free"].get("failed")
    assert res["g1_report"].get("not_run")


def test_subject_collapses_not_run_steps():
    import daily_email
    res = {j: ps._not_run(j) for j in ps.PIPELINE_JOBS}
    subj = daily_email._subject(res, date(2026, 12, 13), [])
    assert "미실행 15단계" in subj and "정상 가동" not in subj
