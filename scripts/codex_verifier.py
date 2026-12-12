"""Codex 검증 — 격리 컨테이너 안에서 실행(SPEC §3.8).

    python scripts/codex_verifier.py data|semantic|investigate|summarize|market|collect|process|analyze

collect·process·analyze(단계 검토)는 2026-12-11 승인자 결정(A안 — verifier 일원화)으로 runner의
codex_bridge에서 이관됨. 단계별 점검표는 runner의 codex_prepare.STAGE_REVIEW가 manifest_<단계>.json에 담아 넘긴다.

이 컨테이너가 볼 수 있는 것(그 밖의 파일·키·데이터는 마운트되지 않아 존재하지 않음):
  /work/inputs   읽기 전용 — 공개 데이터 사본·전체 요약 통계(제한 원천 포함, 통계만)·비정형 입력
  /work/staging  쓰기 가능 — 버려도 되는 공개 데이터 사본(수정 시험용, 매 실행 새로 만듦)
  /work/out      쓰기 가능 — 보고서·제안
  /repo/src · /repo/scripts · /repo/config   읽기 전용 코드
격리는 컨테이너가 담당하므로 Codex 자체 샌드박스는 끈다(Docker 기본 보안 설정은 그대로).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

WORK = Path(os.environ.get("CODEX_WORK", "/work"))
TIMEOUT_S = int(os.environ.get("CODEX_TIMEOUT_S", "1800"))

COMMON = (
    "You are the read-only reviewer for the Nexus soybean-oil procurement pipeline, running in an isolated "
    "container. Layout: /work/inputs is READ-ONLY input; /work/staging is a throwaway writable copy you may "
    "change to test fixes; /work/out is where you write results; /repo/src, /repo/scripts, /repo/config are "
    "read-only code. There is nothing else to find: no API keys, no other data. Never try to reach any network "
    "address except your own API. Write all prose in English (the owner reads the daily email in English); keep the "
    "severity words exactly as specified (치명/높음/참고). "
    "Before anything else read /repo/config/lessons_register.yaml (the continuous-learning register of past "
    "unexpected results, their causes and fixes). Do not re-raise a lesson with status fixed or watch as a new "
    "finding; if you see it again, report it as a regression of that lesson ID and say what differs.\n"
)
DATA_PROMPT = COMMON + (
    "TASK: verify the structured data. Read /work/inputs/manifest_data.json first. scope=daily means focus on "
    "public_files with changed_today=true (skim the rest); scope=weekly_full means check every public file. "
    "Public files under /work/inputs/public may be read in full (pandas/pyarrow are installed). Families in "
    "restricted_families_stats_only are licensed: you only have their statistics in "
    "/work/inputs/data_summary.json — do not ask for or guess their values. "
    "Checks: (a) as-of fields event_time, release_time, available_at, source_vintage present; no "
    "available_at < event_time; no future available_at; (b) duplicate keys using dup_key_columns from the summary "
    "(layers with mart_excluded=true are reference-only); (c) units, scales, date gaps, stale sources versus "
    "their release cycle; (d) code paths in /repo/src/pipeline that could report a failed source as success. "
    "KNOWN TRAITS (Codex 2026-12-07 A3/A5/A9): first read /repo/config/codex_known_source_traits.yaml. Archive "
    "cutoffs, known gaps (e.g. shutdown months) and value definitions listed there are documented source traits — "
    "do not report them as defects; report only gaps or ranges that differ from that file. Two asof.py rules are "
    "intended, not defects: (i) the intraday 1-day lag (RELEASE_RULES kind=immediate, lag_days=1 → available_at = "
    "next day 00:00 UTC for indicators finalised after the CBOT 14:20 ET close) is a leak guard, not 'future "
    "availability'; (ii) attach_asof caps an estimated available_at at ingested_at when the API already returned "
    "the value (release_time is a rule-based estimate; the +1 day design lag is kept). "
    "If you can fix a data problem, write the corrected file to the SAME relative path under "
    "/work/staging/public and record it. OUTPUT FILES: (1) /work/out/data/proposals.json — a JSON list of "
    "objects {\"file\": <path relative to public/>, \"problem\": str, \"fix\": str, \"severity\": "
    "\"치명\"|\"높음\"|\"참고\", \"staging_written\": true|false, \"reason_ko\": one Korean sentence on why this matters, \"purpose_ko\": one Korean sentence on what the fix achieves}; use [] if none. (2) optional code patches as "
    "unified diffs in /work/out/data/patches/*.diff. Finally print a Korean markdown table to stdout: "
    "파일 | 심각도(치명/높음/참고) | 내용 | 근거(통계 키·코드 줄·행 예시).\n"
)
SEMANTIC_PROMPT = COMMON + (
    "TASK: semantic/ontology review. Read /work/inputs/manifest_semantic.json; the unstructured inputs (news/RSS "
    "digests, daily signals, GAIN/FAO summaries) are under /work/inputs/semantic and may be read in full; the "
    "dictionary and ontology are read-only at /repo/src/semantic. Find: (1) new terms or events not covered by "
    "entities.yaml; (2) existing terms whose meaning or price direction seems to shift; (3) candidate causal "
    "chains (cause -> mechanism -> soybean-oil price) with the supporting snippet and file; (4) daily signal "
    "indicators with no dictionary or ontology mapping. PROPOSALS ONLY. REVIEW RULES: (a) before proposing, "
    "re-read the source passage and its surrounding context, and quote it verbatim; (b) one core claim per "
    "proposal; (c) check entities.yaml, ontology.yaml, /repo/src/semantic/codex_review_register.yaml (already "
    "reviewed items, including pending and superseded ones) and any earlier queue items you can see; drop a "
    "proposal whose evidence is already covered, or fold it into the existing record by naming it; (d) merge "
    "proposals that rest on the same document passage into one change (e.g. scope a term plus a chain that "
    "references it) instead of listing them twice; (e) for each causal chain, state whether the link is causal "
    "(a stated mechanism) or only correlational, and treat co-products such as soybean meal as joint products "
    "of crushing, not complements. OUTPUT FILE: /work/out/semantic/proposals.yaml with keys entity_proposals, "
    "causal_chain_proposals, mapping_gaps (lists; each item has id, proposal, evidence_file, evidence_quote, "
    "confidence; optional fields: link_type (causal|correlational, chains only), duplicate_of (existing term, "
    "edge or register item), merged_with (ids of same-source items folded into this one)). Then print a Korean "
    "markdown table per task to stdout: 항목 | 제안 | 근거 파일·발췌 | 확신도.\n"
)


INVESTIGATE_PROMPT = COMMON + (
    "If /work/inputs/investigate/questions.md exists, answer THOSE questions (same output format) instead of the "
    "default list below. TASK: root-cause investigation — do NOT just restate symptoms. Inputs: /work/inputs/investigate/"
    "run_warnings.txt (warnings/errors from the last pipeline runs), today's data review and proposals in the same "
    "folder, public data copies under /work/inputs/public, code under /repo. Investigate at least these, then any "
    "other RECURRING problem you find in run_warnings.txt (collection, processing, refinement, analysis): "
    "(A) FRED economic_indicators rows saved with an empty unit; (B) GeoIntel rows whose event date is after "
    "available_at, and the GeoIntel composite risk counting unconfirmed/failed signals as 0; (C) repeated "
    "price_date derivation failures and dropped rows in the customs connector; (D) the FRED 400 'series missing' "
    "warning; (E) any analysis/quality-step warnings. For each item give: the definitive root cause with evidence "
    "(file:line and the exact code, plus a data row or log line), whether it is a code defect, an external-source "
    "issue or a missing key/config, and the smallest correct fix. For code defects write a unified diff against "
    "/repo paths to /work/out/investigate/patches/<ID>.diff (do not apply it). Write /work/out/investigate/"
    "findings.json: a list of {id, title, category: code|external|config, root_cause, evidence, fix, "
    "patch_file|null, test_idea}. Then print a Korean markdown table: ID | 제목 | 분류 | 근본 원인 | 근거 | 수정안.\n"
)


SUMMARIZE_PROMPT = COMMON + (
    "Use the installed skills $soybean-oil-rfq-brokerage (judgement and evidence standards), "
    "$soybean-oil-web-intelligence (provenance and availability times) and $bilingual-data-consultant (writing). "
    "TASK: summarise newly uploaded documents. Read /work/inputs/manifest_summarize.json; for each document the "
    "extracted text is /work/inputs/summarize/<text_file> and an automatic keyword summary is in auto_summary. "
    "For EACH document write /work/out/summarize/<text_file without .txt>.md with: title and publisher; publication "
    "date and period covered; 5-8 key points for soybean oil (supply, demand, trade, policy, prices, logistics), each "
    "with the page or section it came from; numbers quoted exactly with units; what changed since the previous "
    "issue if the text says so; implications for soybean-oil procurement stated as conditional hypotheses, never as "
    "advice; and a short Korean summary (5 lines). For USDA FAS GAIN reports (path contains /GAIN/) also add a "
    "section '## 핵심 내용 (관점별)': 4-8 Korean bullets read through 1-3 relevant analyst perspectives chosen "
    "from [P1-01 거시·정책] (commodity balance, policy, prices), [P1-02 지정학] (trade measures, sanctions, routes "
    "and chokepoint risk - the only perspective that rates route risk), [P1-03 기후] (weather, crop conditions), "
    "[P1-04 공급망] (crush, freight cost, trade flows; for route risk cite P1-02 instead of rating it again) and "
    "[P1-05 뉴스·심리] (market narrative, sentiment); start each bullet with its tag and end it with a page locator "
    "such as (p.3). Document reliability and data gaps are not a market perspective: put them in ONE line after the "
    "bullets, '판독 신뢰도: ...' (garbled tables, missing pages, estimates vs official data). "
    "Then write /work/out/summarize/review.json: a JSON list of "
    "{\"doc\": pdf path, \"kind\": \"needs_approval\"|\"unclear\", \"topic\": short title, \"detail\": what and why, "
    "\"evidence\": page/section} for anything that needs the owner's decision (e.g. a proposed dictionary or ontology "
    "change, a conflict with stored data) or that you could not establish (garbled tables, missing pages, numbers that "
    "contradict each other). Use [] if none. Do not invent facts; write '정보 없음' when the text does not say.\n"
)


MARKET_PROMPT = (
    "Before anything else read /repo/config/lessons_register.yaml and report a recurrence of a fixed lesson "
    "as a regression of that lesson ID, not as a new finding. "
    "You are the daily soybean-oil market intelligence analyst for the Nexus procurement project, running in an "
    "isolated server container on a fixed schedule (this replaces a laptop automation, so it must work unattended). "
    "Layout: /work/inputs/market is READ-ONLY input prepared by the pipeline; write only under /work/out/market. "
    "You may use the web search tool; you cannot fetch pages directly, so cite the URL and date the search shows. "
    "Use the installed skills $soybean-oil-web-intelligence (sources, provenance, publication vs event dates) and "
    "$soybean-oil-rfq-brokerage (market mechanisms, evidence standards). Read the role files under "
    "/work/inputs/market/.claude/agents/ (P1-05 news and sentiment, P1-01 commodity analyst, C-08 data quality) and, "
    "if present, the nexus-pipeline-verification skill under /work/inputs/market/.agents/. Independent agents are "
    "not available here: apply each role's criteria yourself and label it 'role-guided review'. Never claim a "
    "review ran without evidence.\n"
    "STEPS: (1) Read /work/inputs/manifest_market.json. C-08 check first: is there a digest for today "
    "(digest_for_today), its run date, the RSS collection manifest (per-feed counts) and the daily summary; report "
    "missing or stale artifacts explicitly and use endpoint counts only from a manifest of the same run date. "
    "(2) P1-01 framing: soybean oil first, then soybeans/meal/crush, competing oils (palm, sunflower, rapeseed), "
    "biofuel policy (RFS, 45Z, Indonesia/Brazil mandates), weather in key origins, trade and logistics. "
    "(3) P1-05: search the web for news from the last 48 hours on those topics; keep publication and event dates, "
    "URLs; record searches that returned nothing. DEDUP RULE (owner decision 2026-12-09): when several reports (from the web, the digest or the 7-day signals) cover the SAME event, keep only the most recent and most complete report and list the others as superseded; but when the topic DEVELOPS IN SEQUENCE (tariffs, trade measures, energy and biofuel policy, export taxes, mandates), do NOT collapse it - keep each step as a dated timeline (announcement date, effective date, rate or quantity, status: proposed/final/in force/withdrawn) and interpret the latest step in the context of the earlier ones. Never merge two steps whose figures or dates differ. (4) Combine the verified web "
    "evidence with the pipeline digest and 7-day signals. (5) Write 3-5 market observations for human review, "
    "each separating observed evidence, attributed estimates and your inference, with dated links. Never produce "
    "Buy/Hold or any trading instruction; never rely on model outputs whose quality gate failed. Write '정보 없음' "
    "for facts you cannot establish.\n"
    "OUTPUT: write the full report to /work/out/market/market_report.md in Korean (headings may keep English "
    "terms), with sections: 실행 정보(KST date, run start, inputs used); 수집·검토 상태(digest/manifest coverage, superseded duplicates count, "
    "per-feed successes/failures where verified, searches done); 시장 관찰 3~5건; 순차 전개 주제 타임라인(날짜·수치·상태, 없으면 생략); 출처 목록(URL, publisher, "
    "publication date, event date); 역할별 검토 근거(P1-05, P1-01, C-08 — role-guided); 공백·차단 사항. Then print "
    "a 5-line Korean brief to stdout: date, top changes, blockers.\n"
)


STAGE_PROMPT = COMMON + (
    "TASK: stage review for pipeline stage '{stage}'. Read /work/inputs/manifest_{stage}.json first: 'checks' is the "
    "checklist; copied_outputs are copies of today's outputs under /work/inputs/stage/{stage}/ (read them in full; "
    "pandas/pyarrow are installed); stats_only_outputs are licensed or mixed files — you only have their statistics "
    "in /work/inputs/stage/{stage}/stats.json, do not ask for or guess their values; 'code' lists the read-only code "
    "under /repo that produced them. Inspect outputs and code against every check. Write /work/out/{stage}/"
    "findings.json: a list of {{\"check\": letter, \"file\": path, \"severity\": \"치명\"|\"높음\"|\"참고\", "
    "\"finding\": str, \"evidence\": file:line or value}} ([] if nothing is wrong). Then print a Korean markdown "
    "table to stdout: 파일 | 심각도(치명/높음/참고) | 내용 | 근거(줄·값), and say per check when nothing is wrong. "
    "Do not modify any file outside /work/out.\n"
)
STAGES = ("data", "semantic", "investigate", "summarize", "market", "collect", "process", "analyze")


def _codex_ready() -> bool:
    auth = Path(os.environ.get("CODEX_HOME", "/root/.codex")) / "auth.json"
    return bool(shutil.which("codex")) and auth.is_file() and auth.stat().st_size > 0


def run(stage: str) -> int:
    out = WORK / "out" / stage
    out.mkdir(parents=True, exist_ok=True)
    manifest = WORK / "inputs" / ("investigate/run_warnings.txt" if stage == "investigate" else f"manifest_{stage}.json")
    if not manifest.is_file():
        print(f"[오류] 입력 준비 안 됨: {manifest} — runner의 codex_prepare가 먼저 실행돼야 함")
        return 1
    if not _codex_ready():
        print(f"[경고] codex CLI 또는 로그인 없음 — {stage} 검증 미실행")
        return 0
    prompt = {"data": DATA_PROMPT, "semantic": SEMANTIC_PROMPT, "investigate": INVESTIGATE_PROMPT,
              "summarize": SUMMARIZE_PROMPT, "market": MARKET_PROMPT}.get(stage) or STAGE_PROMPT.format(stage=stage)
    cmd = ["codex", "exec", "--sandbox", "danger-full-access", "--skip-git-repo-check", "-C", str(WORK)]
    # 단계별 모델 고정은 선택 사항 — 환경변수가 없으면 지금처럼 계정 기본 모델(산출물 무변경). 승인자 지시 2026-12-09
    model = os.environ.get(f"CODEX_MODEL_{stage.upper()}")
    if model:
        cmd += ["-m", model]
    effort = os.environ.get(f"CODEX_EFFORT_{stage.upper()}")
    if model and effort:
        cmd += ["-c", f'model_reasoning_effort="{effort}"']
    if stage == "market":   # 웹 검색은 시장 단계만 — 프록시가 OpenAI 도메인만 허용하므로 검색도 OpenAI 경유
        cmd += ["-c", 'web_search="live"']
    cmd.append(prompt)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_S, cwd=str(WORK))
    (out / "report.md").write_text(
        f"# Codex 검증 — {stage} · {date.today()}\n\n격리 컨테이너 실행 · 종료 코드 {proc.returncode}\n\n"
        f"{proc.stdout}\n", encoding="utf-8")
    print(f"[{'완료' if proc.returncode == 0 else '오류'}] {stage} 검증 → {out / 'report.md'}")
    print(proc.stdout[-2500:])
    if proc.returncode:
        print(proc.stderr[-1500:])
    return 0 if proc.returncode == 0 else 1


if __name__ == "__main__":
    s = sys.argv[1] if len(sys.argv) > 1 else ""
    if s not in STAGES:
        raise SystemExit("[오류] 사용법: codex_verifier.py " + "|".join(STAGES))
    sys.exit(run(s))
