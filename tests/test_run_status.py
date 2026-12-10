"""커넥터 원천 요약 헬퍼(src/pipeline/run_status.py) 단위 테스트 — 종료 코드 불변 확인 포함."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from src.pipeline import run_status as rs


@pytest.fixture
def status_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv(rs.STATUS_DIR_ENV, str(tmp_path))
    return tmp_path


@pytest.fixture
def frames() -> dict[str, pd.DataFrame]:
    return {"ok": pd.DataFrame({"value": [1.0, 2.0, 3.0]}), "empty": pd.DataFrame()}


def _summary(status_dir: Path, connector: str) -> dict:
    files = list(status_dir.glob("connector_status_*.json"))
    assert len(files) == 1
    return json.loads(files[0].read_text(encoding="utf-8"))[connector]


def test_partial_failure_is_summarized(status_dir: Path, frames: dict, capsys) -> None:
    @rs.report_sources("demo")
    def run() -> None:
        rs.track("A", frames["ok"])
        rs.track("B", frames["empty"])
        rs.track("C", frames["empty"], optional=True)
        rs.record("D", error="HTTP 500")

    run()
    line = capsys.readouterr().out
    assert "[경고] demo 원천 요약" in line and "실패: D" in line and "행 없음: B" in line
    s = _summary(status_dir, "demo")
    assert (s["sources_ok"], s["sources_empty"], s["sources_failed"], s["sources_skipped"]) \
        == (1, 1, 1, 1)
    assert s["rows_total"] == 3 and s["run_error"] is None


def test_caught_failure_alone_stays_info(status_dir: Path, frames: dict, capsys) -> None:
    @rs.report_sources("caught")
    def run() -> None:
        rs.track("A", frames["ok"])
        rs.record("D", error="HTTP 500")               # 커넥터가 이미 [경고]를 출력한 실패

    run()
    out = capsys.readouterr().out
    assert "[정보] caught 원천 요약" in out and "실패: D" in out


def test_all_ok_logs_info(status_dir: Path, frames: dict, capsys) -> None:
    @rs.report_sources("clean")
    def run() -> None:
        rs.track("A", frames["ok"])
        rs.track("C", frames["empty"], optional=True)   # 키 미등록 보조 원천 — 경고 아님

    run()
    assert "[정보] clean 원천 요약" in capsys.readouterr().out


def test_system_exit_code_unchanged(status_dir: Path) -> None:
    @rs.report_sources("fail")
    def run() -> None:
        rs.track("A", pd.DataFrame())
        raise SystemExit(1)

    with pytest.raises(SystemExit) as exc:
        run()
    assert exc.value.code == 1
    assert _summary(status_dir, "fail")["run_error"].startswith("SystemExit")


def test_exception_propagates_and_return_value_kept(status_dir: Path) -> None:
    @rs.report_sources("boom")
    def run() -> None:
        raise RuntimeError("전량 결측")

    @rs.report_sources("ret")
    def run_ret() -> int:
        return 7

    with pytest.raises(RuntimeError):
        run()
    assert run_ret() == 7
    data = json.loads(next(status_dir.glob("*.json")).read_text(encoding="utf-8"))
    assert set(data) == {"boom", "ret"}            # 같은 날 파일에 커넥터별 병합


def test_record_outside_run_is_noop(frames: dict) -> None:
    assert rs.track("X", frames["ok"]) is frames["ok"]   # 데코레이터 밖 호출 — 예외 없이 통과


def test_total_failure_flagged_without_exit_change(status_dir: Path, frames: dict, capsys) -> None:
    """C9(2026-12-09): 성공 원천 0이면 전량 실패로 표시하되 정상 반환(후속 단계 무영향)."""
    @rs.report_sources("dead")
    def run() -> int:
        rs.record("A", error="HTTP 503")
        rs.track("B", frames["empty"])
        return 0

    assert run() == 0
    out = capsys.readouterr().out
    assert "[오류] dead 원천 요약: 전량 실패" in out
    assert _summary(status_dir, "dead")["total_failure"] is True


def test_skipped_only_is_not_total_failure(status_dir: Path, frames: dict) -> None:
    @rs.report_sources("keyless")
    def run() -> None:
        rs.track("C", frames["empty"], optional=True)

    run()
    assert _summary(status_dir, "keyless")["total_failure"] is False
