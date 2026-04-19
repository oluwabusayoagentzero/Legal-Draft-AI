"""LegalMind LLM module."""

from legalmind.llm.router import (
    EMBEDDING_MODEL,
    EMBEDDING_MODEL_RAW,
    EMBEDDING_DIMENSIONS,
    EMBEDDING_TARGET_DIMENSIONS,
    DEEPSEEK_MODEL,
    DEEPSEEK_MODEL_RAW,
    GEMINI_FLASH_LITE_MODEL,
    GEMINI_FLASH_LITE_MODEL_RAW,
    LONG_DOC_TOKEN_THRESHOLD,
    get_raw_model,
    create_openai_client,
    estimate_tokens,
    select_extraction_model,
    pad_embedding,
    fix_malformed_json,
    parse_json_response,
)
