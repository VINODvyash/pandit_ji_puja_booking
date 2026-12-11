import re

from django.conf import settings


def normalize_phone(value, country_code=None):
    """Return an E.164 string (+919876543210) or None if the number is not valid."""
    if not isinstance(value, str):
        return None
    cc = country_code or settings.DEFAULT_COUNTRY_CODE
    s = re.sub(r"[\s\-().]", "", value.strip())
    if not re.fullmatch(r"\+?\d+", s):
        return None
    if s.startswith("+"):
        s = s[1:]
    elif s.startswith("00"):
        s = s[2:]
    elif cc == "91":
        if len(s) == 11 and s.startswith("0"):
            s = s[1:]
        if len(s) == 10:
            s = cc + s
    elif len(s) <= 10:
        s = cc + s.lstrip("0")
    if s.startswith("91") and len(s) == 12 and s[2] not in "6789":
        return None
    if not 8 <= len(s) <= 15 or s.startswith("0"):
        return None
    return "+" + s


def digits(e164):
    return re.sub(r"\D", "", e164)
