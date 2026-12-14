"""G1·G2 미리보기 묶음(2026-12-13, D1) — 외부 자원 요청 제거·잔존 시 실패·상세 링크 삽입."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_preview_pack as bp  # noqa: E402


@pytest.fixture()
def doc() -> str:
    return ('<html><head><link rel="preconnect" href="https://fonts.googleapis.com">'
            '<link rel="stylesheet" media="print" onload="x" href="https://fonts.googleapis.com/css2?f=a">'
            "<style>@import url('https://fonts.googleapis.com/css2?family=Noto');body{}</style>"
            '<script src="https://cdn.jsdelivr.net/npm/x.js"></script></head>'
            '<body class="b"><svg xmlns="http://www.w3.org/2000/svg"></svg>'
            '<a href="https://example.org/article">기사</a></body></html>')


def test_external_resources_removed_links_kept(doc):
    out = bp.make_self_contained(doc)
    assert "googleapis" not in out and "jsdelivr" not in out
    assert 'href="https://example.org/article"' in out and "w3.org/2000/svg" in out


def test_leftover_external_image_fails():
    with pytest.raises(ValueError):
        bp.make_self_contained('<body><img src="https://x.org/a.png"></body>')
    with pytest.raises(ValueError):
        bp.make_self_contained('<style>.a{background:url("//x.org/b.png")}</style>')


def test_banner_inserted_after_body(doc):
    out = bp.add_banner(bp.make_self_contained(doc), "상세", 'https://drive.google.com/file/d/X/view?"a')
    assert out.index('<body class="b">') < out.index("drive.google.com")
    assert '&quot;a' in out                     # 주소의 따옴표는 이스케이프


def test_fragment_is_wrapped_and_gets_banner():
    """G2 템플릿처럼 <body> 없는 조각도 문서로 감싼 뒤 링크를 넣는다(문자 집합 표기 포함)."""
    frag = "<title>t</title>\n<style>a{}</style>\n<div>본문</div>"
    out = bp.add_banner(bp.ensure_document(frag), "상세", "https://drive.google.com/file/d/X/view")
    assert out.startswith("<!DOCTYPE html>") and '<meta charset="utf-8">' in out
    assert out.index("<style>") < out.index("</head>") < out.index("drive.google.com") < out.index("본문")
    assert bp.ensure_document(out) == out


@pytest.mark.parametrize("bad", [
    '<img src="a.png">',                                   # 상대 경로도 요청
    '<img srcset="data:image/png;base64,AA 1x, b.png 2x">',
    '<video poster="p.jpg"></video>',
    "<style>@import 'x.css';</style>",                     # 따옴표 @import
    "<style>.a{background:url(rel.png)}</style>",
    '<link rel="icon" href="/favicon.ico">',
])
def test_relative_and_hidden_resources_fail(bad):
    """외부 주소만이 아니라 상대 자원·srcset·poster·따옴표 @import도 요청이므로 실패(4차 검토 11번)."""
    with pytest.raises(ValueError):
        bp.make_self_contained(f"<html><head></head><body>{bad}</body></html>")


def test_inline_data_resources_pass_and_csp_added():
    ok = ('<html><head></head><body><img src="data:image/png;base64,AA"><use href="#g"/>'
          "<style>.a{background:url(data:image/png;base64,AA)}</style></body></html>")
    out = bp.add_csp(bp.make_self_contained(ok))
    assert out.index("<head>") < out.index("Content-Security-Policy") < out.index("</head>")
    assert "default-src 'none'" in out and bp.add_csp(out) == out


@pytest.mark.parametrize("url", ["javascript:alert(1)", "http://drive.google.com/x", "data:text/html,x",
                                 "../up.html", "a b.html"])
def test_link_url_must_be_https_or_sibling_html(url):
    with pytest.raises(ValueError):
        bp.check_url(url)
    assert bp.check_url("https://drive.google.com/file/d/X/view") and bp.check_url("g1_preview_2026_12_13.html")


def test_details_page_escapes_date_and_scores(monkeypatch, tmp_path):
    import json
    d = tmp_path / "reports" / "data_quality"
    d.mkdir(parents=True)
    (d / "dq_report_2026-12-13.json").write_text(json.dumps({"connectors": [
        {"connector": "x", "status": "PASS", "dq_score": "<b>1</b>", "dimensions": {"timeliness": 0.98765}}]}),
        encoding="utf-8")
    monkeypatch.setattr(bp, "ROOT", tmp_path)
    page = bp.details_page("<i>d</i>", {"G1": "g1.html"}, {})
    assert "<i>d</i>" not in page and "&lt;b&gt;1&lt;/b&gt;" in page and "0.9877" in page


def test_round5_csp_refresh_srcset_date_host():
    """5차 검토 12·13번 — 본문 글자로 CSP 생략 금지, 자동 이동 거부, data: 단일 srcset 허용, 없는 날짜·호스트 없는 주소 거부."""
    body = "<html><head></head><body><p>Content-Security-Policy 설명</p></body></html>"
    assert "<meta http-equiv=\"Content-Security-Policy\"" in bp.add_csp(body)
    with pytest.raises(ValueError):
        bp.make_self_contained('<html><head><meta http-equiv="refresh" content="0;url=x"></head></html>')
    bp.make_self_contained('<body><img srcset="data:image/png;base64,AA 1x"></body>')
    with pytest.raises(ValueError):
        bp.check_url("https:///nohost")
    with pytest.raises(ValueError):
        bp.build("2026-02-30", Path("unused"), {})


def test_round5_syntax_aware_scan():
    """5차 검토 12번 보완 — 구문 분석 기반: 주석·본문 속 CSP는 정책 아님, 문자 참조·CSS 이스케이프 우회 차단."""
    for doc in ('<html><head><!-- <meta http-equiv="Content-Security-Policy" content="x"> --></head><body></body></html>',
                '<html><head></head><body><meta http-equiv="Content-Security-Policy" content="img-src *"></body></html>'):
        out = bp.add_csp(doc)
        assert out.index("<head>") < out.index(bp.CSP) < out.index("</head>") and bp.add_csp(out) == out
    for bad in ('<img src="&#x68;ttps://x.org/a.png">',                 # 문자 참조로 감춘 외부 주소
                "<style>@im\\port 'x.css';</style>",                     # CSS 이스케이프
                '<div style="background:u\\72l(x.png)"></div>',           # style 속성 + 이스케이프
                '<body><meta http-equiv="Refresh" content="0;url=https://x.org"></body>',
                '<img srcset="data:image/png;base64,AA 1x,b.png 2x">'):  # 쉼표 뒤 공백 없는 두 번째 후보
        with pytest.raises(ValueError):
            bp.make_self_contained(f"<html><head></head><body>{bad}</body></html>")
    ok = '<img srcset="data:image/svg+xml,%3Csvg%3E,a 1x">'             # data: URL 안 쉼표는 후보 구분 아님
    bp.make_self_contained(f"<html><head></head><body>{ok}</body></html>")
    bp.make_self_contained('<body><p>url(rel.png) 본문 글자는 요청 아님</p><a href="https://x.org">링크</a></body>')


def test_round6_head_duplicate_attr_svg_url():
    """6차 검토 — 본문 속 '<head>' 글자 위치에 넣지 않음, 중복 속성은 첫 값, SVG 표시 속성 url() 검사."""
    with pytest.raises(ValueError):
        bp.add_csp('<body><textarea><head></textarea></body>')
    for bad in ('<meta http-equiv="refresh" http-equiv="x" content="0">',
                '<img src="https://x.org/a.png" src="data:,">',
                '<svg><rect filter="url(https://x.org/f.svg#a)"/></svg>',
                '<svg><a><rect filter="u\\72 l(f.svg#a)"/></a></svg>'):
        with pytest.raises(ValueError):
            bp.make_self_contained(f"<html><head></head><body>{bad}</body></html>")
    bp.make_self_contained('<svg><rect filter="url(#blur)"/></svg>')
