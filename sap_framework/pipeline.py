"""End-to-end SAP generation pipeline."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .extractor import extract_section_content
from .generator import render_sap_markdown
from .mapper import map_headers_to_sections
from .models import ProtocolSection, SapHeader, SapSectionContent
from .protocol_parser import load_protocol, load_sap_headers
from .prompts import build_prompt


def _infer_study_meta(page_texts: List[str]) -> Tuple[str, Optional[str]]:
    first = "\n".join(page_texts[:2]) if page_texts else ""
    study_id = None
    m = re.search(r"(H2Q-MC-[A-Z0-9]+(?:\([a-z]\))?)", first)
    if m:
        study_id = m.group(1)

    # Prefer the study title block on the cover page
    title = None
    m2 = re.search(
        r"(Safety and Efficacy of the Xanomeline\s+Transdermal Therapeutic System"
        r"\s*\(TTS\)\s+in Patients\s+with Mild to Moderate Alzheimer.?s Disease)",
        first,
        re.I | re.S,
    )
    if m2:
        title = re.sub(r"\s+", " ", m2.group(1)).strip()
    else:
        for line in (page_texts[0] if page_texts else "").splitlines():
            line = line.strip()
            if re.match(r"^Safety and Efficacy", line, re.I):
                title = line
                break
    if not title:
        title = "Clinical Protocol"
    if study_id:
        name = f"{title} — Protocol {study_id}"
    else:
        name = title
    return name[:220], study_id


def _content_fingerprint(sections: List[SapSectionContent]) -> str:
    payload = []
    for s in sections:
        payload.append(
            {
                "header": s.header.title,
                "applicable": s.applicable,
                "refs": s.source_refs,
                "protocol_text": s.protocol_text,
                "quotes": s.quotes,
                "scores": [round(m.score, 6) for m in s.sources],
            }
        )
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def generate_sap(
    protocol_path: str | Path,
    sap_headers_path: str | Path,
    *,
    top_k: int = 3,
    min_score: float = 0.05,
) -> Dict[str, Any]:
    """
    Run the deterministic protocol → SAP pipeline.

    Returns dict with keys: markdown, sections, fingerprint, meta, prompt (optional LLM).
    """
    page_texts, protocol_sections, raw_sections = load_protocol(protocol_path)
    headers = load_sap_headers(sap_headers_path)
    protocol_name, study_id = _infer_study_meta(page_texts)

    mapping = map_headers_to_sections(
        headers, protocol_sections, top_k=top_k, min_score=min_score
    )

    # Track protocol sections already copied so later SAP headers cross-ref
    # instead of pasting the same verbatim trees repeatedly.
    emitted: set[str] = set()
    owners: Dict[str, str] = {}
    contents: List[SapSectionContent] = []
    for h in headers:
        contents.append(
            extract_section_content(
                h,
                mapping.get(h.index, []),
                catalog=raw_sections,
                emitted=emitted,
                owners=owners,
                sap_label=h.title.strip(),
            )
        )

    markdown = render_sap_markdown(
        contents,
        protocol_name=protocol_name,
        study_id=study_id,
    )
    fingerprint = _content_fingerprint(contents)

    # Build a truncated prompt useful for optional LLM polish (full text can be huge)
    header_block = "\n".join(h.title for h in headers)
    # Prefer analysis-heavy sections for the prompt body to stay within context
    preferred = [
        s
        for s in protocol_sections
        if s.number.startswith(("1", "2", "3.4.4", "3.8", "3.9", "3.10", "4"))
        or s.number in {"1", "2", "4"}
    ]
    if not preferred:
        preferred = protocol_sections
    proto_for_prompt = []
    budget = 120_000
    used = 0
    for s in preferred:
        block = (
            f"\n### Section {s.number} {s.title} "
            f"(pp. {s.page_start}–{s.page_end})\n{s.text}\n"
        )
        if used + len(block) > budget:
            break
        proto_for_prompt.append(block)
        used += len(block)

    prompt = build_prompt("".join(proto_for_prompt), header_block)

    return {
        "markdown": markdown,
        "sections": contents,
        "fingerprint": fingerprint,
        "meta": {
            "protocol_name": protocol_name,
            "study_id": study_id,
            "n_protocol_sections": len(protocol_sections),
            "n_headers": len(headers),
            "n_applicable": sum(1 for c in contents if c.applicable),
        },
        "protocol_sections": protocol_sections,
        "prompt": prompt,
    }


def write_audit_json(
    result: Dict[str, Any], path: str | Path
) -> None:
    """Write machine-readable mapping audit for reproducibility checks."""
    rows = []
    for c in result["sections"]:
        rows.append(
            {
                "header": c.header.title,
                "applicable": c.applicable,
                "source_refs": c.source_refs,
                "quotes": c.quotes,
                "summary": c.summary,
                "protocol_text": c.protocol_text,
                "mapped": [
                    {
                        "section": m.section.number,
                        "title": m.section.title,
                        "pages": [m.section.page_start, m.section.page_end],
                        "score": round(m.score, 6),
                    }
                    for m in c.sources
                ],
            }
        )
    payload = {
        "fingerprint": result["fingerprint"],
        "meta": result["meta"],
        "sections": rows,
    }
    Path(path).write_text(
        json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8"
    )
