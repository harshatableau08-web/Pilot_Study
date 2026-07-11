"""Color conventions for SAP output rendering."""

from __future__ import annotations

import re
from typing import List

# Verbatim protocol copy
COLOR_VERBATIM = "#000000"
# System-generated / assumed / inferred content
COLOR_ASSUMED = "#0052CC"

MARKER_VERBATIM = "[[color:verbatim]]"
MARKER_ASSUMED = "[[color:assumed]]"
TABLE_START = "[[SAP_TABLE]]"
TABLE_END = "[[/SAP_TABLE]]"

# XML 1.0 disallows most C0 controls; keep tab/LF/CR only.
_XML_ILLEGAL = re.compile(
    r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F\uFFFE\uFFFF]"
)


def sanitize_xml_text(text: str) -> str:
    """
    Remove NULL bytes and control characters that break python-docx / XML.
    Preserves normal spaces, tabs, and newlines.
    """
    if not text:
        return ""
    if not isinstance(text, str):
        text = str(text)
    # Drop NULs and other illegal controls; normalize exotic spaces lightly
    text = text.replace("\x00", "")
    text = _XML_ILLEGAL.sub("", text)
    # Replace non-breaking / odd unicode spaces with regular space (keep newlines)
    text = text.replace("\u00a0", " ").replace("\u2028", "\n").replace("\u2029", "\n")
    return text


def mark_verbatim(text: str) -> str:
    return f"{MARKER_VERBATIM}{sanitize_xml_text(text)}"


def mark_assumed(text: str) -> str:
    return f"{MARKER_ASSUMED}{sanitize_xml_text(text)}"


def emit_colored_protocol_body(body: str) -> List[str]:
    """
    Emit protocol body lines with color markers, preserving [[SAP_TABLE]]…
    [[/SAP_TABLE]] blocks as single unmarked units so PDF/DOCX exporters
    can detect and render them as real tables.
    """
    if not body:
        return []
    lines_out: List[str] = []
    i = 0
    text = body
    while i < len(text):
        start = text.find(TABLE_START, i)
        if start < 0:
            chunk = text[i:]
            for para in chunk.split("\n"):
                if para.startswith("[[CROSS_REF]]"):
                    lines_out.append(mark_assumed(para[len("[[CROSS_REF]]") :].strip()))
                elif para.startswith("[Protocol Section ") or para.startswith("Source: Protocol Section "):
                    lines_out.append(mark_assumed(para))
                else:
                    lines_out.append(mark_verbatim(para))
            break
        # Text before table
        if start > i:
            for para in text[i:start].split("\n"):
                if para.startswith("[[CROSS_REF]]"):
                    lines_out.append(mark_assumed(para[len("[[CROSS_REF]]") :].strip()))
                elif para.startswith("[Protocol Section ") or para.startswith(
                    "Source: Protocol Section "
                ):
                    lines_out.append(mark_assumed(para))
                else:
                    lines_out.append(mark_verbatim(para))
        end = text.find(TABLE_END, start)
        if end < 0:
            # Malformed — emit remainder verbatim
            for para in text[start:].split("\n"):
                lines_out.append(mark_verbatim(para))
            break
        end += len(TABLE_END)
        # Keep table marker block intact (no per-line color prefix)
        lines_out.append(text[start:end].strip())
        i = end
        # Skip a single following newline so we don't create an extra blank
        if i < len(text) and text[i] == "\n":
            i += 1
    return lines_out


def strip_color_marker(line: str) -> tuple[str, str]:
    """
    Return (color_hex, clean_text).
    Default for unmarked body text is assumed (blue).
    """
    if line.startswith(MARKER_VERBATIM):
        return COLOR_VERBATIM, sanitize_xml_text(line[len(MARKER_VERBATIM) :])
    if line.startswith(MARKER_ASSUMED):
        return COLOR_ASSUMED, sanitize_xml_text(line[len(MARKER_ASSUMED) :])
    return COLOR_ASSUMED, sanitize_xml_text(line)


def to_html_preview(markdown: str) -> str:
    """Convert tagged markdown into HTML with black/blue coloring for Streamlit."""
    import html
    import re

    out: list[str] = []
    for raw in markdown.splitlines():
        line = raw.rstrip()
        if not line.strip():
            out.append("<br/>")
            continue
        if line.strip() == "---":
            out.append('<hr style="border:none;border-top:1px solid #D0D8E0;margin:1rem 0;"/>')
            continue

        color, text = strip_color_marker(line)
        # Headings without color markers stay dark ink
        if text.startswith("# "):
            out.append(
                f'<h1 style="color:#0F2744;font-family:Georgia,serif;">{html.escape(text[2:])}</h1>'
            )
            continue
        if text.startswith("## "):
            out.append(
                f'<h2 style="color:#1A5C5C;font-family:Georgia,serif;">{html.escape(text[3:])}</h2>'
            )
            continue
        if text.startswith("### "):
            out.append(
                f'<h3 style="color:#2C3E50;">{html.escape(text[4:])}</h3>'
            )
            continue
        if text.startswith("> "):
            # Quotes are verbatim protocol lines → force black unless marked assumed
            qcolor = color if line.startswith(MARKER_ASSUMED) else COLOR_VERBATIM
            if line.startswith(MARKER_VERBATIM) or not line.startswith("[[color:"):
                qcolor = COLOR_VERBATIM if not line.startswith(MARKER_ASSUMED) else COLOR_ASSUMED
            # Re-parse: quote lines may be marked
            if line.startswith(MARKER_VERBATIM) or line.startswith(MARKER_ASSUMED):
                qcolor, text = strip_color_marker(line)
            body = text[2:] if text.startswith("> ") else text
            out.append(
                f'<blockquote style="color:{qcolor};border-left:3px solid #C5CED6;'
                f'padding-left:0.75rem;margin:0.4rem 0;font-style:italic;">'
                f"{html.escape(body)}</blockquote>"
            )
            continue
        if text.startswith("|"):
            out.append(
                f'<div style="color:{COLOR_ASSUMED};font-family:monospace;font-size:0.9rem;">'
                f"{html.escape(text)}</div>"
            )
            continue

        # Bold markers
        esc = html.escape(text)
        esc = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc)
        esc = re.sub(r"\*(.+?)\*", r"<em>\1</em>", esc)
        out.append(f'<p style="color:{color};margin:0.35rem 0;line-height:1.45;">{esc}</p>')

    legend = (
        f'<div style="margin:0 0 1rem 0;padding:0.65rem 0.8rem;background:#F5F7FA;'
        f'border:1px solid #D0D8E0;border-radius:8px;font-size:0.9rem;">'
        f'<span style="color:{COLOR_VERBATIM};font-weight:600;">Black</span> = verbatim protocol text &nbsp;|&nbsp; '
        f'<span style="color:{COLOR_ASSUMED};font-weight:600;">Blue</span> = system-generated / assumed content'
        f"</div>"
    )
    return legend + "\n".join(out)
