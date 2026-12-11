"""Pakistani mobile numbers: validate, normalise to 92XXXXXXXXXX, mask for display."""
from __future__ import annotations

import re


def normalise(text) -> str | None:
    """'0300-1234567' / '+92 300 1234567' / '03001234567' / '923001234567' -> '923001234567'; else None."""
    digits = re.sub(r"[\s\-().]", "", str(text or ""))
    if digits.startswith("+"):
        digits = digits[1:]
    if not digits.isascii() or not digits.isdigit():
        return None
    if digits.startswith("0092"):
        digits = digits[4:]
    elif digits.startswith("92"):
        digits = digits[2:]
    elif digits.startswith("0"):
        digits = digits[1:]
    return "92" + digits if re.fullmatch(r"3[0-4]\d{8}", digits) else None


def mask(phone: str | None) -> str | None:
    """'923001234567' -> '0300****567' (always masked in the UI)."""
    if not phone or not re.fullmatch(r"92\d{10}", phone):
        return None
    local = "0" + phone[2:]
    return local[:4] + "****" + local[-3:]
