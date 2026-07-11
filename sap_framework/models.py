"""Shared data models for the SAP generation pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass(frozen=True)
class ProtocolSection:
    """A parsed protocol section with provenance."""

    number: str
    title: str
    page_start: int
    page_end: int
    text: str
    tables: tuple = ()  # tuple of dicts {caption, rows, page}

    @property
    def label(self) -> str:
        return f"{self.number} {self.title}".strip()


@dataclass(frozen=True)
class SapHeader:
    """One SAP outline header (as provided by the user)."""

    index: int
    title: str
    level: int = 1  # 1 = top-level; reserved for future nesting


@dataclass
class MappedSource:
    """A protocol section matched to an SAP header."""

    section: ProtocolSection
    score: float


@dataclass
class SapSectionContent:
    """Extracted content for one SAP header."""

    header: SapHeader
    applicable: bool
    summary: str
    protocol_text: str = ""  # Verbatim protocol excerpt(s)
    quotes: List[str] = field(default_factory=list)
    sources: List[MappedSource] = field(default_factory=list)
    source_refs: str = "Not Applicable"

    def format_source_refs(self) -> str:
        if not self.sources:
            return "Not Applicable"
        parts = []
        for m in self.sources:
            s = m.section
            page = (
                f"p. {s.page_start}"
                if s.page_start == s.page_end
                else f"pp. {s.page_start}–{s.page_end}"
            )
            parts.append(f"Section {s.number} ({page})")
        seen = set()
        unique = []
        for p in parts:
            if p not in seen:
                seen.add(p)
                unique.append(p)
        return "; ".join(unique)
