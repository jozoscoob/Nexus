"""공용 리미터(src/pipeline/http_limits.py) — 재시도·Retry-After·회로 차단 (2026-12-03)."""
import json
from datetime import date

import httpx
import pytest

from src.pipeline import http_limits as hl


class _FakeClient:
    """미리 정한 응답을 차례로 돌려주는 httpx.Client 대역."""
    responses: list = []

    def __init__(self, **_kw):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def get(self, url, params=None, headers=None):
        item = _FakeClient.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def limiter(tmp_path, monkeypatch):
    monkeypatch.setattr(hl, "STATE", tmp_path / "http_health.json")
    monkeypatch.setattr(hl, "ENABLED", True)
    monkeypatch.setattr(hl.httpx, "Client", _FakeClient)
    sleeps: list[float] = []
    monkeypatch.setattr(hl.time, "sleep", lambda s: sleeps.append(s))
    return sleeps


def _resp(code: int, headers: dict | None = None) -> httpx.Response:
    return httpx.Response(code, headers=headers or {}, request=httpx.Request("GET", "https://x.test/"))


def test_retry_after_is_honoured_then_success(limiter):
    _FakeClient.responses = [_resp(429, {"Retry-After": "7"}), _resp(200)]
    r = hl.limited_get("https://x.test/a")
    assert r.status_code == 200
    assert any(7 <= s <= 9 for s in limiter), limiter
    st = json.loads(hl.STATE.read_text(encoding="utf-8"))
    assert st["x.test"]["last_ok"] == date.today().isoformat()


def test_breaker_opens_after_three_failed_days(limiter):
    hl.STATE.write_text(json.dumps({"x.test": {"fail_days": ["2026-01-01", "2026-01-02"]}}), encoding="utf-8")
    _FakeClient.responses = [httpx.ConnectTimeout("t")] * (hl.MAX_RETRIES + 1)
    with pytest.raises(httpx.RequestError):
        hl.limited_get("https://x.test/a")
    assert [d["host"] for d in hl.down_sources()] == ["x.test"]
    with pytest.raises(hl.CircuitOpen):          # 같은 날 남은 호출은 건너뜀
        hl.limited_get("https://x.test/b")


def test_success_resets_failure_history(limiter):
    hl.STATE.write_text(json.dumps({"x.test": {"fail_days": ["2026-01-01"]}}), encoding="utf-8")
    _FakeClient.responses = [_resp(404)]          # 4xx는 호스트 정상 응답 — 실패로 세지 않음
    hl.limited_get("https://x.test/a")
    assert hl.down_sources() == []
    assert json.loads(hl.STATE.read_text(encoding="utf-8"))["x.test"]["fail_days"] == []
