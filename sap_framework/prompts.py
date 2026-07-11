"""LLM prompt template for optional generative SAP drafting (temperature=0)."""

SAP_EXTRACTION_PROMPT = """You are an expert statistical programmer and regulatory documentation analyst.

Your task is to generate a structured Statistical Analysis Plan (SAP) source document
by extracting relevant content from a clinical protocol.

INPUTS:
1. Full protocol text (provided below)
2. SAP header list (provided below)

OUTPUT REQUIREMENTS:
- For each SAP header, copy the most relevant protocol content VERBATIM (as-is).
- Include section numbers and page numbers when available.
- Include 1–2 quoted lines from the protocol for cross-reference.
- Do NOT paraphrase or summarize the protocol body; paste the source text unchanged.
- Maintain strict SAP structure using the provided headers.
- If a header has no corresponding protocol content, mark it as “Not Applicable”.
- Ensure consistent formatting across all sections.
- Output must be deterministic and reproducible.

PROCESS:
1. Parse the protocol into sections.
2. Map SAP headers to protocol sections using semantic similarity.
3. Copy relevant protocol text as-is under each SAP header.
4. Generate a structured SAP document in Markdown.

Now begin.

=== PROTOCOL START ===
{protocol_text}
=== PROTOCOL END ===

=== SAP HEADERS START ===
{sap_headers}
=== SAP HEADERS END ===
"""


def build_prompt(protocol_text: str, sap_headers: str) -> str:
    return SAP_EXTRACTION_PROMPT.format(
        protocol_text=protocol_text.strip(),
        sap_headers=sap_headers.strip(),
    )
