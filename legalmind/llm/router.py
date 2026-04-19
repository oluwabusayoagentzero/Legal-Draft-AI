"""
LegalMind — LLM Router

Routes LLM calls to appropriate models based on task type and document length.
Uses OpenRouter for unified access to multiple providers.
Includes resilient completion with automatic retry and model fallback.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from typing import TYPE_CHECKING

import structlog
from openai import AsyncOpenAI


class TruncatedResponseError(Exception):
    """Raised when the LLM response was truncated (finish_reason == 'length')."""
    pass

if TYPE_CHECKING:
    from openai import AsyncOpenAI

logger = structlog.get_logger()

# Model configurations
# Pydantic AI format: "provider:model" (for agent definitions)
# RAW format: "model-id" (for direct OpenAI client calls)

EMBEDDING_MODEL = "openrouter:qwen/qwen3-embedding-8b"
EMBEDDING_MODEL_RAW = "qwen/qwen3-embedding-8b"
EMBEDDING_DIMENSIONS = 1024
EMBEDDING_TARGET_DIMENSIONS = 1536  # Padded to match existing schema

DEEPSEEK_MODEL = "openrouter:deepseek/deepseek-chat"
DEEPSEEK_MODEL_RAW = "deepseek/deepseek-chat"

GEMINI_FLASH_LITE_MODEL = "openrouter:google/gemini-3.1-flash-lite-preview"
GEMINI_FLASH_LITE_MODEL_RAW = "google/gemini-3.1-flash-lite-preview"

# Fallback chain: try DeepSeek first, then Gemini Flash Lite
MODEL_FALLBACK_CHAIN = [DEEPSEEK_MODEL_RAW, GEMINI_FLASH_LITE_MODEL_RAW]

LONG_DOC_TOKEN_THRESHOLD = 200_000


def get_raw_model(model: str) -> str:
    """Strip provider prefix from model name for direct OpenAI client calls.

    Examples:
        "openrouter:deepseek/deepseek-chat" -> "deepseek/deepseek-chat"
        "google/gemini-3.1-flash-lite-preview" -> "google/gemini-3.1-flash-lite-preview"
    """
    if ":" in model:
        return model.split(":", 1)[1]
    return model


def create_openai_client() -> AsyncOpenAI:
    """Create OpenAI client configured for OpenRouter."""
    base_url = os.getenv("OPENAI_BASE_URL", "https://openrouter.ai/v1")
    api_key = os.getenv("OPENAI_API_KEY")

    return AsyncOpenAI(
        base_url=base_url,
        api_key=api_key,
        default_headers={
            "HTTP-Referer": "https://legalmind.ai",
            "X-Title": "LegalMind",
        },
    )


async def resilient_completion(
    openai_client: AsyncOpenAI,
    *,
    model: str,
    messages: list[dict],
    temperature: float = 0,
    max_tokens: int | None = None,
    response_format: dict | None = None,
    max_retries: int = 4,
    base_delay: float = 1.0,
) -> object:
    """
    Wrapper around openai_client.chat.completions.create with:
    1. Exponential backoff retry on 429 / 5xx errors
    2. Automatic model fallback (DeepSeek → Gemini Flash Lite)

    Returns the ChatCompletion response object.
    Raises the last exception if all retries and fallbacks are exhausted.
    """
    # Build the list of models to try: current model first, then fallbacks
    models_to_try = [model]
    for fallback in MODEL_FALLBACK_CHAIN:
        if fallback != model and fallback not in models_to_try:
            models_to_try.append(fallback)

    last_exception: Exception | None = None

    for current_model in models_to_try:
        for attempt in range(max_retries):
            try:
                kwargs = {
                    "model": current_model,
                    "messages": messages,
                    "temperature": temperature,
                }
                if max_tokens is not None:
                    kwargs["max_tokens"] = max_tokens
                if response_format is not None:
                    kwargs["response_format"] = response_format

                response = await openai_client.chat.completions.create(**kwargs)

                # Check for truncated output
                finish_reason = getattr(response.choices[0], "finish_reason", None)
                if finish_reason == "length":
                    content_len = len(response.choices[0].message.content or "")
                    logger.warning(
                        "LLM response truncated (finish_reason=length)",
                        model=current_model,
                        content_length=content_len,
                        max_tokens=kwargs.get("max_tokens", "not set"),
                    )
                    raise TruncatedResponseError(
                        f"LLM response truncated after {content_len} chars. "
                        f"Model: {current_model}, max_tokens: {kwargs.get('max_tokens', 'not set')}"
                    )

                if current_model != model:
                    logger.info(
                        "LLM call succeeded with fallback model",
                        original_model=model,
                        fallback_model=current_model,
                        attempt=attempt + 1,
                    )
                return response

            except TruncatedResponseError as te:
                # Truncated output — don't retry same model, skip to fallback
                last_exception = te
                logger.warning(
                    "Skipping to fallback model due to truncated response",
                    model=current_model,
                )
                break  # exit retry loop, try next model in fallback chain

            except Exception as e:
                last_exception = e
                error_str = str(e)
                is_rate_limit = "429" in error_str or "rate" in error_str.lower()
                is_server_error = any(code in error_str for code in ("500", "502", "503", "504"))

                if is_rate_limit or is_server_error:
                    delay = base_delay * (2**attempt)  # 1s, 2s, 4s, 8s
                    logger.warning(
                        "LLM call failed, retrying",
                        model=current_model,
                        attempt=attempt + 1,
                        max_retries=max_retries,
                        delay=delay,
                        error_type="rate_limit" if is_rate_limit else "server_error",
                    )
                    await asyncio.sleep(delay)
                else:
                    # Non-retryable error — raise immediately
                    raise

        # All retries exhausted for this model — try next fallback
        if len(models_to_try) > 1:
            logger.warning(
                "All retries exhausted for model, trying fallback",
                exhausted_model=current_model,
            )

    # All models and retries exhausted
    if last_exception is not None:
        raise last_exception  # type: ignore[misc]
    raise RuntimeError("All LLM models exhausted with no successful response")


def estimate_tokens(text: str) -> int:
    """Estimate token count from text (~4 chars per token)."""
    return len(text) // 4


def select_extraction_model(text: str) -> str:
    """Select LLM based on document length (returns RAW model for OpenAI client)."""
    tokens = estimate_tokens(text)
    if tokens >= LONG_DOC_TOKEN_THRESHOLD:
        return GEMINI_FLASH_LITE_MODEL_RAW
    return DEEPSEEK_MODEL_RAW


def pad_embedding(embedding: list[float]) -> list[float]:
    """Pad embedding from 1024 to 1536 dimensions for compatibility."""
    if len(embedding) >= EMBEDDING_TARGET_DIMENSIONS:
        return embedding[:EMBEDDING_TARGET_DIMENSIONS]

    padded = embedding + [0.0] * (EMBEDDING_TARGET_DIMENSIONS - len(embedding))
    return padded


def fix_malformed_json(json_str: str) -> str:
    """Fix malformed Unicode escape sequences in JSON strings from LLM responses.

    Handles cases like:
    - \\u0xxx (incomplete hex) → \\u000xxx
    - \\u00xx (short) → \\u0000xx
    - \\uXXXX where XXXX contains non-hex chars → strip invalid \\u
    - \\u followed by non-hex chars → strip invalid \\u
    """
    # Pass 1: Fix incomplete \u sequences (1-3 hex digits)
    result = re.sub(
        r"\\u([0-9a-fA-F]{1,3})(?![0-9a-fA-F])",
        lambda m: f"\\u{m.group(1).zfill(4)}",
        json_str,
    )

    # Pass 2: Handle \u followed by exactly 4 chars where some are non-hex
    # e.g., \u201k → strip \u, keep the 4 chars
    result = re.sub(
        r"\\u([^0-9a-fA-F])(.{3})",
        lambda m: m.group(1) + m.group(2),
        result,
    )
    result = re.sub(
        r"\\u([0-9a-fA-F])([^0-9a-fA-F])(.{2})",
        lambda m: m.group(1) + m.group(2) + m.group(3),
        result,
    )
    result = re.sub(
        r"\\u([0-9a-fA-F]{2})([^0-9a-fA-F])(.)",
        lambda m: m.group(1) + m.group(2) + m.group(3),
        result,
    )
    result = re.sub(
        r"\\u([0-9a-fA-F]{3})([^0-9a-fA-F])",
        lambda m: m.group(1) + m.group(2),
        result,
    )

    # Pass 3: Catch any remaining \u not followed by valid 4-hex-digit escape
    # This handles \u at end of string, \u followed by non-hex, etc.
    def _clean_residual_unicode(m):
        after = m.group(1)
        # Check if the next 4 chars are valid hex
        if len(after) >= 4 and all(c in "0123456789abcdefABCDEF" for c in after[:4]):
            return m.group(0)  # Valid escape, keep it
        # Invalid — strip the \u prefix
        return after

    result = re.sub(r"\\u(.{0,4})", _clean_residual_unicode, result)

    return result


def parse_json_response(response_content: str) -> dict:
    """Parse JSON from LLM response with error handling for malformed content."""
    try:
        return json.loads(response_content)
    except json.JSONDecodeError as e:
        logger.warning("Initial JSON parse failed, attempting fix", error=str(e))

    # Attempt 1: Fix malformed Unicode escapes
    try:
        fixed = fix_malformed_json(response_content)
        return json.loads(fixed)
    except json.JSONDecodeError as e:
        logger.warning("Unicode fix insufficient, trying further cleanup", error=str(e))

    # Attempt 2: Aggressive — remove ALL backslashes that aren't valid JSON escapes
    try:
        # Valid JSON escape chars after backslash: " \ / b f n r t u
        cleaned = re.sub(r'\\(?!["\\/bfnrtu])', "", response_content)
        return json.loads(cleaned)
    except json.JSONDecodeError as e:
        logger.warning("Backslash cleanup insufficient, trying unicode strip", error=str(e))

    # Attempt 3: Strip all \uXXXX sequences entirely (nuclear option)
    try:
        stripped = re.sub(r"\\u[0-9a-fA-F]{0,4}", "", response_content)
        return json.loads(stripped)
    except json.JSONDecodeError as e:
        logger.error(
            "All JSON recovery attempts failed",
            error=str(e),
            content_preview=response_content[:500],
        )
        raise ValueError(
            f"Could not parse LLM JSON response after multiple recovery attempts: {e}"
        ) from e
