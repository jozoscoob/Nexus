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
