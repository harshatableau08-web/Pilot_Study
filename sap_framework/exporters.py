"""Export SAP Markdown to PDF and Microsoft Word (.docx) with color coding."""

from __future__ import annotations

import io
import re
from typing import List, Tuple

from .formatting import (
    COLOR_ASSUMED,
    COLOR_VERBATIM,
    MARKER_ASSUMED,
    MARKER_VERBATIM,
    TABLE_END,
    TABLE_START,
    sanitize_xml_text,
    strip_color_marker,
)


def _parse_markdown_blocks(markdown: str) -> List[Tuple[str, str, str]]:
    """
    Returns list of (kind, text, color_hex).
    kind: heading1, heading2, heading3, quote, para, hr, table_row, table_json, blank
    """
    import json

    blocks: List[Tuple[str, str, str]] = []
    in_verbatim_block = False

    parts = re.split(
        rf"({re.escape(TABLE_START)}.*?{re.escape(TABLE_END)})",
        markdown,
        flags=re.S,
    )

    def flush_text(chunk: str) -> None:
        nonlocal in_verbatim_block
        for raw in chunk.splitlines():
            line = raw.rstrip()
            if not line.strip():
                blocks.append(("blank", "", COLOR_ASSUMED))
                continue
            if line.strip() == "---":
                in_verbatim_block = False
                blocks.append(("hr", "", COLOR_ASSUMED))
                continue

            color, text = strip_color_marker(line)

            if text.startswith("# "):
                in_verbatim_block = False
                blocks.append(("heading1", text[2:].strip(), COLOR_ASSUMED))
            elif text.startswith("## "):
                in_verbatim_block = False
                blocks.append(("heading2", text[3:].strip(), COLOR_ASSUMED))
            elif text.startswith("### "):
                title = text[4:].strip().lower()
                in_verbatim_block = "verbatim" in title or "cross-reference" in title
                blocks.append(("heading3", text[4:].strip(), COLOR_ASSUMED))
            elif text.startswith("> "):
                qcolor = (
                    COLOR_ASSUMED
                    if line.startswith(MARKER_ASSUMED)
                    else COLOR_VERBATIM
                )
                if line.startswith(MARKER_VERBATIM):
                    qcolor = COLOR_VERBATIM
                blocks.append(("quote", text[2:].strip(), qcolor))
            elif text.startswith("|"):
                blocks.append(("table_row", text, COLOR_ASSUMED))
            else:
                clean = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
                clean = re.sub(r"\*(.+?)\*", r"\1", clean)
                clean = re.sub(r"`(.+?)`", r"\1", clean)
                if in_verbatim_block and not line.startswith(MARKER_ASSUMED):
                    if not line.startswith(MARKER_VERBATIM):
                        color = COLOR_VERBATIM
                blocks.append(("para", clean, color))

    for part in parts:
        if part.startswith(TABLE_START) and part.endswith(TABLE_END):
            raw = part[len(TABLE_START) : -len(TABLE_END)]
            try:
                blocks.append(("table_json", json.dumps(json.loads(raw)), COLOR_VERBATIM))
            except Exception:
                blocks.append(("para", part, COLOR_VERBATIM))
        else:
            flush_text(part)
    return blocks


def _hex_to_rgb(hex_color: str):
    from docx.shared import RGBColor

    h = hex_color.lstrip("#")
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def markdown_to_docx_bytes(markdown: str, title: str = "SAP Source Document") -> bytes:
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor
    from docx.oxml.ns import qn

    markdown = sanitize_xml_text(markdown)
    title = sanitize_xml_text(title)
    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(0.9)
    section.bottom_margin = Inches(0.9)
    section.left_margin = Inches(1.0)
    section.right_margin = Inches(1.0)

    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    style._element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")

    # Legend
    legend = doc.add_paragraph()
    r1 = legend.add_run("Black")
    r1.bold = True
    r1.font.color.rgb = _hex_to_rgb(COLOR_VERBATIM)
    legend.add_run(" = verbatim protocol text  |  ")
    r2 = legend.add_run("Blue")
    r2.bold = True
    r2.font.color.rgb = _hex_to_rgb(COLOR_ASSUMED)
    legend.add_run(" = system-generated / assumed content")

    for kind, text, color in _parse_markdown_blocks(markdown):
        if kind == "blank":
            continue
        if kind == "hr":
            p = doc.add_paragraph("─" * 40)
            p.runs[0].font.color.rgb = RGBColor(0x8A, 0x96, 0xA3)
            continue
        if kind == "heading1":
            h = doc.add_heading(sanitize_xml_text(text), level=0)
            for run in h.runs:
                run.font.color.rgb = RGBColor(0x0F, 0x27, 0x44)
            continue
        if kind == "heading2":
            h = doc.add_heading(sanitize_xml_text(text), level=1)
            for run in h.runs:
                run.font.color.rgb = RGBColor(0x1A, 0x5C, 0x5C)
            continue
        if kind == "heading3":
            h = doc.add_heading(sanitize_xml_text(text), level=2)
            for run in h.runs:
                run.font.color.rgb = RGBColor(0x2C, 0x3E, 0x50)
            continue
        if kind == "quote":
            p = doc.add_paragraph()
            run = p.add_run(sanitize_xml_text(text))
            run.italic = True
            run.font.color.rgb = _hex_to_rgb(color)
            p.paragraph_format.left_indent = Inches(0.25)
            continue
        if kind == "table_row":
            p = doc.add_paragraph(sanitize_xml_text(text))
            p.runs[0].font.name = "Consolas"
            p.runs[0].font.size = Pt(9)
            p.runs[0].font.color.rgb = _hex_to_rgb(COLOR_ASSUMED)
            continue
        if kind == "table_json":
            import json

            try:
                payload = json.loads(text)
            except Exception:
                continue
            caption = sanitize_xml_text(str(payload.get("caption") or ""))
            rows = payload.get("rows") or []
            if caption:
                cap = doc.add_paragraph()
                run = cap.add_run(caption)
                run.bold = True
                run.font.size = Pt(10)
            if rows:
                cols = max(len(r) for r in rows)
                table = doc.add_table(rows=len(rows), cols=cols)
                table.style = "Table Grid"
                for ri, row in enumerate(rows):
                    for ci in range(cols):
                        cell_text = sanitize_xml_text(
                            str(row[ci] if ci < len(row) else "")
                        )
                        cell = table.rows[ri].cells[ci]
                        cell.text = cell_text
                        for p in cell.paragraphs:
                            for run in p.runs:
                                run.font.size = Pt(9)
                                if ri == 0:
                                    run.bold = True
            doc.add_paragraph("")
            continue
        p = doc.add_paragraph()
        run = p.add_run(sanitize_xml_text(text))
        run.font.color.rgb = _hex_to_rgb(color)
        p.paragraph_format.space_after = Pt(6)

    core = doc.core_properties
    core.title = title
    core.subject = "Statistical Analysis Plan Source Document"

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def markdown_to_pdf_bytes(markdown: str, title: str = "Statistical Analysis Plan (SAP)", **kwargs) -> bytes:
    from .pdf_export import markdown_to_pdf_bytes as _professional_pdf

    return _professional_pdf(
        markdown,
        title=title,
        protocol_name=kwargs.get("protocol_name", ""),
        study_id=kwargs.get("study_id", ""),
        organization=kwargs.get("organization", "Clinical Development"),
        compound=kwargs.get("compound", ""),
        author=kwargs.get("author", "Study Statistician"),
        document_status=kwargs.get("document_status", "Draft"),
        section_titles=kwargs.get("section_titles"),
    )


def export_formats(
    markdown: str,
    *,
    want_pdf: bool,
    want_docx: bool,
    title: str = "Statistical Analysis Plan (SAP)",
    protocol_name: str = "",
    study_id: str = "",
    organization: str = "Clinical Development",
    compound: str = "",
    author: str = "Study Statistician",
    document_status: str = "Draft",
    section_titles: list | None = None,
) -> dict:
    """Build requested binary exports. Keys: pdf, docx (bytes)."""
    out = {}
    if want_pdf:
        out["pdf"] = markdown_to_pdf_bytes(
            markdown,
            title=title,
            protocol_name=protocol_name,
            study_id=study_id,
            organization=organization,
            compound=compound,
            author=author,
            document_status=document_status,
            section_titles=section_titles,
        )
    if want_docx:
        out["docx"] = markdown_to_docx_bytes(markdown, title=title)
    return out