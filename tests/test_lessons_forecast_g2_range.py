"""학습 점검 forecast_miss가 G2 화면과 같은 범위(B4a′, 지평별)로 채점되는지(승인 2026-12-10)."""
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import lessons_check as lc  # noqa: E402
from src.reporting import g2_preview as g2  # noqa: E402


def _series(jump: float) -> pd.Series:
    idx = pd.bdate_range("2024-01-01", "2026-12-09")
    rng = np.random.default_rng(0)
    px = 60 * np.exp(np.cumsum(rng.normal(0, 0.01, len(idx))))
    px[-1] = px[-2] * jump
    return pd.Series(px, index=idx)


def test_scores_every_g2_horizon_with_screen_bands(tmp_path, monkeypatch):
    monkeypatch.setattr(lc, "BAND_LOG", tmp_path / "snaps.json")
    monkeypatch.setattr(lc, "OPS", tmp_path)
    s = _series(0.80)                       # 마지막 날 −20% — 모든 지평의 80% 범위 아래
    monkeypatch.setattr(g2, "_close", lambda: s.copy())
    ev = lc._forecast_events(date(2026, 12, 10))
    assert {e["key"] for e in ev} == {f"G2_{h}d" for h in g2.HORIZONS}
    want = g2.bands(s)["5"]["check"]["q"]
    assert f"{want['p10']:.2f}~{want['p90']:.2f}" in next(e["detail"] for e in ev if e["key"] == "G2_5d")
    assert lc._forecast_events(date(2026, 12, 11)) == []      # 같은 정산일은 한 번만


def test_ignores_prices_after_run_date(tmp_path, monkeypatch):
    monkeypatch.setattr(lc, "BAND_LOG", tmp_path / "snaps.json")
    monkeypatch.setattr(lc, "OPS", tmp_path)
    s = _series(0.80)
    monkeypatch.setattr(g2, "_close", lambda: s.copy())
    ev = lc._forecast_events(date(2026, 12, 8))               # 12-09 급락은 12-08 실행에서 보이면 안 됨
    assert all("2026-12-09" not in e["detail"] for e in ev)
