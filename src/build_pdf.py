"""Generates reports/zippto_report.pdf from the markdown reports.

Layout:
  - Page 1 (A4 portrait, >=10.5pt): CFO Memo (M6), strictly one page.
  - Subsequent pages (A4 landscape, clean wrapping): M1 Data Quality,
    M2 Unit Economics, M3 12 Questions & SQL, M4 Experiment Report,
    Bonus Report (B1 + B2), M7 AI Judgment Log.

Uses headless Microsoft Edge or Google Chrome (zero extra Python PDF deps).
Run:
    python src/build_pdf.py
"""

from __future__ import annotations

import html
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR = ROOT / "reports"
OUT_PDF = REPORTS_DIR / "zippto_report.pdf"

BROWSER_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]


def find_browser() -> str:
    for p in BROWSER_CANDIDATES:
        if Path(p).exists():
            return p
    raise FileNotFoundError("Neither Microsoft Edge nor Google Chrome was found for PDF printing.")


def format_inline(text: str) -> str:
    # Escape HTML first, then apply inline markdown rules safely.
    s = html.escape(text)
    # Inline code (preserve literal characters inside code spans)
    code_tokens: list[str] = []

    def _code_repl(m: re.Match) -> str:
        idx = len(code_tokens)
        code_tokens.append(f"<code>{m.group(1)}</code>")
        return f"\x00CODE{idx}\x00"

    s = re.sub(r"`([^`]+)`", _code_repl, s)
    # Bold + italic, bold, italic
    s = re.sub(r"\*\*\*([^*]+)\*\*\*", r"<strong><em>\1</em></strong>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", s)
    # Clickable https links
    s = re.sub(r"(https://[^\s<|),]+)", r'<a href="\1" style="color:#1f4e78;text-decoration:underline;">\1</a>', s)
    # Restore code tokens
    for i, tok in enumerate(code_tokens):
        s = s.replace(f"\x00CODE{i}\x00", tok)
    return s


def md_to_html(md_text: str) -> str:
    lines = md_text.splitlines()
    out: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Horizontal rule
        if re.match(r"^-{3,}$", stripped):
            out.append("<hr/>")
            i += 1
            continue

        # Fenced code block
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            buf = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                buf.append(html.escape(lines[i]))
                i += 1
            i += 1
            out.append(f'<pre class="codeblock"><code>' + "\n".join(buf) + "</code></pre>")
            continue

        # Headings
        hm = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if hm:
            lvl = len(hm.group(1))
            out.append(f"<h{lvl}>{format_inline(hm.group(2))}</h{lvl}>")
            i += 1
            continue

        # Blockquote / GitHub alert
        if stripped.startswith(">"):
            q_lines = []
            while i < n and lines[i].strip().startswith(">"):
                q_lines.append(re.sub(r"^>\s?", "", lines[i].strip()))
                i += 1
            cls = "callout"
            body_lines = []
            for ql in q_lines:
                am = re.match(r"^\[!(NOTE|IMPORTANT|WARNING|TIP|CAUTION)\]$", ql.strip(), re.I)
                if am:
                    kind = am.group(1).lower()
                    cls = f"callout callout-{kind}"
                    body_lines.append(f'<div class="callout-title">{am.group(1).upper()}</div>')
                elif ql.strip():
                    body_lines.append(f"<p>{format_inline(ql)}</p>")
            out.append(f'<div class="{cls}">' + "".join(body_lines) + "</div>")
            continue

        # GFM Table
        if stripped.startswith("|") and i + 1 < n and re.match(r"^\|[\s:\-|]+\|$", lines[i + 1].strip()):
            def split_row(r: str) -> list[str]:
                r = r.strip()
                if r.startswith("|"):
                    r = r[1:]
                if r.endswith("|"):
                    r = r[:-1]
                # Split on unescaped pipe
                return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", r)]

            headers = split_row(line)
            i += 2
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(split_row(lines[i]))
                i += 1

            # Compact class for very wide tables (>11 columns) so zero clipping
            ncols = len(headers)
            tbl_cls = "data-table tbl-wide" if ncols >= 12 else ("data-table tbl-med" if ncols >= 8 else "data-table")
            thead = "<thead><tr>" + "".join(f"<th>{format_inline(h)}</th>" for h in headers) + "</tr></thead>"
            tbody_rows = []
            for row in rows:
                cells = []
                for j, cell in enumerate(row):
                    hname = headers[j].lower() if j < len(headers) else ""
                    td_cls = ' class="sql-cell"' if "query" in hname or "formula" in hname else ""
                    cells.append(f"<td{td_cls}>{format_inline(cell)}</td>")
                tbody_rows.append("<tr>" + "".join(cells) + "</tr>")
            out.append(f'<div class="tbl-wrap"><table class="{tbl_cls}">{thead}<tbody>' + "".join(tbody_rows) + "</tbody></table></div>")
            continue

        # Ordered list (allow single blank line between loose list items)
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n:
                st = lines[i].strip()
                if re.match(r"^\d+\.\s+", st):
                    items.append(format_inline(re.sub(r"^\d+\.\s+", "", st)))
                    i += 1
                elif not st and i + 1 < n and re.match(r"^\d+\.\s+", lines[i + 1].strip()):
                    i += 1
                else:
                    break
            out.append("<ol>" + "".join(f"<li>{it}</li>" for it in items) + "</ol>")
            continue

        # Unordered list
        if re.match(r"^[-*]\s+", stripped):
            items = []
            while i < n:
                st = lines[i].strip()
                if re.match(r"^[-*]\s+", st):
                    items.append(format_inline(re.sub(r"^[-*]\s+", "", st)))
                    i += 1
                elif st.startswith("  ") and items and lines[i].startswith("  "):
                    items[-1] += " " + format_inline(st)
                    i += 1
                else:
                    break
            out.append("<ul>" + "".join(f"<li>{it}</li>" for it in items) + "</ul>")
            continue

        # Paragraph
        p_lines = [stripped]
        i += 1
        while i < n:
            nxt = lines[i].strip()
            if not nxt or nxt.startswith(("#", "|", ">", "```")) or re.match(r"^(\d+\.\s+|[-*]\s+|-{3,}$)", nxt):
                break
            p_lines.append(nxt)
            i += 1
        out.append("<p>" + format_inline(" ".join(p_lines)) + "</p>")

    return "\n".join(out)


CSS = """
@page memo_page {
    size: A4 portrait;
    margin: 18mm 18mm 16mm 18mm;
    @bottom-right {
        content: "Zippto Night Owl — CFO Memo  |  Page " counter(page);
        font-size: 8pt;
        color: #64748b;
    }
}

@page appendix_page {
    size: A4 landscape;
    margin: 12mm 11mm 13mm 11mm;
    @bottom-right {
        content: "Zippto Night Owl — Technical Appendix  |  Page " counter(page);
        font-size: 7.5pt;
        color: #64748b;
    }
}

* { box-sizing: border-box; }
body {
    margin: 0;
    font-family: "Segoe UI", Arial, Helvetica, sans-serif;
    color: #1e293b;
}

/* PAGE 1: CFO Memo strictly >= 10.5pt */
section.memo {
    page: memo_page;
    font-size: 10.8pt;
    line-height: 1.48;
}
section.memo h1 {
    font-size: 19pt;
    color: #1f4e78;
    border-bottom: 2.5px solid #1f4e78;
    padding-bottom: 5px;
    margin: 0 0 8px 0;
}
section.memo h2 {
    font-size: 12.5pt;
    color: #1f4e78;
    margin: 14px 0 6px 0;
    border-bottom: 1px solid #cbd5e1;
    padding-bottom: 2px;
}
section.memo p {
    margin: 5px 0 8px 0;
}
section.memo ol, section.memo ul {
    margin: 4px 0 8px 0;
    padding-left: 20px;
}
section.memo li {
    margin-bottom: 6px;
}

/* APPENDIX PAGES (A4 Landscape for zero table/SQL cutoff) */
section.appendix {
    page: appendix_page;
    break-before: page;
    font-size: 8.6pt;
    line-height: 1.35;
}
section.appendix h1 {
    font-size: 14pt;
    color: #1f4e78;
    border-bottom: 2px solid #1f4e78;
    padding-bottom: 4px;
    margin: 0 0 8px 0;
}
section.appendix h2 {
    font-size: 10.6pt;
    color: #1f4e78;
    margin: 11px 0 5px 0;
    break-after: avoid;
}
section.appendix h3 {
    font-size: 9.2pt;
    color: #334155;
    margin: 8px 0 4px 0;
    break-after: avoid;
}
section.appendix p, section.appendix li {
    margin: 3px 0;
}
section.appendix ul, section.appendix ol {
    margin: 3px 0 6px 0;
    padding-left: 18px;
}

hr {
    border: none;
    border-top: 1px solid #cbd5e1;
    margin: 8px 0;
}

.callout {
    background: #f1f5f9;
    border-left: 3px solid #1f4e78;
    padding: 6px 10px;
    margin: 6px 0;
    font-size: 8.1pt;
    break-inside: avoid;
}
.callout-warning { background: #fffbeb; border-left-color: #d97706; }
.callout-important { background: #eff6ff; border-left-color: #1d4ed8; }
.callout-title { font-weight: 700; margin-bottom: 2px; font-size: 7.5pt; letter-spacing: 0.4px; }

.tbl-wrap {
    width: 100%;
    margin: 5px 0 9px 0;
}
table.data-table {
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
    font-size: 7.2pt;
    line-height: 1.25;
}
table.tbl-med { font-size: 6.4pt; }
table.tbl-wide { font-size: 5.5pt; }

table.data-table thead { display: table-header-group; }
table.data-table tr { break-inside: avoid; }
table.data-table th {
    background: #1f4e78;
    color: #ffffff;
    font-weight: 600;
    text-align: left;
    padding: 3px 3.5px;
    border: 0.5px solid #1f4e78;
    word-break: break-word;
    overflow-wrap: anywhere;
}
table.data-table td {
    padding: 2.4px 3.5px;
    border: 0.5px solid #cbd5e1;
    vertical-align: top;
    word-break: break-word;
    overflow-wrap: anywhere;
}
table.data-table tbody tr:nth-child(even) { background: #f8fafc; }

td.sql-cell {
    width: 40%;
    font-family: Consolas, "Courier New", monospace;
    font-size: 6.1pt;
    white-space: pre-wrap;
    word-break: break-word;
    overflow-wrap: anywhere;
}
code {
    font-family: Consolas, "Courier New", monospace;
    font-size: 0.92em;
    background: #f1f5f9;
    padding: 0 2px;
    border-radius: 2px;
    word-break: break-word;
    overflow-wrap: anywhere;
}
pre.codeblock {
    background: #f8fafc;
    border: 0.5px solid #cbd5e1;
    padding: 6px;
    white-space: pre-wrap;
    word-break: break-word;
    font-size: 7pt;
}
"""


def build_pdf() -> None:
    memo_html = md_to_html((REPORTS_DIR / "cfo_memo.md").read_text(encoding="utf-8"))

    appendix_files = [
        ("M1 — Data Quality Log", "data_quality_log.md"),
        ("M2 — Unit Economics", "unit_economics.md"),
        ("M3 — The 12 Business Questions & SQL", "questions_answers.md"),
        ("M4 — Experiment Report", "experiment_report.md"),
        ("Bonus — Day Ordering & 4-Week Night Forecast", "bonus_report.md"),
        ("Bonus 3 — Should Night Delivery Close Earlier?", "early_close_report.md"),
        ("M7 — AI Judgment Log", "ai_log.md"),
    ]
    sections_html = [f'<section class="memo">\n{memo_html}\n</section>']
    for _, fname in appendix_files:
        body = md_to_html((REPORTS_DIR / fname).read_text(encoding="utf-8"))
        sections_html.append(f'<section class="appendix">\n{body}\n</section>')

    full_html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>Zippto Night Owl — Final Report</title>
<style>{CSS}</style>
</head>
<body>
{"".join(sections_html)}
</body>
</html>
"""
    browser = find_browser()
    with tempfile.TemporaryDirectory() as td:
        html_path = Path(td) / "report.html"
        html_path.write_text(full_html, encoding="utf-8")
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            f"--print-to-pdf={OUT_PDF}",
            "--no-pdf-header-footer",
            html_path.as_uri(),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if res.returncode != 0 or not OUT_PDF.exists():
            # Fallback to legacy --headless
            cmd[1] = "--headless"
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if res.returncode != 0 or not OUT_PDF.exists():
            raise RuntimeError(f"PDF generation failed: {res.stderr}\n{res.stdout}")
    print(f"Wrote {OUT_PDF} ({OUT_PDF.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    build_pdf()
