"""Morning email (English body, Korean subject) — owner template 2026-12-09.

Subject: on failure the failed stage, e.g. "[Nexus] 수집 단계 데이터 수집 실패"; on success "[Nexus] Pipeline 정상 가동".
Body, always in this order:
  1. Results of today's pipeline (N of total steps): improvements if it succeeded; mechanism and suspected cause of
     each failed step; areas that make the workflow inefficient and additions that would help.
  2. Codex review: findings classified (to apply / disagreement / not applied / duplicate / ambiguous) with reasons.
  3. G1 report: changes vs the previous report (n/N), reasons, what to watch next.
  4. Proposals: workflow direction; items needing the final approver's direct action, by part.
  5. Urgent (notes): stale exchange rates, collectors with no data, sources down, reminders.
HTML part: one sans-serif font, part headline 14pt, sub-headline 12pt, body 10pt; key figures bold; signed
figures coloured (rise red, fall blue — Korean market convention). A plain-text part is kept as fallback.
"""
from __future__ import annotations

import glob
import json
import os
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd


def _ko3(item: dict) -> str:
    """승인 항목의 한국어 이유·목적·즉시 적용 위험 — 게이트(codex_gate.ko_fill)와 같은 대체 문구를 쓴다."""
    try:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from codex_gate import ko_fill
        item = ko_fill(dict(item))
    except Exception:                                          # noqa: BLE001 — 메일은 계속 발송
        pass
    return (f"이유: {item.get('reason_ko') or '정보 없음'} / 목적: {item.get('purpose_ko') or '정보 없음'}"
            f" / 즉시 적용 위험: {item.get('risk_ko') or '정보 없음'}")

ROOT = Path(__file__).resolve().parents[1]
OPS = ROOT / "reports" / "ops"
PIPE = ROOT / "reports" / "pipeline"
QUEUE = ROOT / "codex_work" / "queue" / "pending.json"

JOB_NAME = {"collect_free": "Collect", "te_update": "TE prices", "codex_summarize": "Codex PDF summaries", "digest": "News digest",
            "codex_verify_semantic": "Codex semantic review", "manual_parsers": "Manual uploads",
            "mart_build": "Mart build", "vault_export": "Vault view", "quality": "Quality check",
            "codex_verify_data": "Codex data check", "band_compare": "Range methods", "baseline": "Baseline",
            "g1_report": "G1 report", "g2_preview": "G2 preview", "run_report": "Run report",
            "drive_upload": "Drive upload"}
SEVERITY = {"치명": "critical", "높음": "high", "참고": "note"}
# 실패·건너뜀 → 해결책/대안(규칙표). 위에서부터 첫 일치 적용
REMEDIES = [
    (r"401|credentials|인증 실패", "The source rejected the API key. Check or renew the key; until then the last good data is used."),
    (r"429|rate.?limit|slow down|409|요청 제한", "Rate-limited by the source. It retries on the next run with wider spacing; last good data stays in use."),
    (r"timed out|timeout|Timeout", "The source did not answer in time. It retries on the next run; last good data stays in use. Three misses in a row get a longer timeout or a quieter time slot."),
    (r"\b5\d\d\b", "Server error on the source's side. It retries on the next run; last good data stays in use."),
    (r"미등록|not set|환경변수가 설정되지", "No API key is configured, so this source is skipped. Add the key to collect it."),
    (r"Token Required|비공개", "The source is no longer public. Existing data is kept; an alternative source is needed."),
    (r"패키지 미설치|No module named|ModuleNotFoundError", "A Python package is missing in the runner image. I add it to the image."),
    # 2026-12-12: 12-12 메일에서 '원인 미분류'로 남던 유형
    (r"unexpected keyword argument", "A library version mismatch in the runner image. I pin the package version."),
    (r"비JSON|JSONDecodeError|Expecting value", "The source answered with a page instead of data (usually a rate-limit notice). It retries on the next run; last good data stays in use."),
    (r"링크 없음|파일 없음", "The download link was not found on the source page, usually because the page or file name changed. I check the parser."),
    (r"보류", "Held back on purpose because one of its inputs above was missing; the index is not published with gaps."),
    (r"멈춤|업로드", "Waits for the next manual upload; nothing to fix in code."),
]
# 원천 요약 줄('행 없음: A, B')에서 뽑은 원천 — 따로 경고가 없으면 이 문구를 쓴다
NO_ROWS = "Returned no rows today (no new data, or the source was empty). Last good data stays in use."
SOURCE_FIX = {"stooq BDI": "stooq now blocks scripted downloads behind a browser check. The BDI has no free source and is frozen by design since 2026-11-19."}
SOURCE_EN = {"한국어 헤드라인": "Korean headline (digest)", "한국 조대두유 구조 지표": "Korean crude soybean oil structure (customs upload)",
             "GDELT 이벤트": "GDELT", "USDM 가뭄": "USDM drought", "NASS 작황 진척·등급": "NASS crop progress"}
CODE_ERROR = ("This is a code or data-contract error, not a source problem. Codex investigates it in the next review "
              "and I fix it.")
KEY_SERVICE = {"BOK_ECOS": "Bank of Korea ECOS", "KOSIS": "KOSIS", "OPENWEATHERMAP": "OpenWeatherMap",
               "NASA_FIRMS": "NASA FIRMS", "AISSTREAM": "AISstream", "TRADING_ECONOMICS": "Trading Economics"}
KNOWN = {"ENSO_ONI": "El Nino index (ENSO ONI)", "BDI_ZSCORE": "Baltic Dry Index z-score",
         "GPR_NORMALIZED": "geopolitical risk index (GPR, normalised)"}
CATEGORY_EN = {"지정학": "geopolitical index", "작황(WASDE 수동": "WASDE manual upload", "NASA POWER": "NASA POWER crop weather",
               "ICE 선물": "ICE futures volumes", "BRL/USD": "BRL/USD exchange rate", "ENSO ONI": "ENSO ONI upload",
               "GATS 미국 수출액": "GATS US export value", "PS&D": "PS&D upload", "FAO AMIS": "FAO AMIS",
               "GAIN": "USDA GAIN reports", "AIS": "strait tanker transits (AIS)", "비정형 신호 시계열": "unstructured signal series",
               "해운지수": "shipping index (BDI)", "상품가격(TE": "TE substitute, energy and freight prices"}


def _remedy(text: str, failed_step: bool = False) -> str | None:
    for pat, fix in REMEDIES:
        if re.search(pat, text, re.I):
            return fix
    return CODE_ERROR if failed_step else "Cause not classified yet. I will look at the log and report back."


def _source_name(line: str) -> str:
    """'[경고] EIA Brent 수집 실패: ...' → 'EIA Brent' · 'KOSIS_API_KEY 미등록' → 'KOSIS' · GDELT 질의는 'GDELT'."""
    body = re.sub(r"^\[경고\]\s*", "", line)
    for ko, en in SOURCE_EN.items():
        if body.startswith(ko):
            return en
    m = re.search(r"([A-Z][A-Z_]+?)_(?:MAP_)?(?:API_)?KEY", body)
    if m:
        return KEY_SERVICE.get(m.group(1), m.group(1).replace("_", " ").title())
    m = re.match(r"([A-Za-z][A-Za-z0-9 /&.\-]*?)(?=\s*['(:]|\s+[^\x00-\x7f]|$)", body)
    name = (m.group(1) if m else body[:40]).strip()
    for head in ("GDELT", "ACLED"):                    # 질의·권역별 줄은 원천 하나로
        if name.startswith(head):
            return head
    return name


def _redact(t: str) -> str:
    """메일·기록용 진단 문구에서 내부 정보 제거 — 명령 인자·URL 질의 문자열·IP 주소(Codex 재검토 2026-12-10)."""
    t = re.sub(r"Command '\[.*?\]'", "Command '[…]'", str(t))
    t = re.sub(r"(https?://[^\s?#]+)\?[^\s]*", r"\1?…", t)
    return re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", "[주소]", t)


def _first_error(d: dict) -> str:
    for step in d.get("steps", []):
        if step.get("returncode"):
            lines = [l for l in step.get("tail", "").splitlines() if "[오류]" in l or "Error" in l or "FAILED" in l]
            return _redact(lines[-1] if lines else (step.get("tail", "").strip().splitlines() or [""])[-1])[:180]
    return ""


def _skipped(res: dict[str, dict]) -> list[tuple[str, str]]:
    """성공 단계 안의 [경고] — (원천들, 해결책). 원천 하나에 한 줄(2026-12-12: 같은 원천 중복 제거).

    - '{커넥터} 원천 요약 … — 행 없음: A, B' 줄은 요약이므로 그대로 싣지 않고, 따로 경고가 없는 원천만
      '행 없음'으로 싣는다(FAOSTAT 521처럼 원인이 따로 찍힌 원천은 그 원인으로 한 번만).
    - 원천 하나에 해결책이 여럿이면 REMEDIES 위쪽(더 구체적인) 해결책 하나만 쓴다.
    """
    order = {fix: i for i, (_p, fix) in enumerate(REMEDIES)}
    best: dict[str, tuple[str, str]] = {}            # 정규화 키 → (표시 이름, 해결책)
    no_rows: list[str] = []
    for d in res.values():
        for step in d.get("steps", []):
            for ln in step.get("tail", "").splitlines():
                if not ln.startswith("[경고]"):
                    continue
                if "원천 요약" in ln:
                    m = re.search(r"행 없음:\s*(.+)$", ln)
                    no_rows += [s.strip() for s in m.group(1).split(",")] if m else []
                    continue
                fix = _remedy(ln)
                if fix is None:
                    continue
                src = _source_name(ln)
                key = src.lower()
                if key not in best or order.get(fix, 99) < order.get(best[key][1], 99):
                    best[key] = (src, fix)
    for s in no_rows:
        src = next((en for ko, en in SOURCE_EN.items() if s.startswith(ko)), s)   # 경고 줄과 같은 이름으로
        key = src.lower()
        if key not in best:
            best[key] = (src, SOURCE_FIX.get(s, NO_ROWS))
    seen: dict[str, list[str]] = {}
    for src, fix in best.values():
        seen.setdefault(fix, []).append(src)
    return [(", ".join(v[:6]) + (f" and {len(v) - 6} more" if len(v) > 6 else ""), k) for k, v in seen.items()]


def _price() -> str | None:
    p = ROOT / "data" / "raw" / "cbot_session_close.parquet"
    if not p.is_file():
        return None
    d = pd.read_parquet(p, columns=["price_date", "value", "unit"]).dropna().sort_values("price_date")
    if len(d) < 2:
        return None
    last, prev = d.iloc[-1], d.iloc[-2]
    wk = d[d["price_date"] <= last["price_date"] - pd.Timedelta(days=7)]
    chg = last["value"] - prev["value"]
    out = (f"CBOT soybean oil (front month, settlement): {last['value']:.2f} {last['unit']} on "
           f"{pd.Timestamp(last['price_date']):%d %b}, {chg:+.2f} ({chg / prev['value']:+.2%}) vs {pd.Timestamp(prev['price_date']):%d %b}")
    if len(wk):
        w = wk.iloc[-1]["value"]
        out += f", {(last['value'] - w) / w:+.2%} over a week"
    return out + "."


def _g1() -> dict:
    files = sorted(PIPE.glob("g1_variable_importance_*_ko.md"), key=lambda p: p.stat().st_mtime)
    if not files:
        return {}
    t = files[-1].read_text(encoding="utf-8")
    alerts = re.findall(r"🚨 \*\*(\w+)\*\*: ([-\d.]+) \(임계값 ([^)]+)\)", t)
    ok = re.findall(r"✅ \*\*(\w+)\*\*", t)
    top = re.findall(r"^\| ([A-Za-z0-9_]+) \| (-?\d\.\d+) \| ([\d.]+) \|", t, re.M)
    stale = re.findall(r"^\| ([^|]+) \|[^\n]*?(🚨 기한 초과|📥 업로드 갱신 필요) \((\d+)영업일 · 허용 (\d+)\)", t, re.M)
    return {"file": files[-1].name, "alerts": alerts, "ok": ok, "top": top[:6],
            "all_zero": bool(top) and all(float(w) == 0 for _, _, w in top), "stale": stale,
            # 2026-12-12: 설계상 동결(TE 이용 종료) — 경고가 아니라 상태로 한 줄만 싣는다
            "frozen": re.findall(r"^\| ([^|]+) \|[^\n]*?🧊 설계상 동결 \(([^)]+)\)", t, re.M)}


def _cat_en(k: str) -> str:
    for key, en in CATEGORY_EN.items():
        if key in k:
            return en
    return k.strip()


REMINDERS = ROOT / "config" / "ops_reminders.json"


def _reminders(today: date) -> list[str]:
    """기한이 있는 운영 메모(잊지 않도록 아침 메일에 표시) — config/ops_reminders.json [{text, from, until}]."""
    if not REMINDERS.is_file():
        return []
    try:
        items = json.loads(REMINDERS.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return [x["text"] for x in items
            if x.get("from", "0000-00-00") <= today.isoformat() <= x.get("until", "9999-12-31")]


def _esr_zero_note() -> str | None:
    """ESR 한국 대두유 잠정 0 채우기(승인 2026-12-10)가 쓰이고 있으면 '도착 없음이 아님'을 알리는 한 줄."""
    files = sorted((ROOT / "data" / "raw").glob("production_data_*.parquet"))
    if not files:
        return None
    try:
        d = pd.read_parquet(files[-1], columns=["indicator_code", "price_date", "note", "market_year"])
    except (OSError, ValueError, KeyError):
        return None
    z = d[d["indicator_code"].astype(str).str.startswith("ESR_SBO_KR_")
          & d["note"].fillna("").astype(str).str.startswith("ESR 한국 미등재")]
    if z.empty:
        return None
    my = int(z["market_year"].max())
    last = pd.to_datetime(z["price_date"]).max()
    return (f"{_b('US soybean oil sales to Korea (ESR)')}: Korea is not listed for MY{my - 1}/{str(my)[2:]} through "
            f"{last:%d %b}; those weeks are filled with a provisional 0 meaning no reported US commitments, "
            f"not no arrivals (Korean customs is the arrival measure).")


def _total_failures(today: date) -> list[tuple[str, str]]:
    """connector_status_{날짜}.json의 total_failure 커넥터 → (이름, 실패·행 없음 원천 요약)."""
    p = OPS / f"connector_status_{today:%Y-%m-%d}.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    out = []
    for name, v in sorted(data.items()):
        if not (isinstance(v, dict) and v.get("total_failure")):
            continue
        bad = [s["source"] for s in v.get("sources", []) if s.get("status") in ("failed", "empty")]
        detail = (f"{v.get('sources_failed', 0)} failed, {v.get('sources_empty', 0)} empty"
                  + (f" ({', '.join(bad[:5])})" if bad else "")
                  + (f"; stopped: {_redact(v['run_error'])}" if v.get("run_error") else ""))
        out.append((name, detail))
    return out


# ── 2026-12-09 승인자 템플릿: 제목 규칙·단계 분류 ─────────────────────────────────────────
STAGE = {   # 작업 → (단계 이름, 실패 유형)
    "collect_free": ("수집", "데이터 수집 실패"), "te_update": ("TE 시세 수집", "데이터 수집 실패"),
    "digest": ("비정형 다이제스트", "데이터 수집 실패"), "codex_summarize": ("Codex 문서 요약", "데이터 가공/정제 실패"),
    "manual_parsers": ("수동 업로드 판독", "데이터 가공/정제 실패"), "mart_build": ("마트 구축", "데이터 가공/정제 실패"),
    "vault_export": ("볼트 보기", "결과 전달 실패"), "quality": ("품질 점검", "데이터 가공/정제 실패"),
    "codex_verify_semantic": ("Codex 시맨틱 검토", "데이터 분석 실패"),
    "codex_verify_data": ("Codex 데이터 검토", "데이터 분석 실패"),
    "band_compare": ("범위 방식 비교", "데이터 분석 실패"), "baseline": ("기준선", "데이터 분석 실패"),
    "g1_report": ("G1 보고서", "데이터 분석 실패"), "g2_preview": ("G2 화면", "데이터 분석 실패"),
    "run_report": ("실행 보고", "결과 전달 실패"), "drive_upload": ("Drive 저장", "결과 전달 실패"),
}
# 승인자 지시 2026-12-10: 수집·가공/정제·분석에 더해 4번째 유형 '결과 전달 실패' 유지 —
#   결과물을 내보내는 작업(실행 보고 페이지·볼트 보기·Drive 저장)을 모두 여기에 묶음
MECHANISM = {   # 실패 단계의 작동 방식(메일 1부 — 실패 시 '적용된 메커니즘')
    "collect_free": "runs every free connector (prices, FX, weather, trade, policy) and writes dated parquet files",
    "te_update": "refreshes Trading Economics price series from the uploaded workbooks",
    "digest": "collects the registered RSS feeds and real-time proxies and writes the daily news digest",
    "codex_summarize": "reads newly uploaded PDFs and has Codex write a sourced summary per document",
    "manual_parsers": "parses the owner's manual uploads (WASDE, PSD, GATS, customs, ICE, TE) into parquet",
    "mart_build": "aligns every series on trading days with the as-of rule (available_at <= t) and fails on value conflicts",
    "vault_export": "writes the readable Obsidian view of the latest data",
    "quality": "runs the as-of validator, the semantic-layer check and the test suite",
    "codex_verify_semantic": "has Codex propose dictionary and causal-chain changes from today's material",
    "codex_verify_data": "has Codex check today's data files and propose corrected files, then the gate re-checks them",
    "band_compare": "compares the price-range methods on the same folds",
    "baseline": "scores the naive baselines that any model must beat",
    "g1_report": "ranks drivers, checks alert thresholds and writes the G1 report",
    "g2_preview": "draws the G2 range preview screen",
    "run_report": "writes the run report page",
    "drive_upload": "uploads today's reports to Google Drive",
}
# 승인자 지시 2026-12-09: 서체를 'Sans Serif' 하나로 — Gmail의 Sans Serif와 같은 계열(한글은 각 기기 기본 고딕으로 대체 표시)
FONT = "Arial,Helvetica,sans-serif"
UP, DOWN = "#C62828", "#1565C0"
FX_GROUPS = {   # 통화 → 후보 계열(원천별). 가장 최근 관측일로 신선도를 판정
    "KRW": ["KRW_USD", "FX_KRW_USD_YF", "FX_ECB_KRW_USD", "DEXKOUS"],
    "BRL": ["FX_ECB_BRL_USD", "DEXBZUS"], "CNY": ["FX_ECB_CNY_USD", "DEXCHUS"],
    "MYR": ["FX_ECB_MYR_USD", "DEXMAUS"], "INR": ["FX_ECB_INR_USD", "DEXINUS"],
    "CAD": ["FX_ECB_CAD_USD", "DEXCAUS"], "EUR": ["FX_ECB_USD_EUR", "DEXUSEU"],
}
FX_MAX_BDAYS = 1    # 승인자 지시: 한 영업일보다 오래되면 경고


def _esc(t: object) -> str:
    return (str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&#39;"))


def _b(t: object) -> str:
    """핵심 수치·문장 굵게(HTML 전용 표식 — 텍스트판에서는 제거됨)."""
    return f"\x01{t}\x02"


def _sg(v: float, fmt: str = "{:+.2f}", suffix: str = "") -> str:
    """부호 있는 수치 — 상승 빨강·하락 파랑, 굵게."""
    txt = fmt.format(v) + suffix
    color = UP if v > 0 else DOWN if v < 0 else ""
    return f"\x03{color}\x04{txt}\x05" if color else _b(txt)


_SIGNED = re.compile(r"(?<![\w.,:/\-])(?<!\d\s)([+\-\u2212]\d[\d,]*(?:\.\d+)?%?)(?![\w:\-]|\.\w)")
_COLOR_SPAN = re.compile("(\x03#[0-9A-Fa-f]{6}\x04[^\x03-\x05]*\x05)")
_URL = re.compile(r"(https?://[^\s<>\x00-\x1f]+)")


def _color_signed(t: str) -> str:
    """부호 있는 수치(+/−)를 굵게·양수 빨강·음수 파랑으로(승인자 지시 2026-12-09). 이미 색 지정된 구간은 그대로."""
    parts = _COLOR_SPAN.split(t)
    for i in range(0, len(parts), 2):
        parts[i] = _SIGNED.sub(
            lambda m: "\x03" + (UP if m.group(1)[0] == "+" else DOWN) + "\x04" + m.group(1) + "\x05", parts[i])
    return "".join(parts)


def _fmt_segment(t: str) -> str:
    t = _color_signed(_esc(t))
    t = re.sub("\x03(#[0-9A-Fa-f]{6})\x04([^\x03-\x05]*)\x05", r'<b style="color:\1">\2</b>', t)
    t = re.sub("\x01([^\x01\x02]*)\x02", r"<b>\1</b>", t)
    return re.sub("[\x00-\x08\x0b\x0c\x0e-\x1f]", "", t)      # 남은 제어 문자 제거(색 값은 #RRGGBB만 허용)


def _render_html_inline(t: str) -> str:
    """링크를 먼저 떼어 낸 뒤 링크 밖에서만 굵게·색 서식 적용 — 링크 주소의 숫자에 색이 끼지 않음."""
    out = []
    for i, seg in enumerate(_URL.split(str(t))):
        if i % 2:
            u = _esc(seg)
            out.append(f'<a href="{u}">{u}</a>')
        else:
            out.append(_fmt_segment(seg))
    return "".join(out)


_FRESH_EN = {"적시": "on time", "주기 내": "within cycle", "기한 초과": "overdue", "업로드 갱신 필요": "upload refresh needed"}


def _fresh_en(s: object) -> str:
    s = str(s)
    for k, v in _FRESH_EN.items():
        s = s.replace(k, v)
    return s


def _clip(s: object, n: int) -> str:
    """n자 안에서 문장 끝(없으면 단어 끝)에서 자르고 …를 붙임 — 단어 중간에서 끊지 않음."""
    s = " ".join(str(s).split())
    if len(s) <= n:
        return s
    cut = s[:n]
    end = max(cut.rfind(". "), cut.rfind("; "))
    cut = s[:n - 2]                                  # " …" 포함 n자 이내
    end = max(cut.rfind(". "), cut.rfind("; "))
    if end > n // 2:
        return cut[:end + 1] + " …"
    return (cut.rsplit(" ", 1)[0] if " " in cut[n // 2:] else cut) + " …"


def _plain(t: str) -> str:
    t = re.sub("\x03[^\x04]*\x04([^\x05]*)\x05", r"\1", t)
    return t.replace("\x01", "").replace("\x02", "")


def _bdays_between(d0: date, d1: date) -> int:
    """d0 다음 날부터 d1까지의 평일 수(주말 제외 — 공휴일은 세지 않음)."""
    if d0 >= d1:
        return 0
    return int(len(pd.bdate_range(d0 + pd.Timedelta(days=1), d1)))


def _fx_freshness(today: date) -> list[dict]:
    """통화별 최신 관측일(원천 무관 최댓값)·원천별 최신일 — 한 영업일 초과 시 stale."""
    files = (sorted(glob.glob(str(ROOT / "data" / "raw" / "economic_indicators_*.parquet")))[-1:]
             + sorted(glob.glob(str(ROOT / "data" / "raw" / "commodity_data_*.parquet")))[-1:])
    last: dict[str, date] = {}
    for f in files:
        try:
            d = pd.read_parquet(f).dropna(subset=["value"])
        except Exception:                                    # noqa: BLE001 — 메일은 계속
            continue
        # 실행 시점에 실제로 쓸 수 있었던 값만 — 미래 관측일·가용 시점 이후 값은 최신으로 보지 않음
        d = d[pd.to_datetime(d["price_date"], errors="coerce").dt.date <= today]
        if "available_at" in d.columns:
            av = pd.to_datetime(d["available_at"], utc=True, errors="coerce").dt.tz_localize(None)
            d = d[av.isna() | (av <= pd.Timestamp.now(tz="UTC").tz_localize(None))]
        for code, g in d.groupby("indicator_code"):
            dt = pd.Timestamp(g["price_date"].max()).date()
            last[str(code)] = max(dt, last.get(str(code), dt))
    out = []
    for ccy, codes in FX_GROUPS.items():
        seen = {c: last[c] for c in codes if c in last}
        if not seen:
            out.append({"ccy": ccy, "best": None, "src": {}, "stale": True, "age": None})
            continue
        best = max(seen.values())
        age = _bdays_between(best, today)
        out.append({"ccy": ccy, "best": best, "src": seen, "age": age, "stale": age > FX_MAX_BDAYS})
    return out


def _prev_proposal_keys(today: date, days: int = 7) -> dict[str, str]:
    """직전 7일 Codex 지적의 정규화 키 → 최초 날짜(중복 판정용)."""
    keys: dict[str, str] = {}
    for i in range(days, 0, -1):
        d = today - pd.Timedelta(days=i)
        f = OPS / f"codex_proposals_{d:%Y-%m-%d}.json"
        if not f.is_file():
            continue
        try:
            for p in json.loads(f.read_text(encoding="utf-8")):
                keys.setdefault(_pkey(p), f"{d:%Y-%m-%d}")
        except (OSError, json.JSONDecodeError):
            continue
    return keys


def _pkey(p: dict) -> str:
    fam = re.sub(r"_\d{8}", "", str(p.get("file", "")))
    prob = re.sub(r"[\d.,%]+", "#", str(p.get("problem", "")).lower())[:70]
    return f"{fam}|{prob}"


_TOP_ROW = re.compile(r"^\| ([A-Za-z0-9_]+) \| (-?\d+\.\d+) \| (-?[\d.]+) \|", re.M)   # 선별 가중치는 음수 가능
ALL_CLEAR = "모든 감시 변수가 기준 범위 내"


def _top_section(t: str) -> str:
    """'변수 중요도 TOP 10' 절만 — 다른 표의 행이 순위에 섞이지 않게."""
    i = t.find("## 변수 중요도 TOP 10")
    if i < 0:
        return ""
    j = t.find("\n## ", i + 5)
    return t[i:j if j > 0 else len(t)]


def _g1_parse(path: Path) -> dict:
    t = path.read_text(encoding="utf-8")
    mon = {m[1]: {"alert": m[0] == "🚨", "value": m[2], "thr": m[3]}
           for m in re.findall(r"^- (🚨|✅) \*\*(\w+)\*\*: ([-\d.]+)[^\n]*?\(임계값 ([^)]+)\)", t, re.M)}
    top = [r[0] for r in _TOP_ROW.findall(_top_section(t))][:10]
    fresh = {k.strip(): v for k, v in re.findall(r"^\| ([^|]+) \|[^\n]*\| (✅ 적시|⏳ 주기 내|🚨 기한 초과|📥 업로드 갱신 필요)", t, re.M)}
    return {"mon": mon, "top": top, "fresh": fresh, "all_clear": ALL_CLEAR in t and not mon}


def _g1_change(today: date) -> dict | None:
    files = sorted(PIPE.glob("g1_variable_importance_*_ko.md"), key=lambda p: p.name)
    if not files:
        return None
    by_day: dict[str, Path] = {}
    for f in files:
        by_day[f.name.split("_")[3]] = f        # 날짜별 마지막 보고서
    days = sorted(d for d in by_day if d <= f"{today:%Y%m%d}")   # 실행일 이후 파일 제외
    if not days:
        return None
    if days[-1] != f"{today:%Y%m%d}":                 # 오늘 G1이 없으면 어제 비교를 오늘 결과처럼 싣지 않음
        return {"cur": None, "prev": None, "cur_day": None, "prev_day": days[-1], "missing_today": True}
    cur = _g1_parse(by_day[days[-1]])
    prev = _g1_parse(by_day[days[-2]]) if len(days) > 1 else None
    return {"cur": cur, "prev": prev, "cur_day": days[-1], "prev_day": days[-2] if len(days) > 1 else None}

CHANGE_LOG = ROOT / "config" / "change_log.yaml"
CAT_EN = {"code": "Code", "schedule": "Schedule", "models": "Models", "agents": "Agents", "data_sources": "Data sources"}


def _render_lessons(lc: dict | None, urg: list[str]) -> None:
    """메일 5부 학습 대조 줄 — 등록부 항목에 빈 값이 있어도 문자열로 처리."""
    if not lc:
        return
    for k in lc.get("known", []):
        tag = "Regression of a fixed issue" if k.get("regression") else "Known issue"
        urg.append(f"{_b(tag + ' ' + str(k.get('lesson', '')))} ({k.get('trigger')}: {k.get('key')}) — "
                   f"{_redact(k.get('detail') or '')[:140]}. Recorded fix: {str(k.get('fix') or 'not recorded')[:120]}")
    for n in lc.get("new", []):
        urg.append(f"{_b('New unexpected result')} ({n.get('trigger')}: {n.get('key')}) — "
                   f"{_redact(n.get('detail') or '')[:160]}. Cause and fix to be recorded in the lessons register.")
    if not lc.get("known") and not lc.get("new"):
        urg.append(f"Lessons check: no unexpected results ({lc.get('register_size', 0)} recorded lessons compared).")


def _load_changes(today: date) -> list[dict]:
    """config/change_log.yaml — 형식이 맞고 실행일 이전인 항목만, 최신순."""
    import yaml
    data = yaml.safe_load(CHANGE_LOG.read_text(encoding="utf-8")) or {}
    rows = data.get("changes") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise ValueError("[오류] change_log.yaml 형식 불일치 — changes 목록 없음")
    rows = [r for r in rows if isinstance(r, dict) and str(r.get("date", "")) <= today.isoformat()]
    return sorted(rows, key=lambda r: str(r.get("date")), reverse=True)


def write_change_log_md(today: date) -> list[dict]:
    """Drive용 전체 변경 기록 md — drive_upload가 업로드 전에 부른다(보고 기준일은 건드리지 않음)."""
    rows = _load_changes(today)
    ops = ROOT / "reports" / "ops"
    ops.mkdir(parents=True, exist_ok=True)
    md = ["# Nexus 운영 변경 기록", "", f"갱신: {today.isoformat()} · 원천 config/change_log.yaml", "",
          "| 날짜 | 구분 | 변경 |", "|---|---|---|"]
    md += [f"| {r.get('date')} | {CAT_EN.get(r.get('category'), r.get('category'))} | {r.get('text')} |" for r in rows]
    (ops / f"change_log_{today:%Y-%m-%d}.md").write_text(chr(10).join(md) + chr(10), encoding="utf-8")
    return rows


def _changes(today: date) -> tuple[list[dict], date | None]:
    """변경 기록 전체와 직전 보고일 — 직전 보고일 이후 항목이 메일 6부(승인자 지시 2026-12-09).
    기준일 파일은 '오늘|직전 보고일' 두 값을 보관해 같은 날 다시 만들어도 같은 구역이 나옴(재실행 멱등)."""
    last_p = ROOT / "reports" / "ops" / "last_report_date.txt"
    last = None
    try:
        cur, _, prev = last_p.read_text(encoding="utf-8").strip().partition("|")
        cur_d = date.fromisoformat(cur)
        last = (date.fromisoformat(prev) if prev else None) if cur_d == today else cur_d
    except (OSError, ValueError):
        pass
    rows = write_change_log_md(today)          # 판독 실패는 예외 — 기준일을 옮기지 않음
    try:
        last_p.write_text(f"{today.isoformat()}|{last.isoformat() if last else ''}", encoding="utf-8")
    except OSError:
        pass
    return rows, last


def _change_key(r: dict) -> str:
    """항목 식별자 — 날짜·구분 + 본문 전체의 해시(앞 120자만 쓰면 다른 항목이 겹칠 수 있음 — Codex 12-12)."""
    import hashlib
    digest = hashlib.sha256(str(r.get("text", "")).encode("utf-8")).hexdigest()[:16]
    return f"{r.get('date')}|{r.get('category')}|{digest}"


LEDGER_LOCK_WAIT_S = 30        # 원장 잠금 대기 상한(초)


def _unreported(rows: list[dict], today: date, last: date | None) -> list[dict]:
    """보고 원장 읽기·병합·교체를 운영체제 파일 잠금 하나로 묶는다 — 동시에 도는 두 실행이 서로의 기록을 지우지
    않게(Codex 12-12). 잠금은 고정 파일에 걸고 프로세스가 끝나면 운영체제가 푼다(남은 잠금 파일 정리 불필요).
    제한 시간 안에 잠금을 못 얻으면 원장을 건드리지 않고 당일 항목만 싣는다."""
    ledger_p = ROOT / "reports" / "ops" / "change_log_reported.json"
    fallback = [r for r in rows if str(r.get("date")) == today.isoformat()]
    try:
        import fcntl                                      # runner(리눅스) 전용 — 다른 환경은 잠금 없이 원장 미갱신
    except ImportError:
        print("[경고] 파일 잠금 미지원 환경 — 변경 보고 원장을 갱신하지 않고 당일 항목만 실음")
        return fallback
    try:
        ledger_p.parent.mkdir(parents=True, exist_ok=True)
        fh = open(ledger_p.with_name(ledger_p.name + ".lock"), "a")
    except OSError as e:
        print(f"[경고] 변경 보고 원장 잠금 파일 열기 실패({type(e).__name__}) — 원장 미갱신, 당일 항목만 실음")
        return fallback
    with fh:
        deadline = time.monotonic() + LEDGER_LOCK_WAIT_S
        while True:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                left = deadline - time.monotonic()
                if left <= 0:
                    print("[경고] 변경 보고 원장 잠금 대기 초과 — 원장 미갱신, 당일 항목만 실음")
                    return fallback
                time.sleep(min(0.5, left))
                if time.monotonic() >= deadline:              # 마지막 대기 뒤 시한을 넘긴 시도는 하지 않음
                    print("[경고] 변경 보고 원장 잠금 대기 초과 — 원장 미갱신, 당일 항목만 실음")
                    return fallback
        try:
            return _unreported_locked(rows, today, last, ledger_p)
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _unreported_locked(rows: list[dict], today: date, last: date | None, ledger_p: Path) -> list[dict]:
    """메일 6부에 실을 항목 — 아직 보고되지 않았거나 오늘 처음 보고된 항목(같은 날 재생성 멱등).

    2026-12-12: 구 규칙(항목 날짜 > 직전 보고일)은 보고 메일이 나간 **뒤** 같은 날 배포된 변경(12-11 배포분)을
    다음 날 영영 빠뜨렸다. 보고 원장(reports/ops/change_log_reported.json: 항목 → 첫 보고일)으로 바꾼다.
    원장이 없을 때(첫 실행)는 직전 보고일 **전날보다 이른** 항목만 보고된 것으로 본다 — 직전 보고 메일 뒤에
    배포된 전날·당일 항목을 놓치지 않기 위해(최대 하루치가 한 번 더 실릴 수 있음).
    """
    try:
        ledger = json.loads(ledger_p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        ledger = None
    if not isinstance(ledger, dict):                      # 없음·손상·형식 오류(null·목록) → 부트스트랩
        if ledger_p.exists():
            print("[경고] 변경 보고 원장 형식 오류 — 직전 보고일 기준으로 다시 만듦")
        cut = (last - timedelta(days=1)).isoformat() if last is not None else ""
        ledger = {_change_key(r): last.isoformat() for r in rows if cut and str(r.get("date")) < cut}
    out = [r for r in rows if ledger.get(_change_key(r), today.isoformat()) == today.isoformat()]
    for r in out:
        ledger.setdefault(_change_key(r), today.isoformat())
    try:                                                  # 고유 임시 파일에 쓴 뒤 교체(반쯤 쓴 원장·임시 파일 충돌 방지)
        import tempfile
        fd, tmp = tempfile.mkstemp(prefix=".change_log_reported.", suffix=".tmp", dir=ledger_p.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(ledger, ensure_ascii=False, indent=1))
        os.chmod(tmp, 0o644)                                # mkstemp 0600 → 기존 원장과 같은 권한
        os.replace(tmp, ledger_p)
    except OSError as e:
        print(f"[경고] 변경 보고 원장 저장 실패({type(e).__name__}) — 다음 메일에 같은 항목이 다시 실릴 수 있음")
        if 'tmp' in locals() and os.path.exists(tmp):
            os.remove(tmp)
    return out


def _model_check_line() -> str | None:
    """월간 모델 점검(scripts/model_benchmark_check.py) — 생성 36시간 안이면 4부에 한 줄. 교체는 하지 않음."""
    files = sorted(OPS.glob("model_benchmark_*.json"))
    if not files:
        return None
    try:
        d = json.loads(files[-1].read_text(encoding="utf-8"))
        made = datetime.fromisoformat(d["generated_at"])
    except (ValueError, KeyError, OSError) as e:
        print(f"[경고] 월간 모델 점검 보고 판독 실패 — 메일 줄 생략: {e}")
        return None
    if (datetime.now() - made).total_seconds() > 36 * 3600:
        return None
    scores = [f"{v['label']} {v['score']:.1f}%" for pg in d.get("pages", {}).values()
              for v in pg.get("ours", {}).values() if v.get("score") is not None]
    cands = d.get("candidates", [])
    tail = (f"{len(cands)} candidate(s): " + ", ".join(f"{c['model']} {c['score']:.1f}% ({c['verdict']})"
                                                        for c in cands[:3])) if cands else "no candidate above the assigned models"
    return (f"Monthly model check ({files[-1].stem[-7:]}): {', '.join(scores[:4]) or 'no score found'}; {tail}. "
            "Nothing is switched without your approval.")


def _subject(res: dict[str, dict], today: date, totals: list) -> str:
    failed = [j for j, d in res.items() if d.get("failed") and not d.get("not_run")]
    parts = [f"{STAGE.get(j, (j, '실패'))[0]} 단계 {STAGE.get(j, (j, '실패'))[1]}" for j in failed]
    not_run = [j for j, d in res.items() if d.get("not_run")]
    if not_run:   # 미실행 단계는 한 묶음으로 — 단계마다 늘어놓으면 제목이 15개 구절이 됨
        parts.insert(0, f"일별 파이프라인 미실행 {len(not_run)}단계")
    if totals and "collect_free" not in failed:
        parts.insert(0, f"수집 단계 데이터 수집 실패(원천 전량 실패 {len(totals)}개 — 이후 단계 계속)")
    head = " · ".join(parts) if parts else "Pipeline 정상 가동"
    return f"[Nexus] {head} — {today:%Y-%m-%d}"


def _run_starts(res: dict[str, dict]) -> list[datetime]:
    """작업별 시작 시각 — 기록된 started_at 우선, 없던 시기 결과는 (종료 − 단계 소요 합)으로 추정."""
    return [datetime.fromisoformat(d["started_at"]) if d.get("started_at") else
            datetime.fromisoformat(d["finished_at"]) - timedelta(seconds=sum(s.get("seconds", 0) for s in d.get("steps", [])))
            for d in res.values() if d.get("finished_at")]


def build(res: dict[str, dict], today: date) -> dict:
    failed = {j: d for j, d in res.items() if d.get("failed")}
    total = len(res)
    secs = sum(s.get("seconds", 0) for d in res.values() for s in d.get("steps", []))
    times = [datetime.fromisoformat(d["finished_at"]) for d in res.values() if d.get("finished_at")]
    # 2026-12-12: 시작 시각 = 작업별 (종료 − 단계 소요 합)의 최솟값. 구 코드는 종료 시각의 최솟값을 써서
    #   05:35에 시작한 수집 작업의 '끝난' 시각(05:50)을 시작으로 표기했다.
    #   기록된 시작 시각(started_at)이 있으면 그것을 쓰고, 없던 시기의 결과만 추정으로 대신한다.
    starts = _run_starts(res)
    totals = _total_failures(today)
    subject = _subject(res, today, totals)
    doc: list[tuple[str, str, list[str]]] = []   # (part, sub-headline, lines)

    def sec(part: str, sub: str, lines: list[str]) -> None:
        lines = list(dict.fromkeys(lines))         # 같은 문장 두 번 싣지 않음
        doc.append((part, sub, lines or ["None today."]))

    # ── 1. 파이프라인 결과 ───────────────────────────────────────────────────────────────
    P1 = f"1. Results of today's pipeline ({total - len(failed)} of {total} steps)"
    wall = (max(times) - min(starts)).total_seconds() / 60 if times else 0
    span = f" from {min(starts):%H:%M} to {max(times):%H:%M} ({wall:.0f} minutes on the clock)" if times else ""
    lines = [f"The steps used {_b(f'{secs / 60:.0f} minutes')} of work{span}. "
             + (_b(f"{total - len(failed)} of {total} steps finished") + (f", {_b(len(failed))} failed." if failed else "."))]
    sec(P1, "Summary", lines)
    if failed:
        fl = []
        nr = [j for j, d in failed.items() if d.get("not_run")]
        if nr:
            fl.append(f"{_b(f'{len(nr)} steps did not run today')}: " + ", ".join(JOB_NAME.get(j, j) for j in nr)
                      + ". The runner refused them because another job was still running (HTTP 409), or n8n did "
                        "not start the pipeline. Earlier good outputs stay in place; check today's files in docker/logs.")
        for j, d in failed.items():
            if d.get("not_run"):
                continue
            err = _first_error(d)
            fl.append(f"{_b(STAGE.get(j, (j,))[0] + ' — ' + JOB_NAME.get(j, j))}: this step "
                      f"{MECHANISM.get(j, 'runs a pipeline job')}.")
            fl.append(f"Error: {err or 'no error line in the log'}")
            fl.append(f"Suspected cause and action: {_remedy(err, failed_step=True)} Earlier good outputs stay in place.")
        sec(P1, "Failed steps: mechanism and suspected cause", fl)
    imp: list[str] = []
    steps = sorted(((s.get("seconds", 0), j) for j, d in res.items() for s in d.get("steps", [])), reverse=True)
    if secs and steps:
        top3 = steps[:3]
        imp.append("Slowest steps: " + "; ".join(
            f"{JOB_NAME.get(j, j)} {_b(f'{t / 60:.0f} min')} ({t / secs:.0%})" for t, j in top3)
            + ". Any step above a third of the run is the first target for caching or a smaller input set.")
    if totals:
        imp.append("Collectors with no data at all (exit code 0, so later steps continued): "
                   + "; ".join(f"{_b(n)} — {d}" for n, d in totals) + ".")
    for src, fix in _skipped(res):
        imp.append(f"Skipped source {src}. {fix}")
    health_p = ROOT / "data" / "raw" / "http_health.json"
    down = [(h, v) for h, v in (json.loads(health_p.read_text(encoding="utf-8")).items() if health_p.is_file() else [])
            if len(v.get("fail_days", [])) >= 3]
    for h, v in down:
        imp.append(f"{_b(h)} has failed {len(v['fail_days'])} runs in a row since {v['fail_days'][0]} "
                   f"(last good {v.get('last_ok') or 'never'}). Calling it daily wastes time; replace or slow it.")
    g = _g1()
    for k, _, a, b in (g.get("stale", []) if g else [])[:4]:
        imp.append(f"{_cat_en(k)} is {_b(f'{a} business days')} old (limit {b}); a newer feed would improve G1.")
    sec(P1, "Areas for improvement" if not failed else "Other areas for improvement", imp)

    # ── 2. Codex 검토 ────────────────────────────────────────────────────────────────────
    P2 = "2. Codex review"
    props_p = OPS / f"codex_proposals_{today:%Y-%m-%d}.json"
    props = json.loads(props_p.read_text(encoding="utf-8")) if props_p.is_file() else []
    if not props_p.is_file():
        sec(P2, "Results", ["Codex did not run today."])
    else:
        seen = _prev_proposal_keys(today)
        cls: dict[str, list[str]] = {"apply": [], "disagree": [], "noapply": [], "dup": [], "unclear": []}
        for p in props:
            tag = f"{p.get('id')} {p.get('file', '')}: {_clip(p.get('problem', ''), 150)}"
            also = f" (also raised on {seen[_pkey(p)]})" if _pkey(p) in seen else ""
            if p.get("kind") == "semantic":
                cls["unclear"].append(f"{p.get('id')}: {p.get('count', 0)} dictionary and causal-chain proposals — "
                                      "they change meanings, so they wait for the final approver.")
            elif p.get("gate") == "통과":            # 오늘 게이트 결과가 있으면 중복보다 먼저 보여 줌
                cls["apply"].append(f"{tag}{also} — corrected file passed the checks"
                                    + (" and was applied (backup kept)." if p.get("applied") else "; waits for approval."))
            elif p.get("gate") == "불통과":
                reasons = _clip("; ".join(str(r) for r in p.get("reasons", [])), 160) or "reason not recorded"
                cls["disagree"].append(f"{tag}{also} — Codex's corrected file failed the checks: {reasons}.")
            elif _pkey(p) in seen:
                cls["dup"].append(f"{tag} — same finding as {seen[_pkey(p)]}, not counted again.")
            else:
                cls["noapply"].append(f"{tag} — Codex pointed at it but wrote no corrected file, so nothing was "
                                      "applied; it becomes a code fix.")
        n = sum(len(v) for v in cls.values())
        sec(P2, "Results", [f"{_b(n)} items: {_b(len(cls['apply']))} to apply, {_b(len(cls['disagree']))} disagreement, "
                            f"{_b(len(cls['noapply']))} not applied, {_b(len(cls['dup']))} duplicates, "
                            f"{_b(len(cls['unclear']))} ambiguous.",
                            "Agreement means Codex's corrected file passed the pipeline's own checks (as-of fields, "
                            "row counts, value ranges). A full line-by-line review is done in the work session."])
        sec(P2, "Areas to apply (Claude checks and Codex agree)", cls["apply"])
        sec(P2, "Conflicting opinions (Claude checks and Codex disagree)", cls["disagree"])
        sec(P2, "Not applied, duplicates and ambiguous items", cls["noapply"][:8] + cls["dup"][:6] + cls["unclear"])
    pending = [x for x in json.loads(QUEUE.read_text(encoding="utf-8"))] if QUEUE.is_file() else []
    waiting = [x for x in pending if x.get("status") == "승인 대기"]
    if waiting:
        sec(P2, "Waiting for your approval (reply \"approve <ID>\" or \"reject <ID>\")",
            [f"{x['id']}: {x.get('file', '') or str(x.get('count', '')) + ' proposals'}. {_ko3(x)}" for x in waiting[-6:]])

    # ── 3. G1 보고서 ─────────────────────────────────────────────────────────────────────
    P3 = "3. G1 report"
    link_p = OPS / f"drive_links_{today:%Y-%m-%d}.json"
    link = json.loads(link_p.read_text(encoding="utf-8")).get("folder_url") if link_p.is_file() else None
    head = [f"Today's folder: {link}" if link else "Today's folder: not uploaded (see Drive upload above)."]
    price = _price()
    if price:
        head.append(price)
    ch = _g1_change(today)
    watch: list[str] = []
    if ch and ch["prev"]:
        cur, prev = ch["cur"], ch["prev"]
        det, why = [], []
        items = 0
        changed = 0
        for code, v in cur["mon"].items():
            items += 1
            pv = prev["mon"].get(code)
            if not pv:
                changed += 1
                det.append(f"{KNOWN.get(code, code)}: newly monitored ({v['value']}).")
                continue
            try:
                dv = float(v["value"]) - float(pv["value"])
            except ValueError:
                dv = 0.0
            state = "alert" if v["alert"] else "normal"
            if v["alert"] != pv["alert"] or dv:
                changed += 1 if (v["alert"] != pv["alert"] or abs(dv) > 1e-9) else 0
                det.append(f"{KNOWN.get(code, code)}: {pv['value']} → {_b(v['value'])} ({_sg(dv)}), {state} "
                           f"against threshold {v['thr']}.")
                if v["alert"] != pv["alert"]:
                    why.append(f"{KNOWN.get(code, code)} moved {'past' if v['alert'] else 'back inside'} its threshold "
                               f"({v['thr']}); the value changed {pv['value']} → {v['value']}.")
            if v["alert"]:
                watch.append(f"{KNOWN.get(code, code)} — still beyond its threshold ({v['value']} vs {v['thr']}).")
        for code, pv in prev["mon"].items():
            if code in cur["mon"]:
                continue
            items += 1
            name = KNOWN.get(code, code)
            if cur.get("all_clear"):
                if pv["alert"]:
                    changed += 1
                    det.append(f"{name}: {pv['value']} beyond {pv['thr']} → {_b('back inside its threshold')} "
                               "(today's report lists every monitored variable as normal).")
                    why.append(f"{name} moved back inside its threshold ({pv['thr']}).")
            else:
                changed += 1
                det.append(f"{name}: no longer listed in today's monitoring section.")
        new_top = [c for c in cur["top"] if c not in prev["top"]]
        gone = [c for c in prev["top"] if c not in cur["top"]]
        items += len(set(cur["top"]) | set(prev["top"]))
        changed += len(new_top) + len(gone)
        if new_top or gone:
            det.append("Top-10 co-movers: in " + (", ".join(new_top) or "none") + "; out " + (", ".join(gone) or "none") + ".")
            why.append("Top-10 changes come from the 20-day correlation window rolling forward one day; they are "
                       "correlations, not predictive weights.")
        fr = [(k, prev["fresh"].get(k), v) for k, v in cur["fresh"].items() if prev["fresh"].get(k) and prev["fresh"][k] != v]
        items += len(cur["fresh"])
        changed += len(fr)
        for k, a, b in fr:
            det.append(f"Freshness, {_cat_en(k)}: {_fresh_en(a)} → {_b(_fresh_en(b))}.")
            if b.startswith(("🚨", "📥")):
                watch.append(f"{_cat_en(k)} — now {b}; refresh before it weakens G1 inputs.")
        head.append(f"Changes vs {ch['prev_day']}: {_b(f'{changed}/{items} items')} "
                    "(threshold variables, top-10 co-movers, data freshness).")
        sec(P3, "Changes vs the previous report", head + det)
        sec(P3, "Reasons and grounds", why or ["No threshold crossing or freshness change; small value moves only."])
    elif ch and ch.get("missing_today"):
        sec(P3, "Changes vs the previous report", head + [_b(f"No G1 report for today; the latest is {ch['prev_day']}. "
                                                              "No comparison is shown so old changes are not repeated.")])
    else:
        sec(P3, "Changes vs the previous report", head + ["No earlier report to compare with."])
    if g and g.get("all_zero"):
        watch.append("At the 20-day horizon the Elastic Net keeps no variable; read the top list as correlation only.")
    sec(P3, "Direction for the next day or week", watch[:6])

    # ── 4. 제안 ─────────────────────────────────────────────────────────────────────────
    P4 = "4. Proposals"
    data_items = [p for p in props if p.get("kind") == "data"]
    bar = [f"Codex ({SEVERITY[p['severity']]}, {p['id']}): {p.get('file', '')}. {_clip(p.get('problem', ''), 220)} "
           f"Suggested fix: {_clip(p.get('fix', ''), 180)}" for p in data_items if p.get("severity") in ("치명", "높음")][:3]
    overdue = [s for s in (g.get("stale", []) if g else []) if s[1].startswith("🚨") and int(s[2]) > 3 * int(s[3])]
    bar += [f"Data: {_cat_en(k)} is {a} business days old against a limit of {b}. Refresh or replace the source."
            for k, _, a, b in overdue[:2]]
    mc = _model_check_line()
    if mc:
        bar.append(mc)
    sec(P4, "Direction of the daily workflow", bar or ["Nothing today met the bar for a workflow change."])
    keyless = sorted({src for src, fix in _skipped(res) if "No API key" in fix})
    manual = [k for k, flag, _a, _b2 in (g.get("stale", []) if g else []) if flag.startswith("📥")]
    parts = {
        "Collection": ([f"Collectors with no data: {', '.join(n for n, _ in totals)}."] if totals else [])
                      + ([f"Frozen by design, not a fault: {', '.join(_cat_en(k) for k, _w in g['frozen'])} stopped on "
                          "2026-11-19 when the Trading Economics licence ended. Oil substitutes now come from IMF monthly "
                          "prices and energy from EIA; the Baltic Dry Index has no free source."]
                         if g and g.get("frozen") else [])
                      + ([f"API keys not configured: {', '.join(keyless)}."] if keyless else []),
        "Processing and cleaning": [f"Manual uploads due: {', '.join(_cat_en(k) for k in manual[:6])}."] if manual else [],
        "Preprocessing": [f"{len([x for x in waiting if x.get('kind') == 'semantic'])} dictionary/ontology batches wait "
                          "for approval."] if any(x.get("kind") == "semantic" for x in waiting) else [],
        "Analysis": [f"{len([x for x in waiting if x.get('kind') != 'semantic'])} data corrections wait for approval."]
                    if any(x.get("kind") != "semantic" for x in waiting) else [],
    }
    sec(P4, "Needs the final approver's direct action, by part",
        [f"{_b(k)}: {' '.join(v)}" for k, v in parts.items() if v] or ["Nothing needs your direct action today."])

    # ── 5. 긴급 ─────────────────────────────────────────────────────────────────────────
    P5 = "5. Urgent (notes)"
    urg: list[str] = []
    fx = _fx_freshness(today)
    stale = [x for x in fx if x["stale"]]
    for x in stale:
        srcs = ", ".join(f"{c} {d:%m-%d}" for c, d in x["src"].items()) or "no source"
        urg.append(f"{_b('FX ' + x['ccy'] + '/USD is stale')}: latest {x['best'] or 'none'} "
                   f"({x['age'] if x['age'] is not None else '?'} business days; limit {FX_MAX_BDAYS}). Sources: {srcs}.")
    ok_fx = [x for x in fx if not x["stale"]]
    if ok_fx:
        urg.append("FX current: " + ", ".join(f"{x['ccy']} {x['best']:%m-%d}" for x in ok_fx) + ".")
    for j in failed:
        urg.append(f"{_b(STAGE.get(j, (j, ''))[0] + ' 단계 ' + STAGE.get(j, ('', '실패'))[1])} — see part 1.")
    for name, detail in totals:
        urg.append(f"{_b(name)} got no data: {detail}.")
    for h, v in down:
        urg.append(f"{h} down for {len(v['fail_days'])} runs.")
    esr = _esr_zero_note()
    if esr:
        urg.append(esr)
    urg += _reminders(today)
    try:
        from scripts.lessons_check import check as _lessons
    except ImportError:
        try:
            from lessons_check import check as _lessons
        except ImportError:
            _lessons = None
    try:
        lc = _lessons(res, today, totals, down, _first_error) if _lessons else None
    except Exception as e:                               # noqa: BLE001 — 한 구역 문제로 메일을 멈추지 않음
        lc = None
        urg.append(f"Lessons check unavailable today ({type(e).__name__}).")
    lesson_lines: list[str] = []
    try:
        _render_lessons(lc, lesson_lines)
    except Exception as e:                               # noqa: BLE001
        lesson_lines = [f"Lessons check could not be shown today ({type(e).__name__})."]
    urg += lesson_lines
    sec(P5, "Notes", urg)

    # ── 6. 지난 보고 이후 변경(승인자 지시 2026-12-09) ─────────────────────────────────────
    try:
        rows, last = _changes(today)
    except Exception:                                    # noqa: BLE001
        rows, last = None, None
    if rows is None:
        sec("6. Updates since the last report", "Change log",
            [_b("The change log could not be read today; it will be shown in full in the next report.")])
    else:
        since = _unreported(rows, today, last)
        sec("6. Updates since the last report",
            f"Changes not yet reported (last report {last.isoformat() if last else 'none'}; code, schedule, models, agents, data sources)",
            [f"{_b(CAT_EN.get(r.get('category'), r.get('category')))} ({r.get('date')}): {r.get('text')}" for r in since]
            or ["No changes since the last report."])

    # ── 렌더링: 텍스트 + HTML ───────────────────────────────────────────────────────────
    text: list[str] = []
    html = [f'<div style="font-family:{FONT};font-size:10pt;line-height:1.5;color:#212121">']
    last_part = None
    for part, sub, lines in doc:
        if part != last_part:
            text += ["", part]
            html.append(f'<h2 style="font-family:{FONT};font-size:14pt;font-weight:700;margin:18px 0 6px;'
                        f'border-bottom:1px solid #BDBDBD;padding-bottom:3px">{_esc(part)}</h2>')
            last_part = part
        text.append(f"  {sub}")
        html.append(f'<h3 style="font-family:{FONT};font-size:12pt;font-weight:700;margin:10px 0 4px">{_esc(sub)}</h3>')
        html.append(f'<ul style="font-family:{FONT};font-size:10pt;margin:0 0 6px 18px;padding:0">')
        for ln in lines:
            text.append(f"  - {_plain(ln)}")
            html.append(f'<li style="font-family:{FONT};font-size:10pt;margin:2px 0;color:#212121">'
                        f'{_render_html_inline(ln)}</li>')
        html.append("</ul>")
    html.append("</div>")
    body = "\n".join(text).strip()
    return {"subject": subject, "body": body,
            "html": f'<html><head><meta charset="utf-8"></head><body style="margin:0">{"".join(html)}</body></html>',
            "failed": bool(failed), "steps": total, "fx_stale": [x["ccy"] for x in stale]}
