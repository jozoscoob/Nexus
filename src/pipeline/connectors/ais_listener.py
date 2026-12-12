"""AISstream 상시 수신기 — 6개 해협 일별 탱커 수(승인 2026-12-01, Codex 설계 반영 1단계).

    python -m src.pipeline.connectors.ais_listener      # 상시 실행(compose 서비스 ais-listener)

- 원천: AISstream.io WebSocket(무료 키 AISSTREAM_API_KEY). 6개 해협 박스만 구독.
- 메시지: PositionReport(위치) + ShipStaticData(선종). 선종은 MMSI별 마지막 유효값을 따로 저장(위치 보고는 선종 없음).
- 집계(UTC 일자 × 해협): 박스 안에서 위치가 잡힌 고유 MMSI 수 —
    AIS_{해협}_TANKERS_UNIQUE(선종 80–89), AIS_{해협}_UNKNOWN_TYPE(선종 미확인), AIS_{해협}_VESSELS_ALL,
    AIS_{해협}_POSITION_MSGS(수신 위치 메시지 수 — 커버리지 품질 확인용).
  ⚠️ 1단계는 '박스 안 존재' 기준(통과선 판정 아님) — Codex 권고의 통과선·방향 판정은 다음 단계.
- 출력: 하루가 끝나면 data/raw/ais_strait_risk_YYYYMMDD.parquet(as-of 필드 포함, 익일 가용).
- 상태(진행 중인 날의 MMSI 집합·선종 사전)는 10분마다 data/raw/ais_state.json에 저장 → 재시작해도 이어감.
- 연결 끊김: 지수 백오프로 재접속. 수신 공백은 POSITION_MSGS로 드러남(결측을 0으로 위장하지 않음).
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from src.pipeline.asof import attach_asof  # noqa: E402

URL = "wss://stream.aisstream.io/v0/stream"
OUT_DIR = Path(os.environ.get("NEXUS_DATA_ROOT", "data/raw"))
STATE = OUT_DIR / "ais_state.json"
# [[위도1, 경도1], [위도2, 경도2]] — 해협 양쪽 접근 수역을 포함하는 상자
STRAITS = {
    "HORMUZ":        [[25.5, 55.5], [27.2, 57.5]],
    "MALACCA":       [[1.0, 99.5], [4.5, 104.5]],
    "BAB_EL_MANDEB": [[12.0, 42.8], [13.2, 44.0]],
    "SUEZ":          [[29.8, 32.2], [31.4, 32.7]],
    "PANAMA":        [[8.8, -80.0], [9.5, -79.4]],
    "KOREA_STRAIT":  [[33.8, 128.4], [35.3, 130.2]],
}
CHECKPOINT_S = 600


def _strait_of(lat: float, lon: float) -> str | None:
    for name, ((a1, o1), (a2, o2)) in STRAITS.items():
        if min(a1, a2) <= lat <= max(a1, a2) and min(o1, o2) <= lon <= max(o1, o2):
            return name
    return None


class Tally:
    """UTC 일자별 해협 집계 + MMSI 선종 사전."""

    def __init__(self) -> None:
        self.day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self.seen: dict[str, set[int]] = {s: set() for s in STRAITS}
        self.msgs: dict[str, int] = {s: 0 for s in STRAITS}
        self.types: dict[int, int] = {}

    def load(self) -> None:
        if STATE.is_file():
            d = json.loads(STATE.read_text(encoding="utf-8"))
            self.types = {int(k): int(v) for k, v in d.get("types", {}).items()}
            if d.get("day") == self.day:
                self.seen = {s: set(d["seen"].get(s, [])) for s in STRAITS}
                self.msgs = {s: int(d["msgs"].get(s, 0)) for s in STRAITS}

    def save(self) -> None:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"day": self.day, "seen": {s: sorted(v) for s, v in self.seen.items()},
                                   "msgs": self.msgs, "types": self.types}), encoding="utf-8")
        tmp.replace(STATE)

    def rows(self) -> list[dict]:
        out = []
        for s in STRAITS:
            mm = self.seen[s]
            tankers = sum(1 for m in mm if 80 <= self.types.get(m, -1) <= 89)
            unknown = sum(1 for m in mm if m not in self.types)
            # C6(2026-12-09 승인): 위치 메시지 0건이면 '통항 0'이 아니라 '관측 없음' — 선박 수는 결측(NaN).
            #   메시지 수(POSITION_MSGS=0)는 그대로 남겨 관측 공백을 추적한다.
            observed = self.msgs[s] > 0
            note = ("박스 안 존재 기준(통과선 판정 아님) — 1단계" if observed
                    else "수신 범위 없음(no coverage) — 위치 메시지 0건, 통항 0척 아님(선박 수 결측)")
            for code, val, unit in ((f"AIS_{s}_TANKERS_UNIQUE", tankers, "vessels/day"),
                                    (f"AIS_{s}_UNKNOWN_TYPE", unknown, "vessels/day"),
                                    (f"AIS_{s}_VESSELS_ALL", len(mm), "vessels/day"),
                                    (f"AIS_{s}_POSITION_MSGS", self.msgs[s], "messages/day")):
                is_count = not code.endswith("_POSITION_MSGS")
                value = float(val) if (observed or not is_count) else float("nan")
                out.append({"price_date": pd.Timestamp(self.day), "indicator_code": code, "value": value,
                            "unit": unit, "source_name": "AISSTREAM", "note": note})
        return out

    def flush_day(self) -> None:
        df = pd.DataFrame(self.rows())
        df["ingested_at"] = pd.Timestamp.now(tz="UTC")
        df = attach_asof(df, source="AISSTREAM")
        out = OUT_DIR / f"ais_strait_risk_{self.day.replace('-', '')}.parquet"
        df.to_parquet(out, index=False)
        print(f"[완료] AIS {self.day} — 해협 6곳 집계 → {out.name} "
              f"(탱커 {', '.join('관측없음' if pd.isna(r['value']) else str(int(r['value'])) for r in self.rows() if r['indicator_code'].endswith('TANKERS_UNIQUE'))})",
              flush=True)

    def roll_if_needed(self) -> None:
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if today != self.day:
            self.flush_day()
            self.day = today
            self.seen = {s: set() for s in STRAITS}
            self.msgs = {s: 0 for s in STRAITS}
            self.save()

    def handle(self, msg: dict) -> None:
        kind = msg.get("MessageType")
        meta = msg.get("MetaData", {})
        mmsi = int(meta.get("MMSI", 0) or 0)
        if not mmsi:
            return
        body = msg.get("Message", {}).get(kind, {})
        if kind == "ShipStaticData":
            t = body.get("Type")
            if isinstance(t, int) and t > 0:
                self.types[mmsi] = t
            return
        lat, lon = meta.get("latitude"), meta.get("longitude")
        if lat is None or lon is None:
            return
        s = _strait_of(float(lat), float(lon))
        if s:
            self.seen[s].add(mmsi)
            self.msgs[s] += 1


def main() -> None:
    import websocket  # websocket-client

    key = os.environ.get("AISSTREAM_API_KEY", "").strip()
    if not key:
        raise SystemExit("[오류] AISSTREAM_API_KEY 미등록 — AIS 수신기 시작 불가")
    tally = Tally()
    tally.load()
    sub = json.dumps({"APIKey": key, "BoundingBoxes": list(STRAITS.values()),
                      "FilterMessageTypes": ["PositionReport", "ShipStaticData"]})
    delay = 5
    while True:
        try:
            ws = websocket.create_connection(URL, timeout=60)
            ws.send(sub)
            print(f"[정보] AISstream 연결 — 해협 {len(STRAITS)}곳 구독", flush=True)
            delay = 5
            last_save = time.time()
            while True:
                raw = ws.recv()
                if raw:
                    tally.handle(json.loads(raw))
                tally.roll_if_needed()
                if time.time() - last_save > CHECKPOINT_S:
                    tally.save()
                    last_save = time.time()
        except Exception as e:   # 연결 끊김·시간 초과 — 상태 저장 후 재접속(키 값은 출력하지 않음)
            tally.save()
            print(f"[경고] AISstream 연결 끊김({type(e).__name__}) — {delay}s 후 재접속", flush=True)
            time.sleep(delay)
            delay = min(delay * 2, 300)


if __name__ == "__main__":
    main()
