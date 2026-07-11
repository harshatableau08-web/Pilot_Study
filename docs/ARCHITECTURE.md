# Architecture — SAP Source Document Studio

## 1. Purpose

Convert an uploaded clinical protocol into a structured **Statistical Analysis Plan (SAP) source document** using a **locked FDA-standard header list** (`SAP.txt`). Users confirm headers, optionally refine wording with OpenAI, and download **PDF** and/or **Word** outputs.

## 2. High-level architecture

```text
┌─────────────────────────────────────────────────────────────────┐
│                     Streamlit UI (app.py)                        │
│  Step1 Upload → Step2 Confirm SAP.txt → Step3 Configure → Step4 │
└─────────────┬───────────────────┬───────────────────┬───────────┘
              │                   │                   │
              ▼                   ▼                   ▼
     ┌────────────────┐  ┌─────────────────┐  ┌──────────────────┐
     │  validators.py │  │   pipeline.py   │  │ openai_refiner.py│
     │ protocol check │  │ parse → map →   │  │ Chat Completions │
     │ SAP.txt check  │  │ extract → MD    │  │ temperature = 0  │
     └────────────────┘  └────────┬────────┘  └────────┬─────────┘
                                  │                    │
                                  └─────────┬──────────┘
                                            ▼
                                   ┌─────────────────┐
                                   │  exporters.py   │
                                   │  PDF + DOCX     │
                                   └─────────────────┘
```

## 3. Components

| Layer | Module | Responsibility |
| --- | --- | --- |
| UI | `app.py` | Multi-step wizard, session state, downloads |
| Validation | `sap_framework/validators.py` | Protocol upload checks; locked `SAP.txt` validation |
| Parse | `sap_framework/protocol_parser.py` | PDF/text → numbered sections + page numbers + attachments |
| Map | `sap_framework/mapper.py` | TF-IDF cosine similarity + clinical keyword expansions |
| Extract | `sap_framework/extractor.py` | Concise summaries, quotes, Not Applicable rules |
| Generate | `sap_framework/generator.py` | Deterministic Markdown SAP |
| Refine | `sap_framework/openai_refiner.py` | OpenAI JSON refinement of section drafts |
| Export | `sap_framework/exporters.py` | Markdown → PDF (ReportLab) / DOCX (python-docx) |
| Orchestration | `sap_framework/pipeline.py` | End-to-end run + SHA-256 fingerprint + audit JSON |
| Standard | `SAP.txt` | **Immutable** FDA SAP outline for this application |

## 4. Data flow

1. User uploads protocol bytes → temp file on disk.
2. App loads **fixed** `SAP.txt`, validates structure, shows headers, requires explicit confirmation.
3. User selects export formats (PDF / Word) and OpenAI options.
4. Pipeline:
   - Parse protocol sections
   - Map each SAP header → top protocol sections
   - Extract summaries + quotes
   - Render Markdown
5. If OpenAI enabled: batch-refine sections (`temperature=0`, JSON schema), preserve header order/titles.
6. Export selected binaries; offer Markdown + audit JSON downloads.

## 5. Design decisions

### Locked SAP headers
`SAP.txt` is treated as an FDA standard artifact. Users **do not upload** headers; they only **confirm** them. This keeps output structure consistent across case studies.

### Hybrid extraction (deterministic + LLM)
- **Deterministic path** ensures reproducibility (fingerprint) and works offline.
- **OpenAI path** improves regulatory readability without changing the header skeleton.
- Refinement uses protocol excerpts + draft summaries; model must not invent sections.

### Export strategy
Markdown is the canonical intermediate. PDF/DOCX are renderings of that Markdown for stakeholder distribution.

## 6. Security & configuration

| Concern | Approach |
| --- | --- |
| API key | Prefer `OPENAI_API_KEY` env var; optional session input (not persisted to disk) |
| Uploads | Type/size checks; temp files for processing |
| Secrets | Never commit `.env`; see `.env.example` |
| Regulatory use | Outputs are **source drafts** — require statistician / medical writer review |

## 7. Deployment sketch

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export OPENAI_API_KEY=sk-...
streamlit run app.py
```

For shared hosting: run behind HTTPS, inject `OPENAI_API_KEY` via secrets manager, restrict upload size at reverse proxy.

## 8. Extension points

- Swap TF-IDF for embedding models while keeping the same mapper interface
- Add eCTD packaging or controlled vocabulary checks
- Persist runs to a study workspace / audit trail database
- Multi-protocol batch mode for portfolio case studies
