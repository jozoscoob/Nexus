"""실행 요약 메일 본문 생성(SPEC §3.3) — n8n이 마지막 줄의 `__SUMMARY__{json}`을 읽어 Gmail로 보낸다.

daily : 이번 실행(최근 4시간 안에 끝난 작업)의 성패 → 성공이면 3줄 요약, 실패면 실패 단계·원인 한 줄·로그 위치
weekly: 최근 7일 일일 요약 기록(reports/ops/daily_summary_*.json)의 성패·Codex 지적 건수

제목은 항상 `[Nexus]`로 시작 — Gmail 필터가 'Nexus' 라벨로 옮긴다. 메일 발송 실패는 파이프라인 성패와 무관(n8n에서 분리).
"""
from __future__ import annotations

import glob
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
LOGS = ROOT / "docker" / "logs"
OPS = ROOT / "reports" / "ops"
RUN_WINDOW = timedelta(hours=4)
PIPELINE_JOBS = ["collect_free", "digest", "codex_verify_semantic", "codex_summarize", "manual_parsers", "mart_build", "vault_export",
                 "quality", "codex_verify_data", "band_compare", "baseline", "g1_report", "g2_preview", "run_report", "drive_upload"]
MARKET_SHARED_JOBS = {"digest", "drive_upload"}   # 05:00 시장 작업(nexus_market_daily)도 같은 이름으로 로그를 남김
LABEL = {"collect_free": "수집", "te_update": "TE 시세", "digest": "비정형 다이제스트", "codex_verify_semantic": "Codex 시맨틱 검토",
         "codex_summarize": "Codex 문서 요약",
         "manual_parsers": "수동 파서", "mart_build": "마트", "vault_export": "볼트 보기", "quality": "품질 점검",
         "codex_verify_data": "Codex 데이터 검증", "band_compare": "범위 방식 비교", "baseline": "기준선",
         "g1_report": "G1 보고서", "g2_preview": "G2 화면", "run_report": "실행 보고",
         "drive_upload": "Drive 저장"}


def _run_start(now: datetime) -> datetime:
    """이번 실행의 시작 시각 — 오늘 첫 단계(collect_free) 로그가 있으면 그 시각, 없으면 now−4시간.

    재발송처럼 실행이 끝나고 몇 시간 뒤에 요약을 다시 만들어도 오늘 아침 실행을 그대로 읽게 한다
    (12-10 재발송이 'now 기준 4시간' 창 때문에 0단계로 나간 문제의 수정)."""
    files = sorted(glob.glob(str(LOGS / f"{PIPELINE_JOBS[0]}_*.json")), key=lambda f: Path(f).stat().st_mtime)
    if files:
        t = datetime.fromtimestamp(Path(files[-1]).stat().st_mtime)
        if t.date() == now.date() and t <= now:
            return t - RUN_WINDOW   # collect_free 로그는 단계가 끝날 때 쓰이므로 시작 쪽으로 여유를 둔다
    return now - RUN_WINDOW


NOT_RUN_TAIL = ("[오류] 오늘 이 단계가 실행되지 않음 — 실행기가 다른 작업 중이라 거절(409)했거나 n8n이 "
                "시작하지 않음. docker/logs의 오늘 로그 유무 확인")


def _not_run(job: str) -> dict:
    """오늘 로그가 없는 파이프라인 단계 — 조용히 빠지지 않게 실패로 보인다(2026-12-13: 05:35 실행 15단계가
    모두 409로 건너뛰었는데 05:00 시장 작업 로그 2건만 보고 '정상 가동' 메일이 나감)."""
    return {"job": job, "failed": [job], "not_run": True, "log": "",
            "steps": [{"step": job, "returncode": 1, "seconds": 0, "tail": NOT_RUN_TAIL}]}


def _fresh_results(now: datetime) -> dict[str, dict]:
    out, start = {}, _run_start(now)
    for job in PIPELINE_JOBS:
        files = sorted(glob.glob(str(LOGS / f"{job}_*.json")), key=lambda f: Path(f).stat().st_mtime)
        if not files:
            continue
        if datetime.fromtimestamp(Path(files[-1]).stat().st_mtime) >= start:
            out[job] = json.loads(Path(files[-1]).read_text(encoding="utf-8"))
    if "collect_free" not in out:
        # 첫 단계가 오늘 없으면 같은 이름의 05:00 시장 작업 로그(digest·drive_upload)를 이 실행의 성공으로
        # 세지 않는다. 구역 ②부터 수동 재실행한 단계처럼 시장 작업과 겹치지 않는 로그는 그대로 쓴다.
        out = {j: d for j, d in out.items() if j not in MARKET_SHARED_JOBS}
    return {job: out.get(job) or _not_run(job) for job in PIPELINE_JOBS}


def _first_error(d: dict) -> str:
    for step in d.get("steps", []):
        if step.get("returncode"):
            lines = [l for l in step.get("tail", "").splitlines() if "[오류]" in l or "Error" in l or "FAILED" in l]
            if lines:
                return lines[-1][:200]
            return (step.get("tail", "").strip().splitlines()[-1:] or [""])[0][:200]
    return ""


def _warnings(res: dict[str, dict], limit: int = 3) -> list[str]:
    """성공 단계 안의 [경고] 줄 — 실패는 아니지만 데이터가 갱신되지 않은 원천을 메일에 노출."""
    out = []
    for d in res.values():
        for step in d.get("steps", []):
            out += [l.strip()[:160] for l in step.get("tail", "").splitlines() if l.startswith("[경고]")]
    uniq = list(dict.fromkeys(out))
    # 선택 API 키 미등록은 매일 반복되는 알려진 상태 — 1줄로 접고, 새로 생긴 경고를 앞에 보인다
    keyless = [w for w in uniq if "미등록" in w or "환경변수가 설정되지" in w]
    other = [w for w in uniq if w not in keyless]
    shown = other[:limit] + ([f"외 {len(other) - limit}건"] if len(other) > limit else [])
    return shown + ([f"선택 API 키 미등록으로 건너뛴 원천 {len(keyless)}건(알려진 상태)"] if keyless else [])


def _codex_counts(stage: str) -> str:
    f = OPS / f"codex_verify_{stage}_{date.today():%Y-%m-%d}.md"
    if not f.exists():
        return "미실행"
    t = f.read_text(encoding="utf-8")
    crit = len(re.findall(r"[|]\s*치명\s*[|]", t))
    high = len(re.findall(r"[|]\s*높음\s*[|]", t))
    return f"치명 {crit} · 높음 {high}"


def daily() -> dict:
    """영문 4구역 메일(승인 2026-11-27) — 본문 구성은 scripts/daily_email.py."""
    from daily_email import build
    res = _fresh_results(datetime.now())
    out = build(res, date.today())
    OPS.mkdir(parents=True, exist_ok=True)
    (OPS / f"daily_summary_{date.today():%Y-%m-%d}.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    if out.get("html"):   # 보낸 메일 그대로의 HTML 사본 — Drive에 날짜별 보관(승인자 지시 2026-12-09)
        (OPS / f"daily_email_{date.today():%Y-%m-%d}.html").write_text(out["html"], encoding="utf-8")
    return out


def daily_ko_legacy() -> dict:
    """구 한국어 요약(보관 — 되돌리기용)."""
    now = datetime.now()
    res = _fresh_results(now)
    failed = {j: d for j, d in res.items() if d.get("failed")}
    secs = sum(s.get("seconds", 0) for d in res.values() for s in d.get("steps", []))
    asof = (ROOT / "reports" / "terminal" / "nexus_terminal.html").exists()
    codex_note = f"Codex 데이터 {_codex_counts('data')} / 시맨틱 제안 {'있음' if (OPS / f'codex_verify_semantic_{date.today():%Y-%m-%d}.md').exists() else '미실행'}"
    if failed:
        subject = f"[Nexus] ❌ 파이프라인 실패 {len(failed)}단계 — {date.today()}"
        lines = [f"실패: {', '.join(LABEL.get(j, j) for j in failed)} (성공 {len(res) - len(failed)}단계)"]
        lines += [f"- {LABEL.get(j, j)}: {_first_error(d) or '원인 미상'} · 로그 {Path(d.get('log', '')).name}" for j, d in failed.items()]
        lines += [codex_note, "이전 정상 산출물은 그대로 유지됩니다. 실행 보고: reports/ops/pipeline_run_latest.html"]
    else:
        subject = f"[Nexus] ✅ 일일 파이프라인 정상 — {date.today()}"
        lines = [f"{len(res)}단계 모두 성공 · 소요 {secs / 60:.0f}분",
                 codex_note,
                 "산출물: 터미널·G2 화면·G1 보고서 갱신" + ("" if asof else " (터미널 없음)")]
    prop_p = OPS / f"codex_proposals_{date.today():%Y-%m-%d}.json"
    if prop_p.exists():   # Codex 제안 — 실제 데이터는 승인 후에만 반영(SPEC §3.8)
        props = json.loads(prop_p.read_text(encoding="utf-8"))
        if props:
            auto = [p["id"] for p in props if p.get("applied")]
            need = [p for p in props if p.get("decision") == "승인 필요"]
            nofile = sum(1 for p in props if str(p.get("gate", "")).startswith(("확인할 파일 변경 없음", "해당 없음")))
            sem = sum(p.get("count", 0) for p in props if p.get("kind") == "semantic")
            lines.append(f"Codex 제안: 데이터 {sum(p.get('kind') == 'data' for p in props)}건 · 시맨틱 {sem}건 "
                         f"(목록: reports/ops/codex_proposals_{date.today():%Y-%m-%d}.md)")
            lines.append(f"- 자동 적용(비치명, 백업 보관): {', '.join(auto) if auto else '없음'}")
            lines += [f"- 승인 필요 {p['id']}: {p.get('reason_ko') or str(p.get('problem', ''))[:100]}"
                      f" — 목적: {p.get('purpose_ko') or '정보 없음'}" for p in need]
            lines.append(f"- 확인할 파일 변경 없음(지적만) {nofile}건 — 수정본이 없어 반영된 것 없음, 코드 수정 대상")
    warns = _warnings(res)
    if warns:
        lines += ["주의(실패 아님 — 갱신 건너뜀):"] + [f"- {w}" for w in warns]
    out = {"subject": subject, "body": "\n".join(lines), "failed": bool(failed), "steps": len(res)}
    OPS.mkdir(parents=True, exist_ok=True)
    (OPS / f"daily_summary_{date.today():%Y-%m-%d}.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def weekly() -> dict:
    days = []
    for i in range(7):
        d = date.today() - timedelta(days=i)
        f = OPS / f"daily_summary_{d:%Y-%m-%d}.json"
        days.append((d, json.loads(f.read_text(encoding="utf-8")) if f.exists() else None))
    ran = [x for _, x in days if x]
    ok = sum(1 for x in ran if not x["failed"])
    lines = [f"Last 7 days: {len(ran)} runs, {ok} fully finished, {len(ran) - ok} with failures, "
             f"{7 - len(ran)} days without a run."]
    lines += [f"- {d:%a %d %b}: " + (x["subject"].split(": ", 1)[-1] if x else "no run") for d, x in sorted(days)]
    return {"subject": f"[Nexus] Weekly summary, {date.today() - timedelta(days=6):%d %b} to {date.today():%d %b %Y}",
            "body": "\n".join(lines),
            "failed": len(ran) - ok > 0, "steps": len(ran)}


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "daily"
    out = weekly() if mode == "weekly" else daily()
    print(out["body"])
    print("__SUMMARY__" + json.dumps(out, ensure_ascii=False))
