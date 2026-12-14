"""Codex 수정본 게이트의 시각 계약(5차 검토 7번) — 결측 증가·해석 불가·다음 UTC 자정·전망 행 예외."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import codex_gate  # noqa: E402


@pytest.fixture
def frame() -> pd.DataFrame:
    t = pd.Timestamp("2026-12-01", tz="UTC")
    return pd.DataFrame({"indicator_code": ["A", "A"], "value": [1.0, 2.0],
                         "event_time": [t, t], "available_at": [t, t], "release_time": [t, t],
                         "ingested_at": [t, t]})


def _fails(tmp_path: Path, real: pd.DataFrame, new: pd.DataFrame) -> list[str]:
    rp, np_ = tmp_path / "real.parquet", tmp_path / "new.parquet"
    real.to_parquet(rp)
    new.to_parquet(np_)
    return codex_gate._check(rp, np_)[0]


def test_newly_missing_timestamp_rejected(tmp_path: Path, frame: pd.DataFrame) -> None:
    new = frame.copy()
    new.loc[0, "available_at"] = pd.NaT
    assert any("새 결측" in f or "결측 증가" in f for f in _fails(tmp_path, frame, new))


def test_next_utc_midnight_allowed_but_not_beyond(tmp_path: Path, frame: pd.DataFrame) -> None:
    midnight = pd.Timestamp.now(tz="UTC").normalize() + pd.Timedelta(days=1)
    ok = frame.copy()
    ok["available_at"] = midnight
    ok["event_time"] = midnight - pd.Timedelta(hours=10)
    ok["ingested_at"] = midnight
    assert not [f for f in _fails(tmp_path, frame, ok) if "미래" in f]
    late = ok.copy()
    late["available_at"] = midnight + pd.Timedelta(seconds=1)
    assert any("미래" in f for f in _fails(tmp_path, frame, late))


def test_forecast_row_inversion_is_not_leak(tmp_path: Path, frame: pd.DataFrame) -> None:
    """원본에 이미 있던 전망 라벨 행(event_time > ingested_at)의 역전은 공용 판정과 같이 예외."""
    real = frame.copy()
    real["event_time"] = pd.Timestamp("2027-06-01", tz="UTC")
    new = real.copy()
    new["value"] = [1.5, 2.5]
    assert not [f for f in _fails(tmp_path, real, new) if "event_time" in f or "역전" in f]


def test_forecast_exemption_cannot_be_manufactured(tmp_path: Path, frame: pd.DataFrame) -> None:
    """수정본이 ingested_at을 당겨 관측 행을 '전망'으로 위장해도 역전 증가로 실패."""
    new = frame.copy()
    new["event_time"] = pd.Timestamp("2026-12-03", tz="UTC")
    new["ingested_at"] = pd.Timestamp("2026-11-01", tz="UTC")
    assert any("역전 행" in f for f in _fails(tmp_path, frame, new))


def test_moved_null_rejected(tmp_path: Path, frame: pd.DataFrame) -> None:
    real = frame.copy()
    real.loc[0, "release_time"] = pd.NaT
    new = frame.copy()
    new.loc[1, "release_time"] = pd.NaT                       # 결측 수는 같지만 다른 행이 새로 결측
    assert any("새 결측" in f for f in _fails(tmp_path, real, new))


def test_observed_row_inversion_rejected(tmp_path: Path, frame: pd.DataFrame) -> None:
    new = frame.copy()
    new["event_time"] = pd.Timestamp("2026-12-02", tz="UTC")
    new["ingested_at"] = pd.Timestamp("2026-12-05", tz="UTC")
    assert any("available_at<event_time" in f for f in _fails(tmp_path, frame, new))
