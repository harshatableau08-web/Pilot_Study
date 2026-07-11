"""Extract full verbatim protocol section text for mapped SAP headers."""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .mapper import best_score
from .models import MappedSource, ProtocolSection, SapHeader, SapSectionContent

_LIKELY_NA_PATTERNS = [
    r"ophthalmology",
    r"neurophysiological",
    r"^accumulation ratio$",
    r"comparison of dosing methods",
    r"^questionnaire$",
    r"neurologic examination questionnaire",
    r"subject-reported outcomes",
]

_APPLICABLE_MIN_SCORE = 0.08
# Prefer a more specific child when its score is within this fraction of the parent
_SPECIFICITY_RATIO = 0.72
# Do not expand mega-trees under weak/generic SAP headers
_MAX_TREE_SECTIONS = 12


def _normalize_whitespace(text: str) -> str:
    """Preserve wording; strip XML-illegal controls; normalize line endings."""
    from .formatting import sanitize_xml_text

    text = sanitize_xml_text(text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln.rstrip() for ln in text.split("\n")]
    out: List[str] = []
    blank = 0
    for ln in lines:
        if not ln.strip():
            blank += 1
            if blank <= 2:
                out.append("")
        else:
            blank = 0
            out.append(ln)
    return "\n".join(out).strip()


def _section_sort_key(number: str) -> List[int]:
    parts = []
    for p in number.replace("A.", "0.").split("."):
        try:
            parts.append(int(re.sub(r"[^0-9]", "", p) or "0"))
        except ValueError:
            parts.append(0)
    return parts


def _is_descendant(child_num: str, parent_num: str) -> bool:
    return child_num == parent_num or child_num.startswith(parent_num + ".")


def _tree_size(root_num: str, catalog: Sequence[ProtocolSection]) -> int:
    return sum(1 for s in catalog if _is_descendant(s.number, root_num))


def _prefer_specific_root(
    sources: Sequence[MappedSource],
    catalog: Sequence[ProtocolSection],
    *,
    header_title: str = "",
) -> MappedSource:
    """
    Choose one root section. Prefer a more specific child only when:
    - the parent would expand into a mega-tree, or
    - the child title aligns more strongly with the SAP header.
    """
    if not sources:
        raise ValueError("sources required")
    from .mapper import _title_boost

    ranked = sorted(
        sources,
        key=lambda m: (-m.score, m.section.number.count("."), m.section.number),
    )
    best = ranked[0]
    near = [m for m in ranked if m.score >= best.score * _SPECIFICITY_RATIO]

    # If best is already specific enough, keep it
    best_boost = _title_boost(header_title, best.section) if header_title else 0.0

    # Consider children of best among near-candidates
    children = [
        m
        for m in near
        if m.section.number != best.section.number
        and _is_descendant(m.section.number, best.section.number)
    ]
    if not children:
        return best

    children.sort(
        key=lambda m: (
            -(_title_boost(header_title, m.section) if header_title else 0.0),
            -m.score,
            -m.section.number.count("."),
        )
    )
    child = children[0]
    child_boost = _title_boost(header_title, child.section) if header_title else 0.0

    # Prefer child when it matches the header title better
    if child_boost > best_boost + 0.05:
        return child
    # Or when parent is a mega-section and child score is competitive
    if _tree_size(best.section.number, catalog) > _MAX_TREE_SECTIONS and child.score >= best.score * 0.85:
        return child
    return best


def _expand_section_tree(
    root: ProtocolSection,
    catalog: Sequence[ProtocolSection],
    *,
    expand_descendants: bool = True,
) -> List[ProtocolSection]:
    """
    Return the matched section, optionally with a few direct children when
    the parent body is essentially empty (heading-only).
    """
    by_num = {s.number: s for s in catalog}
    root = by_num.get(root.number, root)
    if not expand_descendants:
        return [root]

    body_len = len((root.text or "").strip())
    # Substantial body → do not pull children (avoids mega-dumps / cross-header dups)
    if body_len >= 80:
        return [root]

    depth = root.number.count(".")
    kids = [
        s
        for s in catalog
        if s.number.startswith(root.number + ".")
        and s.number.count(".") == depth + 1
    ]
    kids = sorted(kids, key=lambda s: _section_sort_key(s.number))[:3]
    return [root, *kids]


def _strip_protocol_section_heading(body: str, number: str, title: str) -> str:
    """Remove leading '3.9.3.3 Title' lines so SAP outline numbers stay unambiguous."""
    if not body:
        return body
    lines = body.split("\n")
    out: List[str] = []
    heading = f"{number} {title}".strip().lower()
    num_l = number.lower().rstrip(".")
    skipped = 0
    for ln in lines:
        raw = ln.strip()
        low = raw.lower()
        # Skip only the first 1–2 heading echoes at the top of the section body
        if skipped < 2 and raw:
            if low == heading or low == num_l or low.startswith(num_l + " " + title.lower()):
                skipped += 1
                continue
            if re.match(rf"^{re.escape(num_l)}\.?\s+{re.escape(title)}$", raw, re.I):
                skipped += 1
                continue
        out.append(ln)
    return "\n".join(out).strip()


def _format_full_section_block(sections: Sequence[ProtocolSection]) -> str:
    """
    Copy section body text for the SAP document.

    Protocol section numbers are kept only in a provenance line (not as body
    headings), so they do not collide with SAP outline numbering. Lab two-column
    lists are replaced with a real table marker when detected.
    """
    from .pdf_export import detect_lab_two_column_table, embed_table_marker

    blocks: List[str] = []
    seen_table_keys: set[str] = set()
    for s in sections:
        page = (
            f"p. {s.page_start}"
            if s.page_start == s.page_end
            else f"pp. {s.page_start}–{s.page_end}"
        )
        # Provenance only — do not emit "3.9.3.3 Title" as a competing heading
        header_line = (
            f"Source: Protocol Section {s.number} — {s.title} ({page})"
        )
        body = _normalize_whitespace(s.text)
        body = _strip_protocol_section_heading(body, s.number, s.title)

        # Replace flattened lab list with a structured table in-place
        lab = detect_lab_two_column_table(body)
        if lab and lab.get("span"):
            start, end = lab["span"]
            marker = embed_table_marker(lab["rows"], caption=lab.get("caption") or "")
            body = (body[:start].rstrip() + "\n\n" + marker + "\n\n" + body[end:].lstrip()).strip()
            seen_table_keys.add(f"lab|{lab.get('caption')}")
        elif lab:
            key = f"lab|{lab.get('caption')}"
            if key not in seen_table_keys:
                seen_table_keys.add(key)
                body = (body.rstrip() + "\n\n" + embed_table_marker(
                    lab["rows"], caption=lab.get("caption") or ""
                )).strip()

        if body:
            blocks.append(f"{header_line}\n\n{body}")
        else:
            blocks.append(header_line)

        for t in getattr(s, "tables", ()) or ():
            key = f"{t.get('page')}|{t.get('caption')}|{len(t.get('rows') or [])}"
            if key in seen_table_keys:
                continue
            seen_table_keys.add(key)
            blocks.append(
                embed_table_marker(
                    t.get("rows") or [],
                    caption=t.get("caption") or f"Table (protocol p. {t.get('page', '')})",
                )
            )

    return "\n\n".join(blocks).strip()


def _collect_full_verbatim(
    sources: Sequence[MappedSource],
    catalog: Sequence[ProtocolSection],
    *,
    emitted: Optional[Set[str]] = None,
    owners: Optional[Dict[str, str]] = None,
    header_title: str = "",
) -> Tuple[str, List[MappedSource], List[str]]:
    """
    Copy the best-matching section tree verbatim, skipping protocol sections
    already emitted under an earlier SAP header (cross-reference instead).

    Returns (protocol_text, expanded_sources, cross_ref_notes).
    """
    if not sources:
        return "", [], []

    emitted = emitted if emitted is not None else set()
    owners = owners if owners is not None else {}

    root_m = _prefer_specific_root(
        sources, catalog, header_title=header_title or ""
    )
    # Always allow controlled expansion (thin parents get direct children only)
    tree = _expand_section_tree(root_m.section, catalog, expand_descendants=True)

    # Optionally attach one extra non-overlapping sibling (e.g. interim 4.6 + 4.7)
    title_l = (header_title or "").lower()
    if "interim" in title_l:
        for m in sorted(sources, key=lambda x: -x.score)[1:4]:
            if m.score < root_m.score * 0.55:
                continue
            if any(
                _is_descendant(m.section.number, s.number)
                or _is_descendant(s.number, m.section.number)
                for s in tree
            ):
                continue
            if m.section.number in emitted:
                continue
            tree = list(tree) + _expand_section_tree(
                m.section, catalog, expand_descendants=False
            )
            break

    fresh: List[ProtocolSection] = []
    already: List[ProtocolSection] = []
    for s in tree:
        if s.number in emitted:
            already.append(s)
        else:
            fresh.append(s)

    cross_notes: List[str] = []
    if already and not fresh:
        # Entire tree already used elsewhere — point reader there
        owner_labels = sorted(
            {owners.get(s.number, "an earlier SAP section") for s in already}
        )
        nums = ", ".join(s.number for s in already[:8])
        more = f" (+{len(already) - 8} more)" if len(already) > 8 else ""
        cross_notes.append(
            f"Protocol Section(s) {nums}{more} were already copied verbatim under "
            f"{'; '.join(owner_labels)}. See that section to avoid duplicate content."
        )
        return "", [MappedSource(section=s, score=root_m.score) for s in already[:1]], cross_notes

    if already and fresh:
        owner_labels = sorted(
            {owners.get(s.number, "an earlier SAP section") for s in already}
        )
        cross_notes.append(
            f"Related Protocol Section(s) {', '.join(s.number for s in already[:6])} "
            f"already appear under {'; '.join(owner_labels)}; "
            f"only new subsections are repeated below."
        )

    blocks = _format_full_section_block(fresh) if fresh else ""
    expanded_sources: List[MappedSource] = []
    for s in fresh:
        score = root_m.score if s.number == root_m.section.number else root_m.score * 0.99
        expanded_sources.append(MappedSource(section=s, score=score))

    return blocks, expanded_sources, cross_notes


def _force_na(header: SapHeader, sources: Sequence[MappedSource]) -> bool:
    title = header.title.lower().strip()
    for pat in _LIKELY_NA_PATTERNS:
        if re.search(pat, title):
            if best_score(list(sources)) < 0.22:
                return True
    return False


def extract_section_content(
    header: SapHeader,
    sources: List[MappedSource],
    *,
    catalog: Optional[Sequence[ProtocolSection]] = None,
    emitted: Optional[Set[str]] = None,
    owners: Optional[Dict[str, str]] = None,
    sap_label: Optional[str] = None,
) -> SapSectionContent:
    """
    Map SAP header → protocol section(s) and copy the FULL section content
    (including subsections) verbatim — no summarization or truncation.

    When ``emitted`` / ``owners`` are provided, protocol sections already used
    under a prior SAP header are not re-copied (cross-reference note instead).
    """
    score = best_score(sources)
    if not sources or score < _APPLICABLE_MIN_SCORE or _force_na(header, sources):
        return SapSectionContent(
            header=header,
            applicable=False,
            summary="Not Applicable",
            protocol_text="",
            quotes=[],
            sources=[],
            source_refs="Not Applicable",
        )

    catalog = list(catalog or [])
    by_num: Dict[str, ProtocolSection] = {s.number: s for s in catalog}
    for m in sources:
        by_num[m.section.number] = m.section
    catalog = list(by_num.values())

    protocol_text, expanded, cross_notes = _collect_full_verbatim(
        sources,
        catalog,
        emitted=emitted,
        owners=owners,
        header_title=header.title,
    )

    label = sap_label or header.title.strip()

    # Pure cross-reference (no new verbatim body)
    if not protocol_text and cross_notes:
        note = " ".join(cross_notes)
        content = SapSectionContent(
            header=header,
            applicable=True,
            summary="Cross-reference to protocol text already included elsewhere.",
            protocol_text="",
            quotes=[],
            sources=expanded,
            source_refs=expanded[0].section.number if expanded else "See prior SAP section",
        )
        # Stash note in protocol_text via assumed marker handled by generator
        content.protocol_text = f"[[CROSS_REF]]{note}"
        content.source_refs = content.format_source_refs() if expanded else "See prior SAP section"
        return content

    if not protocol_text:
        return SapSectionContent(
            header=header,
            applicable=False,
            summary="Not Applicable",
            protocol_text="",
            quotes=[],
            sources=[],
            source_refs="Not Applicable",
        )

    # Register newly emitted protocol sections
    if emitted is not None:
        for m in expanded:
            emitted.add(m.section.number)
            if owners is not None:
                owners.setdefault(m.section.number, label)

    prefix = ""
    if cross_notes:
        prefix = "[[CROSS_REF]]" + " ".join(cross_notes) + "\n\n"

    content = SapSectionContent(
        header=header,
        applicable=True,
        summary="Full protocol section text copied verbatim (including subsections).",
        protocol_text=prefix + protocol_text,
        quotes=[],  # body already contains full text; quotes caused visible duplication
        sources=expanded,
    )
    content.source_refs = content.format_source_refs()
    return content
