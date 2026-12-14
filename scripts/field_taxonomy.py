"""문서 제목 → '대분류 – 소분류' 분야 라벨(고정 분류표 config/summary_taxonomy.yaml).

승인자 지시 2026-12-12(회신 8 — 문서 요약 역할 통합): GAIN·FAO·업로드 PDF 요약과 일별 다이제스트에 같은 분류표를 쓴다.
제목만으로 결정론적으로 정하고, 맞는 항목이 없으면 '기타 – 미분류'(요약 단계의 Codex가 표 안에서만 다시 고를 수 있음).

    python scripts/field_taxonomy.py "26.08_Indonesia_Biofuels Annual"
"""
from __future__ import annotations

import re
import sys
from functools import lru_cache
from pathlib import Path

import yaml

TAXONOMY = Path(__file__).resolve().parents[1] / "config" / "summary_taxonomy.yaml"


@lru_cache(maxsize=1)
def _table() -> tuple[dict, list[tuple[dict, list[re.Pattern]]]]:
    cfg = yaml.safe_load(TAXONOMY.read_text(encoding="utf-8"))
    rows = []
    for lab in cfg["labels"]:
        pats = []
        for kw in lab["keywords"]:
            kw = str(kw).lower()
            if kw.isascii():   # 영문: 단어 시작 일치, 4자 이하는 단어 전체 일치
                tail = r"\b" if len(kw) <= 4 else ""
                pats.append(re.compile(r"\b" + re.escape(kw) + tail))
            else:
                pats.append(re.compile(re.escape(kw)))
        rows.append((lab, pats))
    return cfg["fallback"], rows


def classify(title: str) -> dict:
    """제목 → {'field','sub','perspective','label','matched'} (matched: 맞은 키워드, 없으면 '')."""
    fallback, rows = _table()
    t = re.sub(r"[_]+", " ", (title or "")).lower()
    for lab, pats in rows:
        for pat in pats:
            if pat.search(t):
                return {"field": lab["field"], "sub": lab["sub"], "perspective": lab["perspective"],
                        "label": f"{lab['field']} – {lab['sub']}", "matched": pat.pattern}
    return {**fallback, "label": f"{fallback['field']} – {fallback['sub']}", "matched": ""}


def allowed_labels() -> list[str]:
    fallback, rows = _table()
    return [f"{lab['field']} – {lab['sub']}" for lab, _ in rows] + [f"{fallback['field']} – {fallback['sub']}"]


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        r = classify(arg)
        print(f"{arg} → {r['label']} ({r['perspective']})")
