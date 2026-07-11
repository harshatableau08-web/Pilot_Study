"""
SAP Source Document Studio — Streamlit application.

Wizard:
  1. Upload protocol
  2. Validate & confirm FDA SAP headers (SAP.txt — locked)
  3. Choose outputs + OpenAI refinement
  4. Generate, preview, download PDF / Word
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import streamlit as st

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sap_framework.exporters import export_formats
from sap_framework.formatting import to_html_preview
from sap_framework.openai_refiner import refine_with_openai
from sap_framework.pipeline import generate_sap, write_audit_json
from sap_framework.validators import protocol_file_ok, validate_sap_headers

# Ensure latest module definitions after code edits (Streamlit long-lived process)
import importlib
import sap_framework.formatting as _formatting_mod
import sap_framework.exporters as _exporters_mod
import sap_framework.pdf_export as _pdf_export_mod
import sap_framework.openai_refiner as _openai_refiner_mod
import sap_framework.extractor as _extractor_mod
import sap_framework.mapper as _mapper_mod
import sap_framework.generator as _generator_mod
import sap_framework.pipeline as _pipeline_mod
importlib.reload(_formatting_mod)
importlib.reload(_mapper_mod)
importlib.reload(_extractor_mod)
importlib.reload(_generator_mod)
importlib.reload(_pdf_export_mod)
importlib.reload(_exporters_mod)
importlib.reload(_openai_refiner_mod)
importlib.reload(_pipeline_mod)
from sap_framework.exporters import export_formats  # noqa: F811
from sap_framework.openai_refiner import refine_with_openai  # noqa: F811
from sap_framework.pipeline import generate_sap, write_audit_json  # noqa: F811


SAP_HEADERS_PATH = ROOT / "SAP.txt"
APP_TITLE = "SAP Source Document Studio"
BRAND = "Protocol → SAP"


def _inject_css() -> None:
    st.markdown(
        """
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,560;9..144,700&family=Source+Sans+3:wght@400;500;600;700&display=swap');

:root {
  --ink: #0F2744;
  --teal: #1A5C5C;
  --teal-soft: #E4F0EF;
  --panel: #F5F7FA;
  --line: #D0D8E0;
  --muted: #5A6B7A;
  --danger: #8B2E2E;
  --ok: #1F6B4A;
}

html, body, [class*="css"] {
  font-family: "Source Sans 3", "Segoe UI", sans-serif;
  color: var(--ink);
}

.stApp {
  background:
    radial-gradient(1100px 480px at 8% -8%, #d7e8e7 0%, transparent 55%),
    radial-gradient(800px 360px at 100% 0%, #d9e2ec 0%, transparent 48%),
    linear-gradient(180deg, #F4F7FA 0%, #E8EEF3 100%);
}

/* Hide default Streamlit chrome noise */
#MainMenu { visibility: hidden; }
footer { visibility: hidden; }
header { visibility: hidden; }

.block-container {
  max-width: 1080px;
  padding-top: 1.25rem;
  padding-bottom: 3rem;
}

.hero {
  background: var(--ink);
  color: #F4F7FA;
  border-radius: 18px;
  padding: 1.75rem 1.9rem 1.5rem;
  margin-bottom: 1.25rem;
  position: relative;
  overflow: hidden;
}
.hero::after {
  content: "";
  position: absolute;
  right: -40px;
  top: -40px;
  width: 220px;
  height: 220px;
  border-radius: 50%;
  background: rgba(26, 92, 92, 0.45);
}
.hero-brand {
  font-family: Fraunces, Georgia, serif;
  font-size: 2rem;
  font-weight: 700;
  letter-spacing: -0.02em;
  margin: 0 0 0.35rem 0;
  position: relative;
  z-index: 1;
}
.hero-sub {
  font-size: 1.02rem;
  opacity: 0.88;
  max-width: 46rem;
  line-height: 1.45;
  position: relative;
  z-index: 1;
}
.hero-meta {
  margin-top: 1rem;
  display: flex;
  gap: 0.5rem;
  flex-wrap: wrap;
  position: relative;
  z-index: 1;
}
.pill {
  display: inline-block;
  background: rgba(255,255,255,0.1);
  border: 1px solid rgba(255,255,255,0.18);
  border-radius: 999px;
  padding: 0.28rem 0.75rem;
  font-size: 0.82rem;
  font-weight: 500;
}

.stepper {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 0.5rem;
  margin: 0 0 1.25rem 0;
}
.step {
  background: white;
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 0.7rem 0.8rem;
  min-height: 64px;
}
.step.active {
  border-color: var(--teal);
  box-shadow: inset 3px 0 0 var(--teal);
  background: var(--teal-soft);
}
.step.done {
  border-color: #B7D4C8;
  background: #F2FAF6;
}
.step-num {
  font-size: 0.72rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--muted);
}
.step.active .step-num { color: var(--teal); }
.step-label {
  font-weight: 600;
  font-size: 0.92rem;
  color: var(--ink);
  margin-top: 0.15rem;
}

.panel {
  background: white;
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 1.15rem 1.25rem 1.25rem;
  margin-bottom: 1rem;
}
.panel h3 {
  font-family: Fraunces, Georgia, serif;
  font-size: 1.25rem;
  margin: 0 0 0.35rem 0;
  color: var(--ink);
}
.panel p.lead {
  color: var(--muted);
  margin: 0 0 1rem 0;
  line-height: 1.45;
}

.stat-row {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 0.65rem;
  margin: 0.75rem 0 1rem;
}
.stat {
  background: var(--panel);
  border-radius: 10px;
  padding: 0.75rem 0.85rem;
}
.stat .k {
  font-size: 0.72rem;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--muted);
  font-weight: 600;
}
.stat .v {
  font-family: Fraunces, Georgia, serif;
  font-size: 1.35rem;
  color: var(--ink);
  margin-top: 0.15rem;
}

.header-list {
  max-height: 320px;
  overflow: auto;
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 0.5rem 0.75rem;
  background: #FAFBFC;
  font-size: 0.92rem;
}
.header-list ol {
  margin: 0.25rem 0;
  padding-left: 1.25rem;
}
.header-list li { margin: 0.2rem 0; }

.warn {
  background: #FFF6E8;
  border-left: 3px solid #C4841D;
  padding: 0.65rem 0.8rem;
  border-radius: 0 8px 8px 0;
  color: #5C4314;
  margin: 0.5rem 0;
  font-size: 0.9rem;
}
.err {
  background: #FCECEC;
  border-left: 3px solid var(--danger);
  padding: 0.65rem 0.8rem;
  border-radius: 0 8px 8px 0;
  color: var(--danger);
  margin: 0.5rem 0;
  font-size: 0.9rem;
}
.okbox {
  background: #EAF7F0;
  border-left: 3px solid var(--ok);
  padding: 0.65rem 0.8rem;
  border-radius: 0 8px 8px 0;
  color: #145238;
  margin: 0.5rem 0;
  font-size: 0.9rem;
}

div[data-testid="stFileUploader"] {
  background: var(--panel);
  border: 1px dashed #9AAEBE;
  border-radius: 12px;
  padding: 0.5rem;
}

.stButton > button {
  border-radius: 10px !important;
  font-weight: 600 !important;
  border: none !important;
}
.stButton > button[kind="primary"] {
  background: var(--teal) !important;
  color: white !important;
}
.stDownloadButton > button {
  border-radius: 10px !important;
  font-weight: 600 !important;
  background: var(--ink) !important;
  color: white !important;
  border: none !important;
}

.preview-box {
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 0.75rem 1rem;
  background: #FAFBFC;
  max-height: 480px;
  overflow: auto;
}
</style>
        """,
        unsafe_allow_html=True,
    )


def _init_state() -> None:
    defaults = {
        "step": 1,
        "protocol_name": None,
        "protocol_bytes": None,
        "protocol_path": None,
        "headers_confirmed": False,
        "validation": None,
        "want_pdf": True,
        "want_docx": True,
        "use_openai": True,
        "openai_model": "gpt-4o-mini",
        "result_markdown": None,
        "result_meta": None,
        "exports": {},
        "audit_json": None,
        "fingerprint": None,
        "refine_info": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _stepper(current: int) -> None:
    labels = ["Upload protocol", "Confirm SAP headers", "Configure output", "Generate & download"]
    cells = []
    for i, label in enumerate(labels, start=1):
        cls = "step"
        if i == current:
            cls += " active"
        elif i < current:
            cls += " done"
        cells.append(
            f'<div class="{cls}"><div class="step-num">Step {i}</div>'
            f'<div class="step-label">{label}</div></div>'
        )
    st.markdown(f'<div class="stepper">{"".join(cells)}</div>', unsafe_allow_html=True)


def _hero() -> None:
    st.markdown(
        f"""
<div class="hero">
  <div class="hero-brand">{BRAND}</div>
  <div class="hero-sub">
    Upload a clinical protocol, confirm the locked FDA SAP outline, copy mapped
    protocol text <strong>verbatim</strong> under each FDA SAP header, optionally
    validate mappings with OpenAI, and export PDF and/or Word.
  </div>
  <div class="hero-meta">
    <span class="pill">FDA SAP headers locked</span>
    <span class="pill">Deterministic mapping</span>
    <span class="pill">OpenAI mapping check</span>
    <span class="pill">PDF · DOCX export</span>
  </div>
</div>
        """,
        unsafe_allow_html=True,
    )


def step_upload() -> None:
    st.markdown(
        """
<div class="panel">
  <h3>Upload clinical protocol</h3>
  <p class="lead">
    Provide the full protocol for your case study (PDF preferred). The FDA SAP header
    list is fixed in this application and is not uploaded by the user.
  </p>
</div>
        """,
        unsafe_allow_html=True,
    )

    uploaded = st.file_uploader(
        "Protocol document",
        type=["pdf", "txt", "md"],
        help="Upload the clinical study protocol for SAP extraction.",
        label_visibility="collapsed",
    )

    if uploaded is not None:
        raw = uploaded.getvalue()
        ok, msg = protocol_file_ok(uploaded.name, raw)
        if not ok:
            st.markdown(f'<div class="err">{msg}</div>', unsafe_allow_html=True)
        else:
            st.markdown(f'<div class="okbox">{msg} — {uploaded.name} ({len(raw):,} bytes)</div>', unsafe_allow_html=True)
            st.session_state.protocol_name = uploaded.name
            st.session_state.protocol_bytes = raw

    col1, col2 = st.columns([1, 3])
    with col1:
        if st.button("Continue", type="primary", use_container_width=True, disabled=st.session_state.protocol_bytes is None):
            # Persist upload to temp file for pipeline
            suffix = Path(st.session_state.protocol_name).suffix or ".pdf"
            tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
            tmp.write(st.session_state.protocol_bytes)
            tmp.flush()
            tmp.close()
            st.session_state.protocol_path = tmp.name
            st.session_state.step = 2
            st.rerun()
    with col2:
        st.caption("Accepted: .pdf, .txt, .md · Max 80 MB")


def step_confirm_headers() -> None:
    validation = validate_sap_headers(SAP_HEADERS_PATH)
    st.session_state.validation = validation

    st.markdown(
        """
<div class="panel">
  <h3>Validate & confirm FDA SAP headers</h3>
  <p class="lead">
    <strong>SAP.txt</strong> is the locked FDA-standard outline for this application.
    Review the headers below, acknowledge validation, and confirm before generation.
  </p>
</div>
        """,
        unsafe_allow_html=True,
    )

    if validation.errors:
        for e in validation.errors:
            st.markdown(f'<div class="err">{e}</div>', unsafe_allow_html=True)
    else:
        st.markdown(
            f'<div class="okbox">SAP headers validated · {validation.count} sections · fingerprint {validation.fingerprint}</div>',
            unsafe_allow_html=True,
        )
    for w in validation.warnings:
        st.markdown(f'<div class="warn">{w}</div>', unsafe_allow_html=True)

    st.markdown(
        f"""
<div class="stat-row">
  <div class="stat"><div class="k">Header count</div><div class="v">{validation.count}</div></div>
  <div class="stat"><div class="k">Source</div><div class="v" style="font-size:1rem;margin-top:0.35rem;">SAP.txt (locked)</div></div>
  <div class="stat"><div class="k">Protocol</div><div class="v" style="font-size:1rem;margin-top:0.35rem;">{st.session_state.protocol_name}</div></div>
</div>
        """,
        unsafe_allow_html=True,
    )

    items = "".join(f"<li>{t}</li>" for t in validation.display_titles)
    st.markdown(
        f'<div class="header-list"><ol>{items}</ol></div>',
        unsafe_allow_html=True,
    )

    confirmed = st.checkbox(
        "I confirm these FDA SAP headers are correct for this case study and should be used as the output structure.",
        value=st.session_state.headers_confirmed,
    )
    st.session_state.headers_confirmed = confirmed

    c1, c2 = st.columns(2)
    with c1:
        if st.button("Back", use_container_width=True):
            st.session_state.step = 1
            st.rerun()
    with c2:
        if st.button(
            "Confirm & continue",
            type="primary",
            use_container_width=True,
            disabled=not (validation.ok and confirmed),
        ):
            st.session_state.step = 3
            st.rerun()


def step_configure() -> None:
    st.markdown(
        """
<div class="panel">
  <h3>Configure generation & exports</h3>
  <p class="lead">
    Choose output formats. Protocol text is always copied <strong>as-is</strong> from
    mapped sections. OpenAI (optional) only validates mappings — it does not rewrite
    protocol wording.
  </p>
</div>
        """,
        unsafe_allow_html=True,
    )

    st.subheader("Output formats")
    c1, c2 = st.columns(2)
    with c1:
        st.session_state.want_pdf = st.checkbox("PDF document", value=st.session_state.want_pdf)
    with c2:
        st.session_state.want_docx = st.checkbox("Word document (.docx)", value=st.session_state.want_docx)

    if not st.session_state.want_pdf and not st.session_state.want_docx:
        st.markdown(
            '<div class="warn">Select at least one export format (PDF and/or Word). Markdown preview will still be available.</div>',
            unsafe_allow_html=True,
        )

    st.subheader("OpenAI mapping validation")
    st.session_state.use_openai = st.toggle(
        "Validate uncertain mappings with OpenAI (fast)",
        value=st.session_state.use_openai,
        help="Sends only weak/uncertain mappings (not full protocol text). High-confidence matches are kept as-is.",
    )

    api_key = ""
    if st.session_state.use_openai:
        env_key = os.environ.get("OPENAI_API_KEY", "")
        api_key = st.text_input(
            "OpenAI API key",
            value=env_key,
            type="password",
            help="Stored only in this session. Prefer setting OPENAI_API_KEY in the environment.",
        )
        st.session_state.openai_model = st.selectbox(
            "Model",
            options=["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1"],
            index=0,
        )
        st.session_state["_api_key"] = api_key
        if not api_key:
            st.markdown(
                '<div class="warn">Enter an API key or set OPENAI_API_KEY before generating with refinement.</div>',
                unsafe_allow_html=True,
            )
    else:
        st.caption("Deterministic extraction only — verbatim protocol text under each SAP header.")

    c1, c2 = st.columns(2)
    with c1:
        if st.button("Back", use_container_width=True):
            st.session_state.step = 2
            st.rerun()
    with c2:
        ready = True
        if st.session_state.use_openai and not st.session_state.get("_api_key"):
            ready = False
        if st.button("Generate SAP", type="primary", use_container_width=True, disabled=not ready):
            st.session_state.step = 4
            st.session_state.result_markdown = None
            st.rerun()


def step_generate() -> None:
    st.markdown(
        """
<div class="panel">
  <h3>Generate SAP source document</h3>
  <p class="lead">
    Running protocol parse → SAP header mapping → extraction
    {refine}, then building your selected exports.
  </p>
</div>
        """.format(
            refine="→ OpenAI mapping validation" if st.session_state.use_openai else ""
        ),
        unsafe_allow_html=True,
    )

    if st.session_state.result_markdown is None:
        progress = st.progress(0, text="Parsing protocol…")
        try:
            progress.progress(15, text="Parsing protocol & mapping SAP headers…")
            result = generate_sap(
                st.session_state.protocol_path,
                SAP_HEADERS_PATH,
            )
            progress.progress(45, text="Building deterministic SAP draft…")
            markdown = result["markdown"]
            refine_info = None

            if st.session_state.use_openai:
                progress.progress(60, text="Validating uncertain mappings with OpenAI (fast)…")
                refined = refine_with_openai(
                    result["sections"],
                    protocol_name=result["meta"]["protocol_name"],
                    study_id=result["meta"].get("study_id"),
                    api_key=st.session_state.get("_api_key"),
                    model=st.session_state.openai_model,
                )
                markdown = refined["markdown"]
                refine_info = {
                    "model": refined["model"],
                    "total_tokens": refined["total_tokens"],
                    "validated_count": refined.get("validated_count"),
                    "skipped_confident": refined.get("skipped_confident"),
                    "api_batches": refined.get("api_batches"),
                }

            progress.progress(80, text="Exporting documents…")
            title = "Statistical Analysis Plan (SAP)"
            study_id = result["meta"].get("study_id") or ""
            section_titles = [c.header.title for c in result["sections"]]
            exports = export_formats(
                markdown,
                want_pdf=st.session_state.want_pdf,
                want_docx=st.session_state.want_docx,
                title=title,
                protocol_name=result["meta"].get("protocol_name") or "",
                study_id=study_id,
                organization="Clinical Development",
                compound=study_id or "Investigational Product",
                author="Study Statistician",
                document_status="Draft",
                section_titles=section_titles,
            )

            # Audit JSON as text for download
            audit_path = tempfile.NamedTemporaryFile(delete=False, suffix=".json")
            audit_path.close()
            write_audit_json(result, audit_path.name)
            audit_bytes = Path(audit_path.name).read_bytes()

            st.session_state.result_markdown = markdown
            st.session_state.result_meta = result["meta"]
            st.session_state.fingerprint = result["fingerprint"]
            st.session_state.exports = exports
            st.session_state.audit_json = audit_bytes
            st.session_state.refine_info = refine_info
            progress.progress(100, text="Done")
        except Exception as exc:
            st.markdown(f'<div class="err">Generation failed: {exc}</div>', unsafe_allow_html=True)
            if st.button("Back to configuration"):
                st.session_state.step = 3
                st.rerun()
            return

    meta = st.session_state.result_meta or {}
    st.markdown(
        f"""
<div class="stat-row">
  <div class="stat"><div class="k">Applicable</div><div class="v">{meta.get('n_applicable', '—')} / {meta.get('n_headers', '—')}</div></div>
  <div class="stat"><div class="k">Protocol sections</div><div class="v">{meta.get('n_protocol_sections', '—')}</div></div>
  <div class="stat"><div class="k">Fingerprint</div><div class="v" style="font-size:0.95rem;margin-top:0.4rem;">{(st.session_state.fingerprint or '')[:16]}…</div></div>
</div>
        """,
        unsafe_allow_html=True,
    )
    if st.session_state.refine_info:
        info = st.session_state.refine_info
        extra = ""
        if info.get("validated_count") is not None:
            extra = (
                f" · validated {info['validated_count']} uncertain"
                f" · skipped {info.get('skipped_confident', 0)} confident"
                f" · batches {info.get('api_batches', 0)}"
            )
        st.caption(
            f"OpenAI model: {info['model']} · "
            f"tokens: {info['total_tokens']}{extra}"
        )

    st.subheader("Downloads")
    d1, d2, d3, d4 = st.columns(4)
    stem = Path(st.session_state.protocol_name or "protocol").stem
    with d1:
        if "pdf" in st.session_state.exports:
            st.download_button(
                "Download PDF",
                data=st.session_state.exports["pdf"],
                file_name=f"{stem}_SAP_Source.pdf",
                mime="application/pdf",
                use_container_width=True,
            )
    with d2:
        if "docx" in st.session_state.exports:
            st.download_button(
                "Download Word",
                data=st.session_state.exports["docx"],
                file_name=f"{stem}_SAP_Source.docx",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                use_container_width=True,
            )
    with d3:
        st.download_button(
            "Download Markdown",
            data=st.session_state.result_markdown.encode("utf-8"),
            file_name=f"{stem}_SAP_Source.md",
            mime="text/markdown",
            use_container_width=True,
        )
    with d4:
        if st.session_state.audit_json:
            st.download_button(
                "Download audit JSON",
                data=st.session_state.audit_json,
                file_name=f"{stem}_SAP_audit.json",
                mime="application/json",
                use_container_width=True,
            )

    st.subheader("Preview")
    st.caption("Black = verbatim protocol text · Blue = system-generated / assumed content")
    with st.container():
        st.markdown(
            to_html_preview(st.session_state.result_markdown),
            unsafe_allow_html=True,
        )

    c1, c2 = st.columns(2)
    with c1:
        if st.button("Start over", use_container_width=True):
            for k in list(st.session_state.keys()):
                del st.session_state[k]
            st.rerun()
    with c2:
        if st.button("Back to configuration", use_container_width=True):
            st.session_state.result_markdown = None
            st.session_state.exports = {}
            st.session_state.step = 3
            st.rerun()


def main() -> None:
    st.set_page_config(
        page_title=APP_TITLE,
        page_icon=None,
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    _inject_css()
    _init_state()
    _hero()
    _stepper(st.session_state.step)

    if st.session_state.step == 1:
        step_upload()
    elif st.session_state.step == 2:
        step_confirm_headers()
    elif st.session_state.step == 3:
        step_configure()
    else:
        step_generate()


if __name__ == "__main__":
    main()
