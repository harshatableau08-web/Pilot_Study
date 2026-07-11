"""Parse clinical protocol PDF/text into numbered sections with page numbers."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .models import ProtocolSection

_HEADER_NOISE = re.compile(
    r"^(Xanomeline.*|Copyright ©.*|Clinical Study Protocol\s*$|"
    r"Document Page \d+\s*$|Table of Contents.*|"
    r"Safety and Efficacy of the Xanomeline\s*$|"
    r"Transdermal Therapeutic System.*|"
    r"with Mild to Moderate Alzheimer.*)$",
    re.IGNORECASE,
)

_SECTION_HEADING = re.compile(
    r"^(\d+(?:\.\d+){0,5})\.?\s+([A-Z][^\n]{2,120})$"
)

_TOC_LINE = re.compile(
    r"^(\d+(?:\.\d+){0,5})\.?\s+(.+?)\.{2,}\s*(\d+)\s*$"
)


def _rollup_parent_text(sections: List[ProtocolSection]) -> List[ProtocolSection]:
    """
    Keep each section's own body intact (no truncation).
    For thin parents (body consumed by child headings), attach a mapping-only
    composite in-place only when the parent body is nearly empty — extractor
    still expands descendants from the catalog for full verbatim copy.
    """
    updated: List[ProtocolSection] = []
    for s in sections:
        # Never truncate existing full bodies
        if len(s.text.strip()) >= 200:
            updated.append(s)
            continue
        prefix = s.number + "."
        children = [
            c
            for c in sections
            if c.number.startswith(prefix)
            and c.number.count(".") == s.number.count(".") + 1
        ]
        if not children:
            updated.append(s)
            continue
        # Mapping aid only: include child titles + bodies so TF-IDF can match parents
        combined = "\n\n".join(
            f"{c.number} {c.title}\n{c.text}" for c in children if c.text.strip()
        )
        if not combined:
            updated.append(s)
            continue
        updated.append(
            ProtocolSection(
                number=s.number,
                title=s.title,
                page_start=s.page_start,
                page_end=max(s.page_end, max(c.page_end for c in children)),
                text=(s.text + "\n\n" + combined).strip(),
                tables=tuple(
                    list(s.tables)
                    + [t for c in children for t in (c.tables or ())]
                ),
            )
        )
    return updated


def load_protocol(
    path: str | Path,
) -> Tuple[List[str], List[ProtocolSection], List[ProtocolSection]]:
    """
    Load a protocol from PDF or plain text.

    Returns (page_texts, mapping_sections, raw_sections).
    - mapping_sections: may include rolled-up parent text for better TF-IDF recall
    - raw_sections: each section's own body only — used for full verbatim copy
    """
    path = Path(path)
    pdf_tables: Dict[int, list] = {}
    if path.suffix.lower() == ".pdf":
        page_texts = _extract_pdf_pages(path)
        try:
            from .pdf_export import extract_tables_from_pdf

            pdf_tables = extract_tables_from_pdf(str(path))
        except Exception:
            pdf_tables = {}
    else:
        page_texts = [path.read_text(encoding="utf-8", errors="replace")]

    toc = _parse_toc(page_texts)
    raw_sections = _segment_by_headings(page_texts, toc)
    raw_sections.extend(_extract_attachments(page_texts))
    seen: set[str] = set()
    deduped: List[ProtocolSection] = []
    for s in raw_sections:
        if s.number in seen:
            continue
        seen.add(s.number)
        # Attach any PDF tables whose page falls in this section's range
        attached = []
        for p in range(s.page_start, s.page_end + 1):
            for t in pdf_tables.get(p, []):
                attached.append(t)
        if attached:
            s = ProtocolSection(
                number=s.number,
                title=s.title,
                page_start=s.page_start,
                page_end=s.page_end,
                text=s.text,
                tables=tuple(attached),
            )
        deduped.append(s)
    raw_sections = deduped
    mapping_sections = _rollup_parent_text(raw_sections)
    return page_texts, mapping_sections, raw_sections


def _extract_attachments(page_texts: List[str]) -> List[ProtocolSection]:
    """Capture protocol attachments as sections with multi-page bodies."""
    # Find attachment anchors across the document (skip cover/TOC)
    anchors: List[Tuple[int, str, str]] = []  # (page_idx, id, title)
    for i, page_text in enumerate(page_texts):
        if i < 5:
            continue
        lines = _page_body_lines(page_text)
        for li, line in enumerate(lines):
            m = re.match(
                r"(?i)^Protocol Attachment\s+([A-Z0-9.]+)\.?\s*$",
                line,
            )
            if not m:
                m = re.match(
                    r"(?i)^Protocol Attachment\s+([A-Z0-9.]+)\.?\s+(.+)$",
                    line,
                )
            if not m:
                continue
            att_id = m.group(1).rstrip(".")
            title = m.group(2).strip() if m.lastindex and m.lastindex >= 2 else ""
            if not title and li + 1 < len(lines):
                title = lines[li + 1]
            if not title:
                title = f"Protocol Attachment {att_id}"
            anchors.append((i, att_id, title))

    # Deduplicate by id keeping first body occurrence
    seen: set[str] = set()
    unique: List[Tuple[int, str, str]] = []
    for a in anchors:
        key = a[1].upper()
        if key in seen:
            continue
        seen.add(key)
        unique.append(a)

    attachments: List[ProtocolSection] = []
    for idx, (page_idx, att_id, title) in enumerate(unique):
        end_page = (
            unique[idx + 1][0]
            if idx + 1 < len(unique)
            else min(len(page_texts), page_idx + 3)
        )
        text_parts: List[str] = []
        for pi in range(page_idx, max(page_idx + 1, end_page)):
            text_parts.extend(_page_body_lines(page_texts[pi]))
        text = "\n".join(text_parts).strip()
        # Ensure title terms remain searchable even for sparse attachments
        if title.lower() not in text.lower():
            text = f"{title}\n{text}".strip()
        attachments.append(
            ProtocolSection(
                number=f"A.{att_id}",
                title=title,
                page_start=page_idx + 1,
                page_end=max(page_idx + 1, end_page),
                text=text,
            )
        )
    return attachments


def _extract_pdf_pages(path: Path) -> List[str]:
    import fitz

    doc = fitz.open(path)
    return [page.get_text("text") for page in doc]


def _clean_line(line: str) -> str:
    return re.sub(r"\s+", " ", line).strip()


def _is_noise(line: str) -> bool:
    if not line or len(line) < 2:
        return True
    if _HEADER_NOISE.match(line):
        return True
    if re.match(r"^Page \d+$", line, re.I):
        return True
    return False


def _parse_toc(page_texts: List[str]) -> Dict[str, Tuple[str, int]]:
    """Parse TOC → {section_number: (title, start_page)}, including wrapped titles."""
    toc: Dict[str, Tuple[str, int]] = {}
    scan_limit = min(8, len(page_texts))
    pending_num: Optional[str] = None
    pending_title = ""

    def _commit(num: str, title: str, page: int) -> None:
        title = re.sub(r"\s*\.+\s*$", "", title).strip()
        title = re.sub(r"\s+", " ", title)
        title = re.sub(r"\.{2,}", "", title).strip()
        if len(title) >= 2:
            toc[num] = (title, page)

    for page_text in page_texts[:scan_limit]:
        for raw in page_text.splitlines():
            line = _clean_line(raw)
            if not line or _is_noise(line):
                continue
            line = re.sub(r"\.{2,}", "....", line)

            if pending_num:
                m_cont = re.match(r"^(.+?)\.{2,}\s*(\d+)\s*$", line)
                if m_cont and not re.match(r"^\d+(?:\.\d+)*\.?\s", line):
                    _commit(
                        pending_num,
                        f"{pending_title} {m_cont.group(1)}".strip(),
                        int(m_cont.group(2)),
                    )
                    pending_num, pending_title = None, ""
                    continue
                if re.match(r"^\d+(?:\.\d+)*\.?\s+\S", line):
                    pending_num, pending_title = None, ""

            m = _TOC_LINE.match(line)
            if not m:
                m = re.match(
                    r"^(\d+(?:\.\d+){0,5})\.?\s+(.+?)\s+(?:\.|\s){3,}(\d+)\s*$",
                    line,
                )
            if m:
                _commit(m.group(1), m.group(2).strip(), int(m.group(3)))
                pending_num, pending_title = None, ""
                continue

            m_wrap = re.match(
                r"^(\d+(?:\.\d+){0,5})\.?\s+([A-Z][A-Za-z0-9 ,/\-−–']{3,100})$",
                line,
            )
            if m_wrap and "...." not in line and not re.search(r"\d{2,}$", line):
                pending_num = m_wrap.group(1)
                pending_title = m_wrap.group(2).strip()
    return toc


def _page_body_lines(page_text: str) -> List[str]:
    return [
        line
        for raw in page_text.splitlines()
        for line in [_clean_line(raw)]
        if not _is_noise(line)
    ]


def _segment_by_headings(
    page_texts: List[str], toc: Dict[str, Tuple[str, int]]
) -> List[ProtocolSection]:
    page_spans: List[Tuple[int, int, int]] = []
    chunks: List[str] = []
    cursor = 0
    for i, page_text in enumerate(page_texts):
        body = "\n".join(_page_body_lines(page_text))
        start = cursor
        chunks.append(body)
        cursor += len(body) + 1
        page_spans.append((start, cursor, i + 1))

    full = "\n".join(chunks)

    heading_positions: List[Tuple[int, str, str]] = []
    for m in re.finditer(
        r"(?m)^(\d+(?:\.\d+){0,5})\.?\s+([A-Z][^\n]{2,120})$", full
    ):
        num, title = m.group(1), m.group(2).strip()
        title = re.sub(r"\s+", " ", title)
        if "...." in title or title.count(".") >= 3 or re.search(r"\s\d{1,3}$", title):
            continue
        if len(title) > 120:
            continue
        if num in toc:
            title = toc[num][0]
        heading_positions.append((m.start(), num, title))

    by_num: Dict[str, Tuple[int, str, str]] = {}
    for pos, num, title in heading_positions:
        page = _page_at(pos, page_spans)
        if page <= 4:
            continue
        if num in toc and page + 1 < toc[num][1]:
            continue
        if num not in toc:
            parts = num.split(".")
            if len(parts) == 1 and int(parts[0]) > 6:
                continue
            if not re.match(r"^[A-Z]", title):
                continue
        if num not in by_num:
            by_num[num] = (pos, num, title)
        elif num in toc:
            declared = toc[num][1]
            old_page = _page_at(by_num[num][0], page_spans)
            if abs(page - declared) < abs(old_page - declared):
                by_num[num] = (pos, num, title)

    ordered = sorted(by_num.values(), key=lambda x: x[0])
    if not ordered:
        return [
            ProtocolSection(
                number="0",
                title="Full Protocol",
                page_start=1,
                page_end=len(page_texts),
                text=full.strip(),
            )
        ]

    sections: List[ProtocolSection] = []
    for i, (pos, num, title) in enumerate(ordered):
        end = ordered[i + 1][0] if i + 1 < len(ordered) else len(full)
        body_start = full.find("\n", pos)
        text = (
            ""
            if body_start == -1 or body_start >= end
            else full[body_start + 1 : end].strip()
        )
        if text.count("....") >= 2 or re.search(
            r"\d+\.\d+\.\s+[A-Z].*\.{3,}\s*\d+", text[:500]
        ):
            continue
        sections.append(
            ProtocolSection(
                number=num,
                title=title,
                page_start=_page_at(pos, page_spans),
                page_end=_page_at(max(pos, end - 1), page_spans),
                text=text,
            )
        )

    if toc:
        sections = _enrich_from_toc(sections, toc, page_texts)
        sections = _repair_page_ranges(sections, toc, page_texts)
    return sections


def _page_at(pos: int, page_spans: List[Tuple[int, int, int]]) -> int:
    for start, end, page in page_spans:
        if start <= pos < end:
            return page
    return page_spans[-1][2] if page_spans else 1


def _enrich_from_toc(
    sections: List[ProtocolSection],
    toc: Dict[str, Tuple[str, int]],
    page_texts: List[str],
) -> List[ProtocolSection]:
    existing = {s.number for s in sections}
    extras: List[ProtocolSection] = []
    toc_items = sorted(toc.items(), key=lambda kv: [int(x) for x in kv[0].split(".")])
    for i, (num, (title, start_page)) in enumerate(toc_items):
        if num in existing:
            continue
        end_page = (
            toc_items[i + 1][1][1] if i + 1 < len(toc_items) else len(page_texts)
        )
        start_idx = max(0, start_page - 1)
        end_idx = min(len(page_texts), max(start_page, end_page))
        text = "\n".join(
            line
            for pi in range(start_idx, end_idx)
            for line in _page_body_lines(page_texts[pi])
        ).strip()
        if len(text) < 40:
            continue
        extras.append(
            ProtocolSection(
                number=num,
                title=title,
                page_start=start_page,
                page_end=max(start_page, end_page - 1),
                text=text,
            )
        )
    if not extras:
        return sections
    combined = sections + extras
    combined.sort(key=lambda s: [int(x) for x in s.number.split(".")])
    return combined


def _repair_page_ranges(
    sections: List[ProtocolSection],
    toc: Dict[str, Tuple[str, int]],
    page_texts: List[str],
) -> List[ProtocolSection]:
    toc_items = sorted(toc.items(), key=lambda kv: [int(x) for x in kv[0].split(".")])
    next_page = {
        num: (toc_items[i + 1][1][1] if i + 1 < len(toc_items) else len(page_texts) + 1)
        for i, (num, _) in enumerate(toc_items)
    }
    fixed: List[ProtocolSection] = []
    for s in sections:
        if s.number in toc:
            declared = toc[s.number][1]
            if s.page_start + 2 < declared or s.page_start > declared + 5:
                end_p = max(declared, next_page[s.number] - 1)
                text = "\n".join(
                    line
                    for pi in range(declared - 1, min(len(page_texts), end_p))
                    for line in _page_body_lines(page_texts[pi])
                ).strip()
                if len(text) > len(s.text) * 0.5:
                    s = ProtocolSection(
                        number=s.number,
                        title=toc[s.number][0],
                        page_start=declared,
                        page_end=end_p,
                        text=text,
                    )
        fixed.append(s)
    return fixed


def load_sap_headers(path: str | Path) -> List["SapHeader"]:
    from .mapper import normalize_header_title
    from .models import SapHeader

    headers: List[SapHeader] = []
    idx = 0
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if not raw:
            continue
        if raw.lower() in {"title", "header", "headers", "sap headers", "sap"}:
            continue
        headers.append(SapHeader(index=idx, title=normalize_header_title(raw)))
        idx += 1
    return headers
