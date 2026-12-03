"""ESR 세계 합계·중국 계열(승인자 2026-12-03, Codex 선정 9개 계열 중 신규 7개)."""
import pytest

from src.pipeline.connectors.production_connector import esr_world_rows


@pytest.fixture
def week_records() -> list[dict]:
    base = {"weekEndingDate": "2026-10-01T00:00:00", "unitId": 1}
    return [
        {**base, "countryCode": 5700, "currentMYNetSales": 100, "weeklyExports": 5},
        {**base, "countryCode": 5800, "currentMYNetSales": 40, "weeklyExports": 7},
        {**base, "countryCode": 9990, "currentMYNetSales": -10, "weeklyExports": 0},
    ]


def test_world_is_sum_of_all_destinations(week_records):
    rows = {r["indicator_code"]: r for r in esr_world_rows(week_records, "801", 2026)}
    assert rows["ESR_SOYBEAN_WORLD_NET_SALES"]["value"] == 130     # Unknown(9990) 포함
    assert rows["ESR_SOYBEAN_CN_NET_SALES"]["value"] == 100
    assert all(r["unit"] == "MT" and r["market_year"] == 2026 for r in rows.values())


def test_oil_series_and_unit_guard(week_records):
    codes = {r["indicator_code"] for r in esr_world_rows(week_records, "902", 2026)}
    assert codes == {"ESR_SBO_WORLD_NET_SALES", "ESR_SBO_WORLD_WEEKLY_EXPORTS"}   # 응답에 없는 필드는 만들지 않음
    week_records[0]["unitId"] = 2                                                # MT가 아닌 주는 통째로 제외
    assert esr_world_rows(week_records, "902", 2026) == []
