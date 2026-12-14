"""운영 문서 HTML 변환 인라인 규칙 — 링크 속성 이스케이프·중첩 자리표시자·원문 NUL(12-13 4차 검토 15번)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ops_doc_html as odh  # noqa: E402


def test_nested_code_in_link_label_is_restored():
    out = odh._inline("[`a`](https://x.org/p)")
    assert out == '<a href="https://x.org/p" target="_blank" rel="noopener noreferrer"><code>a</code></a>'


def test_literal_nul_token_cannot_inject_placeholder():
    out = odh._inline("`<b>` \x000\x00 x")
    assert "\x00" not in out and out.count("<code>") == 1 and "&lt;b&gt;" in out
