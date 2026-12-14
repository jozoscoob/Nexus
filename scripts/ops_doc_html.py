"""운영 문서(.md) → 단일 파일 HTML(외부 요청 없음) — 승인자 지시 2026-12-12: 문서마다 웹 페이지로 열 수 있는 HTML판.

    python scripts/ops_doc_html.py docs/operations/<문서>.md [...]     # 같은 폴더에 같은 이름의 .html 생성

지원: 제목(#~####), 문단, 글머리 목록(-, *, 1.), 들여쓴 하위 목록, 표(| … |), 코드 블록(```), 인라인 코드·굵게·기울임·링크,
<details> 접기(속성 없는 details·summary·div·br 태그만 통과 — 그 밖의 원문 HTML은 글자로 이스케이프). 외부 글꼴·스크립트·이미지 요청 없음.
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

CSS = """
:root{--fg:#1f2328;--mut:#59636e;--line:#d1d9e0;--bg:#fff;--soft:#f6f8fa;--acc:#0b5cad}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.65 -apple-system,"Segoe UI","Malgun Gothic","Apple SD Gothic Neo",sans-serif}
main{max-width:980px;margin:0 auto;padding:28px 22px 60px}
h1{font-size:24px;margin:0 0 14px;padding-bottom:8px;border-bottom:2px solid var(--line)}
h2{font-size:19px;margin:30px 0 10px;padding-bottom:4px;border-bottom:1px solid var(--line)}
h3{font-size:16px;margin:22px 0 8px}h4{font-size:15px;margin:18px 0 6px;color:var(--mut)}
p{margin:8px 0}ul,ol{margin:6px 0 10px;padding-left:24px}li{margin:3px 0}
a{color:var(--acc);word-break:break-all}code{background:var(--soft);padding:1px 5px;border-radius:4px;font-size:13px;
font-family:Consolas,"D2Coding",monospace}pre{background:var(--soft);padding:12px;border-radius:6px;overflow:auto}
pre code{background:none;padding:0}table{border-collapse:collapse;margin:10px 0;width:100%;font-size:14px;display:block;overflow-x:auto}
th,td{border:1px solid var(--line);padding:6px 9px;text-align:left;vertical-align:top}th{background:var(--soft)}
blockquote{margin:8px 0;padding:4px 12px;border-left:4px solid var(--line);color:var(--mut)}
details{border:1px solid var(--line);border-radius:6px;padding:6px 12px;margin:10px 0}summary{cursor:pointer;font-weight:600}
hr{border:0;border-top:1px solid var(--line);margin:22px 0}
@media print{main{max-width:none}details{border:0}}
"""


def _inline(t: str) -> str:
    codes: list[str] = []
    t = t.replace("\x00", "")              # 원문의 NUL은 자리표시자로 오인되지 않게 제거(12-13 4차 검토 15번)

    def keep(m: re.Match) -> str:
        codes.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00{len(codes) - 1}\x00"
    t = re.sub(r"`([^`]+)`", keep, t)
    t = html.escape(t, quote=True)       # 따옴표까지 이스케이프 — 링크 속성 탈출 차단(Codex 12-12 10번)
    # 만든 링크는 자리표시자로 보관 — 이후 자동 링크·강조 처리가 링크 안을 다시 바꾸지 않게(Codex 12-13 9번)
    def link(text: str, url: str) -> str:
        codes.append(f'<a href="{url}" target="_blank" rel="noopener noreferrer">{text}</a>')
        return f"\x00{len(codes) - 1}\x00"
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s&]+(?:&amp;[^)\s&]+)*)\)", lambda m: link(m.group(1), m.group(2)), t)
    t = re.sub(r"(?<![\"'>=;])(https?://[^\s<)&\x00]+(?:&amp;[^\s<)&\x00]+)*)", lambda m: link(m.group(1), m.group(1)), t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![*\w])\*([^*\s][^*]*)\*(?!\w)", r"<em>\1</em>", t)
    t = re.sub(r"~~([^~]+)~~", r"<del>\1</del>", t)
    for _ in range(len(codes) + 1):          # 링크 라벨 속 코드처럼 중첩된 자리표시자까지 풀기(12-13 3차 검토 12번)
        if "\x00" not in t:
            break
        t = re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], t)
    return t


def _table(rows: list[str]) -> str:
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    head, body = cells[0], [r for r in cells[1:] if not all(re.fullmatch(r":?-{2,}:?", c or "--") for c in r)]
    out = ["<table><thead><tr>" + "".join(f"<th>{_inline(c)}</th>" for c in head) + "</tr></thead><tbody>"]
    out += ["<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in body]
    return "\n".join(out) + "</tbody></table>"


def _list(lines: list[str]) -> str:
    """들여쓰기 기반 중첩 목록."""
    out: list[str] = []
    stack: list[tuple[int, str]] = []
    for ln in lines:
        m = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", ln)
        if not m:                                     # 이어지는 줄 → 직전 항목에 붙임
            if out:
                out[-1] = out[-1][:-5] + " " + _inline(ln.strip()) + "</li>"
            continue
        ind, tag = len(m.group(1).expandtabs(2)), ("ol" if m.group(2)[0].isdigit() else "ul")
        while stack and stack[-1][0] > ind:
            _, t = stack.pop()
            out.append(f"</{t.split('|')[0]}>" + ("</li>" if t.endswith("|li") else ""))
        if not stack or stack[-1][0] < ind:
            if out and out[-1].endswith("</li>"):
                out[-1] = out[-1][:-5]                 # 하위 목록을 직전 항목 안에 연다
                stack.append((ind, tag + "|li"))
            else:
                stack.append((ind, tag))
            out.append(f"<{tag}>")
        out.append(f"<li>{_inline(m.group(3))}</li>")
    while stack:
        ind, tag = stack.pop()
        out.append(f"</{tag.split('|')[0]}>" + ("</li>" if tag.endswith("|li") else ""))
    return "\n".join(out)


def convert(md: str, title: str) -> str:
    lines, out, i = md.splitlines(), [], 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("```"):
            j = i + 1
            while j < len(lines) and not lines[j].startswith("```"):
                j += 1
            out.append("<pre><code>" + html.escape("\n".join(lines[i + 1:j])) + "</code></pre>")
            i = j + 1
            continue
        if re.fullmatch(r"\s*(<(/?details|/?summary|/?div|br ?/?)>)+\s*(.*?)\s*(</summary>)?\s*", ln):
            # 허용 태그(속성 없는 details·summary·div·br)만 통과, 나머지 원문 HTML은 글자로 이스케이프
            m2 = re.fullmatch(r"(\s*(?:<(?:/?details|/?summary|/?div|br ?/?)>)+)\s*(.*?)\s*(</summary>)?\s*", ln)
            out.append(m2.group(1).strip() + _inline(m2.group(2)) + (m2.group(3) or ""))
            i += 1
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", ln)
        if m:
            out.append(f"<h{len(m.group(1))}>{_inline(m.group(2))}</h{len(m.group(1))}>")
            i += 1
            continue
        if re.match(r"^\s*(---|\*\*\*)\s*$", ln):
            out.append("<hr>")
            i += 1
            continue
        if ln.lstrip().startswith("|"):
            j = i
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                j += 1
            out.append(_table(lines[i:j]))
            i = j
            continue
        if re.match(r"^\s*([-*+]|\d+[.)])\s+", ln):
            j = i
            while j < len(lines) and lines[j].strip() and (re.match(r"^\s*([-*+]|\d+[.)])\s+", lines[j])
                                                            or lines[j].startswith((" ", "\t"))):
                j += 1
            out.append(_list(lines[i:j]))
            i = j
            continue
        if ln.startswith(">"):
            j = i
            while j < len(lines) and lines[j].startswith(">"):
                j += 1
            out.append("<blockquote>" + "<br>".join(_inline(x.lstrip("> ")) for x in lines[i:j]) + "</blockquote>")
            i = j
            continue
        if not ln.strip():
            i += 1
            continue
        j = i
        while j < len(lines) and lines[j].strip() and not re.match(r"^(#{1,4}\s|\s*\||```|\s*([-*+]|\d+[.)])\s|>|\s*<(/?details|/?summary|/?div|br)\b)",
                                                                  lines[j]):
            j += 1
        out.append("<p>" + "<br>".join(_inline(x) for x in lines[i:max(j, i + 1)]) + "</p>")
        i = max(j, i + 1)
    return (f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title>'
            f"<style>{CSS}</style></head><body><main>\n" + "\n".join(out) + "\n</main></body></html>\n")


def main(paths: list[str]) -> int:
    for p in map(Path, paths):
        md = p.read_text(encoding="utf-8")
        m = re.search(r"^#\s+(.*)$", md, re.M)
        dst = p.with_suffix(".html")
        dst.write_text(convert(md, m.group(1) if m else p.stem), encoding="utf-8")
        print(f"[완료] {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
