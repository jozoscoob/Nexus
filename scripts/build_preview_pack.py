"""G1·G2 미리보기 묶음 — 외부 요청 없는 단일 파일 HTML + 상세 페이지 (승인자 지시 2026-12-12, 회신 8 D1).

입력: 최신 G1 일별 브리프·G1 분석 보고서(한국어)·G2 미리보기. 출력 폴더에 다음 4개를 만든다.
  g1_preview_{날짜}.html · g2_preview_{날짜}.html · g1_report_{날짜}.html · preview_details_{날짜}.html
- 외부 글꼴·스크립트·스타일 요청을 모두 지우고, 남은 외부 '자원' 요청이 있으면 실패한다(링크 이동 <a>는 허용).
- 미리보기 머리에 상세 페이지 링크를, 상세 페이지에 각 미리보기 링크를 넣는다. Drive에 올리면 상대 경로가
  통하지 않으므로 주소를 인자로 받는다(먼저 올려 주소를 받은 뒤 다시 만들어 같은 이름으로 덮어쓴다).
가격 데이터를 담으므로 출력은 저장소에 커밋하지 않는다(reports/ 아래 · .gitignore).
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
PIPE = ROOT / "reports" / "pipeline"
OUT_DIR = ROOT / "reports" / "preview_pack"

# 외부 자원을 불러오는 태그·구문(이동 링크 <a href>는 요청이 아니므로 제외)
_EXT_LINK = re.compile(r"<link\b[^>]*\bhref\s*=\s*[\"']?(?:https?:)?//[^>]*>", re.I)
_EXT_SCRIPT = re.compile(r"<script\b[^>]*\bsrc\s*=\s*[\"']?(?:https?:)?//[^>]*>\s*</script>", re.I)
_EXT_IMPORT = re.compile(r"@import\s+url\(\s*[\"']?(?:https?:)?//[^)]*\)\s*;?", re.I)
# 지운 뒤에도 남으면 실패 — 자원 태그의 주소 속성은 data:·#(문서 안)만 허용(상대 경로도 요청이므로 실패),
# CSS url()·@import도 같음(12-13 4차 검토 11번). 5차 검토 12번: 정규식 대신 HTML 구문 분석기(html.parser)로
# 실제 태그·속성(문자 참조 해석 후)만 보고, CSS는 이스케이프를 풀어 검사한다.
_RES_TAGS = {"img", "iframe", "frame", "source", "video", "audio", "embed", "object", "script", "link", "use",
             "image", "input", "track", "base", "feimage"}
_RES_ATTRS = {"src", "href", "data", "xlink:href", "srcset", "imagesrcset", "poster", "background", "codebase"}
_CSS_URL = re.compile(r"url\(\s*([\"']?)(?!data:|#)[^)\s\"']", re.I)
_CSS_IMPORT = re.compile(r"@import\b", re.I)
_CSS_ESC = re.compile(r"\\([0-9a-fA-F]{1,6}\s?|.)", re.S)
CSP = ("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; img-src data:; font-src data:; "
       "style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'none'; frame-src 'none'; "
       "form-action 'none'; base-uri 'none'\">")


def _local_only(value: str) -> bool:
    v = value.strip().strip("\"'").strip()
    return v == "" or v.startswith("#") or v.lower().startswith("data:")


def _srcset_urls(value: str) -> list[str]:
    """srcset 후보 문법(HTML 표준): 공백 건너뜀 → 공백 아닌 연속 문자가 URL(끝 쉼표는 구분자) →
    설명자는 다음 쉼표까지. data: URL 안의 쉼표를 후보 구분으로 오인하지 않는다."""
    urls, i, n = [], 0, len(value)
    while i < n:
        while i < n and (value[i].isspace() or value[i] == ","):
            i += 1
        start = i
        while i < n and not value[i].isspace():
            i += 1
        url = value[start:i]
        if url.endswith(","):
            url = url.rstrip(",")
        else:
            while i < n and value[i] != ",":      # 설명자(1x·100w)
                i += 1
        if url:
            urls.append(url)
    return urls


def _css_unescape(css: str) -> str:
    def one(m: re.Match) -> str:
        t = m.group(1)
        if re.fullmatch(r"[0-9a-fA-F]{1,6}\s?", t):
            try:
                return chr(int(t.strip(), 16))
            except (ValueError, OverflowError):
                return "\ufffd"
        return t
    return _CSS_ESC.sub(one, css)


class _Scan(HTMLParser):
    """실제 태그만 본다 — 주석·스크립트 본문·텍스트 속 글자는 태그가 아님."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.bad: str | None = None
        self.head_end: int | None = None          # 첫 <head> 시작 태그 끝 위치(문자 오프셋)
        self.css: list[str] = []
        self._style = False
        self._lines: list[int] = []
        self._seen_other = False                  # <html> 밖의 다른 시작 태그를 이미 봤는지

    def scan(self, doc: str) -> "_Scan":
        self._lines = [0]
        for k, ch in enumerate(doc):
            if ch == "\n":
                self._lines.append(k + 1)
        self.feed(doc)
        self.close()
        return self

    def _fail(self, what: str) -> None:
        if self.bad is None:
            self.bad = what[:120]

    def handle_starttag(self, tag: str, attrs: list) -> None:
        a: dict[str, str] = {}
        for k, v in attrs:                        # 중복 속성은 브라우저처럼 첫 값만(6차 검토)
            a.setdefault(k.lower(), v or "")
        if tag == "head" and self.head_end is None and not self._seen_other:
            # 문서 머리는 다른 태그보다 앞선 첫 <head>뿐 — textarea·본문 속 '<head>' 글자는 머리가 아님(6차 검토)
            line, col = self.getpos()
            self.head_end = self._lines[line - 1] + col + len(self.get_starttag_text() or "")
        if tag not in ("html", "head"):
            self._seen_other = True
        if tag == "meta" and a.get("http-equiv", "").strip().lower() == "refresh":
            self._fail(f"<meta http-equiv=refresh> 자동 이동 {a.get('content', '')}")
        if tag in _RES_TAGS:
            for name, val in a.items():
                if name not in _RES_ATTRS:
                    continue
                vals = _srcset_urls(val) if name in ("srcset", "imagesrcset") else [val]
                if not all(_local_only(v) for v in vals):
                    self._fail(f"<{tag} {name}={val}>")
        for name, val in a.items():               # style 속성 + SVG 표시 속성(filter·fill·mask 등)의 url()
            if name == "style" or (name not in ("href", "xlink:href") and "url" in _css_unescape(val).lower()):
                self.css.append(val)
        self._style = tag == "style"

    handle_startendtag = handle_starttag

    def handle_endtag(self, tag: str) -> None:
        if tag == "style":
            self._style = False

    def handle_data(self, data: str) -> None:
        if self._style:
            self.css.append(data)


def _leftover(doc: str) -> str | None:
    sc = _Scan().scan(doc)
    if sc.bad:
        return sc.bad
    css = _css_unescape("\n".join(sc.css))
    m = _CSS_URL.search(css) or _CSS_IMPORT.search(css)
    return css[m.start():m.start() + 120] if m else None


def make_self_contained(doc: str) -> str:
    """외부 글꼴·스타일·스크립트 요청을 지운다. 남은 자원 요청(외부·상대 경로)이 있으면 ValueError."""
    doc = _EXT_IMPORT.sub("", _EXT_SCRIPT.sub("", _EXT_LINK.sub("", doc)))
    left = _leftover(doc)
    if left:
        raise ValueError(f"[오류] 외부 자원 요청이 남음: {left!r}")
    return doc


def add_csp(doc: str) -> str:
    """묶음 정책을 실제 <head> 시작 태그 바로 뒤에 항상 넣는다(다른 CSP가 있어도 — 여러 정책은 모두 적용되므로
    더 좁아질 뿐 넓어지지 않음). 이미 같은 정책이 맨 앞에 있으면 그대로(멱등)."""
    pos = _Scan().scan(doc).head_end
    if pos is None:
        raise ValueError("[오류] <head> 태그 없음 — 보안 정책을 넣을 위치를 찾지 못함")
    if doc[pos:].lstrip().startswith(CSP):
        return doc
    return doc[:pos] + "\n" + CSP + doc[pos:]


def ensure_document(doc: str) -> str:
    """조각 HTML(G2 템플릿은 <html>·<body> 없이 <title>·<style>로 시작)을 완전한 문서로 감싼다.

    Drive에서 내려받아 열면 문자 집합 표기가 없어 한글이 깨질 수 있으므로 meta charset도 넣는다.
    """
    if re.search(r"<body\b", doc, re.I):
        return doc
    end = re.search(r"</style\s*>", doc, re.I)
    head, body = (doc[:end.end()], doc[end.end():]) if end else ("", doc)
    if not re.search(r"<meta\s+charset", head, re.I):
        head = '<meta charset="utf-8">\n<meta name="viewport" content="width=device-width,initial-scale=1">\n' + head
    return f'<!DOCTYPE html>\n<html lang="ko">\n<head>\n{head}\n</head>\n<body>\n{body}\n</body>\n</html>\n'


_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_URL_OK = re.compile(r"https://[^\s\"'<>]+|[A-Za-z0-9_.\-]+\.html")


def check_url(url: str) -> str:
    """링크 주소는 호스트가 있는 https:// 또는 같은 폴더의 .html 파일 이름만(javascript:·http: 등 거부)."""
    if url and (not _URL_OK.fullmatch(url) or (url.startswith("https://") and not urlsplit(url).hostname)):
        raise ValueError(f"[오류] 허용되지 않는 링크 주소 형식: {url[:80]!r} — https:// 또는 같은 폴더 .html만")
    return url


def _banner(text: str, url: str) -> str:
    style = ("display:block;padding:8px 14px;background:#14201e;color:#fff;font:14px/1.5 "
             "'Malgun Gothic','Apple SD Gothic Neo',sans-serif;text-decoration:none")
    return f'<a href="{html.escape(url, quote=True)}" style="{style}">{html.escape(text)} ↗</a>'


def add_banner(doc: str, text: str, url: str) -> str:
    """<body> 바로 뒤에 상세 페이지 링크를 넣는다(주소가 없으면 그대로)."""
    if not url:
        return doc
    m = re.search(r"<body\b[^>]*>", doc, re.I)
    if not m:
        raise ValueError("[오류] <body> 태그 없음 — 링크를 넣을 위치를 찾지 못함")
    return doc[:m.end()] + _banner(text, url) + doc[m.end():]


def _latest(pattern: str) -> Path | None:
    files = sorted(PIPE.rglob(pattern), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def _freshness_rows() -> tuple[str, list[str]]:
    """규칙 검사(C-08) 최신 보고서의 원천별 상태·신선도 점수 — 상세 페이지 표."""
    reps = sorted((ROOT / "reports" / "data_quality").glob("dq_report_*.json"))
    if not reps:
        return "규칙 검사 보고서 없음", []
    rep = json.loads(reps[-1].read_text(encoding="utf-8"))
    rows = []
    for c in rep.get("connectors") or []:
        if not isinstance(c, dict):
            continue
        dims = c.get("dimensions") if isinstance(c.get("dimensions"), dict) else {}
        t = dims.get("timeliness")
        rows.append(f"<tr><td>{html.escape(str(c.get('connector', '')))}</td>"
                    f"<td>{html.escape(str(c.get('status', '')))}</td>"
                    f"<td>{_num(c.get('dq_score'))}</td><td>{_num(t)}</td></tr>")
    return f"{rep.get('run_date', '')} 규칙 검사 · 전체 {rep.get('overall_status', '')}", rows


def _num(v) -> str:
    """점수는 숫자만 표시 — 그 밖의 값은 문자로 이스케이프(보고서 내용이 HTML로 해석되지 않게)."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f"{v:.4g}"
    return "" if v is None else html.escape(str(v))


def details_page(day: str, links: dict[str, str], src_note: dict[str, str]) -> str:
    head, rows = _freshness_rows()
    day = html.escape(day)
    li = "".join(f'<li><a href="{html.escape(u, quote=True)}">{html.escape(n)}</a> — {html.escape(src_note.get(n, ""))}</li>'
                 for n, u in links.items() if u)
    table = ("<table><thead><tr><th>원천</th><th>상태</th><th>품질 점수</th><th>신선도 점수</th></tr></thead>"
             f"<tbody>{''.join(rows)}</tbody></table>") if rows else "<p>표시할 원천 없음</p>"
    css = ("body{font:15px/1.65 'Malgun Gothic','Apple SD Gothic Neo',sans-serif;color:#14201e;max-width:900px;"
           "margin:24px auto;padding:0 16px}table{border-collapse:collapse;width:100%;font-size:14px}"
           "th,td{border:1px solid #dbe3e0;padding:5px 8px;text-align:left}th{background:#f2f5f4}"
           "h1{font-size:22px}h2{font-size:17px;margin-top:26px}.mut{color:#5a6b68}")
    return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Nexus 미리보기 상세 — {day}</title>
<style>{css}</style></head><body>
<h1>Nexus 미리보기 상세 — {day}</h1>
<p class="mut">모든 파일은 외부 요청이 없는 단일 HTML입니다(웹 글꼴·외부 스크립트 없음, 설치된 한글 글꼴로 표시).</p>
<h2>파일</h2><ul>{li}</ul>
<h2>무엇을 보여 주나</h2>
<ul><li><b>G1 미리보기</b>: 그날 주의할 변수, 경보, 변수 상태가 지금과 비슷했던 과거 시기의 이후 실측 분포(과거 관측 요약이며 전망이 아님).</li>
<li><b>G2 미리보기</b>: 1·5·20·60거래일 참고 가격 범위(P10~P90), 기간별 표, 경로 시나리오. 범위 그림은 클릭하면 세부 지표가 열림.</li>
<li><b>G1 분석 보고서</b>: 변수 중요도·선행 관계·임계 근거 전체본.</li></ul>
<h2>방법 요약</h2>
<ul><li>모든 입력은 발표 시각 이후에만 사용(as-of 규칙) — 미래 정보가 섞이지 않게 함.</li>
<li>가격 기준은 CME(CBOT) 대두유 정산가 교차검증 계열.</li>
<li>G2 범위는 분위수 모형 + 보정(EnCQR) 계약을 따르며, 기준선(최근값) 대비 성적은 G2 미리보기의 성적표에 표시.</li>
<li>구매·보류 판단은 담당자 승인 절차를 거침 — 화면은 참고 자료임.</li></ul>
<h2>데이터 신선도 — {html.escape(head)}</h2>{table}
</body></html>"""


def build(day: str, out: Path, urls: dict[str, str]) -> dict[str, Path]:
    try:
        if not _DAY.fullmatch(day):
            raise ValueError
        date.fromisoformat(day)                    # 없는 날짜(2026-02-30 등) 거부(5차 검토 13번)
    except ValueError:
        raise ValueError(f"[오류] 날짜 형식은 YYYY-MM-DD(실제 날짜): {day!r}") from None
    g1b = _latest("g1_daily_brief_*.html")
    g1r = _latest("g1_variable_importance_*_ko.html")
    g2 = ROOT / "reports" / "g2_preview" / "g2_preview_latest.html"
    missing = [n for n, p in (("G1 브리프", g1b), ("G1 보고서", g1r), ("G2 미리보기", g2)) if not p or not p.is_file()]
    if missing:
        raise FileNotFoundError(f"[오류] 원본 없음: {', '.join(missing)}")
    tag = day.replace("-", "_")
    names = {"g1": f"g1_preview_{tag}.html", "g2": f"g2_preview_{tag}.html", "g1r": f"g1_report_{tag}.html",
             "det": f"preview_details_{tag}.html"}
    # 주소가 없으면 같은 폴더 상대 링크(로컬에서 바로 열림) — Drive 업로드 후에는 https 주소로 다시 만든다
    urls = {k: check_url(urls.get(k) or names[k]) for k in names}
    out.mkdir(parents=True, exist_ok=True)
    det_url = urls["det"]
    docs = {"g1": add_banner(make_self_contained(g1b.read_text(encoding="utf-8")), "상세 페이지(방법·신선도·전체 보고서)", det_url),
            "g2": add_banner(ensure_document(make_self_contained(g2.read_text(encoding="utf-8"))),
                             "상세 페이지(방법·신선도·전체 보고서)", det_url),
            "g1r": add_banner(make_self_contained(g1r.read_text(encoding="utf-8")), "상세 페이지로", det_url)}
    labels = {"G1 미리보기": urls.get("g1", ""), "G2 미리보기": urls.get("g2", ""), "G1 분석 보고서": urls.get("g1r", "")}
    notes = {"G1 미리보기": g1b.name, "G2 미리보기": g2.name, "G1 분석 보고서": g1r.name}
    docs["det"] = make_self_contained(details_page(day, labels, notes))
    paths = {}
    for k, d in docs.items():
        p = out / names[k]
        p.write_text(add_csp(d), encoding="utf-8")
        paths[k] = p
    print(f"[완료] 미리보기 묶음 → {out} ({', '.join(names.values())}) · 원본 {g1b.name}, {g1r.name}, {g2.name}")
    return paths


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="G1·G2 외부 요청 없는 미리보기 묶음")
    ap.add_argument("--date", default=str(date.today()), help="YYYY-MM-DD")
    ap.add_argument("--out", default=str(OUT_DIR))
    for k in ("g1", "g2", "g1r", "det"):
        ap.add_argument(f"--url-{k}", default="", help="Drive에 올린 뒤 받은 주소(상호 링크용)")
    a = ap.parse_args(argv)
    build(a.date, Path(a.out), {k: getattr(a, f"url_{k}") for k in ("g1", "g2", "g1r", "det")})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
