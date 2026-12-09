"""일별 비정형 다이제스트 값 범위 검증(S-VALID) — 범위 밖 값은 결측, 원값은 note 보존."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import daily_unstructured_digest as dg  # noqa: E402


@pytest.fixture
def bad_values() -> list[tuple[str, float]]:
    """2026-12-07 아카이브에서 관측된 오추출 값(연도·순번)."""
    return [("BRAZIL_HARVEST_PROGRESS", 2025.0), ("WASDE_CONSENSUS_SCORE", 11.0),
            ("WASDE_CONSENSUS_SCORE", 2026.0), ("BCAA", 1.0), ("BCAA", 2026.0)]


@pytest.fixture
def good_values() -> list[tuple[str, float]]:
    return [("BRAZIL_HARVEST_PROGRESS", 0.0), ("BRAZIL_HARVEST_PROGRESS", 87.5),
            ("WASDE_CONSENSUS_SCORE", -0.4), ("BCAA", 62.0)]


def test_out_of_range_becomes_missing_with_raw_in_note(bad_values) -> None:
    for code, v in bad_values:
        value, note = dg.validate_signal_value(code, v, "[PROXY] 원문")
        assert math.isnan(value), code
        assert note.startswith(f"[범위 밖 원값 {v:g} → 결측]") and note.endswith("[PROXY] 원문")


def test_in_range_unchanged(good_values) -> None:
    for code, v in good_values:
        assert dg.validate_signal_value(code, v, "n") == (v, "n")


@pytest.mark.parametrize("code,value", [("HORMUZ_THREAT_LEVEL", 2026.0),   # 범위 미정의 지표
                                        ("BCAA", None), ("BCAA", "n/a")])  # 결측·비수치
def test_other_inputs_pass_through(code: str, value: object) -> None:
    assert dg.validate_signal_value(code, value, "n") == (value, "n")
