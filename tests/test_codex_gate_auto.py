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


def test_semantic_dedupe_drops_known_quotes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """등록부·이전 큐와 같은 근거 발췌(공백·따옴표 차이 무시)는 빼고, 같은 묶음 안의 짝은 유지."""
    reg = tmp_path / "register.yaml"
    reg.write_text("items:\n- kind: entity_proposals\n  evidence_quote: 'Romania says two ships   collided'\n",
                   encoding="utf-8")
    monkeypatch.setattr(codex_gate, "REGISTER", reg)
    queue = tmp_path / "queue"
    (queue / "2026-12-07-S").mkdir(parents=True)
    (queue / "2026-12-07-S" / "proposals.yaml").write_text(
        "causal_chain_proposals:\n- id: M-1\n  evidence_quote: 'Old quote'\n", encoding="utf-8")
    (queue / "2026-12-09-S").mkdir()
    (queue / "2026-12-09-S" / "proposals.yaml").write_text(   # 오늘 큐는 비교 대상 아님
        "entity_proposals:\n- id: X\n  evidence_quote: 'Fresh quote'\n", encoding="utf-8")
    sem = {"entity_proposals": [{"id": "E-1", "evidence_quote": "Romania says two ships\ncollided"},
                                {"id": "E-2", "evidence_quote": "Fresh quote"}],
           "causal_chain_proposals": [{"id": "C-1", "evidence_quote": "Fresh quote"},
                                      {"id": "C-2", "evidence_quote": "old QUOTE"}],
           "mapping_gaps": [{"id": "G-1", "evidence_quote": "Old quote"}]}   # 종류가 다르면 같은 발췌라도 유지
    kept, dropped = codex_gate.drop_known_quotes(sem, codex_gate.known_quotes(queue, "2026-12-09-S"))
    assert [r["id"] for r in kept["entity_proposals"]] == ["E-2"]
    assert [r["id"] for r in kept["causal_chain_proposals"]] == ["C-1"]
    assert [r["id"] for r in kept["mapping_gaps"]] == ["G-1"]
    assert sorted(d["id"] for d in dropped) == ["C-2", "E-1"]
