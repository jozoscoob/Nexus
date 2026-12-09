"""Codex 검토 기록(승인자 지시 2026-12-03) — 승인이 필요하거나 불명확한 항목을 날짜 폴더에 정리.

    python scripts/codex_review_log.py gate        # 일일 데이터 검증·제안 게이트 결과
    python scripts/codex_review_log.py summarize   # 신규 PDF Codex 요약 결과(요약 파일을 PDF 옆에 저장)

출력: reports/codex_review/YYYY/MM/DD/
    needs_approval.md   승인자 결정이 필요한 항목(제안 ID 포함)
    unclear.md          Codex가 확정하지 못했거나 게이트를 통과하지 못한 항목
    summary.md          그날 검토·요약 전체 목록
구간별 원본은 같은 폴더의 .parts/ 에 두고 세 파일을 다시 조립한다(여러 단계가 하루에 각각 실행돼도 겹쳐 쓰지 않음).
"""
from __future__ import annotations

import json
import shutil
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "codex_work"
OPS = ROOT / "reports" / "ops"
TODAY = date.today()
DAY_DIR = ROOT / "reports" / "codex_review" / f"{TODAY:%Y}" / f"{TODAY:%m}" / f"{TODAY:%d}"
PARTS = DAY_DIR / ".parts"
SEV = {"치명": "critical", "높음": "high", "참고": "note"}


def _write_part(name: str, text: str) -> None:
    PARTS.mkdir(parents=True, exist_ok=True)
    (PARTS / name).write_text(text, encoding="utf-8")


def _assemble() -> None:
    for kind, title in (("needs_approval", "Needs your approval"), ("unclear", "Unclear / not established"),
                        ("summary", "Summary of today's Codex review")):
        parts = sorted(PARTS.glob(f"*_{kind}.md"))
        body = "\n\n".join(p.read_text(encoding="utf-8").strip() for p in parts if p.read_text(encoding="utf-8").strip())
        how = ("\n\nHow to approve: reply in the project thread with `approve <ID>` or `reject <ID>` "
               "(several IDs at once is fine)." if kind == "needs_approval" else "")
        (DAY_DIR / f"{kind}.md").write_text(f"# {title} — {TODAY}{how}\n\n{body or 'None today.'}\n", encoding="utf-8")


def _semantic_lists(props: list[dict]) -> None:
    """승인 대기 시맨틱 제안(오늘 + 이전 대기분)마다 읽을 수 있는 목록을 날짜 폴더에 둔다(Drive 미러 대상)."""
    from codex_gate import semantic_list_name, write_semantic_list   # scripts/ 가 sys.path[0]
    import yaml
    qp = WORK / "queue" / "pending.json"
    waiting = [x for x in (json.loads(qp.read_text(encoding="utf-8")) if qp.is_file() else [])
               if x.get("kind") == "semantic" and x.get("status") == "승인 대기"]
    for item in {x["id"]: x for x in [*waiting, *[p for p in props if p.get("kind") == "semantic"]]}.values():
        src = WORK / "queue" / item["id"] / "proposals.yaml"
        name = semantic_list_name(item["id"])
        if (OPS / name).is_file():
            shutil.copy2(OPS / name, DAY_DIR / name)
        elif src.is_file():
            write_semantic_list(yaml.safe_load(src.read_text(encoding="utf-8")) or {}, dict(item), DAY_DIR)
        else:
            print(f"[경고] {item['id']} 시맨틱 제안 원본 없음 — 목록 생략")


def gate() -> None:
    from codex_gate import ko_fill   # 이유·목적·즉시 적용 위험 보장(옛 기록에 빈 값이 있어도 채움)
    p = OPS / f"codex_proposals_{TODAY:%Y-%m-%d}.json"
    props = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else []
    for x in props:
        ko_fill(x)
    if props:
        p.write_text(json.dumps(props, ensure_ascii=False, indent=1), encoding="utf-8")
    DAY_DIR.mkdir(parents=True, exist_ok=True)
    _semantic_lists(props)
    need, unclear, summ, auto = [], [], [], []
    for x in props:
        sev = SEV.get(x.get("severity", ""), x.get("severity", ""))
        what = x.get("problem") or (f"사전·온톨로지 제안 {x.get('count', '')}건" if x.get("kind") == "semantic" else "")
        line = f"- **{x['id']}** · {x.get('kind')} · {x.get('file', x.get('count', ''))} · {sev}: {str(what)[:300]}"
        summ.append(line + f" — gate: {x.get('gate')}")
        ko = (f"\n  이유: {x['reason_ko']}\n  목적: {x['purpose_ko']}\n  즉시 적용 위험: {x['risk_ko']}"
              + (f"\n  목록: [{x['list_file']}]({x['list_file']})" if x.get("list_file") else ""))
        if x.get("applied"):
            auto.append(line + " — 자동 적용됨(설명용 열만, 백업 보관)")
        elif x.get("gate") == "통과" or x.get("kind") == "semantic":
            need.append(line + ko + (f"\n  Suggested fix: {str(x.get('fix', ''))[:300]}" if x.get("fix") else ""))
        elif x.get("gate") == "불통과":
            unclear.append(line + f"\n  Gate refused: {'; '.join(x.get('reasons', []))}")
        elif x.get("severity") in ("치명", "높음"):
            unclear.append(line + "\n  No corrected file — needs a code fix or more evidence.")
    _write_part("10_gate_needs_approval.md", "## Data check and dictionary proposals\n" + "\n".join(need) if need else "")
    _write_part("10_gate_unclear.md", "## Data check\n" + "\n".join(unclear) if unclear else "")
    _write_part("10_gate_summary.md", (f"## Data check ({len(props)} items)\n" + "\n".join(summ)
                                       + ("\n\n### 자동 적용 목록\n" + "\n".join(auto) if auto else ""))
                if summ else "")
    src = OPS / f"codex_proposals_{TODAY:%Y-%m-%d}.md"
    if src.is_file():
        shutil.copy2(src, DAY_DIR / src.name)   # 제안 ID 원본 목록도 같은 폴더에
    _assemble()
    print(f"[완료] Codex 검토 기록(게이트) → {DAY_DIR.relative_to(ROOT)} · 승인 필요 {len(need)} · 불명확 {len(unclear)}")


def summarize() -> None:
    pend_p = WORK / "summarize_pending.json"
    if not pend_p.is_file():
        print("[정보] 요약 대기 목록 없음")
        return
    pend = json.loads(pend_p.read_text(encoding="utf-8"))
    done, out_dir = pend.get("done", {}), WORK / "out" / "summarize"
    summ, saved = [], 0
    DAY_DIR.mkdir(parents=True, exist_ok=True)
    for item in pend.get("todo", []):
        md = out_dir / (Path(item["text_file"]).stem + ".md")
        pdf = ROOT / item["pdf"]
        if not md.is_file():
            summ.append(f"- {item['pdf']}: Codex summary missing (will retry next run)")
            continue
        dst_dir = pdf.parent / "Summary"
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / f"{pdf.stem}.codex.md"
        shutil.copy2(md, dst)
        shutil.copy2(md, DAY_DIR / f"doc_summary_{pdf.stem}.md")   # Drive 'Codex 검토' 날짜 폴더에서 바로 읽도록
        done[item["pdf"]] = item["sha256"]
        saved += 1
        summ.append(f"- {item['pdf']} → {dst.relative_to(ROOT)}")
    need, unclear = [], []
    rv = out_dir / "review.json"
    if rv.is_file():
        try:
            for r in json.loads(rv.read_text(encoding="utf-8")) or []:
                line = f"- **{r.get('topic', '')}** ({r.get('doc', '')}, {r.get('evidence', '')}): {r.get('detail', '')}"
                (need if r.get("kind") == "needs_approval" else unclear).append(line)
        except json.JSONDecodeError as e:
            unclear.append(f"- review.json could not be read ({e})")
    (WORK / "summarized_index.json").write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
    _write_part("20_summarize_needs_approval.md", "## Document summaries\n" + "\n".join(need) if need else "")
    _write_part("20_summarize_unclear.md", "## Document summaries\n" + "\n".join(unclear) if unclear else "")
    _write_part("20_summarize_summary.md", f"## Document summaries ({saved} saved)\n" + "\n".join(summ) if summ else "")
    _assemble()
    print(f"[완료] Codex 문서 요약 {saved}건 저장 · 승인 필요 {len(need)} · 불명확 {len(unclear)} → {DAY_DIR.relative_to(ROOT)}")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "gate":
        gate()
    elif mode == "summarize":
        summarize()
    else:
        raise SystemExit("[오류] 사용법: codex_review_log.py gate|summarize")
