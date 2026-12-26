"""Regression tests ensuring dashboard HTML blocks never render as Markdown code blocks,
and verifying the Night Owl teal/coral/navy theme tokens are configured consistently.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
APP_PATH = ROOT / "dashboard" / "app.py"
CONFIG_PATH = ROOT / ".streamlit" / "config.toml"

HTML_TAG_RE = re.compile(r"^\s*<(?:div|svg|style|p|span|section|header|main)\b", re.I)


def _assert_not_markdown_code_block(html: str, label: str) -> None:
    """CommonMark treats blank lines inside HTML or lines indented >=4 spaces as code blocks."""
    assert "```" not in html, f"{label}: contains Markdown code fence"
    lines = html.splitlines()
    assert lines, f"{label}: empty HTML block"
    for idx, line in enumerate(lines, start=1):
        assert line.strip() != "", f"{label}: blank line at line {idx} can break CommonMark HTML block"
        assert not line.startswith("    ") and not line.startswith("\t"), (
            f"{label}: line {idx} is indented by 4+ spaces/tab and would render as a code block: {line!r}"
        )
    assert not lines[0].startswith((" ", "\t")), f"{label}: first line has leading whitespace"


def test_svg_constants_have_no_indentation_or_blank_lines():
    src = APP_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src)
    found = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in {"OWL_SVG", "SUN_SVG", "MOON_SVG"}:
                    assert isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
                    found[target.id] = node.value.value
    assert set(found) == {"OWL_SVG", "SUN_SVG", "MOON_SVG"}
    for name, svg in found.items():
        _assert_not_markdown_code_block(svg, name)
        assert "\n" not in svg, f"{name}: should be a single line"


def test_all_rendered_html_blocks_cannot_render_as_code_blocks():
    at = AppTest.from_file(str(APP_PATH), default_timeout=60).run()
    assert not at.exception, f"Dashboard raised exception: {at.exception}"

    html_blocks = [
        (idx, m.value)
        for idx, m in enumerate(at.markdown)
        if HTML_TAG_RE.search(m.value) or "<svg" in m.value or "<div class=" in m.value
    ]
    assert len(html_blocks) >= 4, f"Expected >=4 HTML blocks (CSS, banner, 2 verdict cards), found {len(html_blocks)}"

    for idx, html in html_blocks:
        _assert_not_markdown_code_block(html, f"at.markdown[{idx}]")

    joined = "\n".join(h for _, h in html_blocks)
    assert 'class="night-banner"' in joined
    assert 'class="verdict-card day-card"' in joined
    assert 'class="verdict-card night-card"' in joined
    assert "<svg" in joined
    # Ensure no raw literal code block was emitted by Markdown
    assert not any("<div class=" in c.value or "<svg" in c.value for c in at.code), (
        "HTML or SVG appeared inside a rendered code block"
    )


def test_new_palette_tokens_present_in_config_and_app():
    cfg = CONFIG_PATH.read_text(encoding="utf-8")
    assert 'primaryColor = "#0F766E"' in cfg
    assert 'backgroundColor = "#FFFFFF"' in cfg
    assert 'secondaryBackgroundColor = "#F8FAFC"' in cfg
    assert 'textColor = "#0F172A"' in cfg

    src = APP_PATH.read_text(encoding="utf-8")
    for hex_code in ["#0F766E", "#EA580C", "#0F172A", "#FFFFFF", "#F8FAFC"]:
        assert hex_code in src, f"Missing colour token {hex_code} in dashboard/app.py"
    # Confirm none of the old indigo/amber palette tokens remain
    for old_hex in ["#4338CA", "#D97706", "#1E1B4B", "#312E81", "#FFFBEB", "#EEF2FF"]:
        assert old_hex not in src, f"Old palette token {old_hex} still present in dashboard/app.py"


def test_owl_favicon_and_header_clearance():
    icon_path = ROOT / "dashboard" / "owl_icon.png"
    assert icon_path.exists(), "Missing dashboard/owl_icon.png favicon"
    assert icon_path.stat().st_size > 0
    src = APP_PATH.read_text(encoding="utf-8")
    assert "page_icon=" in src, "st.set_page_config must set page_icon"
    m = re.search(r"padding-top:([0-9.]+)rem", src)
    assert m is not None and float(m.group(1)) >= 4.0, (
        f".block-container padding-top must be >=4.0rem to clear Streamlit header toolbar, got {m.group(0) if m else None}"
    )
