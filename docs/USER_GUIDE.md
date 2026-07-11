# End-user guide — SAP Source Document Studio

This guide walks through the Streamlit application UI from first open to downloaded SAP documents.

## Before you start

1. Install dependencies and start the app:

```bash
cd Pilot_Study
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

2. (Recommended) Set your OpenAI key:

```bash
export OPENAI_API_KEY=sk-your-key
```

You can also paste the key in Step 3 of the UI.

3. Have your **clinical protocol** ready (PDF preferred).  
   You do **not** upload SAP headers — `SAP.txt` is the locked FDA standard outline.

---

## UI overview

The home screen shows:

- **Brand / purpose** — Protocol → SAP conversion
- **4-step stepper** — Upload → Confirm headers → Configure → Generate
- **Capability pills** — locked headers, deterministic mapping, OpenAI, PDF/DOCX

Work top to bottom. The stepper highlights your current step.

---

## Step 1 — Upload protocol

**Goal:** Provide the protocol for your case study.

1. Click the upload area (or drag-and-drop).
2. Select a `.pdf`, `.txt`, or `.md` file (max 80 MB).
3. Wait for the green confirmation (filename + size).
4. Click **Continue**.

**Validation you may see**

| Message | Meaning |
| --- | --- |
| Unsupported file type | Use PDF or text only |
| Too small / too large | File size outside limits |
| Not a valid PDF | Extension is `.pdf` but content is not |

---

## Step 2 — Validate & confirm FDA SAP headers

**Goal:** Review the locked outline and explicitly confirm it.

1. Read the validation banner (header count + fingerprint).
2. Scroll the numbered header list (from `SAP.txt`).
3. Check any yellow warnings (duplicates, missing core topics).
4. Tick the confirmation checkbox:  
   *“I confirm these FDA SAP headers are correct…”*
5. Click **Confirm & continue**.

**Notes**

- Headers cannot be edited in the UI (by design).
- **Back** returns to upload without losing the confirmation state until you start over.

---

## Step 3 — Configure output

**Goal:** Choose formats and refinement.

1. **Output formats**
   - Enable **PDF document** and/or **Word document (.docx)**
   - Markdown preview/download is always available later
2. **OpenAI refinement**
   - Leave **on** for polished regulatory wording (recommended)
   - Turn **off** for deterministic-only extraction (no API call)
3. If refinement is on:
   - Enter/confirm **OpenAI API key**
   - Select a **model** (default `gpt-4o-mini`)
4. Click **Generate SAP**

---

## Step 4 — Generate & download

**Goal:** Produce and take away the SAP source document.

1. Watch the progress bar:
   - Parse & map
   - Build draft
   - Refine (if enabled)
   - Export
2. Review summary stats:
   - Applicable vs total headers
   - Protocol section count
   - Content fingerprint
3. Download what you need:
   - **PDF**
   - **Word**
   - **Markdown** (canonical text)
   - **Audit JSON** (mapping scores / provenance)
4. Scroll the on-screen **Preview** to spot-check sections.
5. Use **Start over** for a new protocol, or **Back to configuration** to change formats/model and regenerate.

---

## How to read the output

Each SAP section follows the fixed header and typically includes:

- **Protocol source** — section numbers and pages
- **Summary** — concise extraction (refined if OpenAI was used)
- **Quotes** — 1–2 protocol lines for cross-reference
- **Not Applicable** — no sufficient protocol content for that FDA header

Treat the file as a **source draft**. A statistician / medical writer should review before regulatory use.

---

## Typical case-study path (5 minutes)

1. Upload `CDISC_Pilot_Study.pdf` (or your protocol).
2. Confirm all SAP headers.
3. Enable PDF + Word; keep OpenAI on; use `gpt-4o-mini`.
4. Generate → download PDF and DOCX for your write-up.
5. Attach audit JSON if your reviewer wants traceability.

---

## Troubleshooting

| Issue | What to try |
| --- | --- |
| Generate disabled in Step 3 | Add API key, or turn off OpenAI refinement |
| OpenAI error | Check key, billing, and model name |
| Empty / weak sections | Protocol may lack that topic → expect Not Applicable |
| PDF upload fails | Re-export protocol as a standard PDF |
| App won’t start | Activate venv; `pip install -r requirements.txt` |

---

## Privacy reminder

- Protocol files are written to a temporary path for processing.
- API keys entered in the UI stay in session memory only.
- Do not commit protocols or `.env` files to public repositories.
