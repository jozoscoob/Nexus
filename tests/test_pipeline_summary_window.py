"""요약의 '이번 실행' 범위 — 실행 몇 시간 뒤 다시 만들어도 오늘 아침 실행을 읽어야 한다(12-10 재발송 0단계 회귀)."""
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pipeline_summary as ps  # noqa: E402


def _log(d: Path, job: str, when: datetime, failed=()):
    f = d / f"{job}_{when:%Y%m%d_%H%M%S}.json"
    f.write_text(json.dumps({"failed": list(failed), "steps": [{"seconds": 60}]}), encoding="utf-8")
    os.utime(f, (when.timestamp(), when.timestamp()))


def test_resend_hours_later_reads_morning_run(tmp_path, monkeypatch):
    monkeypatch.setattr(ps, "LOGS", tmp_path)
    now = datetime.now().replace(hour=20, minute=6, second=0, microsecond=0)
    morning = now.replace(hour=6, minute=17)
    _log(tmp_path, "collect_free", morning)
    _log(tmp_path, "g1_report", morning + timedelta(hours=1))
    _log(tmp_path, "drive_upload", morning + timedelta(hours=1, minutes=18), failed=["x"])
    _log(tmp_path, "baseline", morning - timedelta(days=1))   # 어제 실행 — 들어오면 안 됨
    res = ps._fresh_results(now)
    assert set(res) == {"collect_free", "g1_report", "drive_upload"}


def test_no_run_today_falls_back_to_recent_window(tmp_path, monkeypatch):
    monkeypatch.setattr(ps, "LOGS", tmp_path)
    now = datetime.now().replace(hour=20, minute=0, second=0, microsecond=0)
    _log(tmp_path, "collect_free", now - timedelta(days=1))
    _log(tmp_path, "g1_report", now - timedelta(hours=1))
    assert set(ps._fresh_results(now)) == {"g1_report"}
