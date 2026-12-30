"""Safe JSON extraction from LLM output (resume-intelligence Phase 2).

Small, deterministic repair utilities: markdown-fence stripping, balanced
object/array slicing, trailing-comma removal. Deliberately conservative —
anything that cannot be repaired parses as a failure and the caller retries
or falls back to deterministic parsing.
"""

from __future__ import annotations

import json
import re
from typing import Any

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)
_TRAILING_COMMA_RE = re.compile(r",\s*(?=[}\]])")


def repair_json_text(raw: str) -> str:
    """Best-effort cleanup of a JSON-ish LLM response."""
    if raw is None:
        return ""
    text = str(raw).strip()
    fence = _FENCE_RE.search(text)
    if fence:
        text = fence.group(1).strip()
    # Some models prefix with prose; take the first balanced block.
    if not text.startswith(("{", "[")):
        for opener, closer in (("{", "}"), ("[", "]")):
            start = text.find(opener)
            if start != -1:
                depth = 0
                in_string = False
                escaped = False
                for i in range(start, len(text)):
                    ch = text[i]
                    if in_string:
                        if escaped:
                            escaped = False
                        elif ch == "\\":
                            escaped = True
                        elif ch == '"':
                            in_string = False
                        continue
                    if ch == '"':
                        in_string = True
                    elif ch == opener:
                        depth += 1
                    elif ch == closer:
                        depth -= 1
                        if depth == 0:
                            text = text[start:i + 1]
                            break
                break
    text = _TRAILING_COMMA_RE.sub("", text)
    return text.strip()


def parse_llm_json(raw: str) -> Any:
    """Parse an LLM response as JSON. Raises ValueError when unrepairable."""
    text = repair_json_text(raw)
    if not text:
        raise ValueError("empty LLM response")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON from LLM: {exc}") from exc
