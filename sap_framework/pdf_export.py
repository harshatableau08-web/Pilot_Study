"""Professional PDF export matching Novartis-style SAP template layout."""

from __future__ import annotations

import json
import re
from datetime import datetime
from io import BytesIO
from typing import Any, Dict, List, Optional, Sequence, Tuple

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
from .sap_outline import assign_section_numbers, toc_entries

# Template-aligned palette (black text, subtle gray rules — Arial → Helvetica)
_BLACK = "#000000"
_GRAY = "#333333"
_RULE = "#666666"
_LIGHT = "#F2F2F2"
_HEADER_GRAY = "#E6E6E6"
_BLUE = COLOR_ASSUMED  # assumed / system text


def embed_table_marker(rows: Sequence[Sequence[Any]], caption: str = "") -> str:
    clean_rows = []
    for row in rows:
        clean_rows.append([sanitize_xml_text(str(c or "").strip()) for c in row])
    payload = {"caption": sanitize_xml_text(caption or ""), "rows": clean_rows}
    return f"{TABLE_START}{json.dumps(payload, ensure_ascii=True)}{TABLE_END}"


def extract_tables_from_pdf(path: str) -> Dict[int, List[Dict[str, Any]]]:
    import fitz

    doc = fitz.open(path)
    by_page: Dict[int, List[Dict[str, Any]]] = {}
    for i, page in enumerate(doc):
        try:
            found = page.find_tables()
        except Exception:
            continue
        tables = []
        for t in found.tables:
            data = t.extract() or []
            rows = []
            for row in data:
                cells = [("" if c is None else str(c)).strip() for c in row]
                if any(cells):
                    rows.append(cells)
            if len(rows) < 2:
                continue
            width = max(len(r) for r in rows)
            rows = [r + [""] * (width - len(r)) for r in rows]
            caption = ""
            for line in page.get_text("text").splitlines():
                ls = line.strip()
                if re.search(r"Schedule of Events|Table\s+[A-Z0-9.\-]+", ls, re.I):
                    caption = ls
                    break
            tables.append({"caption": caption, "rows": rows, "page": i + 1})
        if tables:
            by_page[i + 1] = tables
    return by_page


def detect_lab_two_column_table(text: str) -> Optional[Dict[str, Any]]:
    """
    Reconstruct Table LZZT.1 (hematology | chemistry) from flattened PDF text.
    PDF text for this table is already left/right interleaved row-by-row.
    Returns dict with caption, rows, and match span (start, end) for substitution.
    """
    if "Hematology:" not in text or "Clinical Chemistry" not in text:
        return None
    m = re.search(
        r"(Table\s+LZZT\.1\.?\s*\n)?Laboratory Tests Performed at Admission.*?"
        r"(Hematology:.*?Other Tests \(Visit 1 only\):.*?)(?=\nLaboratory values|\nHematology, and clinical|\Z)",
        text,
        re.S | re.I,
    )
    if not m:
        m = re.search(
            r"(Hematology:.*?Other Tests \(Visit 1 only\):.*?)(?=\nLaboratory values|\nHematology, and clinical|\Z)",
            text,
            re.S | re.I,
        )
    if not m:
        return None
    block = m.group(0)
    cells: List[str] = []
    for ln in block.splitlines():
        ls = ln.strip()
        if not ls:
            continue
        if re.match(r"Table\s+LZZT\.1", ls, re.I):
            continue
        if re.match(r"Laboratory Tests Performed", ls, re.I):
            continue
        cells.append(ls)

    # Interleaved L/R extraction → pair into two columns
    rows = [["Hematology / Category", "Clinical Chemistry / Other"]]
    i = 0
    while i < len(cells):
        left = cells[i]
        # Trailing single-column block (Other Tests)
        if left.startswith("Other Tests"):
            rows.append([left, ""])
            i += 1
            while i < len(cells):
                rows.append([cells[i], ""])
                i += 1
            break
        right = cells[i + 1] if i + 1 < len(cells) else ""
        # Section headers that belong in the left column should not be paired
        # as the right cell of the previous analyte
        if right.startswith("Urinalysis:") or right.startswith("Other Tests"):
            rows.append([left, ""])
            i += 1
            continue
        rows.append([left, right])
        i += 2

    return {
        "caption": "Table LZZT.1. Laboratory Tests Performed at Admission (Visit 1)",
        "rows": rows,
        "span": (m.start(), m.end()),
    }


def _parse_blocks_with_tables(markdown: str) -> List[Tuple[str, Any, str]]:
    blocks: List[Tuple[str, Any, str]] = []
    in_verbatim = False
    md = sanitize_xml_text(markdown)
    parts = re.split(
        rf"({re.escape(TABLE_START)}.*?{re.escape(TABLE_END)})", md, flags=re.S
    )

    def flush_text(chunk: str) -> None:
        nonlocal in_verbatim
        for raw in chunk.splitlines():
            line = raw.rstrip()
            if not line.strip():
                blocks.append(("blank", "", COLOR_ASSUMED))
                continue
            if line.strip() == "---":
                in_verbatim = False
                blocks.append(("hr", "", COLOR_ASSUMED))
                continue
            color, text = strip_color_marker(line)
            if text.startswith("# "):
                in_verbatim = False
                blocks.append(("heading1", text[2:].strip(), COLOR_ASSUMED))
            elif text.startswith("## "):
                in_verbatim = False
                blocks.append(("heading2", text[3:].strip(), COLOR_ASSUMED))
            elif text.startswith("### "):
                title = text[4:].strip().lower()
                in_verbatim = "verbatim" in title or "cross-reference" in title
                blocks.append(("heading3", text[4:].strip(), COLOR_ASSUMED))
            elif text.startswith("> "):
                qcolor = (
                    COLOR_ASSUMED if line.startswith(MARKER_ASSUMED) else COLOR_VERBATIM
                )
                blocks.append(("quote", text[2:].strip(), qcolor))
            elif text.startswith("|") and text.count("|") >= 2:
                blocks.append(("md_table_row", text, COLOR_ASSUMED))
            else:
                clean = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
                clean = re.sub(r"\*(.+?)\*", r"\1", clean)
                clean = re.sub(r"`(.+?)`", r"\1", clean)
                if in_verbatim and not line.startswith(MARKER_ASSUMED):
                    color = COLOR_VERBATIM
                if re.match(r"^[•\-\*]\s+", clean) or re.match(r"^[a-z]\)\s+", clean, re.I):
                    blocks.append(("bullet", re.sub(r"^[•\-\*]\s+", "", clean), color))
                else:
                    blocks.append(("para", clean, color))

    for part in parts:
        if part.startswith(TABLE_START) and part.endswith(TABLE_END):
            raw = part[len(TABLE_START) : -len(TABLE_END)]
            try:
                blocks.append(("table", json.loads(raw), COLOR_VERBATIM))
            except json.JSONDecodeError:
                flush_text(part)
        else:
            flush_text(part)

    collapsed: List[Tuple[str, Any, str]] = []
    buf_rows: List[List[str]] = []
    for kind, payload, color in blocks:
        if kind == "md_table_row":
            cells = [c.strip() for c in str(payload).strip("|").split("|")]
            if all(re.match(r"^:?-+:?$", c or "") for c in cells):
                continue
            buf_rows.append(cells)
        else:
            if buf_rows:
                collapsed.append(
                    ("table", {"caption": "", "rows": buf_rows}, COLOR_ASSUMED)
                )
                buf_rows = []
            collapsed.append((kind, payload, color))
    if buf_rows:
        collapsed.append(("table", {"caption": "", "rows": buf_rows}, COLOR_ASSUMED))
    return collapsed


def _build_rl_table(payload: Dict[str, Any], usable_width: float, table_no: str = ""):
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, Table, TableStyle

    rows = payload.get("rows") or []
    if not rows:
        return None
    caption = payload.get("caption") or ""
    if table_no and caption and not caption.lower().startswith("table"):
        caption = f"Table {table_no}  {caption}"
    elif table_no and not caption:
        caption = f"Table {table_no}"

    cell_style = ParagraphStyle(
        name="TblCell",
        fontName="Helvetica",
        fontSize=7,
        leading=8.5,
        textColor=colors.black,
    )
    header_style = ParagraphStyle(
        name="TblHead",
        fontName="Helvetica-Bold",
        fontSize=7,
        leading=8.5,
        textColor=colors.black,
    )

    def cell_para(text: str, header: bool = False):
        t = (
            sanitize_xml_text(str(text or ""))
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
        return Paragraph(t or " ", header_style if header else cell_style)

    width = max(len(r) for r in rows)
    norm = [list(r) + [""] * (width - len(r)) for r in rows]
    data = [[cell_para(c, header=(i == 0)) for c in r] for i, r in enumerate(norm)]
    col_w = usable_width / width
    tbl = Table(data, colWidths=[col_w] * width, repeatRows=1)
    cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(_HEADER_GRAY)),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("ALIGN", (1, 0), (-1, -1), "CENTER"),
        ("ALIGN", (0, 0), (0, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.black),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.HexColor(_RULE)),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]
    for i in range(1, len(data)):
        if i % 2 == 0:
            cmds.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor(_LIGHT)))
    tbl.setStyle(TableStyle(cmds))
    return caption, tbl


def markdown_to_pdf_bytes(
    markdown: str,
    title: str = "Statistical Analysis Plan (SAP)",
    *,
    protocol_name: str = "",
    study_id: str = "",
    organization: str = "Clinical Development",
    compound: str = "",
    author: str = "Study Statistician",
    document_status: str = "Draft",
    section_titles: Optional[Sequence[str]] = None,
) -> bytes:
    """
    Render SAP PDF in Novartis-style template layout:
    cover → document history → TOC → numbered body with professional tables.
    """
    from reportlab.lib.colors import HexColor, black, white
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        KeepTogether,
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
        HRFlowable,
    )

    markdown = sanitize_xml_text(markdown)
    title = sanitize_xml_text(title)
    protocol_name = sanitize_xml_text(protocol_name or "Clinical Protocol")
    study_id = sanitize_xml_text(study_id or "")
    compound = sanitize_xml_text(compound or study_id or "Investigational Product")
    organization = sanitize_xml_text(organization)

    # Infer section titles from ## headings if not provided
    if not section_titles:
        section_titles = []
        for line in markdown.splitlines():
            _, text = strip_color_marker(line)
            if text.startswith("## "):
                t = text[3:].strip()
                # strip leading numbers if already present
                t = re.sub(r"^\d+(?:\.\d+)*\s+", "", t)
                if t and not t.lower().startswith("document control"):
                    section_titles.append(t)

    numbers = assign_section_numbers(section_titles)
    toc = toc_entries(section_titles)

    buf = BytesIO()
    left = right = 0.85 * inch
    top, bottom = 0.9 * inch, 0.75 * inch
    page_w, page_h = LETTER
    usable = page_w - left - right

    doc = SimpleDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=left,
        rightMargin=right,
        topMargin=top,
        bottomMargin=bottom,
        title=title,
        author=author,
    )

    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            name="CoverOrg",
            fontName="Helvetica",
            fontSize=14,
            leading=18,
            textColor=black,
            spaceAfter=10,
        )
    )
    styles.add(
        ParagraphStyle(
            name="CoverCompound",
            fontName="Helvetica-Bold",
            fontSize=16,
            leading=20,
            textColor=black,
            spaceAfter=4,
        )
    )
    styles.add(
        ParagraphStyle(
            name="CoverStudy",
            fontName="Helvetica",
            fontSize=12,
            leading=16,
            textColor=black,
            spaceAfter=4,
        )
    )
    styles.add(
        ParagraphStyle(
            name="CoverTitleMain",
            fontName="Helvetica",
            fontSize=14,
            leading=18,
            textColor=black,
            spaceBefore=14,
            spaceAfter=18,
        )
    )
    styles.add(
        ParagraphStyle(
            name="CoverMeta",
            fontName="Helvetica",
            fontSize=10,
            leading=14,
            textColor=black,
        )
    )
    styles.add(
        ParagraphStyle(
            name="CoverConf",
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=HexColor(_GRAY),
            spaceBefore=36,
        )
    )
    styles.add(
        ParagraphStyle(
            name="DocH1",
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=14,
            textColor=black,
            spaceBefore=10,
            spaceAfter=6,
        )
    )
    styles.add(
        ParagraphStyle(
            name="SecH1",
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=14,
            textColor=black,
            spaceBefore=14,
            spaceAfter=6,
        )
    )
    styles.add(
        ParagraphStyle(
            name="SecH2",
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=13,
            textColor=black,
            spaceBefore=10,
            spaceAfter=4,
        )
    )
    styles.add(
        ParagraphStyle(
            name="SecH3",
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=12,
            textColor=black,
            spaceBefore=8,
            spaceAfter=3,
        )
    )
    styles.add(
        ParagraphStyle(
            name="BodyBlack",
            fontName="Helvetica",
            fontSize=10,
            leading=13,
            textColor=black,
            alignment=TA_JUSTIFY,
            spaceAfter=3,
        )
    )
    styles.add(
        ParagraphStyle(
            name="BodyBlue",
            fontName="Helvetica",
            fontSize=10,
            leading=13,
            textColor=HexColor(_BLUE),
            alignment=TA_JUSTIFY,
            spaceAfter=3,
        )
    )
    styles.add(
        ParagraphStyle(
            name="Quote",
            fontName="Helvetica-Oblique",
            fontSize=9,
            leading=12,
            textColor=black,
            leftIndent=12,
            spaceAfter=3,
        )
    )
    styles.add(
        ParagraphStyle(
            name="Caption",
            fontName="Helvetica-Bold",
            fontSize=9,
            leading=11,
            textColor=black,
            spaceBefore=6,
            spaceAfter=3,
        )
    )
    styles.add(
        ParagraphStyle(
            name="TOCLine",
            fontName="Helvetica",
            fontSize=10,
            leading=14,
            textColor=black,
        )
    )
    styles.add(
        ParagraphStyle(
            name="Legend",
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            textColor=HexColor(_GRAY),
            spaceAfter=8,
        )
    )
    styles.add(
        ParagraphStyle(
            name="SAPBullet",
            fontName="Helvetica",
            fontSize=10,
            leading=13,
            textColor=black,
            leftIndent=14,
            spaceAfter=2,
        )
    )

    def esc(s: str) -> str:
        return (
            sanitize_xml_text(s)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

    story: List[Any] = []
    release = datetime.utcnow().strftime("%d-%b-%Y")

    # ========== COVER ==========
    story.append(Paragraph(esc(organization), styles["CoverOrg"]))
    story.append(Paragraph(esc(compound), styles["CoverCompound"]))
    if study_id:
        story.append(Paragraph(esc(study_id), styles["CoverStudy"]))
    story.append(Paragraph(esc(protocol_name), styles["CoverStudy"]))
    story.append(Spacer(1, 10))
    story.append(Paragraph("Statistical Analysis Plan (SAP)", styles["CoverTitleMain"]))

    meta_data = [
        [Paragraph("<b>Author:</b>", styles["CoverMeta"]), Paragraph(esc(author), styles["CoverMeta"])],
        [Paragraph("<b>Document type:</b>", styles["CoverMeta"]), Paragraph("SAP Documentation", styles["CoverMeta"])],
        [Paragraph("<b>Document status:</b>", styles["CoverMeta"]), Paragraph(esc(document_status), styles["CoverMeta"])],
        [Paragraph("<b>Release date:</b>", styles["CoverMeta"]), Paragraph(release, styles["CoverMeta"])],
        [Paragraph("<b>Number of pages:</b>", styles["CoverMeta"]), Paragraph("[auto]", styles["CoverMeta"])],
    ]
    meta_tbl = Table(meta_data, colWidths=[1.6 * inch, usable - 1.6 * inch])
    meta_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    story.append(meta_tbl)
    story.append(Spacer(1, 40))
    story.append(
        Paragraph(
            f"Property of {esc(organization)}<br/>For business use only<br/>"
            "May not be used, divulged, published or otherwise disclosed<br/>"
            "without the consent of the sponsor.",
            styles["CoverConf"],
        )
    )
    story.append(PageBreak())

    # ========== DOCUMENT HISTORY ==========
    story.append(Paragraph("Document History – Changes compared to previous final version of SAP", styles["DocH1"]))
    hist = [
        [
            Paragraph("<b>Date</b>", styles["CoverMeta"]),
            Paragraph("<b>Time point</b>", styles["CoverMeta"]),
            Paragraph("<b>Reason for update</b>", styles["CoverMeta"]),
            Paragraph("<b>Outcome for update</b>", styles["CoverMeta"]),
            Paragraph("<b>Section impacted</b>", styles["CoverMeta"]),
        ],
        [
            Paragraph(release, styles["CoverMeta"]),
            Paragraph("Current", styles["CoverMeta"]),
            Paragraph("Initial generation from clinical protocol", styles["CoverMeta"]),
            Paragraph("SAP source document created by Protocol→SAP Studio", styles["CoverMeta"]),
            Paragraph("All", styles["CoverMeta"]),
        ],
    ]
    ht = Table(hist, colWidths=[0.95 * inch, 0.9 * inch, 1.5 * inch, 2.0 * inch, 1.1 * inch])
    ht.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), HexColor(_HEADER_GRAY)),
                ("BOX", (0, 0), (-1, -1), 0.6, black),
                ("INNERGRID", (0, 0), (-1, -1), 0.3, HexColor(_RULE)),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    story.append(ht)
    story.append(PageBreak())

    # ========== TOC ==========
    story.append(Paragraph("Table of contents", styles["DocH1"]))
    for num, t in toc:
        depth = num.count(".")
        indent = 12 * depth
        dots = "." * max(3, 48 - len(num) - len(t) // 2)
        line = f"{num}&nbsp;&nbsp;{esc(t)}"
        story.append(
            Paragraph(
                line,
                ParagraphStyle(
                    f"TOC{num}",
                    parent=styles["TOCLine"],
                    leftIndent=indent,
                    spaceAfter=2,
                ),
            )
        )
    story.append(Spacer(1, 8))
    story.append(
        Paragraph(
            f'<font color="{COLOR_VERBATIM}"><b>Black</b></font> = verbatim protocol text &nbsp;|&nbsp; '
            f'<font color="{COLOR_ASSUMED}"><b>Blue</b></font> = system-generated / assumed content',
            styles["Legend"],
        )
    )
    story.append(PageBreak())

    # ========== BODY ==========
    table_counter = 0
    chapter = "1"

    def heading_style_for(num: str):
        depth = num.count(".")
        if depth == 0:
            return styles["SecH1"]
        if depth == 1:
            return styles["SecH2"]
        return styles["SecH3"]

    prev_blank = False
    for kind, payload, color in _parse_blocks_with_tables(markdown):
        if kind == "blank":
            if not prev_blank:
                story.append(Spacer(1, 2))
            prev_blank = True
            continue
        prev_blank = False

        if kind == "hr":
            continue  # template uses minimal rules

        if kind == "heading1":
            # skip main title duplicates
            continue

        if kind == "heading2":
            raw_title = str(payload).strip()
            clean_title = re.sub(r"^\d+(?:\.\d+)*\s+", "", raw_title)
            if clean_title.lower().startswith("document control"):
                continue
            num = numbers.get(clean_title) or numbers.get(raw_title) or ""
            # try fuzzy
            if not num:
                for t, n in numbers.items():
                    if _fuzzy(t, clean_title):
                        num = n
                        break
            if num and "." not in num:
                chapter = num
            label = f"{num}  {clean_title}" if num else clean_title
            style = heading_style_for(num or "1.1.1")
            story.append(Paragraph(esc(label), style))
            continue

        if kind == "heading3":
            # Sub-labels like "Protocol text (verbatim)" — keep subtle
            t = str(payload).strip()
            if "verbatim" in t.lower():
                story.append(
                    Paragraph(
                        "<i>Protocol text (verbatim)</i>",
                        ParagraphStyle(
                            "VerbatimLabel",
                            parent=styles["BodyBlue"],
                            fontName="Helvetica-Oblique",
                            fontSize=9,
                            textColor=HexColor(_BLUE),
                            spaceBefore=2,
                            spaceAfter=2,
                        ),
                    )
                )
            elif "cross-reference" in t.lower():
                story.append(
                    Paragraph(
                        "<i>Protocol cross-reference quotes</i>",
                        ParagraphStyle(
                            "QuoteLabel",
                            parent=styles["BodyBlue"],
                            fontName="Helvetica-Oblique",
                            fontSize=9,
                            textColor=HexColor(_BLUE),
                        ),
                    )
                )
            else:
                story.append(Paragraph(esc(t), styles["SecH3"]))
            continue

        if kind == "table":
            table_counter += 1
            tno = f"{chapter}-{table_counter}"
            built = _build_rl_table(
                payload if isinstance(payload, dict) else {}, usable, table_no=tno
            )
            if built:
                caption, tbl = built
                group = []
                if caption:
                    group.append(Paragraph(esc(caption), styles["Caption"]))
                group.append(tbl)
                group.append(Spacer(1, 6))
                story.append(KeepTogether(group))
            continue

        if kind == "quote":
            story.append(Paragraph(f"“{esc(str(payload))}”", styles["Quote"]))
            continue

        if kind == "bullet":
            style = styles["SAPBullet"]
            if color.upper() == COLOR_ASSUMED.upper():
                style = ParagraphStyle(
                    "SAPBulletBlue",
                    parent=styles["SAPBullet"],
                    textColor=HexColor(_BLUE),
                )
            story.append(Paragraph(f"• {esc(str(payload))}", style))
            continue

        text = str(payload)
        if text.startswith("[Protocol Section"):
            story.append(
                Paragraph(
                    f"<b>{esc(text)}</b>",
                    ParagraphStyle(
                        "SrcLabel",
                        parent=styles["BodyBlue"],
                        fontName="Helvetica-Bold",
                        fontSize=9,
                        textColor=HexColor(_BLUE),
                        spaceBefore=4,
                        spaceAfter=2,
                    ),
                )
            )
            continue

        style = (
            styles["BodyBlack"]
            if color.upper() == COLOR_VERBATIM.upper()
            else styles["BodyBlue"]
        )
        story.append(Paragraph(esc(text), style))

    # Running header/footer like template
    def _hf(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Helvetica", 9)
        canvas.setFillColor(black)
        # Header line 1
        org_short = organization if len(organization) <= 22 else (organization.split()[0] if organization else "Sponsor")
        canvas.drawString(left, page_h - 0.5 * inch, org_short)
        canvas.drawCentredString(page_w / 2, page_h - 0.5 * inch, "For business use only")
        canvas.drawRightString(page_w - right, page_h - 0.5 * inch, f"Page {doc_.page}")
        # Header line 2
        canvas.setFont("Helvetica", 8)
        canvas.drawString(left, page_h - 0.65 * inch, "SAP")
        canvas.drawRightString(page_w - right, page_h - 0.65 * inch, study_id or compound)
        canvas.setStrokeColor(HexColor(_RULE))
        canvas.setLineWidth(0.5)
        canvas.line(left, page_h - 0.72 * inch, page_w - right, page_h - 0.72 * inch)
        # Footer
        canvas.line(left, 0.55 * inch, page_w - right, 0.55 * inch)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(HexColor(_GRAY))
        canvas.drawString(left, 0.4 * inch, "Confidential — Working Draft")
        canvas.restoreState()

    doc.build(story, onFirstPage=_hf, onLaterPages=_hf)
    return buf.getvalue()


def _fuzzy(a: str, b: str) -> bool:
    def n(s: str) -> str:
        return re.sub(r"[^a-z0-9]+", "", s.lower())

    x, y = n(a), n(b)
    return x == y or x in y or y in x
