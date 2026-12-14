"""Codex 검증 컨테이너 입력 준비(runner 측) — SPEC §3.8.

    python scripts/codex_prepare.py data       # 공개 데이터 사본 + 전체 요약 통계 + 스테이징 사본
    python scripts/codex_prepare.py semantic   # 비정형 요약·다이제스트·신호 사본
    python scripts/codex_prepare.py collect|process|analyze   # 단계 검토: 오늘 갱신 산출물 사본(제한 원천은 통계만)
                                                                # + 생성 코드 경로 + 점검표 (A안 2026-12-11)

codex_work/ (gitignore)
  inputs/   검증 컨테이너에 읽기 전용으로 보임 — 공개 데이터 사본·요약 통계·비정형 입력만
  staging/  검증 컨테이너가 쓸 수 있는 버려도 되는 사본 — 매 실행 새로 만듦
  out/      검증 컨테이너의 보고서·제안 파일
  queue/    게이트 통과 제안 보관(runner 전용 — 검증 컨테이너에 마운트하지 않음)
라이선스·재배포 제한 원천(config/codex_data_access.yaml)은 파일 사본을 만들지 않고 요약 통계만 넘긴다.
"""
from __future__ import annotations

import glob
import hashlib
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

WORK = Path(os.environ.get("CODEX_WORK_HOST", str(ROOT / "codex_work")))
CFG = yaml.safe_load((ROOT / "config" / "codex_data_access.yaml").read_text(encoding="utf-8"))


SUMMARY_ASOF_FIELDS = ("event_time", "period_end", "release_time", "available_at", "source_vintage")
IDENTITY_AXES = ("region_code", "country_code", "hs_code", "lead_days", "valid_date")
def _mart_excluded() -> tuple[str, ...]:
    """마트 미투입 층 — build_feature_mart.EXCLUDE_PREFIXES를 그대로 읽는다(2026-12-12: 사본이 낡아
    AgTransport·TE 정규화 사본을 마트 투입으로 잘못 표기). 모듈을 가져오지 않고 소스에서 값만 읽음."""
    import ast
    src = (ROOT / "src" / "features" / "build_feature_mart.py").read_text(encoding="utf-8")
    for node in ast.parse(src).body:
        if isinstance(node, ast.AnnAssign) and getattr(node.target, "id", "") == "EXCLUDE_PREFIXES":
            return tuple(ast.literal_eval(node.value))
    raise RuntimeError("[오류] build_feature_mart.EXCLUDE_PREFIXES를 찾지 못함 — 마트 제외 표기를 만들 수 없음")


MART_EXCLUDED = _mart_excluded()
# A4(Codex 2026-12-07): indicator_code가 없는 넓은 형식 파일의 중복 키 — 정의 근거는
# config/codex_known_source_traits.yaml wide_file_dup_keys. 존재하는 열만 키로 씀.
WIDE_DUP_KEYS = {"customs_import": ("price_date", "hsCode", "hsCd", "country_code", "source_name")}


def _file_stats(f: Path, fam: str, now: pd.Timestamp) -> dict:
    """파일 1개의 구조·품질 통계 — 라이선스 원값은 넘기지 않음."""
    try:
        df = pd.read_parquet(f)
    except Exception as e:  # 손상 파일 — 요약에 표시
        return {"error": type(e).__name__}
    cols = list(df.columns)
    item = {"file": str(f.relative_to(ROOT)).replace("\\", "/"), "rows": int(len(df)), "n_columns": len(cols),
            "columns": cols[:40],
            # as-of 5필드 존재를 명시 — 열 목록 절단으로 '필드 없음' 오판이 나지 않게(2026-11-24 첫 서버 검증)
            "asof_fields_present": [c for c in SUMMARY_ASOF_FIELDS if c in cols],
            "mart_excluded": fam.startswith(MART_EXCLUDED)}
    if "indicator_code" in df.columns:
        item["indicators"] = int(df["indicator_code"].nunique())
    if "price_date" in df.columns:
        d = pd.to_datetime(df["price_date"], errors="coerce")
        item["date_min"], item["date_max"] = str(d.min())[:10], str(d.max())[:10]
    if "value" in df.columns:
        item["value_null_rate"] = round(float(df["value"].isna().mean()), 4)
    if {"indicator_code", "event_time"} <= set(df.columns):
        # 식별 키 = 지표·시점 + 원천이 따로 둔 축(지역·국가·품목·예보 선행일) — 축을 빼면 정상 행이 중복으로 집계됨
        key = ["indicator_code", "event_time"] + [c for c in IDENTITY_AXES if c in cols]
        item["dup_key_columns"] = key
        item["dup_keys"] = int(df.duplicated(key).sum())
    elif fam in WIDE_DUP_KEYS:
        key = [c for c in WIDE_DUP_KEYS[fam] if c in cols]
        item["dup_key_columns"] = key
        item["dup_keys"] = int(df.duplicated(key).sum()) if key else None
    if {"available_at", "event_time"} <= set(df.columns):
        av = pd.to_datetime(df["available_at"], errors="coerce", utc=True).dt.tz_localize(None)
        ev = pd.to_datetime(df["event_time"], errors="coerce", utc=True).dt.tz_localize(None)
        item["available_before_event"] = int((av < ev).sum())
        item["future_available"] = int((av > now + pd.Timedelta(days=1)).sum())
    else:
        item["asof_fields"] = "missing"
    if len(cols) > 40:   # 넓은 파일(마트 등) — 타깃 열 목록은 따로 보존해 누수 점검 가능하게
        item["target_columns"] = [c for c in cols if str(c).startswith("target_")]
    return item


def _data_summary() -> dict:
    """라이선스 원값 없이 파일별 구조·품질 통계만 — Codex에 넘기는 유일한 데이터 정보."""
    now = pd.Timestamp.now(tz="UTC").tz_localize(None)
    return {fam: _file_stats(f, fam, now) for fam, f in sorted(_latest_files().items())}


SEMANTIC_INPUTS = ["data/processed/unstructured_daily_signals.csv", "reports/market/daily_unstructured_digest_*.md",
                   "src/semantic/*.yaml", "src/semantic/causal_chains.md", "data/raw/**/Summary/*.md"]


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


RULE_STATUSES = ("PASS", "WARNING", "REJECTED", "READ_ERROR")     # 규칙 판정 상태 — 이 밖의 값은 형식 오류
# 규칙(C-08)이 실제로 실행한 검사 ID — 규칙 보고서의 checks_done을 그대로 쓴다(점수로 추정하지 않음, 4차 검토 5번).
# consistency의 중복 검사는 '완전 중복 행'이지 중복 키가 아니고, timeliness는 수집 시각 신선도이지 발표 주기 대비가 아님.
RULE_CHECK_IDS = ("value_range", "null_ratio", "required_columns", "date_order", "full_row_duplicates",
                  "ingest_freshness", "skewness")
RULE_DIGESTS = "rule_digests.json"   # 게이트 전용 판정·해시 기록 — 러너 전용 위치(WORK/attest, 검증 컨테이너 미마운트)
RULES_MAX_AGE_S = int(os.environ.get("CODEX_RULES_MAX_AGE_S", "10800"))   # 같은 작업의 규칙 결과만(기본 3시간)


def _raw_rel(path: str) -> str | None:
    """C-08 보고서의 파일 경로 → data/raw 기준 상대경로(게이트·제안과 같은 식별자). 매핑 불가면 None.

    부분 문자열이 아니라 정규화한 경로가 data/raw 안에 있는지로 판정(12-13 검토 2번 — metadata/raw/ 오인 방지).
    """
    if not isinstance(path, str) or not path.strip():
        return None
    raw = (ROOT / "data" / "raw").resolve()
    p = Path(path.replace("\\", "/"))
    try:
        rel = (p if p.is_absolute() else ROOT / p).resolve().relative_to(raw)
    except (ValueError, OSError):
        return None
    return str(rel).replace("\\", "/") or None


def _sha(f: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with f.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _rule_results(copied: dict[str, str | None] | None = None) -> dict:
    """결정론적 규칙 결과(C-08 품질 점수·as-of 검사) — Codex 데이터 검토보다 먼저 돌고, 그 판정은 확정이다.

    승인자 지시 2026-12-12(회신 8 — 규칙과 LLM 검토의 결합): 규칙이 먼저 판정(게이트)하고, LLM은 규칙이 판단할 수
    없는 것만 보며 새 규칙을 제안한다. LLM은 규칙 실패를 뒤집을 수 없다(지시문·게이트 양쪽에서 강제).
    valid=False(보고서 없음·다른 실행 것·형식 오류)이면 게이트는 어떤 수정본도 자동 적용하지 않는다(실패 시 닫힘).
    12-13: 보고서의 run_id가 이번 러너 작업 실행 ID와 같아야 유효(규칙 단계가 실패해 이전 보고서가 남은 경우 차단),
    파일별 내용 해시(sha256)를 넘겨 게이트가 '규칙이 본 내용과 같은 파일'에만 판정을 적용하게 한다.
    제한(라이선스) 원천은 경고 문구·메시지를 넘기지 않고 상태·점수·실패 차원만 넘긴다.
    """
    f = ROOT / "reports" / "data_quality" / f"dq_report_{date.today()}.json"
    base = {"valid": False, "overall_status": "없음", "connectors": []}
    if not f.is_file():
        return {**base, "note": "오늘 규칙 검사 보고서 없음 — 규칙 단계가 실행되지 않았음"}
    age = datetime.now().timestamp() - f.stat().st_mtime
    if age > RULES_MAX_AGE_S:
        return {**base, "note": f"규칙 검사 보고서가 {int(age // 60)}분 전 것 — 이번 실행 결과가 아님(규칙 단계 실패 추정)"}
    try:
        rep = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {**base, "note": "규칙 검사 보고서 읽기 실패"}
    run_id = os.environ.get("NEXUS_JOB_RUN_ID")
    if not isinstance(rep, dict) or not run_id or rep.get("run_id") != run_id:
        return {**base, "note": "규칙 검사 보고서가 이번 작업 실행의 것이 아님(실행 ID 불일치·없음)"}
    conns = rep.get("connectors")
    sha_ok = lambda v: v is None or (isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) is not None)  # noqa: E731

    def _cov_ok(c: dict) -> bool:
        """검사 범위 필드 형식(5차 검토 8번): 파일을 실제로 읽은 행은 checks_done이 목록이어야 하고(null 불가),
        value_range_columns는 있으면 문자열 목록이어야 함(문자열·스칼라를 글자 단위로 펼치지 않게)."""
        cd, vr = c.get("checks_done"), c.get("value_range_columns")
        needs = "file" in c and c.get("status") != "READ_ERROR"
        if needs and not isinstance(cd, list):
            return False
        if "checks_done" in c and not (isinstance(cd, list) and all(x in RULE_CHECK_IDS for x in cd)):
            return False
        if "value_range_columns" in c and not (isinstance(vr, list) and all(isinstance(x, str) for x in vr)):
            return False
        return True
    if (not isinstance(conns, list) or not isinstance(rep.get("overall_status"), str)
            or not all(isinstance(c, dict) and c.get("status") in RULE_STATUSES and sha_ok(c.get("sha256"))
                       # 파일 행은 차원 점수 필수 — 파일 없는 집계 행(필수 산출물 누락 등)만 생략 가능, 있으면 형식 검사
                       and (isinstance(c.get("dimensions"), dict) or ("file" not in c and "dimensions" not in c))
                       and _cov_ok(c)
                       for c in conns)):
        return {**base, "note": "규칙 검사 보고서 형식 오류(필수 필드·상태값·해시 형식)"}
    rows = []
    for c in conns:
        rel = _raw_rel(c.get("file", ""))
        dims = c.get("dimensions") or {}
        sha = c.get("sha256")
        if copied is not None and (rel is None or copied.get(rel) is None or copied[rel] != sha):
            sha = None            # 사본 해시가 없거나 규칙이 본 내용과 다름 — 검사 범위를 Codex에 넘기지 않음(5차 검토 8번)
        # 해시가 없거나(읽기 실패·사본 불일치) READ_ERROR면 규칙이 그 바이트를 검사했다고 볼 수 없음 → 범위 비움
        # (Codex가 직접 검사 — 4차 검토 5번). 판정(status) 자체는 그대로 확정이다.
        done = sorted(set(c.get("checks_done") or [])) if sha and c["status"] != "READ_ERROR" else []
        row = {"connector": str(c.get("connector", "")), "file": rel, "status": c["status"],
               "dq_score": c.get("dq_score"), "sha256": sha, "checks_done": done,
               "value_range_columns": (sorted(set(c.get("value_range_columns") or []))
                                       if "value_range" in done else []),
               "failing_dimensions": sorted(str(k) for k, v in dims.items()
                                            if isinstance(v, (int, float)) and v < 0.7)}
        if rel is None:
            row["note"] = "경로 매핑 불가 — 게이트가 승인 필요로 처리"
        elif _restricted(ROOT / "data" / "raw" / rel):
            row["restricted"] = True              # 진단 원문은 제한 데이터 값을 담을 수 있어 넘기지 않음
        else:
            alerts = c.get("alerts") if isinstance(c.get("alerts"), list) else []
            row["alerts"] = [str(a)[:200] for a in alerts[:6]]
        rows.append(row)
    return {"valid": True, "run_id": run_id, "overall_status": rep.get("overall_status"),
            "overall_dq_score": rep.get("overall_dq_score"), "connectors": rows}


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
    rules = _rule_results({x["file"]: _sha(pub_in / x["file"]) for x in files})
    # 게이트 전용 기록(판정·해시)은 러너만 쓰는 곳에, Codex에는 해시를 뺀 판정만 넘긴다(12-13 3차 검토 7번)
    (WORK / "attest").mkdir(parents=True, exist_ok=True)
    (WORK / "attest" / RULE_DIGESTS).write_text(json.dumps(rules, ensure_ascii=False, indent=1), encoding="utf-8")
    codex_rules = {**rules, "connectors": [{k: v for k, v in r.items() if k != "sha256"} for r in rules["connectors"]]}
    (WORK / "inputs" / "rule_results.json").write_text(json.dumps(codex_rules, ensure_ascii=False, indent=1),
                                                       encoding="utf-8")
    code = sorted({"/repo/" + str(Path(x).relative_to(ROOT)).replace("\\", "/")
                   for pat in ("src/pipeline/**/*.py",) for x in glob.glob(str(ROOT / pat), recursive=True)})
    manifest = {"stage": "data", "date": str(date.today()), "scope": scope, "public_files": files, "code": code,
                "restricted_families_stats_only": restricted, "rule_results": "rule_results.json",
                "rule_gate": rules.get("overall_status", "없음")}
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
    from field_taxonomy import classify   # 제목 → 고정 분류표 분야 라벨(승인자 지시 2026-12-12)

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
        fl = classify(pdf.stem)
        items.append({"pdf": rel, "sha256": h, "pages": pages, "text_file": out.name,
                      "field_label": fl["label"], "field_perspective": fl["perspective"],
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



# ── 단계 검토(수집·정제·분석) — 승인자 결정 2026-12-11 'A안 verifier 일원화'로 codex_bridge에서 이관 ──
# 산출물(오늘 갱신분) + 그 산출물을 만든 코드 + 단계 점검표. 검증 컨테이너는 /repo/src·scripts·config만 보므로
# reports/·docker/logs/·data/ 산출물은 사본으로 넘긴다. 제한 원천과 data/gold(라이선스 원천 혼합 마트)는 통계만.
STAGE_REVIEW: dict[str, dict] = {
    "collect": {
        "outputs": ["data/raw/*.parquet", "data/processed/unstructured_daily_signals.csv", "docker/logs/collect_free_*.log"],
        "code": ["src/pipeline/connectors/*_connector.py", "src/pipeline/asof.py"],
        "checks": "(a) every collected parquet has price_date, indicator_code, value and the as-of fields "
                  "event_time/available_at/ingested_at; (b) no duplicate (price_date, indicator_code) rows that would make "
                  "an as-of join pick an arbitrary value; (c) available_at is never earlier than event_time and never in the "
                  "future; (d) connector errors are not silently reported as success (empty frames, swallowed exceptions).",
    },
    "process": {
        "outputs": ["data/gold/feature_mart.parquet", "data/gold/feature_contract.yaml", "reports/market/feature_mart_*.md",
                    "reports/market/data_readiness_*.md", "reports/market/session_close_validation_*.md",
                    "docker/logs/mart_*.log", "docker/logs/manual_parsers_*.log"],
        "code": ["src/features/build_feature_mart.py", "src/pipeline/asof.py", "scripts/validate_asof.py",
                 "scripts/validate_session_close.py", "scripts/data_readiness.py"],
        "checks": "(a) the feature mart joins each indicator with available_at <= t (no forward-fill from period start); "
                  "(b) value conflicts fail hard instead of being resolved silently; (c) target columns (target_*) are never "
                  "used as features; (d) the target series is the CME settlement with time_basis checks. The mart itself is "
                  "stats-only (licensed sources inside): use its entry in stats.json (columns, target_columns, as-of counts).",
    },
    "analyze": {
        "outputs": ["reports/market/g2_band_backtest_*.md", "reports/g2_preview/g2_preview_latest.html",
                    "reports/g2_preview/band_method_compare.json", "reports/market/g1_*.md"],
        "code": ["src/evaluation/band_backtest.py", "scripts/g2_band_method_compare.py", "src/reporting/g2_preview.py",
                 "src/logistics/route_scenarios.py"],
        "checks": "(a) walk-forward evaluation uses only information realized by t (calibration pairs with s+h <= t); "
                  "(b) every number on the G2 page matches its source table or JSON; (c) coverage/width/pinball are computed "
                  "as documented; (d) page wording makes no probability promise or buy/hold recommendation.",
    },
}
STAGE_MAX_FILES = 60
STATS_ONLY_DIRS = ("data/gold/",)


def _today_files(patterns: list[str]) -> list[Path]:
    today, out = date.today(), []
    for pat in patterns:
        for f in glob.glob(str(ROOT / pat)):
            if datetime.fromtimestamp(Path(f).stat().st_mtime).date() == today:
                out.append(Path(f))
    return sorted(out)


def prepare_stage(stage: str) -> dict:
    """수집·정제·분석 단계 검토 입력 — 오늘 갱신 산출물 사본(제한·마트는 통계만) + 코드 경로 + 점검표."""
    spec = STAGE_REVIEW[stage]
    dst = _fresh_dir(WORK / "inputs" / "stage" / stage)
    _fresh_dir(WORK / "out" / stage)
    now = pd.Timestamp.now(tz="UTC").tz_localize(None)
    copied, stats = [], {}
    for f in _today_files(spec["outputs"])[:STAGE_MAX_FILES]:
        rel = str(f.relative_to(ROOT)).replace("\\", "/")
        stats_only = rel.startswith(STATS_ONLY_DIRS) and f.suffix == ".parquet"
        if stats_only or (f.suffix == ".parquet" and _restricted(f)):
            stats[rel] = _file_stats(f, re.sub(r"_\d{8}$", "", f.stem), now)
            continue
        if any(m.lower() in rel.lower() for m in CFG["restricted"]):
            continue                                   # 제한 원천 이름이 든 텍스트 산출물은 넘기지 않음
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst / rel)
        copied.append(rel)
    (dst / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    code = sorted({"/repo/" + str(Path(f).relative_to(ROOT)).replace("\\", "/")
                   for pat in spec["code"] for f in glob.glob(str(ROOT / pat))})
    manifest = {"stage": stage, "date": str(date.today()), "checks": spec["checks"],
                "copied_outputs": copied, "stats_only_outputs": sorted(stats), "code": code}
    (WORK / "inputs" / f"manifest_{stage}.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1),
                                                             encoding="utf-8")
    print(f"[완료] Codex 입력 준비({stage} 단계) — 사본 {len(copied)}건 · 통계만 {len(stats)}건 · 코드 {len(code)}건")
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
    elif stage in STAGE_REVIEW:
        prepare_stage(stage)
    else:
        raise SystemExit("[오류] 사용법: codex_prepare.py data|semantic|investigate|summarize|market|"
                         "collect|process|analyze")
