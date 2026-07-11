"""Render structured SAP Markdown from extracted section content."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional, Sequence

from .formatting import mark_assumed, emit_colored_protocol_body
from .models import SapSectionContent
from .sap_outline import assign_section_numbers


def render_sap_markdown(
    sections: Sequence[SapSectionContent],
    *,
    protocol_name: str = "Clinical Protocol",
    study_id: Optional[str] = None,
    generator: str = "sap_framework (deterministic TF-IDF)",
) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    titles = [c.header.title.strip() for c in sections]
    numbers = assign_section_numbers(titles)

    lines: List[str] = [
        "# Statistical Analysis Plan (SAP)",
        "",
        mark_assumed(f"**Protocol:** {protocol_name}"),
    ]
    if study_id:
        lines.append(mark_assumed(f"**Study ID:** {study_id}"))
    lines.extend(
        [
            mark_assumed(f"**Generated:** {now}"),
            mark_assumed(f"**Generator:** {generator}"),
            "",
            mark_assumed(
                "> Black text = verbatim protocol copy. Blue text = system-generated "
                "or assumed content (e.g. Not Applicable rationale, mapping notes)."
            ),
            "",
            "---",
            "",
        ]
    )

    for content in sections:
        title = content.header.title.strip()
        num = numbers.get(title, "")
        heading = f"{num} {title}".strip() if num else title
        lines.append(f"## {heading}")
        lines.append("")
        if not content.applicable:
            lines.append(mark_assumed("**Status:** Not Applicable"))
            lines.append("")
            lines.append(
                mark_assumed(
                    "No sufficiently relevant content was identified in the protocol "
                    "for this SAP header."
                )
            )
            lines.append("")
            lines.append(mark_assumed("**Protocol source:** Not Applicable"))
            lines.append("")
            continue

        lines.append(mark_assumed(f"**Protocol source:** {content.source_refs}"))
        lines.append("")
        body = (content.protocol_text or "").strip()

        # Cross-reference notes (no re-copy of protocol text already used)
        if body.startswith("[[CROSS_REF]]"):
            rest = body[len("[[CROSS_REF]]") :]
            note, _, remainder = rest.partition("\n\n")
            lines.append(mark_assumed(f"**Cross-reference:** {note.strip()}"))
            lines.append("")
            body = remainder.strip()
            if not body:
                continue

        lines.append("### Protocol text (verbatim)")
        lines.append("")
        if body:
            lines.extend(emit_colored_protocol_body(body))
            lines.append("")
        else:
            lines.append(
                mark_assumed("_No protocol body text available for the mapped section._")
            )
            lines.append("")

    lines.append("---")
    lines.append("")
    lines.append(
        mark_assumed(
            "*End of SAP source document. Verbatim excerpts (black) are for source "
            "tracing; blue text indicates system assumptions. Final SAP language "
            "should be reviewed by a qualified statistician and medical writer.*"
        )
    )
    lines.append("")
    return "\n".join(lines)
