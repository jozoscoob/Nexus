"""feature mart ⓪ 일자 스냅샷 정리 — 개정 소급·옛 값 되살림·스냅샷 내 충돌 회귀 테스트."""
from pathlib import Path

import pandas as pd
import pytest

from src.features.build_feature_mart import asof_align, load_long


def _snap(dirpath: Path, day: str, rows: list[tuple[str, float, str, str]],
          family: str = "test_family") -> None:
    """rows = (event_time, value, available_at, ingested_at)."""
    df = pd.DataFrame(rows, columns=["event_time", "value", "available_at", "ingested_at"])
    df["indicator_code"] = "TEST_X"
    df["release_time"] = df["available_at"]
    df["source_vintage"] = None
    df["unit"] = "USD"
    df.to_parquet(dirpath / f"{family}_{day}.parquet")


@pytest.fixture()
def raw(tmp_path: Path) -> Path:
    return tmp_path


def _value_on(long: pd.DataFrame, day: str) -> float:
    out = asof_align(long, pd.DatetimeIndex([pd.Timestamp(day)]))
    return float(out["value"].iloc[0])


def test_late_correction_does_not_displace_newer_observation(raw: Path) -> None:
    # 12-01=10, 12-02=20을 12-03 수집 → 12-05 수집본에서 12-01이 11로 정정
    _snap(raw, "20261203", [("2026-12-01", 10, "2026-12-02", "2026-12-02 21:00"),
                             ("2026-12-02", 20, "2026-12-03", "2026-12-02 21:00")])
    _snap(raw, "20261205", [("2026-12-01", 11, "2026-12-02", "2026-12-05 21:00"),
                             ("2026-12-02", 20, "2026-12-03", "2026-12-05 21:00")])
    long = load_long(str(raw)).long
    assert _value_on(long, "2026-12-04") == 20
    assert _value_on(long, "2026-12-08") == 20      # 정정된 12-01 값(11)이 되살아나면 안 됨


def test_revision_not_backdated(raw: Path) -> None:
    _snap(raw, "20261203", [("2026-12-02", 20, "2026-12-03", "2026-12-02 21:00")])
    _snap(raw, "20261205", [("2026-12-02", 21, "2026-12-03", "2026-12-04 21:00")])
    long = load_long(str(raw)).long
    assert _value_on(long, "2026-12-04") == 20      # 정정값은 처음 수집된 뒤(12-05)부터만
    assert _value_on(long, "2026-12-07") == 21


def test_unchanged_value_keeps_first_seen_availability(raw: Path) -> None:
    # 같은 값을 다시 받을 때마다 가용일이 수집 시각으로 찍혀도(IMF 최초값 전용) 처음 받은 날을 유지
    _snap(raw, "20261203", [("2026-11-01", 5, "2026-12-03", "2026-12-03 01:00")])
    _snap(raw, "20261210", [("2026-11-01", 5, "2026-12-10", "2026-12-10 01:00")])
    long = load_long(str(raw)).long
    assert _value_on(long, "2026-12-05") == 5


def test_conflict_inside_one_snapshot_fails(raw: Path) -> None:
    _snap(raw, "20261203", [("2026-12-02", 20, "2026-12-03", "2026-12-02 21:00"),
                             ("2026-12-02", 99, "2026-12-03", "2026-12-02 21:00")])
    with pytest.raises(RuntimeError, match="한 스냅샷 안"):
        load_long(str(raw))


def test_conflict_inside_one_snapshot_fails_for_provisional_rows(raw: Path) -> None:
    # 장중(마감 전 수집) 행끼리 충돌해도 조용히 하나를 고르지 않는다
    _snap(raw, "20261203", [("2026-12-03", 10, "2026-12-04", "2026-12-03 15:00"),
                             ("2026-12-03", 99, "2026-12-04", "2026-12-03 15:00")])
    with pytest.raises(RuntimeError, match="한 스냅샷 안"):
        load_long(str(raw))


def test_provisional_only_snapshot_does_not_crash(raw: Path) -> None:
    _snap(raw, "20261203", [("2026-12-03", 10, "2026-12-03", "2026-12-03 15:00")])
    _snap(raw, "20261204", [("2026-12-03", 12, "2026-12-03", "2026-12-03 16:00")])
    long = load_long(str(raw)).long
    assert list(long["value"]) == [12]


def test_cross_family_revision_conflict_not_hidden_by_pruning(raw: Path) -> None:
    # 두 계열이 처음엔 같은 값 → 한 계열만 정정. 정정값이 '옛 값 되살림' 정리로 지워지기 전에 충돌로 잡혀야 함
    for fam in ("fam_a", "fam_b"):
        _snap(raw, "20261203", [("2026-12-01", 10, "2026-12-02", "2026-12-02 21:00"),
                                 ("2026-12-02", 20, "2026-12-03", "2026-12-02 21:00")], family=fam)
    _snap(raw, "20261205", [("2026-12-01", 11, "2026-12-02", "2026-12-05 21:00"),
                             ("2026-12-02", 20, "2026-12-03", "2026-12-05 21:00")], family="fam_b")
    with pytest.raises(RuntimeError, match="값이 여러 개"):
        load_long(str(raw))


def test_revision_respects_release_floor(raw: Path) -> None:
    # 정정값의 발표 규칙 하한(12-09)이 처음 수집일(12-05)보다 늦으면 하한을 지킨다
    _snap(raw, "20261203", [("2026-12-02", 20, "2026-12-03", "2026-12-02 21:00")])
    _snap(raw, "20261205", [("2026-12-02", 21, "2026-12-09", "2026-12-04 21:00")])
    long = load_long(str(raw)).long
    assert _value_on(long, "2026-12-07") == 20
    assert _value_on(long, "2026-12-09") == 21
