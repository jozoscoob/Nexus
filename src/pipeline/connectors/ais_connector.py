"""
AIS 선박 추적 커넥터 — WBS 1.1.6 확장 (지정학 리스크 카테고리)
수집 대상: 주요 해협(호르무즈·말라카·파나마) 통과 탱커 수 및 위험 신호

데이터 소스: AISstream.io WebSocket API (Hormuz Monitor 참조 아키텍처)
  - 호르무즈 해협 좌표: 25.75-27.1°N, 55.75-57.45°E
  - 말라카 해협 좌표: 1.1-3.0°N, 100.5-104.0°E
  - 파나마 운하 좌표: 7.7-9.5°N, 79.5-80.1°W

대두유 관련성:
  - 호르무즈 봉쇄 → 유가 급등 → 벙커유 비용 → CFR 운임 프리미엄 +3~8%
  - 말라카 해협 → 브라질/아르헨티나산 대두유 → 중국/인도 주요 통로
  - 파나마 운하 → 미국산 대두유 → 아시아 수출 경로

현행 구현 (Phase A):
  - AISstream.io REST API (WebSocket 대신 HTTP 폴링 방식)
  - 환경변수: AISSTREAM_API_KEY (aisstream.io 무료 가입 후 발급)
  - 폴백 없음: 키 미등록 시 해당 해협 미수집(2026-12-11 Perplexity 폴백 제거)

Phase B 계획:
  - AISstream.io WebSocket 실시간 연결 (hormuzmoni 패턴 참조)
  - MarineTraffic API v3 (유료, 더 정확한 선박 분류)
  - PortWatch (세계은행 공개 API) — 항구별 입출항 통계

C-01 × P-02 결정 (2026-05-26):
  - AISstream.io Phase A 수용 (무료 tier, 좌표 기반 필터)
  - MarineTraffic Phase B 검토 (정확도 향상 vs. 비용 트레이드오프)
  - 수집 지표: 탱커 통과 수, 방향(인바운드/아웃바운드), 위험 레벨

참조: github.com/rahoney/hormuz-monitor (AISstream 아키텍처)

실행 환경: GitHub Actions (스케줄: 1.1.6 지정학 리스크 커넥터와 동일 실행)
"""

from __future__ import annotations

import os
from datetime import date
from typing import Any

import pandas as pd

# as-of 헬퍼 로드 — 스크립트 직접 실행 시 저장소 루트를 경로에 추가
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[3]))
from src.pipeline.asof import attach_asof  # noqa: E402
from src.pipeline.run_status import record, report_sources  # noqa: E402

OUTPUT_DIR = "data/raw"

# 주요 해협 좌표 (Hormuz Monitor 참조)
STRAITS: dict[str, dict[str, Any]] = {
    "HORMUZ": {
        "name_ko": "호르무즈 해협",
        "bbox": {"min_lat": 25.75, "max_lat": 27.1, "min_lon": 55.75, "max_lon": 57.45},
        "sbo_relevance": "유가 충격 → 벙커유 비용 → CFR 운임 +3~8%",
    },
    "MALACCA": {
        "name_ko": "말라카 해협",
        "bbox": {"min_lat": 1.1, "max_lat": 3.0, "min_lon": 100.5, "max_lon": 104.0},
        "sbo_relevance": "브라질/아르헨티나 → 중국/인도 주요 통로",
    },
    "PANAMA": {
        "name_ko": "파나마 운하",
        "bbox": {"min_lat": 7.7, "max_lat": 9.5, "min_lon": -80.1, "max_lon": -79.5},
        "sbo_relevance": "미국산 대두유 → 아시아 수출 경로",
    },
}

# AIS 선박 유형 (탱커: type 80-89, 화학/유류 탱커: 80, 82, 83, 84, 85)
TANKER_TYPE_CODES = {80, 81, 82, 83, 84, 85, 86, 87, 88, 89}


def _fetch_strait_via_aisstream(strait_key: str, api_key: str) -> list[dict]:
    """AISstream.io WebSocket API로 해협 탱커 통과 수 수집.

    ※ AISstream.io는 WebSocket 전용 API입니다 (REST 엔드포인트 없음).
       WebSocket 주소: wss://stream.aisstream.io/v0/stream
       인증: 연결 직후 JSON payload에 APIkey 필드 전송
       참조: github.com/Hue-Jhan/OSINT-War-Room, github.com/JJ/AISstreamer

    Phase A GitHub Actions 환경에서는 websocket-client 패키지로 동기적으로 수집.
    Phase B에서 asyncio + websockets 비동기 스트리밍으로 전환 예정.

    유의사항:
      - 무료 tier에서 과도한 연결 시 IP 차단 발생 가능 (24시간 대기 또는 키 재발급)
      - AISstream.io는 "experimental" 서비스로 엔드포인트 변경 가능성 있음
    """
    today = date.today().isoformat()
    strait = STRAITS[strait_key]
    bbox   = strait["bbox"]

    try:
        import websocket  # pip install websocket-client
        import json as _json

        ws_url    = "wss://stream.aisstream.io/v0/stream"
        subscribe = _json.dumps({
            "APIkey":       api_key,
            "BoundingBoxes": [[
                [bbox["min_lat"], bbox["min_lon"]],
                [bbox["max_lat"], bbox["max_lon"]],
            ]],
            "FilterMessageTypes": ["PositionReport", "ShipStaticData"],
        })

        ships_seen: dict[str, dict] = {}
        MAX_MESSAGES = 200

        def _on_message(ws_obj, message):
            try:
                data = _json.loads(message)
                mmsi = str(data.get("MetaData", {}).get("MMSI", ""))
                ship_type = data.get("Message", {}).get("ShipStaticData", {}).get("Type", 0)
                if mmsi:
                    ships_seen[mmsi] = {"shipType": ship_type}
                if len(ships_seen) >= MAX_MESSAGES:
                    ws_obj.close()
            except Exception:
                pass

        def _on_open(ws_obj):
            ws_obj.send(subscribe)

        ws = websocket.WebSocketApp(ws_url, on_message=_on_message, on_open=_on_open)
        ws.run_forever(ping_interval=20, ping_timeout=10)

        tankers = [
            s for s in ships_seen.values()
            if s.get("shipType", 0) in TANKER_TYPE_CODES
        ]

        rows = [{
            "price_date":     today,
            "source_name":    "AISstream/WebSocket",
            "indicator_code": f"AIS_{strait_key}_TANKER_COUNT",
            "value":          float(len(tankers)),
            "unit":           "vessels",
            "note":           (
                f"[AIS-OFFICIAL: {strait['name_ko']} 탱커 수 "
                f"({len(ships_seen)}척 관측 중 탱커 {len(tankers)}척)]"
            ),
        }]
        print(f"[완료] AIS {strait_key}: {len(ships_seen)}척 관측, 탱커 {len(tankers)}척")
        return rows

    except ImportError:
        print("[경고] websocket-client 미설치 — AISstream WebSocket 수집 건너뜀.")
        return []
    except Exception as e:
        print(f"[경고] AISstream {strait_key} WebSocket 수집 실패: {e}")
        return []


# 2026-12-12: 해협 위험 복합 지수 — 상시 수신기(ais_listener) 일별 파일에서 산출(수집 작업 목록 복귀).
#   구 지수는 WebSocket 200메시지 표본의 *_TANKER_COUNT(더 이상 발행 안 됨)를 업계 평균 척수(35/80/35)와
#   비교했다 — 수신기의 '박스 안 고유 MMSI' 척도와 단위가 달라 쓸 수 없다. 기준을 **자기 계열의 직전
#   30관측일 중앙값**으로 바꾸고, 관측 없는 해협(위치 메시지 0건)은 0척이 아니라 제외한다.
COMPOSITE_WEIGHTS = {"HORMUZ": 0.50, "MALACCA": 0.30, "PANAMA": 0.20}
BASELINE_DAYS = 30
MIN_BASELINE_OBS = 7


def _listener_history(raw_dir: str = OUTPUT_DIR) -> pd.DataFrame:
    """수신기 일별 파일 전체 → (price_date, indicator_code, value, available_at). 복합 지수 파일은 제외.

    같은 관측일·지표가 여러 파일에 있으면 가용 시각이 가장 늦은(최신 판) 행을 쓰고, 그 가용 시각을 복합 지수의
    가용 시각 하한으로 넘긴다(Codex 12-12 검토 — 늦게 도착한 정정값이 과거 시점 지수를 바꾸지 않게)."""
    import glob
    frames, bad = [], []
    for f in sorted(glob.glob(os.path.join(raw_dir, "ais_strait_risk_*.parquet"))):
        if "composite" in os.path.basename(f):
            continue
        try:
            d = pd.read_parquet(f)
            need = {"price_date", "indicator_code", "value"} - set(d.columns)
            if need:
                raise ValueError(f"필수 열 없음 {sorted(need)}")
            d = d[[c for c in ("price_date", "indicator_code", "value", "available_at") if c in d.columns]]
        except Exception as e:                                    # noqa: BLE001
            print(f"[경고] AIS 파일 판독 실패 — {os.path.basename(f)}: {type(e).__name__}")
            bad.append(os.path.basename(f))
            continue
        frames.append(d)
    if bad:                                   # 기준 표본이 빠진 채 지수를 내지 않는다(Codex 12-12 4차)
        raise ValueError(f"AIS 수신기 파일 {len(bad)}개 판독 실패: {', '.join(bad[:3])}")
    if not frames:
        return pd.DataFrame(columns=["price_date", "indicator_code", "value", "available_at"])
    out = pd.concat(frames, ignore_index=True)
    out["price_date"] = pd.to_datetime(out["price_date"], errors="coerce")
    if "available_at" not in out.columns:
        out["available_at"] = pd.NaT
    out["available_at"] = pd.to_datetime(out["available_at"], errors="coerce", utc=True).dt.tz_localize(None)
    out = out.dropna(subset=["price_date"]).sort_values("available_at", na_position="first", kind="stable")
    return out.drop_duplicates(["price_date", "indicator_code"], keep="last")


def _compute_risk_composite(hist: pd.DataFrame) -> list[dict]:
    """최신 관측일의 해협별 탱커 수 ÷ 직전 30관측일 중앙값 → 0~100 위험 점수 가중 평균.

    탱커 수 감소 → 위험 상승(역 관계). 관측 없는 해협·기준 표본 부족 해협은 가중에서 빠지고 note에 남긴다.
    산출 가능한 해협이 하나도 없으면 빈 목록(0점 위장 금지).
    """
    if hist.empty:
        return []
    day = hist["price_date"].max()
    parts, notes, valid_w, score_sum = [], [], 0.0, 0.0
    for strait, w in COMPOSITE_WEIGHTS.items():
        s = hist[hist["indicator_code"] == f"AIS_{strait}_TANKERS_UNIQUE"].sort_values("price_date")
        today = s[s["price_date"] == day]["value"]
        if today.empty or today.isna().all():
            notes.append(f"{strait} 관측 없음(no coverage)")
            continue
        base = s[s["price_date"] < day]["value"].dropna().tail(BASELINE_DAYS)
        if len(base) < MIN_BASELINE_OBS or base.median() <= 0:
            notes.append(f"{strait} 기준 표본 {len(base)}일 — 산출 보류")
            continue
        ratio = float(today.iloc[-1]) / float(base.median())
        score = max(0.0, min(100.0, (1.0 - ratio) * 100))
        parts.append(f"{strait} {int(today.iloc[-1])}척/중앙값 {base.median():.0f}")
        score_sum += score * w
        valid_w += w
    if valid_w == 0:
        print(f"[경고] 해협 위험 복합 지수 산출 불가({day:%Y-%m-%d}): {'; '.join(notes)}")
        return []
    # 가용 시각 하한: 포함·제외·점수를 정한 **모든 행** — 세 해협의 관측일 이전 전 이력(값이 빈 행 포함).
    #   제외된 해협도 오래된 정정으로 기준 중앙값이 바뀌어 빠질 수 있으므로 창을 자르지 않는다.
    #   알려진 최신 가용 시각과, 모르는 행이 있으면 그 사실을 함께 넘긴다 → run()이 수집 시각과 비교해 늦은 쪽.
    codes = [f"AIS_{k}_TANKERS_UNIQUE" for k in COMPOSITE_WEIGHTS]
    material = hist[hist["indicator_code"].isin(codes) & (hist["price_date"] <= day)]
    av = material["available_at"] if "available_at" in material.columns else pd.Series(pd.NaT, index=material.index)
    inputs_avail, inputs_unknown = av.max(), bool(av.isna().any())
    return [{
        "price_date":     day,
        "inputs_available_at": inputs_avail,
        "inputs_unknown_asof": inputs_unknown,
        "source_name":    "AIS/NexusComposite",
        "indicator_code": "SBO_STRAIT_RISK_COMPOSITE",
        "value":          round(score_sum / valid_w, 1),
        "unit":           "0-100 (높을수록 공급 위험)",
        "note":           (f"[COMPOSITE: Hormuz 50%+Malacca 30%+Panama 20% · 기준=직전 {BASELINE_DAYS}관측일 중앙값 · "
                           f"반영 가중 {valid_w:.0%}] " + " · ".join(parts)
                           + (f" | 제외: {'; '.join(notes)}" if notes else "")),
    }]


@report_sources("ais")
def run() -> None:
    """해협 위험 복합 지수 산출(수신기 일별 파일 기반). 실시간 수집은 ais_listener 서비스가 담당."""
    if os.environ.get("BACKFILL_MODE", "").lower() == "true":
        print("[정보] BACKFILL_MODE 활성화 — AIS 복합 지수 건너뜀")
        return
    try:
        hist = _listener_history()
    except ValueError as e:
        print(f"[경고] 해협 위험 복합 지수 보류 — {e}")
        record("AIS 해협 위험 복합 지수", error=str(e))
        return
    rows = _compute_risk_composite(hist)
    if not rows:
        # 전체 입력으로 다시 봐도 산출 불가가 확인된 관측일 — 이전 실행이 남긴 값을 지운다(낡은 값 표시 방지)
        if not hist.empty:
            stale = f"{OUTPUT_DIR}/ais_strait_risk_composite_{hist['price_date'].max():%Y%m%d}.parquet"
            if os.path.exists(stale):
                os.remove(stale)
                print(f"[경고] 해협 위험 복합 지수 산출 불가 확정 — 이전 값 파일 삭제: {os.path.basename(stale)}")
        record("AIS 해협 위험 복합 지수")
        return
    df = pd.DataFrame(rows)
    inputs_avail = pd.to_datetime(df.pop("inputs_available_at"))
    inputs_unknown = df.pop("inputs_unknown_asof")
    df["ingested_at"] = pd.Timestamp.now("UTC")
    out = f"{OUTPUT_DIR}/ais_strait_risk_composite_{df['price_date'].iloc[0]:%Y%m%d}.parquet"
    df = attach_asof(df, source="AISSTREAM")
    # 가용 시각 = 규칙 추정·입력 행의 알려진 최신 가용 시각 중 늦은 쪽. 가용 시각을 모르는 입력이 있으면
    #   수집 시각도 함께 비교한다(알려진 최신값이 수집 시각보다 늦을 수 있으므로 버리지 않음).
    cands = [pd.to_datetime(df["available_at"]), inputs_avail]
    if bool(inputs_unknown.iloc[0]):
        cands.append(df["ingested_at"].dt.tz_localize(None))
    df["available_at"] = pd.concat(cands, axis=1).max(axis=1)
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix=".composite.", suffix=".tmp", dir=OUTPUT_DIR)   # 쓰기마다 고유 임시 파일
    os.close(fd)
    try:
        df.to_parquet(tmp, index=False)
        os.chmod(tmp, 0o644)                                    # mkstemp 0600 → 일반 산출물 권한
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    record("AIS 해협 위험 복합 지수", rows=len(df))
    print(f"[완료] 해협 위험 복합 지수 {df['value'].iloc[0]} ({df['price_date'].iloc[0]:%Y-%m-%d}) → {out}")


if __name__ == "__main__":
    run()
