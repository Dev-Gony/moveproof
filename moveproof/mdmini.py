"""Tiny Markdown -> HTML renderer for the dispute letter (no dependencies).

Supports the subset the letter generator emits: headings, bold/italic/code,
flat and nested bullet lists, pipe tables, horizontal rules, blockquotes.
"""
from __future__ import annotations

import html
import re

_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)")
_CODE = re.compile(r"`([^`]+)`")


def _inline(text: str) -> str:
    s = html.escape(text)
    s = _CODE.sub(r"<code>\1</code>", s)
    s = _BOLD.sub(r"<strong>\1</strong>", s)
    s = _ITALIC.sub(r"<em>\1</em>", s)
    return s


def md_to_html(md: str) -> str:
    lines = md.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    i = 0
    n = len(lines)
    list_level = 0

    def close_lists(to_level: int = 0):
        nonlocal list_level
        while list_level > to_level:
            out.append("</ul>")
            list_level -= 1

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if stripped.startswith("|"):
            close_lists()
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                raw = lines[i].strip().strip("|").split("|")
                rows.append([c.strip() for c in raw])
                i += 1
            if rows:
                out.append('<div class="table-wrap"><table>')
                header = rows[0]
                body = rows[1:]
                # skip separator row like --- | ---:
                body = [r for r in body if not all(set(c) <= set("-: ") and c for c in r)]
                out.append("<thead><tr>" + "".join(f"<th>{_inline(c)}</th>" for c in header) + "</tr></thead><tbody>")
                for r in body:
                    out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>")
                out.append("</tbody></table></div>")
            continue

        if not stripped:
            close_lists()
            i += 1
            continue

        if stripped.startswith("### "):
            close_lists()
            out.append(f"<h3>{_inline(stripped[4:])}</h3>")
        elif stripped.startswith("## "):
            close_lists()
            out.append(f"<h2>{_inline(stripped[3:])}</h2>")
        elif stripped.startswith("# "):
            close_lists()
            out.append(f"<h1>{_inline(stripped[2:])}</h1>")
        elif stripped in ("---", "***", "___"):
            close_lists()
            out.append("<hr>")
        elif line.startswith("  - "):
            if list_level < 2:
                out.append('<ul class="sub">')
                list_level += 1
            out.append(f"<li>{_inline(stripped[2:])}</li>")
        elif stripped.startswith("- "):
            close_lists(1)
            if list_level < 1:
                out.append("<ul>")
                list_level = 1
            out.append(f"<li>{_inline(stripped[2:])}</li>")
        elif re.match(r"^\d+\.\s", stripped):
            close_lists()
            # Collect consecutive numbered items into one <ol>
            items = []
            while i < n and re.match(r"^\d+\.\s", lines[i].strip()):
                items.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            out.append("<ol>" + "".join(f"<li>{_inline(it)}</li>" for it in items) + "</ol>")
            continue
        elif stripped.startswith(">"):
            close_lists()
            out.append(f"<blockquote>{_inline(stripped.lstrip('> ').strip())}</blockquote>")
        else:
            close_lists()
            breaks = line.endswith("  ")
            out.append(f"<p>{_inline(stripped)}{'<br>' if breaks else ''}</p>")
        i += 1

    close_lists()
    return "\n".join(out)
