"""지속 학습 루프 — 오늘의 예상 밖 결과를 등록부(config/lessons_register.yaml)와 대조(승인자 지시 2026-12-09).

사건 종류: step_failed(실패 단계) · collector_empty(원천 전량 실패 수집기) · source_down(3회 이상 연속 실패 호스트) ·
codex_disagree(Codex 수정본이 점검 불통과) · g1_rank_jump(G1 상위 변인 급변) · forecast_miss(G2 화면 80% 참고 범위 이탈, 지평별).
결과: reports/ops/lessons_check_{날짜}.json — known(등록부 일치, fixed면 '회귀') / new(등록부에 없음 — 원인·조치 기록 필요).
아침 메일 5부가 읽고, 새 사건은 다음 작업 세션에서 등록부와 월간 아카이브에 원인·조치를 채운다(자동 기록은 사건까지).
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "config" / "lessons_register.yaml"
OPS = ROOT / "reports" / "ops"
PIPE = ROOT / "reports" / "pipeline"
BAND_LOG = OPS / "g2_band_snapshots.json"
RANK_JUMP = 5          # 상위 10 안에서 순위가 5칸 이상 움직이거나 새로 3위 안에 들면 급변
TOP_N = 10


def redact(t: object) -> str:
    """기록 전 비식별 — 명령 인자·URL 질의 문자열·IP 주소."""
    t = re.sub(r"Command '\[.*?\]'", "Command '[…]'", str(t))
    t = re.sub(r"(https?://[^\s?#]+)\?[^\s]*", r"\1?…", t)
    return re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", "[주소]", t)


def load_register() -> list[dict]:
    try:
        import yaml
        rows = (yaml.safe_load(REGISTER.read_text(encoding="utf-8")) or {}).get("lessons") or []
        return [L for L in rows if isinstance(L, dict) and L.get("id")]
    except Exception:                                    # noqa: BLE001 — 등록부 문제로 메일을 멈추지 않음
        return []


def _top(path: Path) -> list[str]:
    """'변수 중요도 TOP 10' 절의 순위 — 선별 가중치(3열)는 음수일 수 있음."""
    t = path.read_text(encoding="utf-8")
    i = t.find("## 변수 중요도 TOP 10")
    if i < 0:
        return []
    j = t.find("\n## ", i + 5)
    sect = t[i:j if j > 0 else len(t)]
    return re.findall(r"^\| ([A-Za-z0-9_]+) \| -?\d+\.\d+ \| -?[\d.]+ \|", sect, re.M)[:TOP_N]


def _g1_rank_events(today: date) -> list[dict]:
    files = sorted(PIPE.glob("g1_variable_importance_*_ko.md"), key=lambda p: p.name)
    by_day: dict[str, Path] = {}
    for f in files:
        by_day[f.name.split("_")[3]] = f
    days = sorted(d for d in by_day if d <= today.strftime("%Y%m%d"))
    # 오늘 보고서가 없으면(G1 실패) 지난 비교를 오늘 결과처럼 되풀이하지 않음
    if len(days) < 2 or days[-1] != today.strftime("%Y%m%d"):
        return []
    cur, prev = _top(by_day[days[-1]]), _top(by_day[days[-2]])
    out = []
    for i, v in enumerate(cur):
        j = prev.index(v) if v in prev else None
        if (j is None and i < 3) or (j is not None and abs(i - j) >= RANK_JUMP):
            out.append({"trigger": "g1_rank_jump", "key": v,
                        "detail": f"{v}: {'순위 밖' if j is None else f'{j + 1}위'} → {i + 1}위 ({days[-2]} → {days[-1]})"})
    return out


def _forecast_events(today: date) -> list[dict]:
    """G2 화면과 같은 범위로 채점(승인 2026-12-10) — 지평(1·5·20·60거래일)마다 h거래일 전에 화면이 냈을
    80% 참고 범위(B4a′: 중심 현재가, 폭 EWMA × √h, p10~p90)를 최신 정산가로 채점한다.

    범위는 src.reporting.g2_preview.bands()가 화면에 쓰는 것과 같은 함수로 만들고(발행일 o까지의 정산가만 사용),
    실행일 이후 정산가는 쓰지 않는다. 같은 정산일·지평은 한 번만 보고하고, 같은 날 재생성은 같은 결과를 낸다."""
    from src.reporting import g2_preview as g2
    try:
        close = g2._close()
    except SystemExit:
        return []
    close.index = pd.to_datetime(close.index)
    close = close[close.index <= pd.Timestamp(today)]
    if len(close) < 300:
        return []
    snaps = json.loads(BAND_LOG.read_text(encoding="utf-8")) if BAND_LOG.is_file() else []
    snaps = [x for x in snaps if x.get("method") == "B4a′"]      # 12-10 이전 B2 스냅숏은 화면과 다른 범위 — 채점에서 제외
    as_of = close.index[-1].strftime("%Y-%m-%d")
    out = []
    for h, item in g2.bands(close).items():
        c, rec = item["check"], item.get("recent", {})
        key = {"as_of": as_of, "h": int(h)}
        old = next((x for x in snaps if x["as_of"] == as_of and x["h"] == int(h)), None)
        if old is None:
            old = {**key, "method": "B4a′", "origin": c["origin"], "lo": c["q"]["p10"], "hi": c["q"]["p90"],
                   "real": round(float(c["realized"]), 2), "in80": bool(c["in80"]), "reported_on": today.isoformat()}
            snaps.append(old)
        if old["reported_on"] != today.isoformat() or old["in80"]:
            continue
        side = "위" if old["real"] > old["hi"] else "아래"
        out.append({"trigger": "forecast_miss", "key": f"G2_{h}d",
                    "detail": f"{old['origin']} 기준 {item['label']}({h}거래일) 80% 참고 범위 {old['lo']:.2f}~{old['hi']:.2f}, "
                              f"{as_of} 실제 {old['real']:.2f} — 범위 {side} (G2 화면과 같은 B4a′; 최근 {rec.get('n', '?')}회 "
                              f"80% 적중 {rec.get('cov80', '?')}%)"})
    _save_snaps(snaps)
    return out


def _save_snaps(snaps: list[dict]) -> None:
    """원자적 교체 — 중단돼도 깨진 JSON이 남지 않음."""
    OPS.mkdir(parents=True, exist_ok=True)
    tmp = BAND_LOG.with_suffix(".tmp")
    tmp.write_text(json.dumps(snaps[-120:], ensure_ascii=False), encoding="utf-8")
    tmp.replace(BAND_LOG)


def collect_events(res: dict[str, dict], today: date, totals: list[tuple[str, str]],
                   down: list[tuple[str, dict]], first_error) -> list[dict]:
    ev: list[dict] = []
    for j, d in res.items():
        if d.get("failed"):
            ev.append({"trigger": "step_failed", "key": j, "detail": first_error(d) or "오류 줄 없음"})
    ev += [{"trigger": "collector_empty", "key": n, "detail": det} for n, det in totals]
    ev += [{"trigger": "source_down", "key": h, "detail": f"{len(v.get('fail_days', []))}회 연속 실패"} for h, v in down]
    props_p = OPS / f"codex_proposals_{today:%Y-%m-%d}.json"
    if props_p.is_file():
        for p in json.loads(props_p.read_text(encoding="utf-8")):
            if p.get("gate") == "불통과":
                ev.append({"trigger": "codex_disagree", "key": p.get("id", ""),
                           "detail": f"{p.get('file', '')}: {'; '.join(p.get('reasons', []))[:160]}"})
    for fn in (lambda: _g1_rank_events(today), lambda: _forecast_events(today)):
        try:
            ev += fn()
        except Exception as e:                           # noqa: BLE001
            ev.append({"trigger": "gate_surprise", "key": "lessons_check", "detail": f"점검 실패: {e}"})
    return ev


def match(ev: dict, lessons: list[dict]) -> dict | None:
    for L in lessons:
        m = L.get("match")
        if not isinstance(m, dict):              # 대조 규칙 없는 기록 전용 항목은 건너뜀(전부 일치로 오판 방지)
            continue
        if L.get("trigger") != ev["trigger"]:
            continue
        key = str(m.get("key", "*"))
        if key != "*" and key.lower() not in ev["key"].lower():
            continue
        pat = m.get("pattern")
        if pat is not None and not isinstance(pat, str):
            continue
        try:
            if pat and not re.search(pat, f"{ev['key']} {ev['detail']}", re.I):
                continue
        except re.error:                         # 잘못된 정규식 항목은 대조에서 제외
            continue
        return L
    return None


def check(res: dict[str, dict], today: date, totals, down, first_error) -> dict:
    lessons = load_register()
    known, new = [], []
    for ev in collect_events(res, today, totals, down, first_error):
        ev["detail"] = redact(ev.get("detail", ""))
        L = match(ev, lessons)
        if L:
            known.append({**ev, "lesson": L["id"], "status": L.get("status"), "fix": L.get("fix", ""),
                          "regression": L.get("status") == "fixed"})
        else:
            new.append(ev)
    out = {"date": today.isoformat(), "known": known, "new": new, "register_size": len(lessons)}
    try:
        OPS.mkdir(parents=True, exist_ok=True)
        (OPS / f"lessons_check_{today:%Y-%m-%d}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1),
                                                                   encoding="utf-8")
    except OSError:
        pass
    return out
