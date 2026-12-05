"""Context window utilities for short-term memory token estimation and truncation."""

from __future__ import annotations


# ---------------------------------------------------------------------------
# Token estimation
# ---------------------------------------------------------------------------

def estimate_tokens(text: str) -> int:
    """Estimate token count for mixed Chinese/English text.

    Rough heuristic:
    - CJK characters: ~1.5 chars per token
    - ASCII/English: ~4 chars per token
    - Numbers/punctuation: negligible, folded into surrounding text
    """
    if not text:
        return 0

    cjk_chars = sum(1 for c in text if '一' <= c <= '鿿' or '㐀' <= c <= '䶿')
    ascii_chars = len(text) - cjk_chars

    cjk_tokens = cjk_chars / 1.5
    ascii_tokens = ascii_chars / 4.0

    return int(cjk_tokens + ascii_tokens) + 1  # +1 for rounding safety


# ---------------------------------------------------------------------------
# Adaptive truncation
# ---------------------------------------------------------------------------

def adaptive_truncate(text: str, max_tokens: int) -> str:
    """Truncate text to fit within max_tokens, breaking at paragraph boundaries."""
    if not text or max_tokens <= 0:
        return ""

    if estimate_tokens(text) <= max_tokens:
        return text

    suffix = "\n...[已压缩]"
    suffix_tokens = estimate_tokens(suffix)
    budget = max_tokens - suffix_tokens

    if budget <= 0:
        return text[:max_tokens * 2] + suffix  # rough fallback

    paragraphs = text.split("\n\n")
    result_parts: list[str] = []
    current_tokens = 0

    for para in paragraphs:
        para_tokens = estimate_tokens(para)
        if current_tokens + para_tokens > budget:
            break
        result_parts.append(para)
        current_tokens += para_tokens

    if not result_parts:
        # Even the first paragraph is too long, truncate mid-paragraph
        result = text[:budget * 2]  # rough char estimate
        return result.rstrip() + suffix

    return "\n\n".join(result_parts) + suffix
