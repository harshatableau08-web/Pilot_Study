"""Map flat FDA SAP headers to hierarchical section numbers (Novartis-style SAP outline)."""

from __future__ import annotations

import re
from typing import Dict, List, Sequence, Tuple

# Canonical outline from the Output Template Sample (Novartis SAP style)
_CANONICAL: List[Tuple[str, str]] = [
    ("1", "Introduction"),
    ("1.1", "Study objectives and endpoints"),
    ("1.1.1", "Primary objective(s)"),
    ("1.1.2", "Secondary objective(s)"),
    ("2", "Statistical methods"),
    ("2.1", "Data analysis general information"),
    ("2.1.1", "General definitions"),
    ("2.1.2", "Visit windows"),
    ("2.1.3", "Multiple assessments within visit windows"),
    ("2.1.4", "Issues resolved in the analysis datasets"),
    ("2.2", "Analysis sets"),
    ("2.2.1", "Subgroups of interest"),
    ("2.3", "Subject disposition, demographics and other baseline characteristics"),
    ("2.3.1", "Subject disposition"),
    ("2.3.2", "Background and demographic characteristics"),
    ("2.3.3", "Medical history"),
    ("2.4", "Treatments (study treatment, rescue medication, concomitant therapies, compliance)"),
    ("2.4.1", "Exposure to study treatment / compliance / time at risk for AE"),
    ("2.4.2", "Prior, concomitant and post therapies"),
    ("2.5", "Analysis of the primary objective"),
    ("2.6", "Analysis of the key secondary objective"),
    ("2.7", "Analysis of secondary objectives"),
    ("2.7.1", "Secondary endpoint"),
    ("2.7.2", "Statistical hypothesis, model, and method of analysis"),
    ("2.8", "Safety Analyses"),
    ("2.8.1", "Treatment exposure"),
    ("2.8.2", "Adverse events (AEs) Deaths"),
    ("2.8.3", "Laboratory data"),
    ("2.8.4", "ECG and echocardiographic data"),
    ("2.8.5", "Vital signs"),
    ("2.8.6", "Ophthalmology Examination"),
    ("2.8.7", "Neurophysiological Examination"),
    ("2.8.8", "questionnaire"),
    ("2.8.9", "Neurologic examination questionnaire"),
    ("2.8.10", "Acceptability and palatability questionnaire"),
    ("2.9", "Pharmacokinetic endpoints"),
    ("2.9.1", "Accumulation ratio"),
    ("2.9.2", "Age and weight dependency"),
    ("2.9.3", "Comparison of dosing methods"),
    ("2.10", "PD and PK/PD analyses"),
    ("2.11", "Subject-reported outcomes"),
    ("2.12", "Interim analysis"),
    ("3", "Sample size calculation"),
]


def _norm(s: str) -> str:
    s = s.lower().strip()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def assign_section_numbers(titles: Sequence[str]) -> Dict[str, str]:
    """
    Map each SAP header title -> hierarchical number (e.g. '2.1.2').
    Falls back to sequential numbering when a title is not in the canonical outline.
    """
    canon_by_norm = {_norm(t): num for num, t in _CANONICAL}
    used_nums = set()
    out: Dict[str, str] = {}
    fallback = 1
    for title in titles:
        key = _norm(title)
        num = canon_by_norm.get(key)
        if not num:
            # fuzzy: substring match
            for ct, cnum in ((_norm(t), n) for n, t in _CANONICAL):
                if key in ct or ct in key:
                    num = cnum
                    break
        if not num or num in used_nums:
            num = f"A.{fallback}"
            fallback += 1
        used_nums.add(num)
        out[title] = num
    return out


def toc_entries(titles: Sequence[str]) -> List[Tuple[str, str]]:
    """Return ordered (number, title) for TOC generation."""
    nums = assign_section_numbers(titles)
    return [(nums[t], t) for t in titles]
