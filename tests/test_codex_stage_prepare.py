"""Codex 단계 검토 입력 준비 — 제한 원천·마트는 통계만 넘기는지 검증(A안 verifier 일원화, 2026-12-11)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import codex_prepare as cp  # noqa: E402


@pytest.fixture()
def stage_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    frame = {"price_date": ["2026-12-10"], "indicator_code": ["X"], "value": [1.0],
             "event_time": ["2026-12-10"], "available_at": ["2026-12-11"]}
    (tmp_path / "data" / "raw").mkdir(parents=True)
    (tmp_path / "data" / "gold").mkdir(parents=True)
    pd.DataFrame({**frame, "source_name": ["USDA NASS"]}).to_parquet(tmp_path / "data/raw/public_x.parquet")
    pd.DataFrame({**frame, "source_name": ["TradingEconomics"]}).to_parquet(tmp_path / "data/raw/lic_x.parquet")
    pd.DataFrame({"target_ret20": [0.1], "CBOT_BO_CLOSE": [70.0]}).to_parquet(
        tmp_path / "data/gold/feature_mart.parquet")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a_connector.py").write_text("x = 1\n", encoding="utf-8")
    monkeypatch.setattr(cp, "ROOT", tmp_path)
    monkeypatch.setattr(cp, "WORK", tmp_path / "work")
    monkeypatch.setitem(cp.STAGE_REVIEW, "collect", {
        "outputs": ["data/raw/*.parquet", "data/gold/feature_mart.parquet"],
        "code": ["src/*_connector.py"], "checks": "(a) test"})
    return tmp_path


def test_restricted_and_mart_are_stats_only(stage_root: Path) -> None:
    m = cp.prepare_stage("collect")
    assert m["copied_outputs"] == ["data/raw/public_x.parquet"]
    assert set(m["stats_only_outputs"]) == {"data/raw/lic_x.parquet", "data/gold/feature_mart.parquet"}
    base = stage_root / "work" / "inputs" / "stage" / "collect"
    assert not (base / "data/raw/lic_x.parquet").exists(), "제한 원천 사본이 넘어감"
    assert not (base / "data/gold/feature_mart.parquet").exists(), "마트 사본이 넘어감"
    stats = json.loads((base / "stats.json").read_text(encoding="utf-8"))
    assert stats["data/raw/lic_x.parquet"]["rows"] == 1
    assert "70.0" not in json.dumps(stats), "통계에 원값이 섞임"
    assert m["code"] == ["/repo/src/a_connector.py"]
    assert (stage_root / "work" / "inputs" / "manifest_collect.json").is_file()


def test_bridge_has_no_llm_verify() -> None:
    proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "codex_bridge.py"), "verify", "collect"],
                          capture_output=True, text=True)
    assert proc.returncode != 0 and "격리 검증 컨테이너" in proc.stderr
