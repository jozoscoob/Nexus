"""월간 모델 점검 — 공개 벤치마크에서 현재 지정 모델의 점수를 찾아 교체 후보를 보고(자동 교체 없음).

승인자 지시(2026-12-10, 역할 중복 의견 7): 에이전트·스킬 모델을 SWE 등 벤치마크 점수로 고른다.
절차(docs/operations/model_selection_procedure_2026_12_11.md):
  1) 매월 첫 주간 정비(일 09:00)에서 한 번 실행 — 이번 달 보고 파일이 있으면 건너뜀(--force로 재실행)
  2) 벤치마크 페이지 본문에서 지정 모델 별칭을 찾고 가까운 백분율을 점수로 기록
  3) 지정 모델보다 높은 점수의 같은 계열 모델이 보이면 '후보'로만 표시 — 설정·코드는 바꾸지 않음
  4) 아침 메일 4부가 생성 36시간 안의 보고를 한 줄로 싣는다
출력: reports/ops/model_benchmark_{YYYY-MM}.json
"""
from __future__ import annotations

import argparse
import html
import json
import re
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "reports" / "ops"
MODELS_CFG = ROOT / "config" / "llm_models.json"

# 공개 벤치마크 — 코드 작업(SWE)·터미널 작업·일반 추론. 페이지 구조가 바뀌어도 본문 문자열 검색이라 깨지지 않게 함
# swebench.com 공식 표는 화면을 스크립트로 그려 본문 판독이 안 됨(2026-12-11 확인) — 집계 사이트로 대체
# 1차 기준(승인자 지정 2026-12-11): 아래 4개 리더보드. 화면을 스크립트로 그리는 페이지는 본문 판독이 안 되면
# '미게재'로 남고 점검은 멈추지 않는다. 2차(보조): 지정 모델이 실리는 터미널·SWE 벤치마크.
SOURCES = {
    "Open LLM Leaderboard": "https://huggingface.co/spaces/open-llm-leaderboard/open_llm_leaderboard",
    "LiveBench": "https://livebench.ai/",
    "Aider polyglot": "https://aider.chat/docs/leaderboards/",
    "BigCode Models": "https://huggingface.co/spaces/bigcode/bigcode-models-leaderboard",
    "Terminal-Bench": "https://www.tbench.ai/leaderboard",
    "SWE-bench Verified(집계)": "https://benchlm.ai/benchmarks/swe-bench-verified",
}
PRIMARY = {"Open LLM Leaderboard", "LiveBench", "Aider polyglot", "BigCode Models"}
# 모델 id → 페이지에 실리는 표기
ALIASES = {
    "claude-opus-5-5": ["Claude Opus 5.5", "Opus 5.5"],
    "claude-sonnet-5-5": ["Claude Sonnet 5.5", "Sonnet 5.5"],
    "gpt-6.2-sol": ["GPT-6.2 Sol", "GPT-6.2-Sol", "gpt-6.2-sol", "GPT-6.2"],
    "gpt-6-luna": ["GPT-6 Luna", "GPT-6-Luna", "gpt-6-luna"],
}
# 같은 계열의 더 새 모델 표기(후보 탐지용) — 계열 이름 + 버전
FAMILY_RE = re.compile(r"\b((?:Claude )?(?:Opus|Sonnet|Haiku|Fable|Mythos) \d+(?:\.\d+)?"
                       r"|GPT-\d+(?:\.\d+)?(?: (?:Sol|Luna|Astra))?)\b")
PCT_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s?%(?:\s*±\s*(\d{1,2}(?:\.\d+)?)\s?%)?")
WINDOW = 120   # 별칭 뒤 몇 글자 안의 첫 백분율을 점수로 봄


def _text(url: str) -> str:
    r = httpx.get(url, timeout=httpx.Timeout(30, connect=15), follow_redirects=True,
                  headers={"User-Agent": "nexus-model-check/1.0"})
    r.raise_for_status()
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", r.text, flags=re.S | re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)))


def _score_after(text: str, pos: int) -> tuple[float, float] | None:
    """(점수, 95% 신뢰구간 반폭 — 없으면 0)."""
    m = PCT_RE.search(text, pos, pos + WINDOW)
    if not m or float(m.group(1)) > 100:
        return None
    return float(m.group(1)), float(m.group(2) or 0)


def _vendor(label: str) -> str:
    return "openai" if label.upper().startswith("GPT") else "anthropic"


def scan(text: str) -> tuple[dict, dict]:
    """(지정 모델별 점수, 페이지에 보이는 계열 모델별 점수)."""
    ours = {}
    for mid, names in ALIASES.items():
        for n in names:
            i = text.find(n)
            if i >= 0:
                sc = _score_after(text, i + len(n))
                ours[mid] = {"label": n, "score": sc[0] if sc else None, "ci": sc[1] if sc else None}
                break
    seen = {}
    for m in FAMILY_RE.finditer(text):
        sc = _score_after(text, m.end())
        if sc is not None and sc[0] > seen.get(m.group(1), (-1, 0))[0]:
            seen[m.group(1)] = sc
    return ours, seen


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    month = datetime.now().strftime("%Y-%m")
    out = OUT_DIR / f"model_benchmark_{month}.json"
    if out.exists() and not a.force:
        print(f"[정보] 이번 달 모델 점검 완료됨({out.name}) — 건너뜀")
        return 0
    assigned = json.loads(MODELS_CFG.read_text(encoding="utf-8")).get("agent_models", {})
    in_use = sorted({v[0] for k, v in assigned.items() if not k.startswith("_")})
    pages, candidates = {}, []
    for name, url in SOURCES.items():
        try:
            ours, seen = scan(_text(url))
        except Exception as e:   # 한 페이지 실패가 점검 전체를 막지 않게
            pages[name] = {"url": url, "tier": "1차" if name in PRIMARY else "2차",
                           "error": f"{type(e).__name__}: {str(e)[:120]}"}
            print(f"[경고] {name} 조회 실패 — {e}")
            continue
        pages[name] = {"url": url, "tier": "1차" if name in PRIMARY else "2차", "ours": ours,
                       "top_seen": {k: v[0] for k, v in sorted(seen.items(), key=lambda x: -x[1][0])[:10]}}
        # 후보: 같은 회사 지정 모델 최고점보다 높은 모델. 신뢰구간이 겹치면 '근소 우위'로만 표시
        for label, (s, ci) in seen.items():
            if any(label == n or label in n for ns in ALIASES.values() for n in ns):
                continue
            mine = [(v["score"], v["ci"] or 0) for k, v in ours.items()
                    if v.get("score") is not None and _vendor(ALIASES[k][0]) == _vendor(label)]
            if not mine:
                continue
            best, best_ci = max(mine)
            if s > best:
                clear = (s - ci) > (best + best_ci)
                candidates.append({"benchmark": name, "model": label, "score": s, "ci": ci,
                                   "best_assigned": best, "verdict": "우위" if clear else "근소 우위(신뢰구간 겹침)"})
    report = {"generated_at": datetime.now().isoformat(timespec="seconds"), "models_in_use": in_use,
              "pages": pages, "candidates": candidates,
              "note": "후보는 보고만 함 — 교체는 최종 결정자 승인 후 .claude/agents frontmatter·INDEX·llm_models.json 동시 수정. "
                      "1차 리더보드에 지정 모델이 없으면 고정 과제 시험(docs/operations/model_eval_2026_12)으로 판단"}
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    found = sum(1 for p in pages.values() for v in p.get("ours", {}).values() if v.get("score") is not None)
    print(f"[완료] 월간 모델 점검 — 페이지 {len(pages)}개 · 지정 모델 점수 확인 {found}건 · 후보 {len(candidates)}건 → {out.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
