# SAP Source Document Studio

Streamlit application that turns an uploaded clinical protocol into a structured **Statistical Analysis Plan (SAP) source document** using a **locked FDA-standard header list** (`SAP.txt`).

## Features

- Upload protocol (PDF / TXT / MD)
- Validate & confirm fixed FDA SAP headers
- Deterministic protocol→SAP mapping (TF-IDF)
- Optional OpenAI refinement (`temperature=0`)
- Export **PDF** and/or **Word (.docx)** (+ Markdown & audit JSON)

## Quick start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# optional but recommended for refinement
cp .env.example .env   # then edit OPENAI_API_KEY

streamlit run app.py
```

Open the local URL Streamlit prints (usually http://localhost:8501).

## Documentation

| Doc | Audience |
| --- | --- |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | End users — step-by-step UI walkthrough |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Engineers — system design & data flow |

## CLI (optional, no UI)

```bash
python -m sap_framework.cli \
  --protocol CDISC_Pilot_Study.pdf \
  --headers SAP.txt \
  --output SAP_Source_Document.md \
  --audit sap_audit.json
```

## Project layout

```
app.py                 # Streamlit wizard
SAP.txt                # Locked FDA SAP headers (do not treat as user upload)
sap_framework/         # Parse, map, extract, refine, export
docs/                  # Architecture + user guide
CDISC_Pilot_Study.pdf  # Sample protocol for the pilot case study
```

## Notes

- `SAP.txt` is application-owned and confirmed by the user, not uploaded per case.
- Outputs are source drafts for case-study / authoring workflows — not final regulatory submissions without human review.
