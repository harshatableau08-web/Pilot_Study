#!/usr/bin/env python3
"""CLI for SAP source document generation from a clinical protocol."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Allow running as `python -m sap_framework.cli` or `python sap_framework/cli.py`
if __name__ == "__main__" and __package__ is None:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sap_framework.pipeline import generate_sap, write_audit_json


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Generate a structured Statistical Analysis Plan (SAP) source document "
            "by mapping SAP headers to clinical protocol sections."
        )
    )
    parser.add_argument(
        "--protocol",
        "-p",
        required=True,
        help="Path to protocol PDF or plain-text file",
    )
    parser.add_argument(
        "--headers",
        "-H",
        required=True,
        help="Path to SAP headers text file (one header per line)",
    )
    parser.add_argument(
        "--output",
        "-o",
        default="SAP_Source_Document.md",
        help="Output Markdown path (default: SAP_Source_Document.md)",
    )
    parser.add_argument(
        "--audit",
        default=None,
        help="Optional JSON audit trail path (mapping scores + quotes)",
    )
    parser.add_argument(
        "--prompt-out",
        default=None,
        help="Optional path to write the LLM prompt (for temperature=0 drafting)",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=3,
        help="Max protocol sections mapped per SAP header (default: 3)",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=0.05,
        help="Minimum cosine similarity to keep a mapping (default: 0.05)",
    )
    args = parser.parse_args(argv)

    result = generate_sap(
        args.protocol,
        args.headers,
        top_k=args.top_k,
        min_score=args.min_score,
    )

    out = Path(args.output)
    out.write_text(result["markdown"], encoding="utf-8")

    if args.audit:
        write_audit_json(result, args.audit)

    if args.prompt_out:
        Path(args.prompt_out).write_text(result["prompt"], encoding="utf-8")

    meta = result["meta"]
    print(f"Wrote {out}")
    print(
        f"Protocol sections: {meta['n_protocol_sections']} | "
        f"SAP headers: {meta['n_headers']} | "
        f"Applicable: {meta['n_applicable']} | "
        f"Fingerprint: {result['fingerprint'][:16]}…"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
