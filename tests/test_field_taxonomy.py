"""문서 요약 분야 라벨(고정 분류표, 2026-12-12) — 제목 판정과 오탐 방지."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from field_taxonomy import allowed_labels, classify  # noqa: E402


@pytest.mark.parametrize("title,label", [
    ("26.08_Indonesia_Biofuels Annual", "거시·정책 – 바이오연료 정책"),
    ("Indonesia raises biodiesel mandate to B50", "거시·정책 – 바이오디젤"),
    ("Iran threatens to close Strait of Hormuz", "지정학 – 호르무즈 해협"),
    ("WTO panel rules on Indonesia nickel", "외교·정책 – WTO"),
    ("Kyiv car bomb kills a senior Ukrainian commander", "지정학 – 분쟁·제재"),
    ("Argentina cuts soybean export tax", "경제·무역 – 수출세·관세"),
    ("26.04_South Korea_Oilseeds and Products Annual", "거시·정책 – 수급 전망(WASDE·PSD)"),
])
def test_known_titles(title, label):
    assert classify(title)["label"] == label


def test_short_keywords_need_whole_words():
    # war·rin·saf 같은 짧은 영문 키워드가 toward·during·safety에 걸리면 안 됨
    for t in ("Toward a new award", "Prices during the safety review"):
        assert classify(t)["field"] != "지정학"
        assert "바이오연료" not in classify(t)["label"]


def test_every_label_is_in_the_fixed_table():
    labels = set(allowed_labels())
    assert "기타 – 미분류" in labels
    for t in ("", "unrelated words", "26.08_Argentina_Biofuels Annual"):
        assert classify(t)["label"] in labels
