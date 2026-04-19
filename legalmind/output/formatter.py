"""
LegalMind — DOCX Output Formatter

Converts draft agent output into a properly formatted DOCX document.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from docx import Document as DocxDocument
from docx.shared import Inches, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH

import structlog

logger = structlog.get_logger()


def format_draft_to_docx(
    draft: dict,
    output_path: str | None = None,
) -> str:
    """
    Convert a draft document dict into a DOCX file.

    Args:
        draft: DraftDocument dict (from draft agent output)
        output_path: Optional output path. If None, uses a temp file.

    Returns:
        Path to the generated DOCX file.
    """
    doc = DocxDocument()

    # ---- Title ----
    title = doc.add_heading(draft.get("title", "Legal Agreement"), level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # ---- Preamble (recitals, WHEREAS clauses) ----
    preamble = draft.get("preamble", "")
    if preamble:
        doc.add_paragraph(preamble)
        doc.add_paragraph()

    # ---- Document Info ----
    doc.add_paragraph()
    info_para = doc.add_paragraph()
    info_para.add_run("Document Type: ").bold = True
    info_para.add_run(draft.get("doc_type", ""))
    info_para.add_run("\n")
    info_para.add_run("Jurisdiction: ").bold = True
    info_para.add_run(draft.get("jurisdiction", ""))
    info_para.add_run("\n")
    info_para.add_run("Governing Law: ").bold = True
    info_para.add_run(draft.get("governing_law", ""))

    # ---- Parties ----
    doc.add_heading("Parties", level=1)
    for party in draft.get("parties", []):
        para = doc.add_paragraph(style="List Bullet")
        para.add_run(party.get("name", "")).bold = True
        role = party.get("role", "")
        entity_type = party.get("entity_type", "")
        para.add_run(f" ({role}, {entity_type})")

    # ---- Defined Terms ----
    defined_terms = draft.get("defined_terms", {})
    if defined_terms:
        doc.add_heading("Definitions", level=1)
        for term, definition in defined_terms.items():
            para = doc.add_paragraph()
            para.add_run(f'"{term}"').bold = True
            para.add_run(f" means {definition}")

    # ---- Clauses ----
    doc.add_heading("Terms and Conditions", level=1)
    for clause in draft.get("clauses", []):
        section_num = clause.get("section_number", "")
        clause_title = clause.get("title", clause.get("clause_type", ""))
        heading_text = f"{section_num}. {clause_title}" if section_num else clause_title
        doc.add_heading(heading_text, level=2)

        clause_text = clause.get("text", "")
        doc.add_paragraph(clause_text)

    # ---- Notes ----
    notes = draft.get("notes", [])
    if notes:
        doc.add_page_break()
        doc.add_heading("Notes", level=1)
        for note in notes:
            doc.add_paragraph(note, style="List Bullet")

    # ---- Signature Block ----
    doc.add_page_break()
    doc.add_heading("Execution", level=1)
    doc.add_paragraph(
        "IN WITNESS WHEREOF, the parties have executed this Agreement "
        "as of the date first written above."
    )

    for party in draft.get("parties", []):
        doc.add_paragraph()
        para = doc.add_paragraph()
        para.add_run(f"For and on behalf of {party.get('name', '')}:").bold = True
        doc.add_paragraph()
        doc.add_paragraph("_" * 40)
        doc.add_paragraph("Name:")
        doc.add_paragraph("Title:")
        doc.add_paragraph("Date:")

    # Save
    if output_path is None:
        tmp = tempfile.NamedTemporaryFile(suffix=".docx", delete=False)
        output_path = tmp.name
        tmp.close()

    doc.save(output_path)
    logger.info("DOCX generated", path=output_path)
    return output_path
