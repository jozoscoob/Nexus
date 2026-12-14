"""공개 정책 원천(2026-12-12) — EPU 일별 판독과 연방관보 게재일·시행일 분리."""
from __future__ import annotations

import pandas as pd
import pytest

from src.pipeline.connectors import policy_sources_connector as ps


class _Resp:
    def __init__(self, text="", js=None):
        self.text, self._js = text, js

    def raise_for_status(self):
        return None

    def json(self):
        return self._js


@pytest.fixture()
def client():
    class C:
        def get(self, url, **kw):
            if url == ps.EPU_DAILY:
                return _Resp("day,month,year,daily_policy_index\n1,1,2009,10\n10,12,2026,350.5\n11,12,2026,387.9\n")
            page = kw["params"]["page"]
            docs = [{"document_number": "A1", "title": "RFS rule", "publication_date": "2026-04-01", "type": "Rule",
                     "html_url": "https://x/1", "effective_on": "2026-06-15"},
                    {"document_number": "A2", "title": "RFS notice", "publication_date": "2026-04-01",
                     "type": "Notice", "html_url": "https://x/2", "effective_on": None}]
            return _Resp(js={"count": 2, "results": [docs[page - 1]],          # 쪽마다 1건 — 2쪽 넘김 확인
                             "next_page_url": "https://x/next" if page == 1 else None})
    return C()


def test_epu_daily_next_day_release_and_window(client):
    d = ps.fetch_epu_daily(client)
    assert list(d["value"]) == [350.5, 387.9]                       # 2010 이전 제외
    assert (d["release_time"] - d["price_date"] == pd.Timedelta(days=1)).all()
    assert d["release_time_estimated"].all()


def test_federal_register_counts_per_day_and_keeps_effective_date(client):
    d = ps.fetch_federal_register(client, "FR_RFS_DOCS", "rfs", "environmental-protection-agency")
    assert len(d) == 1 and d["value"].iloc[0] == 2.0
    assert d["effective_on"].iloc[0] == "2026-06-15"                 # 발표일과 시행일 분리 저장
    assert d["release_time_estimated"].iloc[0]                       # 게재일은 실측, 시각은 추정
    assert "검색 결과 건수" in d["note"].iloc[0]
    assert "https://x/1" in d["note"].iloc[0]


def test_federal_register_truncated_count_fails_source():
    class C:
        def get(self, url, **kw):
            return _Resp(js={"count": 5, "results": [{"document_number": "A1", "title": "t", "type": "Rule",
                                                       "publication_date": "2026-04-01", "html_url": "u",
                                                       "effective_on": None}], "next_page_url": None})
    with pytest.raises(RuntimeError):
        ps.fetch_federal_register(C(), "FR_RFS_DOCS", "rfs", "epa")


def test_redirect_outside_allowed_hosts_is_blocked():
    import httpx
    with pytest.raises(httpx.RequestError):
        ps._check_host(httpx.Request("GET", "https://evil.example/x"))
    ps._check_host(httpx.Request("GET", "https://www.federalregister.gov/api/v1/documents.json"))


def test_partial_rerun_keeps_failed_indicators(tmp_path):
    from src.pipeline.run_status import keep_failed_from_same_day
    out = tmp_path / "s.parquet"
    pd.DataFrame({"indicator_code": ["A", "B"], "value": [1.0, 2.0]}).to_parquet(out)
    new = keep_failed_from_same_day(pd.DataFrame({"indicator_code": ["A"], "value": [9.0]}), out, {"B"})
    assert sorted(zip(new["indicator_code"], new["value"])) == [("A", 9.0), ("B", 2.0)]
    # 정상 실행이 0건을 돌려준 지표(실패 아님)는 묵은 값으로 되살리지 않음(4차 검토 10번)
    new = keep_failed_from_same_day(pd.DataFrame({"indicator_code": ["A"], "value": [9.0]}), out, set())
    assert list(new["indicator_code"]) == ["A"]


@pytest.mark.parametrize("js", [
    {"count": 3, "results": [], "next_page_url": None},          # 양의 건수인데 행 없음 → 빈 결과가 아니라 실패
    {"results": [], "next_page_url": None},                       # 건수 누락
    {"count": "2", "results": [], "next_page_url": None},         # 비정수 건수
    {"count": 1, "results": [{"document_number": "A1", "title": "t", "type": "Rule", "publication_date": None,
                              "html_url": "u"}], "next_page_url": None},   # 게재일 없는 문서
    {"count": 1, "results": None, "next_page_url": None},          # 결과 null
    {"count": 1, "results": [{"document_number": "A1", "title": "t", "type": "Rule",
                              "publication_date": "2026-13-01x", "html_url": "u"}], "next_page_url": None},
    {"count": 1, "results": [{"document_number": "A1", "title": "t", "type": "Rule", "publication_date": "2026-06-01",
                              "html_url": "u"}, {"document_number": "A1", "title": "t", "type": "Rule",
                              "publication_date": "2026-06-02", "html_url": "u"}], "next_page_url": None},  # 날짜 충돌
])
def test_federal_register_bad_metadata_fails_source(js):
    class C:
        def get(self, url, **kw):
            return _Resp(js=js)
    with pytest.raises(RuntimeError):
        ps.fetch_federal_register(C(), "FR_RFS_DOCS", "rfs", "epa")


def test_federal_register_zero_count_is_empty():
    class C:
        def get(self, url, **kw):
            return _Resp(js={"count": 0, "results": [], "next_page_url": None})
    assert ps.fetch_federal_register(C(), "FR_RFS_DOCS", "rfs", "epa").empty


def test_partial_rerun_keeps_source_specific_columns(tmp_path):
    """복구 행의 원천 전용 열(effective_on·chain_check)을 잃지 않음 — 열 합집합(3차 검토 11번)."""
    from src.pipeline.run_status import keep_failed_from_same_day
    out = tmp_path / "s.parquet"
    pd.DataFrame({"indicator_code": ["FR", "EPU"], "value": [1.0, 2.0],
                  "effective_on": ["2026-06-15", None]}).to_parquet(out)
    new = keep_failed_from_same_day(pd.DataFrame({"indicator_code": ["EPU"], "value": [9.0]}), out, {"FR"})
    assert new.set_index("indicator_code").loc["FR", "effective_on"] == "2026-06-15"
