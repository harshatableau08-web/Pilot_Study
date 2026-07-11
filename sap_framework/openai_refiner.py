"""Fast OpenAI mapping validation — compact payloads, one/few API calls."""

from __future__ import annotations

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .models import SapSectionContent

REFINE_SYSTEM = (
    "Validate SAP header to protocol mappings. "
    "Return ONLY compact JSON: "
    '{"sections":[{"h":"<exact header>","a":true|false,"n":"<optional short note>"}]}. '
    "Keep headers exact. Prefer the given mapping unless clearly wrong. No protocol rewrites."
)

REFINE_USER_TEMPLATE = """Protocol: {protocol_name} | Study: {study_id}
Validate these mappings. Return compact JSON only.

{drafts_json}
"""

# Skip API when deterministic match is already usable
_SKIP_API_MIN_SCORE = 0.14


def _best_score(content: SapSectionContent) -> float:
    if not content.sources:
        return 0.0
    return max(m.score for m in content.sources)


def _section_to_slim(content: SapSectionContent) -> Dict[str, Any]:
    top = content.sources[:1]
    mapped = ""
    if top:
        m = top[0]
        mapped = f"{m.section.number} {m.section.title} ({m.score:.2f})"
    return {
        "h": content.header.title,
        "a": content.applicable,
        "s": mapped or content.source_refs,
    }


def _needs_api_validation(content: SapSectionContent) -> bool:
    """Send only N/A or weak matches — confident hits stay local."""
    if not content.applicable:
        return True
    return _best_score(content) < _SKIP_API_MIN_SCORE


def _parse_response(raw: str) -> Dict[str, Dict[str, Any]]:
    raw = (raw or "").strip()
    # Extract JSON object if model wrapped extra text
    if not raw.startswith("{"):
        m = re.search(r"\{.*\}", raw, re.S)
        if m:
            raw = m.group(0)
    parsed = json.loads(raw)
    items = parsed.get("sections") or parsed.get("data") or []
    if isinstance(items, dict):
        items = list(items.values())
    out: Dict[str, Dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        header = str(item.get("h") or item.get("header") or "").strip()
        if not header:
            continue
        applicable = item.get("a", item.get("applicable"))
        note = str(item.get("n") or item.get("mapping_note") or "").strip()
        source_refs = str(item.get("source_refs") or item.get("s") or "").strip()
        out[header.lower()] = {
            "header": header,
            "applicable": bool(applicable) if applicable is not None else True,
            "mapping_note": note,
            "source_refs": source_refs,
        }
    return out


def _call_batch(
    client: Any,
    model: str,
    protocol_name: str,
    study_id: str,
    batch: List[Dict[str, Any]],
) -> Tuple[Dict[str, Dict[str, Any]], int]:
    import time

    user = REFINE_USER_TEMPLATE.format(
        protocol_name=protocol_name,
        study_id=study_id,
        drafts_json=json.dumps(batch, ensure_ascii=True, separators=(",", ":")),
    )
    last_err: Optional[Exception] = None
    for attempt in range(3):
        try:
            response = client.chat.completions.create(
                model=model,
                temperature=0,
                max_tokens=3500,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": REFINE_SYSTEM},
                    {"role": "user", "content": user},
                ],
            )
            tokens = response.usage.total_tokens if response.usage else 0
            raw = response.choices[0].message.content or "{}"
            return _parse_response(raw), int(tokens or 0)
        except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
            last_err = exc
            continue
        except Exception as exc:
            # Retry transient network / connection failures
            name = type(exc).__name__
            msg = str(exc).lower()
            transient = (
                "connection" in name.lower()
                or "timeout" in name.lower()
                or "connection" in msg
                or "timeout" in msg
                or "temporarily" in msg
            )
            last_err = exc
            if transient and attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise RuntimeError(
                f"OpenAI connection failed after retries: {exc}. "
                "Check network access to api.openai.com, API key, and try again."
            ) from exc
    raise RuntimeError(f"OpenAI validation failed to return valid JSON: {last_err}")


def refine_with_openai(
    contents: Sequence[SapSectionContent],
    *,
    protocol_name: str,
    study_id: Optional[str] = None,
    api_key: Optional[str] = None,
    model: str = "gpt-4o-mini",
    batch_size: int = 30,
    max_workers: int = 3,
    validate_all: bool = False,
) -> Dict[str, Any]:
    """
    Fast mapping validation.

    - No verbatim protocol bodies sent to the API
    - High-confidence mappings skipped
    - Compact JSON + parallel small batches
    """
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError(
            "openai package is not installed. Run: pip install openai"
        ) from exc

    key = api_key or os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError(
            "OpenAI API key missing. Set OPENAI_API_KEY or enter a key in the app."
        )

    # Explicit timeout helps surface slow/proxy issues instead of hanging forever
    client = OpenAI(api_key=key, timeout=60.0, max_retries=2)
    study = study_id or "N/A"

    slim_all = [_section_to_slim(c) for c in contents]
    if validate_all:
        to_validate = slim_all
    else:
        to_validate = [
            _section_to_slim(c)
            for c in contents
            if _needs_api_validation(c)
        ]

    refined_by_header: Dict[str, Dict[str, Any]] = {}
    total_tokens = 0
    api_batches = 0

    if to_validate:
        # Prefer a single call when small enough
        if len(to_validate) <= batch_size:
            batches = [to_validate]
        else:
            batches = [
                to_validate[i : i + batch_size]
                for i in range(0, len(to_validate), batch_size)
            ]
        api_batches = len(batches)

        if len(batches) == 1:
            got, tokens = _call_batch(client, model, protocol_name, study, batches[0])
            refined_by_header.update(got)
            total_tokens += tokens
        else:
            with ThreadPoolExecutor(max_workers=min(max_workers, len(batches))) as pool:
                futures = [
                    pool.submit(_call_batch, client, model, protocol_name, study, b)
                    for b in batches
                ]
                for fut in as_completed(futures):
                    got, tokens = fut.result()
                    refined_by_header.update(got)
                    total_tokens += tokens

    merged: List[Dict[str, Any]] = []
    for c in contents:
        key = c.header.title.lower()
        item = refined_by_header.get(key)
        protocol_text = c.protocol_text
        applicable = c.applicable
        source_refs = c.source_refs
        mapping_note = ""
        if item:
            applicable = bool(item.get("applicable", c.applicable))
            if item.get("source_refs"):
                # Only override refs if model returned a useful non-score string
                sr = item["source_refs"]
                if "Section" in sr or sr == "Not Applicable":
                    source_refs = sr
            mapping_note = str(item.get("mapping_note") or "").strip()
            if not applicable:
                protocol_text = ""
                source_refs = source_refs if source_refs != "Not Applicable" else "Not Applicable"
                if not source_refs:
                    source_refs = "Not Applicable"
        merged.append(
            {
                "header": c.header.title,
                "applicable": applicable,
                "protocol_text": protocol_text if applicable else "",
                "quotes": c.quotes if applicable else [],
                "source_refs": source_refs,
                "mapping_note": mapping_note,
            }
        )

    markdown = render_refined_markdown(
        merged,
        protocol_name=protocol_name,
        study_id=study_id,
        generator=f"sap_framework (verbatim) + OpenAI validate ({model})",
    )
    return {
        "markdown": markdown,
        "sections": merged,
        "model": model,
        "total_tokens": total_tokens,
        "api_batches": api_batches,
        "validated_count": len(to_validate),
        "skipped_confident": len(contents) - len(to_validate),
    }


def render_refined_markdown(
    sections: Sequence[Dict[str, Any]],
    *,
    protocol_name: str,
    study_id: Optional[str] = None,
    generator: str = "sap_framework (verbatim) + OpenAI",
) -> str:
    from datetime import datetime, timezone

    from .formatting import emit_colored_protocol_body, mark_assumed
    from .sap_outline import assign_section_numbers

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    titles = [str(s.get("header", "")).strip() for s in sections]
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

    for s in sections:
        title = str(s.get("header", "")).strip()
        num = numbers.get(title, "")
        heading = f"{num} {title}".strip() if num else title
        lines.append(f"## {heading}")
        lines.append("")
        if not s.get("applicable"):
            lines.append(mark_assumed("**Status:** Not Applicable"))
            lines.append("")
            note = s.get("mapping_note") or (
                "No sufficiently relevant content was identified in the protocol "
                "for this SAP header."
            )
            lines.append(mark_assumed(str(note)))
            lines.append("")
            lines.append(
                mark_assumed(
                    f"**Protocol source:** {s.get('source_refs') or 'Not Applicable'}"
                )
            )
            lines.append("")
            continue

        lines.append(
            mark_assumed(f"**Protocol source:** {s.get('source_refs') or 'See protocol'}")
        )
        lines.append("")
        if s.get("mapping_note"):
            lines.append(mark_assumed(f"*Mapping note:* {s['mapping_note']}"))
            lines.append("")

        body = str(s.get("protocol_text") or "").strip()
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
        # Intentionally omit quote echoes — full verbatim body is already included.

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
