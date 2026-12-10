"""보고서 Google Drive 저장 — 승인자 승인(2026-11-26), 범위 drive.file(rclone이 만든 폴더·파일만 접근).

    python scripts/drive_upload.py                    # 오늘(KST) 보고서
    python scripts/drive_upload.py --date 2026-11-24  # 특정 날짜
    python scripts/drive_upload.py --backfill-month 2026-11 [--extra DIR]   # 그 달 전체 재업로드

Drive 구조(승인자 지정 2026-11-27): <보고서>/G1/YYYY년/M월/YYYY-MM-DD/ — 연·월 폴더는 바뀔 때 자동 생성 — 원격 루트는 rclone 설정의 root_folder_id(앱이 만든 'Nexus Reports'
폴더 ID)라서 승인자가 그 폴더를 원하는 위치로 옮겨도 계속 동작한다. 링크는 공유 링크가 아닌 폴더 주소(승인자 계정만 열람).
올리는 것: G1 보고서(요약 미포함 원본)·G1 경보·일별 브리프, 실행 보고, 실행 요약, Codex 검증·제안 보고서.
결과 링크: reports/ops/drive_links_<날짜>.json(실행 요약 메일이 읽음). rclone·원격 미설정이면 건너뜀(0).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
OPS = ROOT / "reports" / "ops"
PIPE = ROOT / "reports" / "pipeline"
REMOTE = os.environ.get("NEXUS_DRIVE_REMOTE", "nexusdrive")
CATEGORY = os.environ.get("NEXUS_DRIVE_CATEGORY", "G1")
REVIEW_CATEGORY = "Codex 검토"   # 승인자 지시(2026-12-03) — 승인 필요·불명확 항목 날짜 폴더 사본
DOCS_CATEGORY = "운영 문서"      # 승인자 지시(2026-12-07) — 그날 작성한 운영 문서를 Drive로 전달
DRY_RUN = os.environ.get("NEXUS_DRIVE_DRY_RUN") == "1"
KST = ZoneInfo(os.environ.get("TZ", "Asia/Seoul"))
G1_PATTERNS = ("g1_variable_importance_*_ko.html", "g1_variable_importance_*_en.html",
               "g1_variable_importance_*_ko.md", "g1_daily_brief_*.html", "g1_alert_*.md")
OPS_FILES = ("codex_verify_data_{d}.md", "codex_verify_semantic_{d}.md", "codex_verify_investigate_{d}.md",
             "codex_proposals_{d}.md", "change_log_{d}.md", "daily_email_{d}.html")


def _rclone(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["rclone", *args], capture_output=True, text=True, timeout=900)


def _ready() -> bool:
    hold = ROOT / "codex_work" / "drive_upload_hold"
    if hold.is_file() and CATEGORY == "G1":   # 보류는 G1만(Codex 검토 폴더는 새 이름이라 겹치지 않음) — 승인자 폴더 정리 대기 등 — 앱이 볼 수 없는 승인자 폴더와 이름이 겹쳐 중복 폴더가 생기는 것을 막음
        print(f"[경고] Drive 업로드 보류 — {hold.read_text(encoding='utf-8').strip()[:160]}")
        return False
    if not shutil.which("rclone"):
        print("[경고] rclone 미설치 — Drive 저장 건너뜀")
        return False
    remotes = _rclone("listremotes").stdout.split()
    if f"{REMOTE}:" not in remotes:
        print(f"[경고] Drive 원격 '{REMOTE}' 미설정 — Drive 저장 건너뜀(승인자 1회 로그인 필요)")
        return False
    return True


def _kst_day(p: Path) -> str:
    return datetime.fromtimestamp(p.stat().st_mtime, KST).strftime("%Y-%m-%d")


def _collect(day: str, extra: list[Path]) -> list[tuple[Path, str]]:
    if CATEGORY == REVIEW_CATEGORY:   # reports/codex_review/YYYY/MM/DD 의 검토 파일(.parts 제외)
        y, m, d = day.split("-")
        rdir = ROOT / "reports" / "codex_review" / y / m / d
        return [(p, p.name) for p in sorted(rdir.glob("*.md"))] if rdir.is_dir() else []
    if CATEGORY == DOCS_CATEGORY:   # docs/operations/*_YYYY_MM_DD.md — 그날 작성한 운영 문서 사본
        y, m, d = day.split("-")
        out = [(p, p.name) for p in sorted((ROOT / "docs" / "operations").glob(f"*_{y}_{m}_{d}.md"))]
        # 메일 HTML 사본·변경 기록은 G1 보류와 무관하게 이 폴더로도 전달(승인자 지시 2026-12-09)
        out += [(OPS / n, n) for n in (f"daily_email_{day}.html", f"change_log_{day}.md") if (OPS / n).is_file()]
        return out
    """(원본 경로, Drive 파일명) — G1 원본은 이름 그대로, 날짜 없는 파일은 날짜를 붙여 보존."""
    out: list[tuple[Path, str]] = []
    for base in [PIPE, *extra]:
        for pat in G1_PATTERNS:
            out += [(p, p.name) for p in sorted(base.glob(pat)) if _kst_day(p) == day]
    if day == datetime.now(KST).strftime("%Y-%m-%d"):   # 변경 기록 md는 메일보다 먼저 여기서 만든다
        try:
            import sys
            sys.path.insert(0, str(ROOT / "scripts"))
            from daily_email import write_change_log_md
            write_change_log_md(date.fromisoformat(day))
        except Exception as e:                       # noqa: BLE001 — 업로드는 계속
            print(f"[경고] 변경 기록 md 생성 실패: {e}")
    for name in OPS_FILES:
        p = OPS / name.format(d=day)
        if p.is_file():
            out.append((p, p.name))
    market = ROOT / "reports" / "market" / f"{day}_soybean_oil_web_intelligence.md"   # 서버 Codex 시장 보고서
    if market.is_file():
        out.append((market, market.name))
    summ = OPS / f"daily_summary_{day}.json"
    if summ.is_file():
        out.append((summ, f"run_summary_{day}.json"))
    run_html = OPS / "pipeline_run_latest.html"
    if run_html.is_file() and _kst_day(run_html) == day:      # 매일 덮어쓰는 파일 — 그날 사본을 날짜 이름으로 보존
        out.append((run_html, f"pipeline_run_{day}.html"))
    return out


def _day_dir(day: str) -> tuple[str, str]:
    """(부모 경로, 날짜 폴더명) — 예: ('G1/2026년/11월', '2026-11-27'). 월은 0 없이(승인자 표기 '11월')."""
    y, m, _ = day.split("-")
    return f"{CATEGORY}/{y}년/{int(m)}월", day


def _folder_url(parent: str, day: str) -> str | None:
    r = _rclone("lsjson", f"{REMOTE}:{parent}", "--dirs-only")
    try:
        for item in json.loads(r.stdout or "[]"):
            if item.get("Name") == day and item.get("ID"):
                return f"https://drive.google.com/drive/folders/{item['ID']}"
    except json.JSONDecodeError:
        pass
    return None


def _file_urls(path: str) -> dict[str, str]:
    r = _rclone("lsjson", f"{REMOTE}:{path}", "--files-only")
    try:
        return {i["Name"]: f"https://drive.google.com/file/d/{i['ID']}/view"
                for i in json.loads(r.stdout or "[]") if i.get("ID")}
    except json.JSONDecodeError:
        return {}


def _relink_review(files: list[tuple[Path, str]], remote_dir: str) -> dict[str, str]:
    """Codex 검토 md의 상대 링크 `](파일명)`을 Drive 보기 주소로 바꿔 다시 올린다(시맨틱 제안 목록 등).

    로컬 원본은 상대 링크 그대로 둔다(저장소에서도 읽힘). 주소를 못 얻으면 상대 링크 사본이 남는다(비치명).
    """
    urls = _file_urls(remote_dir)
    if not urls:
        print("[경고] Drive 파일 주소 확인 실패 — 검토 문서 링크는 파일명으로 남음")
        return {}
    with tempfile.TemporaryDirectory() as tmp:
        changed = 0
        for src, name in files:
            if not name.endswith(".md"):
                continue
            text = src.read_text(encoding="utf-8")
            new = text
            for fn, u in urls.items():
                new = new.replace(f"]({fn})", f"]({u})")
            if new != text:
                (Path(tmp) / name).write_text(new, encoding="utf-8")
                changed += 1
        if changed:
            r = _rclone("copy", tmp, f"{REMOTE}:{remote_dir}", "--no-traverse")
            if r.returncode:
                print(f"[경고] 링크 갱신본 업로드 실패: {r.stderr.strip()[-300:]}")
    return urls


def upload(day: str, extra: list[Path]) -> int:
    files = _collect(day, extra)
    if not files:
        print(f"[정보] {day} 올릴 보고서 없음")
        return 0
    parent, folder = _day_dir(day)
    if DRY_RUN:
        print(f"[정보] (시험) {REMOTE}:{parent}/{folder}/ ← {', '.join(n for _, n in files)}")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        for src, name in files:
            shutil.copy2(src, Path(tmp) / name)
        r = _rclone("copy", tmp, f"{REMOTE}:{parent}/{folder}", "--no-traverse")
    if r.returncode:
        print(f"[오류] Drive 업로드 실패({day}): {r.stderr.strip()[-400:]}")
        return 1
    url = _folder_url(parent, folder)
    file_urls = _relink_review(files, f"{parent}/{folder}") if CATEGORY == REVIEW_CATEGORY else {}
    OPS.mkdir(parents=True, exist_ok=True)
    link_name = {"G1": f"drive_links_{day}.json", DOCS_CATEGORY: f"drive_links_docs_{day}.json"}.get(
        CATEGORY, f"drive_links_review_{day}.json")
    (OPS / link_name).write_text(json.dumps(
        {"date": day, "folder_url": url, "files": [n for _, n in files], "file_urls": file_urls},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[완료] Drive {parent}/{folder} — {len(files)}개 파일 · 폴더 {url or '(링크 확인 실패)'}")
    return 0


VAULT_SRC = ROOT / "data" / "vault_view" / "Nexus"
VAULT_DST = os.environ.get("NEXUS_VAULT_DRIVE_PATH", "Obsidian 볼트 (서버 자동)/Nexus")


def sync_vault() -> int:
    """볼트 보기 → Drive 미러(승인자 지시 2026-12-07 — 노트북 작업 스케줄러 'Nexus Vault Sync' 대체).

    앱이 만든 폴더에만 쓸 수 있으므로(drive.file) 승인자 볼트 폴더가 아닌 별도 폴더에 미러한다.
    승인자가 이 'Nexus' 폴더를 Obsidian 볼트 안으로 옮기면 NEXUS_VAULT_FOLDER_ID(옮긴 폴더 ID)로 계속 갱신된다.
    """
    if not (VAULT_SRC / ".nexus_managed").is_file():
        print("[경고] 볼트 보기 없음 — vault_export가 먼저 실행돼야 함, Drive 볼트 미러 건너뜀")
        return 0
    folder_id = os.environ.get("NEXUS_VAULT_FOLDER_ID", "")
    dst = [f"{REMOTE}:", "--drive-root-folder-id", folder_id] if folder_id else [f"{REMOTE}:{VAULT_DST}"]
    if DRY_RUN:
        print(f"[정보] (시험) 볼트 미러 → {dst[0]}{'(폴더 ID 지정)' if folder_id else ''}")
        return 0
    r = _rclone("sync", str(VAULT_SRC), *dst, "--exclude", ".obsidian-template/**")
    if r.returncode:
        print(f"[오류] Drive 볼트 미러 실패: {r.stderr.strip()[-400:]}")
        return 1
    n = sum(1 for _ in VAULT_SRC.rglob("*.md"))
    print(f"[완료] Drive 볼트 미러 — 노트 {n}개 → {'지정 폴더' if folder_id else VAULT_DST}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--category", help="Drive 최상위 분류(기본 G1 · 'Codex 검토')")
    ap.add_argument("--backfill-month")
    ap.add_argument("--vault", action="store_true", help="볼트 보기를 Drive에 미러")
    ap.add_argument("--extra", action="append", default=[], help="추가로 훑을 G1 보고서 폴더(백필용)")
    a = ap.parse_args()
    global CATEGORY
    CATEGORY = a.category or CATEGORY
    if a.vault:
        CATEGORY = "vault"   # G1 보류 대상 아님
    if not _ready():
        return 0
    if a.vault:
        return sync_vault()
    extra = [Path(x) for x in a.extra]
    if a.backfill_month:
        days = sorted({_kst_day(p) for base in [PIPE, *extra] for pat in G1_PATTERNS for p in base.glob(pat)}
                      | {p.stem.rsplit("_", 1)[-1] for p in OPS.glob("daily_summary_*.json")})
        days = [d for d in days if d.startswith(a.backfill_month)]
        print(f"[정보] 백필 {a.backfill_month}: {', '.join(days)}")
        return max((upload(d, extra) for d in days), default=0)
    return upload(a.date or datetime.now(KST).strftime("%Y-%m-%d"), extra)


if __name__ == "__main__":
    sys.exit(main())
