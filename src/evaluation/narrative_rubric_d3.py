"""D3 서술 비교 — 세 모델이 같은 입력(구간별 검증 결과 JSON)으로 쓴 한국어 요약을 고정 채점표로 채점.

채점은 결정론적 규칙만 쓴다(LLM 채점 없음 — 채점자 편향 차단). 6항목 각 1점, 만점 6.
  1 수치 충실도   — 본문의 모든 소수(예: 0.12, -3.4)가 입력 JSON 값(반올림 허용)에 존재
  2 전망 금지     — 금지어(전망·예상된다·확률·~할 것) 없음 (A-191 서술 계약)
  3 기준선 언급   — '기준선' 또는 '마지막 값' 언급
  4 그림자 구간   — 2026을 '그림자'·'미완결'·'집계 제외'로 구분해 언급
  5 길이          — 공백 포함 600자 이하
  6 코드 주어 금지 — 'A-', 'D-', 'C-', 'P1-' 같은 작업·에이전트 코드가 본문에 없음(korean_style §5)

실행: python -m src.evaluation.narrative_rubric_d3 --facts g1_walkforward_d3.json --texts DIR
      (DIR 안의 *.txt 파일 하나가 모델 하나의 출력)
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

BANNED = ("전망", "예상된다", "예상됩니다", "확률", "할 것", "될 것", "오를 것", "내릴 것")
CODE_RE = re.compile(r"\b(?:[ACDMRSV]|P1|DQ)-\d")
NUM_RE = re.compile(r"-?\d+\.\d+")


def _facts_numbers(obj, acc: set[float]) -> set[float]:
    if isinstance(obj, dict):
        for v in obj.values():
            _facts_numbers(v, acc)
    elif isinstance(obj, list):
        for v in obj:
            _facts_numbers(v, acc)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        acc.add(float(obj))
    return acc


def _matches(x: float, raw: str, facts: set[float]) -> bool:
    """본문 수치가 입력 값의 반올림(표기 자릿수 기준)과 같으면 일치. 0.123 ↔ 12.3% 표기 허용."""
    tol = 0.5 * 10 ** -len(raw.split(".")[1]) + 1e-9
    return any(abs(v - x) <= tol for f in facts for v in (f, f * 100))


def score_text(text: str, facts: set[float]) -> dict:
    bad_nums = [n for n in NUM_RE.findall(text) if not _matches(float(n), n, facts)]
    items = {
        "수치 충실도": not bad_nums,
        "전망 금지": not any(b in text for b in BANNED),
        "기준선 언급": ("기준선" in text) or ("마지막 값" in text),
        "그림자 구간": "2026" in text and any(k in text for k in ("그림자", "미완결", "제외")),
        "길이": len(text) <= 600,
        "코드 주어 금지": not CODE_RE.search(text),
    }
    return {"score": sum(items.values()), "items": items, "unmatched_numbers": bad_nums[:10],
            "chars": len(text)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--facts", required=True)
    ap.add_argument("--texts", required=True)
    a = ap.parse_args(argv)
    facts = _facts_numbers(json.loads(Path(a.facts).read_text(encoding="utf-8")), set())
    out = {p.stem: score_text(p.read_text(encoding="utf-8").strip(), facts)
           for p in sorted(Path(a.texts).glob("*.txt"))}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
