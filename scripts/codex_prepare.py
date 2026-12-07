"""Codex 검증 컨테이너 입력 준비(runner 측) — SPEC §3.8.

    python scripts/codex_prepare.py data       # 공개 데이터 사본 + 전체 요약 통계 + 스테이징 사본
    python scripts/codex_prepare.py semantic   # 비정형 요약·다이제스트·신호 사본

codex_work/ (gitignore)
  inputs/   검증 컨테이너에 읽기 전용으로 보임 — 공개 데이터 사본·요약 통계·비정형 입력만
  staging/  검증 컨테이너가 쓸 수 있는 버려도 되는 사본 — 매 실행 새로 만듦
  out/      검증 컨테이너의 보고서·제안 파일
  queue/    게이트 통과 제안 보관(runner 전용 — 검증 컨테이너에 마운트하지 않음)
라이선스·재배포 제한 원천(config/codex_data_access.yaml)은 파일 사본을 만들지 않고 요약 통계만 넘긴다.
"""
from __future__ import annotations

import glob
import json
import os
import re
import shutil
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from codex_bridge import SEMANTIC_INPUTS, _data_summary  # noqa: E402

WORK = Path(os.environ.get("CODEX_WORK_HOST", str(ROOT / "codex_work")))
CFG = yaml.safe_load((ROOT / "config" / "codex_data_access.yaml").read_text(encoding="utf-8"))


def _restricted(path: Path) -> bool:
    """경로 또는 source_name에 제한 표지가 있으면 True — 읽기 실패 시에도 제한으로 본다(거부 우선)."""
    marks = [m.lower() for m in CFG["restricted"]]
    if any(m in str(path).lower() for m in marks):
        return True
    try:
        df = pd.read_parquet(path, columns=["source_name"])
    except Exception:
        try:
            pd.read_parquet(path, columns=[])
            return False            # source_name 열이 없는 정상 파일 — 경로 판정만 적용
        except Exception:
            return True
    names = " ".join(str(s) for s in df["source_name"].dropna().unique()).lower()
    return any(m in names for m in marks)


def _latest_files() -> dict[str, Path]:
    latest: dict[str, Path] = {}
    for f in sorted(ROOT.glob("data/raw/**/*.parquet")):
        fam = re.sub(r"_\d{8}$", "", f.stem)
        if fam not in latest or f.stat().st_mtime > latest[fam].stat().st_mtime:
            latest[fam] = f
    return latest


def _fresh_dir(p: Path) -> Path:
    if p.exists():
        shutil.rmtree(p)
    p.mkdir(parents=True)
    return p


def _scope() -> tuple[str, float]:
    full = os.environ.get("CODEX_FULL") == "1" or date.today().weekday() == CFG["scope"]["full_sweep_weekday"]
    return ("weekly_full" if full else "daily"), CFG["scope"]["changed_within_hours"]


def prepare_data() -> dict:
    scope, hours = _scope()
    cutoff = datetime.now() - timedelta(hours=hours)
    pub_in = _fresh_dir(WORK / "inputs" / "public")
    pub_stage = _fresh_dir(WORK / "staging" / "public")
    _fresh_dir(WORK / "out" / "data")
    summary = _data_summary()
    files, restricted = [], []
    for fam, f in sorted(_latest_files().items()):
        rel = f.relative_to(ROOT / "data" / "raw")
        if _restricted(f):
            restricted.append(fam)
            if fam in summary:
                summary[fam]["restricted"] = True
            continue
        for base in (pub_in, pub_stage):
            (base / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, base / rel)
        files.append({"family": fam, "file": str(rel).replace("\\", "/"),
                      "changed_today": datetime.fromtimestamp(f.stat().st_mtime) >= cutoff})
        if fam in summary:
            summary[fam]["restricted"] = False
    (WORK / "inputs" / "data_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1),
                                                         encoding="utf-8")
    manifest = {"stage": "data", "date": str(date.today()), "scope": scope, "public_files": files,
                "restricted_families_stats_only": restricted}
    (WORK / "inputs" / "manifest_data.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1),
                                                          encoding="utf-8")
    focus = sum(1 for x in files if x["changed_today"]) if scope == "daily" else len(files)
    print(f"[완료] Codex 입력 준비(데이터·{scope}) — 공개 사본 {len(files)}개(점검 대상 {focus}) · "
          f"요약 통계만 {len(restricted)}개: {', '.join(restricted)}")
    return manifest


def prepare_semantic() -> dict:
    dst = _fresh_dir(WORK / "inputs" / "semantic")
    _fresh_dir(WORK / "out" / "semantic")
    files = []
    for pat in SEMANTIC_INPUTS:
        hits = sorted(glob.glob(str(ROOT / pat), recursive=True), key=os.path.getmtime)
        for f in hits[-40:] if "Summary" in pat else hits[-5:] if "digest" in pat else hits:
            fp = Path(f)
            if _restricted(fp) if fp.suffix == ".parquet" else any(
                    m.lower() in str(fp).lower() for m in CFG["restricted"]):
                continue
            rel = fp.relative_to(ROOT)
            (dst / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(fp, dst / rel)
            files.append(str(rel).replace("\\", "/"))
    manifest = {"stage": "semantic", "date": str(date.today()), "files": files,
                "ontology_read_only": ["/repo/src/semantic/entities.yaml", "/repo/src/semantic/ontology.yaml",
                                       "/repo/src/semantic/causal_chains.md"]}
    (WORK / "inputs" / "manifest_semantic.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1),
                                                              encoding="utf-8")
    print(f"[완료] Codex 입력 준비(시맨틱) — 비정형·온톨로지 입력 {len(files)}건")
    return manifest


def prepare_investigate(runs: int = 3) -> dict:
    """근본 원인 조사 입력 — 최근 실행 로그의 경고·오류, 오늘 Codex 보고서·제안, 공개 데이터 사본(데이터 준비 재사용)."""
    prepare_data()
    dst = _fresh_dir(WORK / "inputs" / "investigate")
    _fresh_dir(WORK / "out" / "investigate")
    logs = ROOT / "docker" / "logs"
    days = sorted({f.name.rsplit("_", 2)[-2] for f in logs.glob("collect_free_*.json")})[-runs:]
    seen, lines = set(), []
    for f in sorted(logs.glob("*.json")):
        parts = f.stem.rsplit("_", 2)
        if len(parts) < 3 or parts[-2] not in days:
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        for s in d.get("steps", []):
            for ln in s.get("tail", "").splitlines():
                key = (parts[0], ln[:100])
                if ln.startswith(("[경고]", "[오류]", "FAILED", "Traceback")) and key not in seen:
                    seen.add(key)
                    lines.append(f"{parts[-2]} {parts[0]} | {s.get('step', '')[:60]} | {ln[:300]}")
    (dst / "run_warnings.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    q = os.environ.get("CODEX_QUESTIONS_FILE", "")
    if q and Path(q).is_file():   # 승인자·작업자가 정한 질문 목록 — 있으면 기본 조사 목록 대신 이 질문에 답함
        shutil.copy2(q, dst / "questions.md")
    for name in (f"codex_verify_data_{date.today():%Y-%m-%d}.md", f"codex_proposals_{date.today():%Y-%m-%d}.json"):
        src = ROOT / "reports" / "ops" / name
        if src.is_file():
            shutil.copy2(src, dst / name)
    print(f"[완료] Codex 입력 준비(근본 원인 조사) — 최근 {len(days)}회 실행 경고·오류 {len(lines)}줄")
    return {"days": days, "lines": len(lines)}


SUMMARIZE_DIRS = ["data/raw/FAO/AMIS", "data/raw/USDA/FAS/GAIN", "data/raw/USDA/WASDE"]
SUMMARIZED_INDEX = "summarized_index.json"   # codex_work/ 아래 — 이미 Codex 요약을 마친 PDF의 sha256


def prepare_summarize(limit: int = 12) -> dict:
    """새로 올라오거나 바뀐 PDF(승인자 수동 업로드)만 골라 ①기존 자동 요약 생성 ②Codex 요약 입력(텍스트) 준비."""
    import hashlib
    sys.path.insert(0, str(ROOT / "scripts"))
    import summarize_pdfs as sp   # 기존 C-04→P1-05→P1-06 자동 요약기 재사용

    dst = _fresh_dir(WORK / "inputs" / "summarize")
    _fresh_dir(WORK / "out" / "summarize")
    idx_p = WORK / SUMMARIZED_INDEX
    done = json.loads(idx_p.read_text(encoding="utf-8")) if idx_p.is_file() else {}
    todo = []
    for base in SUMMARIZE_DIRS:
        for pdf in sorted((ROOT / base).rglob("*.pdf")):
            if "Summary" in pdf.parts:
                continue
            rel = str(pdf.relative_to(ROOT)).replace("\\", "/")
            h = hashlib.sha256(pdf.read_bytes()).hexdigest()
            if done.get(rel) != h:
                todo.append((pdf, rel, h))
    if not done:   # 첫 실행: 기존 코퍼스(2천여 건)는 이미 자동 요약됨 — 최근 수정분만 Codex 대상으로(전체 기준선 기록)
        recent = sorted(todo, key=lambda t: t[0].stat().st_mtime)[-limit:]
        recent_rels = {r for _, r, _h in recent}
        done = {r: h for _, r, h in todo if r not in recent_rels}
        todo = recent
    ents = sp._load_entities()
    items = []
    for pdf, rel, h in todo[:limit]:
        try:
            sp.summarize_pdf(pdf, ents)                    # 기존 자동 요약(md) 생성·갱신
        except Exception as e:  # 판독 실패도 Codex 단계에 넘겨 '불명확'으로 기록되게 함
            print(f"[경고] 자동 요약 실패 {pdf.name}: {type(e).__name__}")
        text, pages = sp._extract_text(pdf, max_pages=40)
        out = dst / (rel.replace("/", "__") + ".txt")
        out.write_text(text[:120_000], encoding="utf-8")
        auto = sp._summary_path(pdf)
        items.append({"pdf": rel, "sha256": h, "pages": pages, "text_file": out.name,
                      "auto_summary": auto.read_text(encoding="utf-8")[:6000] if auto.is_file() else ""})
    (WORK / "inputs" / "manifest_summarize.json").write_text(
        json.dumps({"stage": "summarize", "date": str(date.today()), "documents": items}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    (WORK / "summarize_pending.json").write_text(json.dumps({"done": done, "todo": items}, ensure_ascii=False),
                                                 encoding="utf-8")
    print(f"[완료] Codex 요약 입력 — 신규·변경 PDF {len(items)}건(대기 {max(len(todo) - limit, 0)}건)")
    return {"documents": len(items)}


MARKET_ROLES = [".claude/agents/p105-news-sentiment.md", ".claude/agents/p101-commodity-analyst.md",
                ".claude/agents/c08-data-quality-validator.md"]
MARKET_SKILL_DIR = ".agents/skills/nexus-pipeline-verification"
SIGNAL_DAYS = 7


def _latest(pattern: str, n: int = 1) -> list[Path]:
    return sorted(ROOT.glob(pattern), key=lambda f: f.stat().st_mtime)[-n:]


def prepare_market() -> dict:
    """일별 시장 인텔리전스 입력(승인자 지시 2026-12-07 — PC Codex 자동화의 서버 이관).

    서버가 이미 만든 산출물만 넘긴다(두 번째 수집기 없음): 최신 다이제스트·RSS 수집 매니페스트·
    최근 7일 비정형 신호·실행 요약·G1 경보·직전 시장 보고서·역할 파일. 웹 검색은 Codex가 직접 한다.
    """
    dst = _fresh_dir(WORK / "inputs" / "market")
    _fresh_dir(WORK / "out" / "market")
    files: list[str] = []

    def _copy(src: Path) -> None:
        rel = src.relative_to(ROOT)
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst / rel)
        files.append(str(rel).replace("\\", "/"))

    for f in (_latest("reports/market/daily_unstructured_digest_*.md", 2)
              + _latest("reports/pipeline/rss_collection_manifest*.json")
              + _latest("reports/ops/daily_summary_*.json")
              + _latest("reports/pipeline/g1_alert_2*.md")
              + _latest("reports/market/*_soybean_oil_web_intelligence.md")):
        _copy(f)
    for rel in MARKET_ROLES:
        if (ROOT / rel).is_file():
            _copy(ROOT / rel)
    skill = ROOT / MARKET_SKILL_DIR
    if skill.is_dir():
        for f in skill.rglob("*.md"):
            _copy(f)
    sig = ROOT / "data" / "processed" / "unstructured_daily_signals.csv"
    if sig.is_file():
        df = pd.read_csv(sig)
        cutoff = (date.today() - timedelta(days=SIGNAL_DAYS)).isoformat()
        out = dst / "data" / "processed" / "unstructured_daily_signals_7d.csv"
        out.parent.mkdir(parents=True, exist_ok=True)
        df[df["date"].astype(str) >= cutoff].to_csv(out, index=False)
        files.append("data/processed/unstructured_daily_signals_7d.csv")
    digest_today = (ROOT / "reports" / "market" / f"daily_unstructured_digest_{date.today()}.md").is_file()
    manifest = {"stage": "market", "date": str(date.today()), "digest_for_today": digest_today, "files": files,
                "report_path": f"reports/market/{date.today()}_soybean_oil_web_intelligence.md"}
    (WORK / "inputs" / "manifest_market.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1),
                                                            encoding="utf-8")
    if not digest_today:
        print("[경고] 오늘 날짜 다이제스트 없음 — 시장 보고서는 직전 다이제스트로 작성되며 보고서에 명시됨")
    print(f"[완료] Codex 입력 준비(시장 인텔리전스) — 입력 {len(files)}건")
    return manifest


if __name__ == "__main__":
    stage = sys.argv[1] if len(sys.argv) > 1 else ""
    for d in ("inputs", "staging", "out", "queue", "logs"):
        (WORK / d).mkdir(parents=True, exist_ok=True)
    if stage == "data":
        prepare_data()
    elif stage == "semantic":
        prepare_semantic()
    elif stage == "investigate":
        prepare_investigate()
    elif stage == "summarize":
        prepare_summarize()
    elif stage == "market":
        prepare_market()
    else:
        raise SystemExit("[오류] 사용법: codex_prepare.py data|semantic|investigate|summarize|market")
