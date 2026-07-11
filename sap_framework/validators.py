"""Validate the fixed FDA-standard SAP header list (SAP.txt)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from .mapper import normalize_header_title
from .models import SapHeader
from .protocol_parser import load_sap_headers

# Expected FDA-style outline shape for this pilot (non-empty, unique after normalize)
_MIN_HEADERS = 20
_MAX_HEADERS = 80


@dataclass
class HeaderValidationResult:
    ok: bool
    headers: List[SapHeader]
    display_titles: List[str]
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    source_path: Optional[str] = None
    fingerprint: str = ""

    @property
    def count(self) -> int:
        return len(self.headers)


def validate_sap_headers(path: str | Path) -> HeaderValidationResult:
    """
    Load and validate the locked FDA SAP header file.

    Checks: file exists, non-empty, reasonable count, unique normalized titles,
    no blank-only content after filtering placeholders.
    """
    path = Path(path)
    warnings: List[str] = []
    errors: List[str] = []

    if not path.exists():
        return HeaderValidationResult(
            ok=False,
            headers=[],
            display_titles=[],
            errors=[f"SAP header file not found: {path}"],
            source_path=str(path),
        )

    raw_lines = path.read_text(encoding="utf-8").splitlines()
    if not any(line.strip() for line in raw_lines):
        return HeaderValidationResult(
            ok=False,
            headers=[],
            display_titles=[],
            errors=["SAP header file is empty."],
            source_path=str(path),
        )

    headers = load_sap_headers(path)
    if not headers:
        errors.append(
            "No usable SAP headers after filtering placeholders (e.g. 'title')."
        )

    if len(headers) < _MIN_HEADERS:
        errors.append(
            f"Expected at least {_MIN_HEADERS} SAP headers; found {len(headers)}."
        )
    if len(headers) > _MAX_HEADERS:
        warnings.append(
            f"Unusually large header list ({len(headers)}). Confirm this is the FDA standard outline."
        )

    seen = {}
    for h in headers:
        key = h.title.lower().strip()
        if key in seen:
            warnings.append(
                f"Duplicate header after normalization: “{h.title}” "
                f"(also “{seen[key]}”)."
            )
        else:
            seen[key] = h.title

    # Soft checks for core regulatory sections
    blob = " ".join(h.title.lower() for h in headers)
    for required in (
        "introduction",
        "primary objective",
        "statistical",
        "safety",
        "sample size",
        "interim",
    ):
        if required not in blob:
            warnings.append(
                f"Core topic “{required}” not detected in SAP headers — verify SAP.txt."
            )

    display = [h.title for h in headers]
    import hashlib

    fp = hashlib.sha256("\n".join(display).encode("utf-8")).hexdigest()[:16]

    return HeaderValidationResult(
        ok=len(errors) == 0,
        headers=headers,
        display_titles=display,
        warnings=warnings,
        errors=errors,
        source_path=str(path.resolve()),
        fingerprint=fp,
    )


def protocol_file_ok(filename: str, raw_bytes: bytes) -> tuple[bool, str]:
    """Basic upload validation for protocol documents."""
    name = filename.lower()
    if not name.endswith((".pdf", ".txt", ".md")):
        return False, "Unsupported file type. Upload a PDF or plain-text protocol (.pdf, .txt, .md)."
    if len(raw_bytes) < 200:
        return False, "File appears too small to be a clinical protocol."
    if len(raw_bytes) > 80 * 1024 * 1024:
        return False, "File exceeds 80 MB limit."
    if name.endswith(".pdf") and not raw_bytes.startswith(b"%PDF"):
        return False, "File extension is .pdf but content is not a valid PDF."
    return True, "Protocol file accepted."
