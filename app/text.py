"""Clean text that came from a device, a phone or an AI."""
from __future__ import annotations

import re
import unicodedata


def clean_text(value: str, lines: bool = False) -> str:
    """Drop control, invisible and direction-changing characters, as the app does."""
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Cf")
    value = re.sub("\r\n?|[\u2028\u2029]", "\n", value)
    value = "".join(" " if unicodedata.category(ch) == "Cc" and not (lines and ch == "\n") else ch for ch in value)
    if lines:
        return re.sub(r"\n{3,}", "\n\n", re.sub(r"[^\S\n]+", " ", value)).strip()
    return re.sub(r"\s+", " ", value).strip()
