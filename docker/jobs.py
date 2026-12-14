"""n8n → 파이프라인 작업 실행 엔드포인트 (D-053).

POST /run/<job> 로 정해진 작업만 실행한다(임의 명령 불가). 한 번에 하나만 실행.
subprocess는 파이프라인 단계 오케스트레이션 용도이며 데이터 접근은 각 스크립트의 SDK가 담당한다.
"""
import hmac
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PY = sys.executable
# 2026-11-19: Actions 정지(09-29~)로 Actions 전용이던 geointel·shipping 수집을 로컬로 이관 +
#   portwatch(IMF 해협 통과 척수 — AISstream 해협 집계 대체) 신규. Perplexity 경로는 2026-12-11 전면 제거.
CONNECTORS = ["economic", "climate", "gpr", "wasde", "production", "commodity", "customs", "cot",
              "geointel", "shipping", "portwatch", "maritime_alerts", "acled", "agtransport",
              "ais",   # 2026-12-12: 해협 위험 복합 지수(수신기 일별 파일 기반) 수집 목록 복귀
              "public_capture",   # 2026-12-12: 동결 BDI 대체 확인값(공개 RSS 캡처·BDRY) — 신선도 전용
              "policy_sources"]   # 2026-12-12: EPU·미 연방관보(RFS·대중 관세) — 검색 LLM 대체, 신선도 전용
MANUAL_PARSERS = ["ingest_te_xlsx", "normalize_te_units", "ingest_wasde_xlsx", "ingest_psd_data", "ingest_gats_data",
                  "ingest_ice_volumes", "ingest_nasa_power_xlsx", "ingest_customs_gw_uploads",
                  "ingest_fx_brl_usd_xlsx", "ingest_enso_oni_xlsx"]

# 작업명 → (단계 목록, 실패 시 중단 여부). 수집은 비치명, 마트·게이트는 fail-closed(A-108).
JOBS: dict[str, tuple[list[list[str]], bool]] = {
    "databento": ([[PY, "scripts/ingest_databento_bo.py"]], True),
    "collect_free": ([[PY, f"src/pipeline/connectors/{c}_connector.py"] for c in CONNECTORS], False),
    "manual_parsers": ([[PY, f"scripts/{s}.py"] for s in MANUAL_PARSERS]
                       + [[PY, "-m", "src.features.structural_indicators"]], False),
    # 목표변수(CBOT_BO_CLOSE) 발행이 선행돼야 준비도 게이트가 열림 — Actions 전용이던 단계를 로컬에도
    #   배치(2026-11-17). 무료 경로: 커밋된 Databento CSV + yfinance 정산가 교차검증(유료 API 미호출).
    "mart": ([[PY, "scripts/validate_session_close.py"],
              [PY, "scripts/data_readiness.py"],
              [PY, "-m", "src.features.build_feature_mart", "--self-test"],
              [PY, "-m", "src.features.build_feature_mart"],
              [PY, "scripts/validate_asof.py"]], True),
    # 단일 파이프라인(SPEC §3.1): ②정제의 마트 생성 / ③품질 점검을 분리한 작업 — 기존 'mart'는 시연·주간 정비용으로 유지
    "mart_build": ([[PY, "scripts/validate_session_close.py"],
                    [PY, "-m", "src.features.build_feature_mart", "--self-test"],
                    [PY, "-m", "src.features.build_feature_mart"]], True),
    "quality": ([[PY, "scripts/data_readiness.py"],
                 [PY, "scripts/validate_asof.py"],
                 [PY, "scripts/validate_semantic_layer.py", "--strict"],
                 [PY, "-m", "pytest", "-q", "tests"]], False),
    # Codex 검증(SPEC §3.8): runner가 입력 준비(공개 사본·제한 원천은 통계만) → 격리 검증 컨테이너 호출 → 제안 게이트.
    #   검증 컨테이너가 없으면(노트북) 호출 단계가 '미실행'으로 건너뜀
    #   2026-12-12(승인자 지시 — 규칙 먼저·LLM은 규칙이 못 보는 것만): C-08 품질 규칙이 먼저 판정하고 그 결과가
    #   Codex 입력(rule_results.json)으로 넘어간다. 규칙 실패는 단계 실패로 기록되지만 Codex 검토는 계속 진행(비치명).
    "codex_verify_data": ([[PY, "-m", "src.pipeline.validators.c08_dq_validator", "--latest-only"],
                           [PY, "scripts/codex_prepare.py", "data"], [PY, "scripts/codex_remote.py", "data"],
                           [PY, "scripts/codex_gate.py"], [PY, "scripts/codex_review_log.py", "gate"]], False),
    "codex_verify_semantic": ([[PY, "scripts/codex_prepare.py", "semantic"],
                               [PY, "scripts/codex_remote.py", "semantic"]], False),
    # 근본 원인 조사(승인자 지시 2026-11-26): 최근 실행 경고·오류 + 오늘 검토 결과 → Codex가 원인·근거·수정 diff 제안(적용은 작업자)
    # 승인자 수동 업로드 PDF(FAO AMIS·GAIN·WASDE)의 Codex 요약(2026-12-03) — 신규·변경분만, 검토 항목은 날짜 폴더로
    "codex_summarize": ([[PY, "scripts/codex_prepare.py", "summarize"], [PY, "scripts/codex_remote.py", "summarize"],
                         [PY, "scripts/codex_review_log.py", "summarize"]], False),
    # USDA FAS GAIN 월간 수집(승인자 지시 2026-12-07) — Biofuels·Oilseeds 신규 보고서 수집→요약→판독→시계열,
    #   + 참고 카테고리(Commodities/ — 2026-12-09, docs/operations/gain_commodities_2026_12_09.md) 기본 범위 all
    # 이어서 Codex 요약 단계(신규 PDF만). 매월 첫 영업일 08:00 KST(n8n nexus_gain_monthly)
    "gain_monthly": ([[PY, "scripts/fetch_gain_reports.py"], [PY, "scripts/gain_postprocess.py"],
                      [PY, "scripts/ingest_gain_pdf.py", "--incremental"],
                      [PY, "scripts/build_unstructured_timeseries.py"],
                      [PY, "scripts/codex_prepare.py", "summarize"], [PY, "scripts/codex_remote.py", "summarize"],
                      [PY, "scripts/codex_review_log.py", "summarize"]], False),
    # 일별 시장 인텔리전스(승인자 지시 2026-12-07) — PC Codex 자동화를 서버로 이관, 매일 05:00 KST(n8n)
    "codex_market": ([[PY, "scripts/codex_prepare.py", "market"], [PY, "scripts/codex_remote.py", "market"]], False),
    # GDELT 원시 파일 병행 수집(섀도, 2026-12-08~21) — data/shadow 전용, 점수·경보 미사용
    "gdelt_shadow": ([[PY, "scripts/gdelt_shadow.py"]], False),
    "codex_investigate": ([[PY, "scripts/codex_prepare.py", "investigate"],
                           [PY, "scripts/codex_remote.py", "investigate"]], False),
    # 메일 본문 생성(실행 요약·주간 요약) — n8n이 응답의 마지막 줄 JSON을 메일로 보냄
    "pipeline_summary": ([[PY, "scripts/pipeline_summary.py", "daily"]], False),
    # 보고서 Google Drive 저장(승인자 승인 2026-11-26) — 날짜별 폴더, 링크는 메일에. rclone 미설정이면 건너뜀(비치명)
    "drive_upload": ([[PY, "scripts/drive_upload.py"],
                      [PY, "scripts/drive_upload.py", "--category", "Codex 검토"],
                      [PY, "scripts/drive_upload.py", "--vault"]], False),
    "weekly_summary": ([[PY, "scripts/pipeline_summary.py", "weekly"]], False),
    # TE 시세 xlsx 증분 갱신(TRADING_ECONOMICS_API_KEY) → 정형화 — Actions te_xlsx_update.yml 대체
    "te_update": ([[PY, "scripts/update_te_xlsx_from_api.py", "--mode", "snapshot"],
                   [PY, "scripts/ingest_te_xlsx.py"]], False),
    # 일별 비정형 다이제스트(RSS·GDELT·신호 아카이브) — Actions external_data_refresh 다이제스트 잡 대체
    "digest": ([[PY, "scripts/daily_unstructured_digest.py"]], False),
    # TE 시세 공백 복구(수집 중단 기간을 historical 창으로 재조회 — 일별 스냅샷이 공백을 가리는 문제 대응)
    "te_repair": ([[PY, "scripts/update_te_xlsx_from_api.py", "--mode", "historical", "--repair-gap"],
                   [PY, "scripts/ingest_te_xlsx.py"]], False),
    # G2 Preview 화면: 해상 경로 시나리오 → 화면 생성(portwatch 수집·마트 이후)
    "g2_preview": ([[PY, "-m", "src.logistics.route_scenarios"],
                    [PY, "-m", "src.reporting.g2_preview"]], False),
    # Codex 연동(승인자 도구) — 비정형 크롤러 실행·산출 계약 검증 / 당일 산출물 교차검증. 미설정이면 건너뜀(비치명)
    "codex_crawl": ([[PY, "scripts/codex_bridge.py", "crawl"]], False),
    # 시맨틱 레이어 → Obsidian 볼트 보기(data/vault_view/Nexus). 검증 실패 시 내보내지 않음(정본은 YAML)
    "vault_export": ([[PY, "scripts/validate_semantic_layer.py", "--strict"],
                      [PY, "scripts/export_obsidian_vault.py"]], True),
    "baseline": ([[PY, "-m", "src.evaluation.band_backtest"]], True),
    # 분석·평가: 참고 범위 산출 방식 5종 walk-forward 비교(모델 비교·검증)
    "band_compare": ([[PY, "scripts/g2_band_method_compare.py"]], True),
    # G1 변수 중요도·일별 브리프(약 6분) — 마트 이후. reports/pipeline/g1_daily_brief_*.html
    "g1_report": ([[PY, "src/forecasting/variable_importance_g1.py"]], False),
    # 시연용 빠른 수집 — 해상 경로(PortWatch)·해상 경보 RSS만. 실패해도 저장된 데이터로 이후 단계 진행(비치명)
    "collect_quick": ([[PY, f"src/pipeline/connectors/{c}_connector.py"] for c in ("portwatch", "maritime_alerts")], False),
    # 단계별 Codex 교차검증 — 준비는 runner, 실행은 격리 검증 컨테이너(승인자 결정 2026-12-11 A안 verifier 일원화).
    # 검증 컨테이너 없음·산출물 없음이면 건너뜀(비치명)
    "codex_verify_collect": ([[PY, "scripts/codex_prepare.py", "collect"],
                              [PY, "scripts/codex_remote.py", "collect"]], False),
    "codex_verify_process": ([[PY, "scripts/codex_prepare.py", "process"],
                              [PY, "scripts/codex_remote.py", "process"]], False),
    "codex_verify_analyze": ([[PY, "scripts/codex_prepare.py", "analyze"],
                              [PY, "scripts/codex_remote.py", "analyze"]], False),
    # 최종 산출물: 단계별 성패·소요·산출물 링크를 한 화면으로(reports/ops/pipeline_run_latest.html)
    "run_report": ([[PY, "scripts/pipeline_run_report.py"],
                    [PY, "-m", "scripts.build_terminal"]], False),   # + 대화형 터미널(reports/terminal/nexus_terminal.html)
    "tests": ([[PY, "-m", "pytest", "-q", "tests"]], True),
    # 월간 모델 점검(승인자 지시 2026-12-10 의견 7) — 주간 정비에 붙어 돌고 이번 달 보고가 있으면 건너뜀. 자동 교체 없음
    "model_check": ([[PY, "scripts/model_benchmark_check.py"]], False),
}
# 검증 컨테이너 역할(SPEC §3.8): Codex 검증 작업만 노출하고, 자기 API 토큰을 하위 프로세스에 넘기지 않는다
ROLE = os.environ.get("NEXUS_ROLE", "runner")
if ROLE == "verifier":
    JOBS = {"codex_verify_data": ([[PY, "scripts/codex_verifier.py", "data"]], False),
            "codex_verify_semantic": ([[PY, "scripts/codex_verifier.py", "semantic"]], False),
            "codex_verify_investigate": ([[PY, "scripts/codex_verifier.py", "investigate"]], False),
            "codex_verify_summarize": ([[PY, "scripts/codex_verifier.py", "summarize"]], False),
            "codex_verify_market": ([[PY, "scripts/codex_verifier.py", "market"]], False),
            "codex_verify_collect": ([[PY, "scripts/codex_verifier.py", "collect"]], False),
            "codex_verify_process": ([[PY, "scripts/codex_verifier.py", "process"]], False),
            "codex_verify_analyze": ([[PY, "scripts/codex_verifier.py", "analyze"]], False)}
REPO = os.environ.get("NEXUS_REPO", "/repo")
RUNNER_TOKEN = os.environ.get("VERIFIER_TOKEN" if ROLE == "verifier" else "RUNNER_TOKEN", "")
LOG_DIR = Path(os.environ.get("JOB_LOG_DIR", str(Path(REPO) / "docker" / "logs")))
CHILD_ENV = {k: v for k, v in os.environ.items() if not (ROLE == "verifier" and k.endswith("_TOKEN"))}
TAIL_CHARS = 4000
ALERT_MAX_BYTES = 16384
_lock = threading.Lock()
LOCK_WAIT_S = int(os.environ.get("JOB_LOCK_WAIT_S", "1800"))   # 0이면 기다리지 않고 즉시 409
SUMMARY_PREFIX = "__SUMMARY__"


def _tail(out: str) -> str:
    """출력 끝부분만 남기되 메일 요약 줄(__SUMMARY__)은 통째로 보존한다.

    n8n은 tail에서 `__SUMMARY__`로 시작하는 줄을 찾아 메일을 만든다. 요약이 TAIL_CHARS보다
    길면 앞부분(접두사 포함)이 잘려 '요약 생성 실패' 메일로 떨어졌다(2026-12-04·12-08).
    """
    lines = out.splitlines()
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].startswith(SUMMARY_PREFIX):
            rest = "\n".join(lines[:i] + lines[i + 1:])
            return rest[-TAIL_CHARS:] + "\n" + lines[i]
    return out[-TAIL_CHARS:]


def _total_failures() -> list[str]:
    """오늘 커넥터 상태 파일(src/pipeline/run_status.py)에서 전량 실패로 표시된 커넥터 목록."""
    p = Path(REPO) / "reports" / "ops" / f"connector_status_{time.strftime('%Y-%m-%d')}.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return sorted(k for k, v in data.items() if isinstance(v, dict) and v.get("total_failure"))


def run_job(name: str) -> tuple[int, dict]:
    steps, stop_on_fail = JOBS[name]
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / f"{name}_{time.strftime('%Y%m%d_%H%M%S')}.log"
    results = []
    started_at = time.strftime("%Y-%m-%dT%H:%M:%S")      # 실제 시작 시각(메일 시작 시각 표기용 — 2026-12-12)
    # 작업 실행 ID — 같은 실행의 단계끼리만 결과를 주고받게 한다(규칙 검사 보고서가 이전 실행 것이면 무효, 12-13)
    run_env = {**CHILD_ENV, "NEXUS_JOB_RUN_ID": f"{name}_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"}
    # 중단된 Codex 적용(교체 후 큐 기록 전 중단)이 있으면 어떤 작업보다 먼저 되돌린다 — 다른 작업이
    # 확정되지 않은 원본을 읽지 않게(12-14 7차 검토). 복구가 판단 불가로 멈추면 작업을 시작하지 않는다.
    steps = [[sys.executable, "scripts/codex_apply.py", "--recover"], *steps]
    with log_path.open("w", encoding="utf-8") as log:
        for i, argv in enumerate(steps):
            t0 = time.time()
            proc = subprocess.run(argv, cwd=REPO, capture_output=True, text=True, env=run_env)
            log.write(f"$ {' '.join(argv)}\n{proc.stdout}{proc.stderr}\n")
            results.append({"step": " ".join(argv[1:]), "returncode": proc.returncode,
                            "seconds": round(time.time() - t0, 1),
                            "tail": _tail(proc.stdout + proc.stderr)})
            if proc.returncode != 0 and (stop_on_fail or i == 0):
                break
    failed = [r["step"] for r in results if r["returncode"] != 0]
    recover_failed = bool(results) and results[0]["returncode"] != 0
    status = 500 if failed and (stop_on_fail or recover_failed) else 200
    body = {"job": name, "failed": failed, "log": str(log_path), "steps": results,
            "started_at": started_at, "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    if name.startswith("collect"):
        body["total_failures"] = _total_failures()   # C9: 전량 실패 커넥터(종료 코드 0이어도) — 상태·메일 노출용
    # 실행 결과를 로그 옆 JSON으로 남김 — 실행 보고서(run_report)가 단계별 성패·소요 시간을 읽음
    log_path.with_suffix(".json").write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    return status, body


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: dict) -> None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        self._send(200, {"status": "ok", "jobs": sorted(JOBS)})

    def do_POST(self) -> None:
        # 작업 API 인증(SPEC §3.4): RUNNER_TOKEN이 설정돼 있으면 같은 토큰을 가진 요청만 실행 — 같은 네트워크의 다른 컨테이너 차단
        if RUNNER_TOKEN and not hmac.compare_digest(self.headers.get("X-Runner-Token", ""), RUNNER_TOKEN):
            return self._send(401, {"error": "[오류] 인증 토큰 없음 또는 불일치"})
        if self.path == "/alert":            # n8n 실패 알림 수신 — 크기 제한 후 로그에 한 줄씩 기록
            n = min(int(self.headers.get("Content-Length") or 0), ALERT_MAX_BYTES)
            raw = self.rfile.read(n).decode("utf-8", "replace")
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            with (LOG_DIR / "alerts.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "body": raw}, ensure_ascii=False) + "\n")
            print(f"[경고] 파이프라인 실패 알림 수신 — {raw[:300]}", flush=True)
            return self._send(200, {"status": "recorded"})
        name = self.path.removeprefix("/run/")
        if name not in JOBS:
            return self._send(404, {"error": f"[오류] 알 수 없는 작업: {name}"})
        # 다른 작업이 돌고 있으면 바로 거절하지 않고 최대 LOCK_WAIT_S초 기다린다(2026-12-13: 05:00 시장 작업의
        # Drive 볼트 미러가 길어져 05:35 일별 파이프라인 15단계가 모두 409로 건너뛰어짐). n8n 단계 제한 시간은 2시간.
        got = _lock.acquire(timeout=LOCK_WAIT_S) if LOCK_WAIT_S > 0 else _lock.acquire(blocking=False)
        if not got:
            return self._send(409, {"error": f"[경고] 다른 작업이 실행 중입니다({LOCK_WAIT_S}초 대기 후 거절)."})
        try:
            self._send(*run_job(name))
        finally:
            _lock.release()


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
