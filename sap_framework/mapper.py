"""Deterministic SAP-header → protocol-section mapping via TF-IDF cosine similarity."""

from __future__ import annotations

import re
from typing import Dict, List, Sequence

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .models import MappedSource, ProtocolSection, SapHeader

# Curated synonym / keyword expansions — deterministic boosts for clinical SAP mapping.
# Keys are lowercase substrings of SAP headers; values are extra query terms.
_KEYWORD_EXPANSIONS: Dict[str, List[str]] = {
    "introduction": ["background", "rationale", "xanomeline", "alzheimer", "muscarinic"],
    "primary objective": [
        "primary objectives",
        "primary efficacy",
        "adas-cog",
        "cibic",
        "efficacy analyses",
    ],
    "secondary objective": ["secondary objectives", "secondary efficacy", "npi", "dad"],
    "study objectives": ["objectives", "endpoints", "study objectives"],
    "statistical methods": [
        "statistical methodology",
        "anova",
        "ancova",
        "locf",
        "one-sided",
    ],
    "data analysis general": [
        "general considerations",
        "baseline",
        "definitions",
    ],
    "general definitions": ["definitions", "general considerations", "baseline"],
    "visit windows": [
        "times of analyses",
        "visit window",
        "schedule of events",
        "week 0",
        "endpoint",
    ],
    "multiple assessments": [
        "times of analyses",
        "multiple",
        "locf",
        "endpoint",
        "postrandomization",
    ],
    "issues resolved": [
        "computed total score",
        "missing",
        "locf",
        "analysis datasets",
        "statistical methodology",
        "efficacy variables to be analyzed",
    ],
    "analysis sets": [
        "qualifications for analysis",
        "analysis population",
        "included in all analyses",
        "baseline measurement",
    ],
    "subgroups": ["subgroup analyses", "age", "gender", "mmse", "apo e"],
    "subject disposition": ["patient disposition", "discontinuations", "disposition"],
    "demographic": ["demographics", "baseline", "patient characteristics"],
    "medical history": ["medical history", "disease diagnostic", "inclusion", "exclusion"],
    "treatments": ["concomitant therapy", "dosage", "administration", "rescue"],
    "exposure": ["compliance", "dosage", "administration", "time at risk"],
    "prior, concomitant": [
        "concomitant therapy",
        "prior",
        "medication",
        "chloral",
        "zolpidem",
    ],
    "concomitant": ["concomitant therapy", "medication", "permitted"],
    "key secondary": ["secondary", "npi-x", "efficacy"],
    "secondary objectives": ["secondary objectives", "efficacy variables"],
    "secondary endpoint": [
        "efficacy variables to be analyzed",
        "secondary",
        "adas-cog",
        "npi",
        "dad",
        "cibic",
    ],
    "statistical hypothesis": [
        "statistical methodology",
        "one-sided justification",
        "hypothesis",
        "p-value",
        "anova",
        "ancova",
    ],
    "safety analyses": ["safety analyses", "adverse event", "clinical adverse"],
    "safety": ["safety analyses", "adverse event", "clinical adverse"],
    "treatment exposure": [
        "compliance",
        "dosage",
        "administration",
        "exposure",
        "tts",
        "study extensions",
    ],
    "exposure to study": ["compliance", "dosage", "administration", "exposure"],
    "adverse events": ["adverse event", "clinical adverse", "serious adverse", "deaths"],
    "deaths": ["death", "serious adverse", "adverse event"],
    "laboratory": [
        "clinical laboratory tests",
        "laboratory tests",
        "laboratory measures",
        "clinical chemistry",
        "hematology",
    ],
    "analysis of the primary": [
        "primary objectives",
        "primary efficacy",
        "adas-cog",
        "cibic+",
        "statistical methodology",
    ],
    "analysis of secondary": [
        "secondary objectives",
        "secondary efficacy",
        "npi",
        "dad",
    ],
    "analysis of the key": ["secondary objectives", "npi", "efficacy criteria"],
    "ecg": ["cardiovascular", "ecg", "ambulatory", "12-lead", "echocardiograph"],
    "echocardiographic": ["cardiovascular", "ecg", "ambulatory"],
    "vital signs": ["vital sign", "blood pressure", "pulse"],
    "ophthalmology": ["ophthalmolog", "eye", "vision"],
    "neurophysiological": ["neurophysiolog", "eeg"],
    "questionnaire": [
        "survey",
        "questionnaire",
        "acceptability",
        "npi",
        "mmse",
        "attachment",
    ],
    "neurologic examination": ["neurologic", "neurological", "mmse", "examination"],
    "acceptability": [
        "acceptability",
        "palatability",
        "tts acceptability",
        "survey",
        "attachment lzzt.9",
    ],
    "palatability": ["acceptability", "palatability", "tts acceptability", "survey"],
    "pharmacokinetic": ["pharmacokinetic", "plasma concentration", "pk"],
    "accumulation": ["accumulation", "pharmacokinetic", "plasma"],
    "age and weight": [
        "weight",
        "age",
        "population pharmacokinetic",
        "patient characteristics",
    ],
    "dosing methods": ["dosage", "administration", "tts", "dosing"],
    "pk/pd": ["pharmacokinetic/pharmacodynamic", "pk/pd", "population pharmacokinetic"],
    "pd and pk": ["pharmacokinetic/pharmacodynamic", "pharmacodynamic"],
    "subject-reported": ["patient-reported", "caregiver", "npi", "dad", "acceptability"],
    "interim analysis": [
        "interim efficacy analyses",
        "interim safety analyses",
        "interim efficacy",
        "interim safety",
    ],
    "sample size": ["sample size", "power", "enrollment"],
}


def normalize_header_title(title: str) -> str:
    """
    Normalize noisy SAP outline labels (glued words, CamelCase, punctuation).
    Examples: 'Statisticalmethods' → 'Statistical methods'; 'SafetyAnalyses' → 'Safety Analyses'
    """
    t = title.strip()
    t = re.sub(r"[_/]+", " ", t)
    # Insert space before CamelCase boundaries
    t = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", t)
    t = re.sub(r"(?i)\bofthe\b", "of the", t)
    t = re.sub(r"(?i)\bandthe\b", "and the", t)
    # Insert space between glued lowercase dictionary-like joins when trailing known tokens
    for token in (
        "methods",
        "analyses",
        "analysis",
        "objectives",
        "objective",
        "endpoints",
        "endpoint",
        "information",
        "definitions",
        "characteristics",
        "disposition",
        "questionnaire",
        "examination",
        "calculation",
        "outcomes",
        "therapies",
        "medication",
        "compliance",
    ):
        t = re.sub(rf"(?i)([a-z])({token})\b", rf"\1 \2", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s\-/+]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _expand_query(header_title: str) -> str:
    base = _normalize(normalize_header_title(header_title))
    extras: List[str] = []
    for key, terms in _KEYWORD_EXPANSIONS.items():
        if key in base:
            extras.extend(terms)
    return base + " " + " ".join(extras)


def _section_document(section: ProtocolSection) -> str:
    # Weight title/number more heavily by repetition
    head = f"{section.number} {section.title} {section.title} {section.title}"
    body = section.text[:5000]
    return _normalize(f"{head} {body}")


def _title_boost(header_title: str, section: ProtocolSection) -> float:
    """Deterministic boost when SAP header aligns with protocol section title."""
    h = _normalize(normalize_header_title(header_title))
    t = _normalize(section.title)
    if not h or not t:
        return 0.0
    if h == t:
        return 0.85
    # Strip trailing plural / parenthetical noise
    h2 = re.sub(r"\(.*?\)", "", h).strip()
    t2 = re.sub(r"\(.*?\)", "", t).strip()
    if h2 == t2:
        return 0.85
    # Avoid weak substring hits like "objective" ⊂ "primary objectives" for broad headers
    if len(h2) >= 12 and (h2 in t2 or t2 in h2):
        return 0.55
    # Explicit high-value clinical alignments (exact title targets only)
    aliases = {
        "statistical methods": ["statistical methodology"],
        "data analysis general information": ["general considerations"],
        "general definitions": ["general considerations"],
        "primary objective": ["primary objectives"],
        "secondary objective": ["secondary objectives"],
        "study objectives and endpoints": ["objectives"],
        "laboratory data": ["clinical laboratory tests"],
        "statistical hypothesis, model, and method of analysis": [
            "statistical methodology",
            "one-sided justification",
        ],
        "issues resolved in the analysis datasets": [
            "statistical methodology",
            "efficacy variables to be analyzed",
        ],
        "secondary endpoint": ["efficacy variables to be analyzed"],
        "visit windows": ["times of analyses"],
        "analysis sets": ["qualifications for analysis"],
        "subject disposition, demographics and other baseline characteristics": [
            "demographics and patient characteristics measured at baseline",
        ],
        "subject disposition": ["patient disposition criteria"],
        "background and demographic characteristics": [
            "demographics and patient characteristics measured at baseline",
        ],
        "medical history": ["disease diagnostic criteria"],
        "interim analysis": ["interim efficacy analyses", "interim safety analyses"],
        "analysis of the primary objective": ["statistical methodology"],
        "analysis of the key secondary objective": ["statistical methodology"],
        "analysis of secondary objectives": ["statistical methodology"],
        "pharmacokinetic endpoints": ["pharmacokinetic/pharmacodynamic analyses"],
    }
    for key, targets in aliases.items():
        if key == h2 or (len(key) >= 10 and key in h2):
            for tgt in targets:
                if t2 == tgt:
                    return 0.8
                # Allow mild containment only when target is long enough to be specific
                if len(tgt) >= 18 and (tgt in t2 or t2 in tgt):
                    return 0.7
    # Token overlap Jaccard
    ht = set(h2.split())
    tt = set(t2.split())
    if not ht or not tt:
        return 0.0
    j = len(ht & tt) / len(ht | tt)
    if j >= 0.6:
        return 0.35 * j
    return 0.0


def map_headers_to_sections(
    headers: Sequence[SapHeader],
    sections: Sequence[ProtocolSection],
    *,
    top_k: int = 3,
    min_score: float = 0.05,
) -> Dict[int, List[MappedSource]]:
    """
    Map each SAP header to the top-k most similar protocol sections.

    Deterministic: fixed TF-IDF analyzer, sorted stable ties by section number,
    plus explicit title-match boosts.
    """
    if not sections:
        return {h.index: [] for h in headers}

    docs = [_section_document(s) for s in sections]
    queries = [_expand_query(h.title) for h in headers]

    vectorizer = TfidfVectorizer(
        ngram_range=(1, 2),
        min_df=1,
        max_df=0.98,
        sublinear_tf=True,
        norm="l2",
    )
    matrix = vectorizer.fit_transform(docs + queries)
    doc_matrix = matrix[: len(docs)]
    query_matrix = matrix[len(docs) :]

    sims = cosine_similarity(query_matrix, doc_matrix)

    mapping: Dict[int, List[MappedSource]] = {}
    for qi, header in enumerate(headers):
        scores = np.array(sims[qi], dtype=float)
        for i, section in enumerate(sections):
            boost = _title_boost(header.title, section)
            if boost:
                scores[i] = min(1.0, max(scores[i], boost) + 0.05 * boost)

        # Prefer higher score, then stable section number (specificity handled later)
        ranked_idx = sorted(
            range(len(sections)),
            key=lambda i: (-scores[i], sections[i].number),
        )
        chosen: List[MappedSource] = []
        chosen_nums: List[str] = []
        for i in ranked_idx[: top_k * 5]:
            score = float(scores[i])
            if score < min_score:
                continue
            # Drop obvious TOC/false sections with almost no body unless title-boosted
            if len(sections[i].text) < 80 and _title_boost(header.title, sections[i]) < 0.5:
                continue
            num = sections[i].number
            # Skip ancestor/descendant duplicates in the shortlist — keep first (best)
            if any(
                num == c or num.startswith(c + ".") or c.startswith(num + ".")
                for c in chosen_nums
            ):
                continue
            chosen.append(MappedSource(section=sections[i], score=score))
            chosen_nums.append(num)
            if len(chosen) >= top_k:
                break
        mapping[header.index] = chosen
    return mapping


def best_score(sources: List[MappedSource]) -> float:
    return max((s.score for s in sources), default=0.0)
