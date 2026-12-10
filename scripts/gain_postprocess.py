"""GAIN 신규 보고서 후처리 — 요약 md 생성 + 코퍼스 인덱스 병합.

`fetch_gain_reports.py`가 state의 pending_post에 남긴 신규 PDF만 요약한다.
`summarize_pdfs.py gain`은 범위 내 요약 전부를 다시 쓰고 인덱스 CSV를 처리분으로 덮어쓰므로
(서버는 sparse checkout이라 기존 PDF가 없어 인덱스가 수 건으로 줄어듦) 월별 자동화에 쓰지 않는다.
여기서는 `summarize_pdf()`를 파일 단위로 호출하고 인덱스는 path 기준으로 병합한다.

사용:
    python scripts/gain_postprocess.py              # state의 pending_post 처리
    python scripts/gain_postprocess.py <pdf> ...    # 지정 파일만 처리(저장소 루트 기준 경로)
"""
from __future__ import annotations

import csv
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import fetch_gain_reports as fetch  # noqa: E402
import summarize_pdfs  # noqa: E402

INDEX_PATH = Path("data/processed/unstructured_index_gain.csv")
# 참고 카테고리(Commodities/…)는 별도 색인 — 검토 전까지 비정형 시계열(UNSTR)에 넣지 않는다(2026-12-09)
COMMODITY_INDEX_PATH = Path("data/processed/unstructured_index_gain_commodities.csv")


def index_for(rel: str) -> Path:
    return COMMODITY_INDEX_PATH if f"/GAIN/{fetch.COMMODITY_ROOT}/" in f"/{rel}" else INDEX_PATH


def merge_index(rows: list[dict], index_path: Path = INDEX_PATH) -> int:
    """인덱스 CSV에 rows를 path 기준으로 병합(기존 행 보존·동일 path는 교체)."""
    existing: list[dict] = []
    fields: list[str] = list(rows[0].keys())
    if index_path.is_file():
        with index_path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            fields = list(reader.fieldnames or fields)
            existing = list(reader)
    by_path = {r["path"]: r for r in existing}
    for r in rows:
        by_path[r["path"]] = {k: r.get(k, "") for k in fields}
    merged = sorted(by_path.values(), key=lambda r: r["path"])
    index_path.parent.mkdir(parents=True, exist_ok=True)
    with index_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(merged)
    return len(merged)


def main() -> int:
    os.chdir(ROOT)   # 인덱스·요약 경로를 기존 코퍼스와 같은 저장소 상대 경로로 기록
    explicit = [a.replace("\\", "/") for a in sys.argv[1:]]
    state = fetch.load_state()
    targets = explicit or list(state.get("pending_post", []))
    if not targets:
        print("[완료] 후처리 대상 없음(신규 GAIN 보고서 없음)")
        return 0
    entities = summarize_pdfs._load_entities()
    rows: dict[Path, list[dict]] = {}
    done: list[str] = []
    for rel in targets:
        pdf = Path(rel)
        if not pdf.is_file():
            print(f"  [경고] 파일 없음 — 건너뜀: {rel}")
            continue
        try:
            readable = summarize_pdfs.summarize_pdf(pdf, entities)
        except Exception as e:   # 개별 파일 실패가 월별 작업 전체를 멈추지 않게 함
            print(f"  [오류] 요약 실패: {rel}: {e}")
            continue
        rows.setdefault(index_for(rel), []).append(dict(summarize_pdfs._LAST_META))
        done.append(rel)
        print(f"  [요약] {'정상' if readable else '판독불가'} — {rel}")
    for path, part in rows.items():
        total = merge_index(part, path)
        print(f"[완료] 인덱스 병합 {len(part)}건 → {path.as_posix()} (총 {total}행)")
    if not explicit:
        state["pending_post"] = [r for r in targets if r not in done]
        fetch.save_state(state)
    print(f"[완료] GAIN 후처리 — 요약 {len(done)}건 · 남은 대기 {len(targets) - len(done)}건")
    return 0


if __name__ == "__main__":
    sys.exit(main())
