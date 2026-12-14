"""Codex 제안 게이트(runner 측, SPEC §3.8) — 실제 데이터는 바꾸지 않는다.

    python scripts/codex_gate.py

데이터 제안(codex_work/out/data/proposals.json)마다 스테이징 수정본과 실제 파일(data/raw)을 비교:
  ① 열·자료형 동일  ② as-of 필드 존재 · available_at<event_time 0 · 미래 available_at 0
  ③ 행 수 변화 ≤ 기준  ④ 수치 열 규모(최소·최대)가 원본 대비 기준 배수 이내  ⑤ 변경 행 수(전후 비교)
통과한 수정본은 codex_work/queue/<제안ID>/로 보관(스테이징은 다음 실행에 지워지므로) → 승인자 승인 후
scripts/codex_apply.py <제안ID>로만 실제 데이터에 반영(설명용 열만 바뀐 비치명 수정본은 자동 적용 — 2026-12-07). 시맨틱 제안은 목록만 등록(적용은 YAML 편집 — 승인 후 작업자).
결과: reports/ops/codex_proposals_<날짜>.json·.md, codex_work/queue/pending.json
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:          # 공용 as-of 판정(src.pipeline.asof)을 쓰기 위해
    sys.path.insert(0, str(ROOT))
TS_COLS = ("event_time", "release_time", "available_at")
WORK = Path(os.environ.get("CODEX_WORK_HOST", str(ROOT / "codex_work")))
CFG = yaml.safe_load((ROOT / "config" / "codex_data_access.yaml").read_text(encoding="utf-8"))["gate"]
OPS = ROOT / "reports" / "ops"


def _check(real_p: Path | bytes, new_p: Path) -> tuple[list[str], dict]:
    fails, info = [], {}
    real = pd.read_parquet(io.BytesIO(real_p) if isinstance(real_p, bytes) else real_p)
    new = pd.read_parquet(new_p)
    if list(real.columns) != list(new.columns) or [str(t) for t in real.dtypes] != [str(t) for t in new.dtypes]:
        fails.append("열·자료형 불일치")
    for c in ("event_time", "release_time", "available_at", "source_vintage"):
        if c in real.columns and c not in new.columns:
            fails.append(f"as-of 필드 삭제: {c}")
    # 시각 계약(5차 검토 7번): 해석 불가·새로 생긴 결측은 NaT로 바뀌어 아래 비교를 빠져나가므로 먼저 막는다
    ts_new, ts_real = {}, {}
    for c in TS_COLS:
        if c not in new.columns:
            continue
        nv = ts_new[c] = pd.to_datetime(new[c], errors="coerce", utc=True)
        bad = int((nv.isna() & new[c].notna()).sum())
        if bad:
            fails.append(f"{c} 해석 불가 {bad}행")
        if c in real.columns:
            rv = ts_real[c] = pd.to_datetime(real[c], errors="coerce", utc=True)
            if len(rv) == len(nv):           # 같은 행 위치에서 값이 결측으로 바뀐 행(결측을 다른 행으로 옮겨도 잡힘)
                moved = int((nv.isna().to_numpy() & rv.notna().to_numpy()).sum())
                if moved:
                    fails.append(f"{c} 새 결측 {moved}행")
            elif int(nv.isna().sum()) > int(rv.isna().sum()):
                fails.append(f"{c} 결측 증가 {int(rv.isna().sum())}→{int(nv.isna().sum())}행")
    if "available_at" in ts_new:
        # 허용 예외는 장중 1일 지연(다음 날 00:00 UTC)뿐 — 지금 기준 다음 UTC 자정을 넘으면 미래 값
        limit = pd.Timestamp.now(tz="UTC").normalize() + pd.Timedelta(days=1)
        fut = int((ts_new["available_at"] > limit).sum())
        if fut:
            fails.append(f"미래 available_at {fut}행(다음 UTC 자정 초과)")
    if {"available_at", "event_time"} <= set(ts_new):
        from src.pipeline.asof import leak_inversions   # 전망 행 예외는 게이트 공용 판정과 같게
        # 시간대가 다른 값끼리 비교되지 않게 UTC로 맞춘 사본으로 판정(6차 검토)
        utc = new.assign(**{c: v.dt.tz_localize(None) for c, v in ts_new.items()})
        if "ingested_at" in new.columns:
            utc["ingested_at"] = pd.to_datetime(new["ingested_at"], errors="coerce", utc=True).dt.tz_localize(None)
        inv = int(leak_inversions(utc).sum())
        if inv:
            fails.append(f"available_at<event_time {inv}행")
        # 전망 예외는 수정본의 ingested_at에 기대므로, 예외 없이 본 역전이 원본에 없던 행에 새로 생기면 실패
        # (같은 길이면 행 위치별, 아니면 개수 — 예외 악용 차단, 6·7차 검토)
        strict_new = (ts_new["available_at"] < ts_new["event_time"]).to_numpy()
        if {"available_at", "event_time"} <= set(ts_real):
            strict_real = (ts_real["available_at"] < ts_real["event_time"]).to_numpy()
        else:
            strict_real = None
        if strict_real is not None and len(strict_real) == len(strict_new):
            added = int((strict_new & ~strict_real).sum())
            if added:
                fails.append(f"역전 행 새로 생김 {added}행(전망 예외 포함)")
        elif int(strict_new.sum()) > (int(strict_real.sum()) if strict_real is not None else 0):
            fails.append(f"역전 행 증가 → {int(strict_new.sum())}행(전망 예외 포함)")
    ratio = abs(len(new) - len(real)) / max(len(real), 1)
    info.update(rows_before=len(real), rows_after=len(new))
    if ratio > CFG["max_row_change_ratio"]:
        fails.append(f"행 수 변화 {ratio:.1%} > {CFG['max_row_change_ratio']:.0%}")
    for c in real.select_dtypes("number").columns.intersection(new.columns):
        a, b = real[c].abs().max(), pd.to_numeric(new[c], errors="coerce").abs().max()
        if pd.notna(a) and pd.notna(b) and a > 0 and b > 0 and max(a / b, b / a) > CFG["max_value_scale_ratio"]:
            fails.append(f"수치 규모 급변: {c} ({a:.4g}→{b:.4g})")
    if not fails and list(real.columns) == list(new.columns) and len(real) == len(new):
        r, n = real.reset_index(drop=True), new.reset_index(drop=True)
        both_na = r.isna() & n.isna()                  # 결측끼리만 같다고 봄 — 결측↔문자열 '<NA>'는 변경(5차 검토 3번)
        diff = (r.astype(object).astype(str) != n.astype(object).astype(str)) & ~both_na
        diff |= r.isna() ^ n.isna()
        info["rows_changed"] = int(diff.any(axis=1).sum())
        info["columns_changed"] = [c for c in diff.columns if bool(diff[c].any())]
    return fails, info


# 표시용 게이트 문구(승인자 지시 2026-12-07 — 쉬운 말로)
NO_FILE = "확인할 파일 변경 없음(지적만)"
CODE_ONLY = "코드 지적(적용 대상 아님)"
GATE_LABEL = {"통과": "수정본 확인 통과", "불통과": "수정본 확인 실패", NO_FILE: NO_FILE, CODE_ONLY: CODE_ONLY}


def _auto_ok(item: dict) -> bool:
    """비치명 판정 — 행 수 동일하고 바뀐 열이 모두 설명용 열(값·날짜·as-of 불변)."""
    cols = item.get("columns_changed")
    return (item.get("gate") == "통과" and cols is not None and item.get("rows_before") == item.get("rows_after")
            and set(cols) <= set(CFG.get("auto_apply_columns", [])))


SEM_KEYS = {"entity_proposals": "새 용어·사건", "causal_chain_proposals": "인과 사슬", "mapping_gaps": "미연결 지표"}
KO_FIELDS = ("reason_ko", "purpose_ko", "risk_ko")


REGISTER = ROOT / "src" / "semantic" / "codex_review_register.yaml"


def _norm_quote(s: object) -> str:
    """발췌 비교용 정규화 — 따옴표 통일·공백(줄바꿈 포함) 압축·소문자."""
    s = str(s or "").translate(str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'}))
    return " ".join(s.split()).lower()


def known_quotes(queue: Path, today_id: str) -> set[str]:
    """이미 다룬 근거 발췌 — 검토 등록부 + 이전 날짜 시맨틱 큐(오늘 제외)."""
    known: set[str] = set()
    if REGISTER.is_file():
        for it in (yaml.safe_load(REGISTER.read_text(encoding="utf-8")) or {}).get("items") or []:
            if isinstance(it, dict):
                known.add(f"{it.get('kind', '')}|{_norm_quote(it.get('evidence_quote'))}")
    for qp in sorted(queue.glob("*-S/proposals.yaml")):
        if qp.parent.name >= today_id:   # 오늘·미래 묶음 제외(과거 재실행 시 미래 큐 미사용)
            continue
        try:
            old = yaml.safe_load(qp.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as e:
            print(f"[경고] 중복 판정에서 제외한 과거 묶음 {qp.parent.name}: {e}")
            continue
        if not isinstance(old, dict):
            print(f"[경고] 중복 판정에서 제외한 과거 묶음 {qp.parent.name}: 형식 불일치")
            continue
        for k in SEM_KEYS:
            v = old.get(k)
            if not isinstance(v, list):                  # 문법상 유효하나 목록이 아닌 값은 건너뜀
                continue
            known.update(f"{k}|{_norm_quote(r.get('evidence_quote'))}" for r in v if isinstance(r, dict))
    known = {q for q in known if not q.endswith("|")}
    return known


def drop_known_quotes(sem: dict, known: set[str]) -> tuple[dict, list[dict]]:
    """발췌가 이미 다룬 것과 같은 제안을 뺀다(같은 묶음 안의 종류별 짝은 유지 — 한 변경 묶음)."""
    out, dropped = dict(sem), []
    for k in SEM_KEYS:
        keep = []
        for r in sem.get(k) or []:
            if isinstance(r, dict) and f"{k}|{_norm_quote(r.get('evidence_quote'))}" in known:
                dropped.append({"id": r.get("id"), "kind": k, "evidence_quote": r.get("evidence_quote")})
            else:
                keep.append(r)
        out[k] = keep
    return out, dropped


def semantic_list_name(sem_id: str) -> str:
    """시맨틱 제안 목록 파일명 — Codex 검토 날짜 폴더(Drive 미러)에서 바로 열어 읽는 사본."""
    return f"semantic_proposals_{sem_id[:10]}.md"


def _risk_ko(item: dict) -> str:
    """승인 즉시 적용 시 위험(한국어) — Codex가 risk_ko를 남기지 않았을 때의 규칙 기반 문장."""
    if item.get("kind") == "semantic":
        return ("근거 확인 없이 사전·온톨로지에 넣으면 약한 근거의 용어·인과 사슬이 다음 날부터 경보·브리프 "
                "해석에 바로 쓰임 — 항목별 근거 발췌를 확인한 뒤 일부만 승인할 수 있음")
    if item.get("gate") == "통과":
        n = item.get("rows_changed")
        cols = ", ".join(item.get("columns_changed") or []) or "확인 안 된"
        return (f"실제 데이터 {n if n is not None else '일부'}행({cols} 열)이 바로 바뀌어 다음 마트·G1 산출에 "
                "반영됨 — 적용 전 백업이 남아 되돌릴 수 있음")
    if item.get("kind") == "code":
        return "데이터를 바꾸지 않는 코드 지적 — 승인·적용 대상이 아니며 코드 수정과 재검증이 필요함"
    if item.get("gate") == "불통과":
        return "수정본이 검증을 통과하지 못해 적용하면 데이터 계약(열·as-of·규모)이 깨질 수 있음 — 적용 대상 아님"
    return "Codex가 수정본을 만들지 않아 바로 적용할 대상이 없음 — 코드 수정 후 재검증이 필요함"


def ko_fill(item: dict) -> dict:
    """승인 항목이 한국어 이유·목적·즉시 적용 위험을 항상 갖게 한다(비어 있으면 규칙 기반 문장)."""
    if item.get("kind") == "semantic":
        n = item.get("count", "")
        item["reason_ko"] = item.get("reason_ko") or (
            f"비정형 자료(GAIN·FAO 요약, 뉴스 다이제스트)에서 사전·온톨로지에 없는 항목 {n}건이 나옴"
            + (f"({item['breakdown_ko']})" if item.get("breakdown_ko") else ""))
        item["purpose_ko"] = item.get("purpose_ko") or (
            "승인한 항목만 사전(entities.yaml)·인과 사슬(ontology.yaml)에 추가해 경보·브리프가 새 사건을 해석하게 함")
        item.setdefault("list_file", semantic_list_name(item["id"]))
    else:
        tgt = item.get("file") or "대상 파일"
        item["reason_ko"] = item.get("reason_ko") or f"{tgt}에서 Codex가 데이터 문제를 지적함(요지는 '내용' 참조)"
        item["purpose_ko"] = item.get("purpose_ko") or f"{tgt}의 지적 사항을 검증된 값으로 바로잡음"
    item["risk_ko"] = item.get("risk_ko") or _risk_ko(item)
    return item


def _cell(v: object, n: int = 240) -> str:
    return " ".join(str(v or "").split()).replace("|", "/")[:n]


def write_semantic_list(sem: dict, item: dict, out_dir: Path) -> Path:
    """시맨틱 제안 전 항목을 한국어 표로 — 승인자가 Drive에서 바로 읽고 항목별로 고를 수 있게."""
    ko_fill(item)
    lines = [f"# 사전·온톨로지 제안 — {item['id']}", "",
             f"- 이유: {item['reason_ko']}", f"- 목적: {item['purpose_ko']}", f"- 즉시 적용 위험: {item['risk_ko']}",
             f"- 승인: 프로젝트 대화에 `approve {item['id']}`(전체) 또는 항목 ID를 함께 적어 일부만 승인", ""]
    for key, label in SEM_KEYS.items():
        rows = sem.get(key) or []
        if not rows:
            continue
        lines += [f"## {label} ({len(rows)}건)", "", "| 항목 | 제안 | 근거 파일 | 근거 발췌 | 확신도 |",
                  "|---|---|---|---|---|"]
        lines += [f"| {_cell(r.get('id'), 40)} | {_cell(r.get('proposal'), 400)} | {_cell(r.get('evidence_file'), 160)} "
                  f"| {_cell(r.get('evidence_quote'), 240)} | {_cell(r.get('confidence'), 20)} |"
                  for r in rows if isinstance(r, dict)]
        lines.append("")
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / item["list_file"]
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


RULE_REPEAT_DAYS = 3        # 같은 규칙 제안이 서로 다른 날 3번 나오면 규칙 후보로 올림(승인자 지시 2026-12-12)
RULE_WINDOW_DAYS = 14


# 러너만 쓰는 검증 증명·규칙 기록(검증 컨테이너에 마운트되지 않음 — 12-13 3차 검토 2·7번)


def _rule_state() -> dict:
    """이번 실행의 규칙 검사(C-08) 판정 — 실패 시 닫힘(Codex 12-12 검토 1·2번, 12-13 검토 1·2번, 3차 1·4번).

    읽는 곳은 러너 전용 attest/rule_digests.json(Codex에 넘기는 rule_results.json에는 해시가 없음).
    run_id가 이번 러너 작업 실행 ID와 같아야 유효. 파일 식별은 data/raw 기준 상대경로.
    checked는 {상대경로: 규칙이 본 내용 해시} — PASS·WARNING이고 해시가 있으며 같은 경로에 상충 판정이 없을 때만.
    그 밖의 상태(REJECTED·READ_ERROR·알 수 없는 값)와 상충 판정은 failed.
    """
    f = WORK / "attest" / "rule_digests.json"   # 러너 전용(검증 컨테이너 미마운트)
    empty = {"valid": False, "failed": set(), "checked": {}}
    try:
        rules = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except (OSError, ValueError):
        return empty
    run_id = os.environ.get("NEXUS_JOB_RUN_ID")
    if (not isinstance(rules, dict) or rules.get("valid") is not True or not isinstance(rules.get("connectors"), list)
            or not run_id or rules.get("run_id") != run_id):
        return empty
    by_file: dict[str, list[dict]] = {}
    for c in rules["connectors"]:
        if isinstance(c, dict) and isinstance(c.get("file"), str) and c["file"]:
            by_file.setdefault(c["file"], []).append(c)
    failed, checked = set(), {}
    for rel, rs in by_file.items():
        shas = {c.get("sha256") if isinstance(c.get("sha256"), str) else repr(type(c.get("sha256"))) for c in rs}
        if (len(rs) == 1 and rs[0].get("status") in ("PASS", "WARNING") and isinstance(rs[0].get("sha256"), str)):
            checked[rel] = rs[0]["sha256"]
        elif len(rs) > 1 or any(c.get("status") not in ("PASS", "WARNING") for c in rs) or len(shas) > 1:
            failed.add(rel)          # 상충 판정·실패 상태는 실패로(통과 해시가 살아남지 않게)
    return {"valid": True, "failed": failed, "checked": checked}


def _attestation(stage: str, data: bytes | None, same_run: bool) -> dict | None:
    """러너가 남긴 검증 증명 — 산출물 해시가 같고(같은 실행이어야 하면 run_id도 같을 때) 돌려줌.

    data는 게이트가 한 번 읽은 산출물 바이트 — 해시 확인과 파싱이 같은 바이트를 쓴다(4차 검토 2번).
    """
    f = WORK / "attest" / f"{stage}.json"
    try:
        a = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None
    except (OSError, ValueError):
        return None
    if (not isinstance(a, dict) or data is None or a.get("output_sha256") != hashlib.sha256(data).hexdigest()
            or not isinstance(a.get("staged", {}), dict)):
        return None
    if same_run and (not os.environ.get("NEXUS_JOB_RUN_ID") or a.get("run_id") != os.environ["NEXUS_JOB_RUN_ID"]):
        return None
    return a


def _read(f: Path) -> bytes | None:
    try:
        return f.read_bytes() if f.is_file() else None
    except OSError:
        return None


def valid_rel(rel) -> bool:
    """제안 경로 형식 — 정규화 전에 검사(4차 검토 3번). public/ 기준 상대경로(지시문 계약)만 허용.

    선행 '/'·역슬래시·NUL·콜론(드라이브)·빈 구간·'.'·'..'·앞뒤 공백 구간은 거부 — 'public/' 접두사도 계약에 없으므로 거부.
    """
    if not isinstance(rel, str) or not rel or rel.startswith("/") or any(c in rel for c in "\\\x00:"):
        return False
    segs = rel.split("/")
    return segs[0] != "public" and all(seg and seg not in (".", "..") and seg.strip() == seg for seg in segs)


def no_link_file(root: Path, rel: str) -> Path | None:
    """root 아래 rel을 심볼릭 링크를 따라가지 않고 찾는다(상위 폴더 포함). 일반 파일이면 경로, 아니면 None."""
    p = root
    if p.is_symlink():
        return None
    for seg in rel.split("/"):
        p = p / seg
        if p.is_symlink():
            return None
    return p if p.is_file() else None


def _sha_file(f: Path) -> str:
    h = hashlib.sha256()
    with f.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _rule_failed_files() -> set[str]:
    """규칙 실패 파일(상대경로) — 표시용. 판정은 _rule_state()를 쓴다."""
    return _rule_state()["failed"]


def _norm(v) -> str:
    return " ".join(str(v).lower().split())


def _ws(v) -> str:
    """앞뒤 공백만 정리(대소문자·내부 공백·값 타입 보존) — 다른 리터럴을 같은 규칙으로 합치지 않음(12-13 검토 6번·3차 8번)."""
    return json.dumps(v.strip() if isinstance(v, str) else v, ensure_ascii=False, sort_keys=True, default=str)


def _rule_key(r: dict) -> str:
    """같은 이름이라도 조건·기준값·대상이 다르면 다른 제안으로 센다. 이름만 소문자로 맞춘다."""
    fams = r.get("families") if isinstance(r.get("families"), list) else []
    return json.dumps([_norm(r.get("name", "")), _ws(r.get("logic", "")), _ws(r.get("threshold", "")),
                       sorted(_ws(x) for x in fams)], ensure_ascii=False)


def track_rule_proposals(props: list[dict], today: str, queue: Path, record: bool = True) -> list[dict]:
    """LLM의 규칙 제안을 날짜별로 쌓고, 서로 다른 날 RULE_REPEAT_DAYS번 나온 같은 정의를 규칙 후보로 돌려준다.

    record=False(직전 결과를 복원한 날)이면 기록하지 않는다 — 복원된 제안을 새 관측으로 세지 않음.
    창은 오늘 포함 RULE_WINDOW_DAYS개 날짜.
    """
    log = queue / "rule_proposals.jsonl"
    rows = []
    if log.is_file():
        for line in log.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if not (isinstance(r, dict) and isinstance(r.get("date"), str) and isinstance(r.get("name"), str)):
                continue                                              # 형식이 맞는 행만(스칼라·깨진 행 무시)
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["date"]):   # 날짜 전체가 YYYY-MM-DD일 때만(4차 검토 7번)
                continue
            try:
                date.fromisoformat(r["date"])
            except ValueError:
                continue
            if not isinstance(r.get("families", []), list):
                continue                                              # 형식이 틀린 과거 행은 관측으로 세지 않음
            rows.append(r)
    if record:
        rows = [r for r in rows if r.get("date") != today]            # 같은 날 재실행은 덮어씀
        for i, p in enumerate(props, 1):
            rp = p.get("rule_proposal")
            if (isinstance(rp, dict) and isinstance(rp.get("name"), str) and rp["name"].strip()
                    and isinstance(rp.get("families", []), list)):     # 형식이 틀린 제안은 기록하지 않음
                rows.append({"date": today, "id": p.get("_id") or f"{today}-D{i}", "name": _norm(rp["name"]),
                             "logic": rp.get("logic", ""), "threshold": rp.get("threshold", ""),
                             "families": rp.get("families", []), "file": p.get("file", "")})
    cutoff = (date.fromisoformat(today) - timedelta(days=RULE_WINDOW_DAYS - 1)).isoformat()
    rows = [r for r in rows if cutoff <= r["date"] <= today]          # 미래 날짜 행 제외
    if record:
        log.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    by_key: dict[str, list[dict]] = {}
    for r in rows:
        by_key.setdefault(_rule_key(r), []).append(r)
    return [{"name": rs[-1]["name"], "days": sorted({r["date"] for r in rs}), "latest": rs[-1]}
            for _, rs in sorted(by_key.items()) if len({r["date"] for r in rs}) >= RULE_REPEAT_DAYS]


def main() -> int:
    today = f"{date.today():%Y-%m-%d}"
    queue = WORK / "queue"
    queue.mkdir(parents=True, exist_ok=True)
    pending_p = queue / "pending.json"
    pending = json.loads(pending_p.read_text(encoding="utf-8")) if pending_p.is_file() else []
    results = []
    prop_p = WORK / "out" / "data" / "proposals.json"
    props = []
    out_dir = WORK / "out" / "data"
    # 러너가 이번 작업 실행에서 성공을 확인하고 남긴 증명(같은 run_id·같은 산출물 해시)이 있을 때만 소비(3차 검토 2번)
    prop_raw = _read(prop_p)
    att = _attestation("data", prop_raw, same_run=True)
    validated = att is not None
    if prop_raw is not None and validated:
        try:
            props = json.loads(prop_raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            print(f"[경고] proposals.json 형식 오류: {e} — 검증 안 된 실행으로 처리")
            props, validated = [], False
        if not isinstance(props, list) or not all(isinstance(x, dict) for x in props):
            print("[경고] proposals.json 형식 오류(목록·객체 항목 아님) — 제안 0건이 아니라 형식 오류로 처리")
            props, validated = [], False
    elif prop_p.is_file():
        print("[경고] 데이터 검토 산출물에 이번 실행의 검증 증명이 없음 — 이번 실행 제안을 쓰지 않음")
    rules = _rule_state()   # 규칙이 먼저 판정 — 규칙 실패·미확인 파일의 LLM 수정본은 자동 적용 금지
    rule_failed = rules["failed"]
    # 새로 실행돼 검증을 통과한 결과만 반복 관측으로 기록(복원·실패 실행은 기존 기록을 지우지 않음)
    restored = bool(att and att.get("restored"))
    fresh = validated and not restored
    raw_root, stg_root = (ROOT / "data" / "raw").resolve(), WORK / "staging" / "public"
    q_root = queue.resolve()

    def _path_ok(rel) -> bool:
        """형식(정규화 전) + 정규 경로 동일 + 실제 파일이 data/raw 안에 있음."""
        if not valid_rel(rel):
            return False
        real_p = (raw_root / rel).resolve()
        return (real_p.is_relative_to(raw_root) and real_p.relative_to(raw_root).as_posix() == rel
                and real_p.is_file())
    tracked: list[dict] = []     # 경로 검사를 통과한 데이터 제안 — 원래 ID 그대로 이력에 기록(5차 검토 10번)
    taken = {x.get("id") for x in pending} | {x.name for x in queue.glob("*") if x.is_dir()}
    for i, p in enumerate(props, 1):
        pid, k = f"{today}-D{i}", 1
        while pid in taken:                      # 같은 날 재실행이 이전 제안 ID·큐 경로를 덮지 않게(5차 검토 5번)
            k += 1
            pid = f"{today}-D{i}-{k}"
        taken.add(pid)
        if p.get("kind") == "code":
            # 코드 경로 지적(데이터 검토 (d)) — 데이터 파일에 붙이지 않고 기록만, 큐에는 절대 올리지 않음
            results.append({"id": pid.replace("-D", "-C", 1), "kind": "code", "file": str(p.get("file", ""))[:200],
                            "gate": CODE_ONLY, "problem": p.get("problem", ""), "fix": p.get("fix", ""),
                            "severity": p.get("severity", ""), "reason_ko": p.get("reason_ko", ""),
                            "purpose_ko": p.get("purpose_ko", "")})
            continue
        rel = p.get("file") if isinstance(p.get("file"), str) else ""
        real_p = (raw_root / rel).resolve() if valid_rel(rel) else raw_root
        # 제출 경로 형식을 정규화 전에 검사하고, 정규화한 경로가 같아야 함 — 링크·'..'·선행 '/'로 다른 곳을 가리키지 않게
        if (not _path_ok(rel) or not (q_root / pid / rel).resolve().is_relative_to(q_root / pid)):
            results.append({"id": pid, "kind": "data", "file": rel, "gate": "불통과",
                            "reasons": ["경로가 정규 상대경로가 아니거나 data/raw·큐 밖·실제 파일 없음 — 큐에 올리지 않음"]})
            continue
        tracked.append({**p, "_id": pid})
        item = {"id": pid, "kind": "data", "file": rel, "problem": p.get("problem", ""), "fix": p.get("fix", ""),
                "severity": p.get("severity", ""), "reason_ko": p.get("reason_ko", ""),
                "purpose_ko": p.get("purpose_ko", "")}
        new_p = no_link_file(stg_root, rel)              # 링크를 따라가지 않음(상위 폴더 포함 — 4차 검토 3번)
        staged = (att or {}).get("staged", {}).get(rel)
        if p.get("staging_written") is not True or new_p is None:
            item.update(gate=NO_FILE)
        elif not isinstance(staged, str):
            item.update(gate="불통과", reasons=["수정본이 이번 실행의 검증 증명에 없음(묵은 파일·복원·교체)"])
        else:
            # 큐에 먼저 복사하고 그 사본의 해시를 증명과 대조 — 이후 검사·적용은 모두 이 사본(같은 바이트)으로(4차 검토 2번)
            dst = queue / pid / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(new_p, dst)
            if _sha_file(dst) != staged:
                dst.unlink(missing_ok=True)
                item.update(gate="불통과", reasons=["수정본이 이번 실행의 검증 증명과 다름(묵은 파일·복원·교체)"])
                results.append(item)
                continue
            try:
                base = real_p.read_bytes()               # 검사한 바로 그 바이트의 해시를 적용 기준으로(5차 검토 4번)
                fails, info = _check(base, dst)
            except Exception as e:                       # 읽기 실패는 이 제안만 거부(5차 검토 7번)
                fails, info, base = [f"수정본·원본 판독 실패: {type(e).__name__}"], {}, b""
            item.update(info, gate="불통과" if fails else "통과", reasons=fails)
            if fails:
                dst.unlink(missing_ok=True)
            else:
                item["staged_sha256"] = staged           # 적용 시 큐 사본이 이 바이트인지 다시 확인
                exp = rules["checked"].get(rel)
                base_sha = hashlib.sha256(base).hexdigest()
                item["expected_sha256"] = base_sha       # 수동 승인 건도 검토한 원본에 묶음 — 이후 원본이 바뀌면 적용 중단
                same = exp is not None and exp == base_sha
                rule_ok = rules["valid"] and same and rel not in rule_failed and not restored
                item["decision"] = "자동 적용" if _auto_ok(item) and rule_ok else "승인 필요"
                if _auto_ok(item) and not rule_ok:
                    item["rule_note"] = ("직전 결과 복원 — 자동 적용 안 함" if restored else
                                         "규칙 실패 파일" if rel in rule_failed else
                                         "규칙 검사 후 파일 내용이 바뀜 — 판정 무효" if rel in rules["checked"] else
                                         "이번 실행의 규칙 판정 없음·확인 불가 — 실패 시 닫힘")
                    print(f"[정보] {pid}: 자동 적용 보류 — {item['rule_note']}")
                pending.append({**item, "status": "승인 대기"})
        results.append(item)
    # 규칙 제안 이력에는 경로·형식 검사를 통과한 제안만 관측으로 기록(4차 검토 7번)
    candidates = track_rule_proposals(tracked, today, queue, record=fresh)
    sem_p = WORK / "out" / "semantic" / "proposals.yaml"
    # 시맨틱은 별도 작업이 만든다 — 그 작업의 성공 증명(같은 산출물 해시)이 있을 때만 소비. 승인 대상일 뿐 자동 적용 없음.
    sem_raw = _read(sem_p)
    if sem_raw is not None and _attestation("semantic", sem_raw, same_run=False) is None:
        print("[경고] 시맨틱 산출물에 검증 증명이 없음(실패·미실행·교체) — 이번 실행 제안을 쓰지 않음")
    elif sem_raw is not None:
        try:
            sem = yaml.safe_load(sem_raw.decode("utf-8", errors="strict")) or {}
            if not isinstance(sem, dict):
                raise yaml.YAMLError("최상위가 객체가 아님")
            sem, dropped = drop_known_quotes(sem, known_quotes(queue, f"{today}-S"))
            if dropped:
                print(f"[정보] 시맨틱 제안 중복 제외 {len(dropped)}건(등록부·이전 큐와 같은 근거 발췌)")
            counts = {k: len(sem.get(k) or []) for k in SEM_KEYS}
            n = sum(counts.values())
            if n:
                dst = queue / f"{today}-S" / "proposals.yaml"
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_text(yaml.safe_dump({**sem, "dropped_duplicates": dropped}, allow_unicode=True,
                                              sort_keys=False), encoding="utf-8")
                item = {"id": f"{today}-S", "kind": "semantic", "count": n, "gate": "검토 대상(사전·온톨로지 후보 — 승인 후 반영)",
                        "breakdown_ko": " · ".join([f"{SEM_KEYS[k]} {v}건" for k, v in counts.items() if v]
                                                   + ([f"중복 제외 {len(dropped)}건"] if dropped else []))}
                write_semantic_list(sem, item, OPS)
                results.append(item)
                pending = [x for x in pending if x["id"] != item["id"]] + [{**item, "status": "승인 대기"}]
        except (yaml.YAMLError, UnicodeDecodeError) as e:
            print(f"[경고] 시맨틱 proposals.yaml 형식 오류: {e}")
    for r in results:
        ko_fill(r)
    by_id = {r["id"]: r for r in results}
    pending = [{**x, **{k: by_id[x["id"]][k] for k in KO_FIELDS}} if x.get("id") in by_id else x for x in pending]
    pending_p.write_text(json.dumps(pending, ensure_ascii=False, indent=1), encoding="utf-8")
    for item in [r for r in results if r.get("decision") == "자동 적용"]:   # 비치명 — 백업 후 반영(codex_apply)
        try:
            import codex_apply
            codex_apply.main(item["id"], False)
            item["applied"] = True
        except (SystemExit, Exception) as e:  # 적용 실패는 승인 대기로 되돌림(비치명)
            item.update(decision="승인 필요", applied=False, reasons=[*item.get("reasons", []), f"자동 적용 실패: {e}"])
    OPS.mkdir(parents=True, exist_ok=True)
    (OPS / f"codex_proposals_{today}.json").write_text(json.dumps(results, ensure_ascii=False, indent=1),
                                                        encoding="utf-8")
    auto = [r["id"] for r in results if r.get("applied")]
    need = [r for r in results if r.get("decision") == "승인 필요" or r.get("kind") == "semantic"]
    lines = [f"# Codex 제안 — {today}", "",
             f"- 자동 적용(비치명 — 설명용 열만 바뀜, 백업 보관): {', '.join(auto) if auto else '없음'}",
             f"- 승인 필요: {', '.join(r['id'] for r in need) if need else '없음'}",
             "- '확인할 파일 변경 없음(지적만)' = Codex가 수정본 파일을 만들지 않아 확인할 대상이 없었다는 뜻(지적만 기록, "
             "반영된 것 없음 — 코드 수정이 필요한 항목).", "",
             "| ID | 종류 | 대상 | 확인 결과 | 처리 | 이유·목적(한국어) | 즉시 적용 위험 | 내용 |",
             "|---|---|---|---|---|---|---|---|"]
    lines += [f"| {r['id']} | {r['kind']} | {r.get('file', r.get('count', ''))} | {GATE_LABEL.get(r['gate'], r['gate'])} "
              f"{'· ' + '; '.join(r.get('reasons', [])) if r.get('reasons') else ''} | "
              f"{'자동 적용됨' if r.get('applied') else r.get('decision', '기록만')}"
              f"{' (' + r['rule_note'] + ')' if r.get('rule_note') else ''} | "
              f"{_cell(r['reason_ko'], 160)} / {_cell(r['purpose_ko'], 120)} | {_cell(r['risk_ko'], 160)} | "
              f"{_cell(r.get('problem') or ('목록: ' + r['list_file'] if r.get('list_file') else ''), 120)} |"
              for r in results]
    if candidates:
        lines += ["", f"## 규칙 후보 — LLM이 서로 다른 날 {RULE_REPEAT_DAYS}번 이상 같은 규칙을 제안함(승인 후 규칙으로 등록)", "",
                  "| 규칙 이름 | 조건 | 기준값 | 대상 | 제안된 날 |", "|---|---|---|---|---|"]
        lines += [f"| {c['name']} | {_cell(c['latest'].get('logic'), 160)} | {_cell(c['latest'].get('threshold'), 40)} | "
                  f"{_cell(', '.join(map(str, c['latest'].get('families') or [])), 80)} | {', '.join(c['days'])} |"
                  for c in candidates]
    if not rules["valid"]:
        lines += ["", "- 이번 실행의 규칙 검사 결과를 확인할 수 없음 — 모든 LLM 수정본을 승인 필요로 돌림(실패 시 닫힘)"]
    if rule_failed:
        lines += ["", f"- 규칙 검사 실패 파일(LLM 수정본 자동 적용 안 함): {', '.join(sorted(rule_failed))}"]
    if not fresh:
        lines += ["", "- 오늘 데이터 검토는 직전 결과 복원 — 규칙 제안을 새 관측으로 세지 않음"]
    lines += ["", "승인할 제안 ID를 알려 주세요. 승인된 항목만 백업 후 반영됩니다(scripts/codex_apply.py)."]
    (OPS / f"codex_proposals_{today}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    ok = sum(1 for r in results if r["gate"] == "통과")
    print(f"[완료] Codex 제안 게이트 — 제안 {len(results)}건 · 데이터 수정본 통과 {ok}건 · 승인 대기 누적 "
          f"{sum(1 for x in pending if x['status'] == '승인 대기')}건")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
