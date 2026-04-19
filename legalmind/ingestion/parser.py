"""
LegalMind — Document Parser (Docling)

Unified parsing strategy using Docling but highly optimized:
1. OCR is disabled (legal documents are text-based so we don't need image reading)
2. Table structure AI models are disabled
This keeps the parser fast while maintaining Docling's excellent document structure capabilities.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import structlog
from openai import AsyncOpenAI
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.datamodel.base_models import InputFormat

from legalmind.llm.router import DEEPSEEK_MODEL, resilient_completion

logger = structlog.get_logger()


# ============================================================
# Docling (Optimized Pipeline)
# ============================================================


def parse_document(file_path: str | Path) -> str:
    """
    Parse a PDF or DOCX file using Docling, optimized for high speed.
    """
    file_path = Path(file_path)
    if not file_path.exists():
        raise FileNotFoundError(f"Document not found: {file_path}")

    logger.info("Parsing document with Docling (Optimized)", path=str(file_path))

    pipeline_options = PdfPipelineOptions()
    # Disable OCR and heavy AI models for speed
    pipeline_options.do_ocr = False
    pipeline_options.do_table_structure = False
    pipeline_options.generate_page_images = False
    pipeline_options.generate_picture_images = False

    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)}
    )

    result = converter.convert(str(file_path))
    text = result.document.export_to_markdown()

    logger.info("Document parsed successfully", path=str(file_path), length=len(text))
    return text


async def parse_upload(file_content: bytes, filename: str) -> str:
    """
    Parse an uploaded file (bytes) by writing to a temp file
    and running through the parser.
    """
    suffix = Path(filename).suffix.lower()
    if suffix not in (".pdf", ".docx", ".doc"):
        raise ValueError(f"Unsupported file type: {suffix}. Only PDF, DOCX, and DOC are accepted.")

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(file_content)
        tmp_path = tmp.name

    try:
        import asyncio
        import os

        if suffix == ".doc":
            # Convert .doc to .docx on the fly
            def convert_to_docx(input_path):
                out_path = input_path + "x"
                try:
                    # Prefer win32com if available (flawless conversion on Windows with MS Office)
                    import pythoncom
                    import win32com.client

                    # Must initialize COM apartment in this worker thread
                    pythoncom.CoInitialize()
                    try:
                        word = win32com.client.Dispatch("Word.Application")
                        word.Visible = False
                        try:
                            doc = word.Documents.Open(os.path.abspath(input_path))
                            # 16 = wdFormatDocumentDefault (.docx)
                            doc.SaveAs2(os.path.abspath(out_path), FileFormat=16)
                            doc.Close()
                        finally:
                            word.Quit()
                    finally:
                        pythoncom.CoUninitialize()
                    return out_path, True  # True means it was converted via win32
                except ImportError:
                    # Fallback to aspose-words for cross-platform
                    import aspose.words as aw

                    doc = aw.Document(input_path)
                    doc.save(out_path)
                    return (
                        out_path,
                        False,
                    )  # False means it was converted via Aspose (has watermark)

            out_path, used_win32 = await asyncio.to_thread(convert_to_docx, tmp_path)

            try:
                parsed_text = await asyncio.to_thread(parse_document, out_path)
                # Clean up Aspose watermarks if fallback was used
                if not used_win32:
                    lines = parsed_text.split("\n")
                    cleaned_lines = [
                        l for l in lines if "Evaluation Only." not in l and "Aspose Pty" not in l
                    ]
                    parsed_text = "\n".join(cleaned_lines)
                return parsed_text
            finally:
                Path(out_path).unlink(missing_ok=True)
        else:
            return await asyncio.to_thread(parse_document, tmp_path)
    finally:
        Path(tmp_path).unlink(missing_ok=True)


# ============================================================
# Document Classification
# ============================================================

CLASSIFICATION_PROMPT = """You are a legal document classifier.
Given the following legal document text, classify it into exactly one of these types:
- Employment (employment contracts, offer letters, employment agreements)
- Lease (lease agreements, rental contracts, real estate agreements)
- MSA (master service agreements, service contracts, SOW, consulting agreements)

Respond with ONLY the document type as a single word: Employment, Lease, or MSA.
Do not include any other text.

Document text (first 3000 characters):
{text}
"""


async def classify_document_type(
    text: str,
    openai_client: AsyncOpenAI,
    model: str | None = None,
) -> str:
    """
    Classify a parsed document into Employment, Lease, or MSA
    using OpenAI-compatible LLM.

    Args:
        text: The parsed document text
        openai_client: AsyncOpenAI client instance
        model: LLM model to use (defaults to DeepSeek)
    """
    model = model or DEEPSEEK_MODEL
    snippet = text[:3000]

    response = await resilient_completion(
        openai_client,
        model=model,
        messages=[{"role": "user", "content": CLASSIFICATION_PROMPT.format(text=snippet)}],
        temperature=0,
        max_tokens=10,
    )

    doc_type = response.choices[0].message.content.strip()

    # Handle LLM responses that include extra text like "The document is: Employment"
    valid_types = ["Employment", "Lease", "MSA"]
    found_type = None
    for valid_type in valid_types:
        if valid_type.lower() in doc_type.lower():
            found_type = valid_type
            break

    if found_type is None:
        logger.warning("Unexpected classification result, defaulting to MSA", result=doc_type)
        doc_type = "MSA"
    else:
        doc_type = found_type

    logger.info("Document classified", type=doc_type, model=model)
    return doc_type
