"""UK VAT registration number checking.

A VAT number is one of the few things on an invoice that can be verified
arithmetically without asking anyone. HMRC's standard VRN is 9 digits where
the last two are a check pair, validated by one of two published variants of
a modulus-97 calculation ("97" and the later "9755").

This does not prove the number belongs to the supplier -- only that it is a
well-formed VRN. Confirming ownership needs HMRC's lookup API, which is noted
as a known limit in the README.
"""

from __future__ import annotations

import re

_WEIGHTS = (8, 7, 6, 5, 4, 3, 2)

# Government departments and health authorities use short non-checksummed
# forms. A council's supplier list contains both.
_GD_HA = re.compile(r"^(GD\d{3}|HA\d{3})$")


def normalise(raw: str | None) -> str | None:
    """Strip punctuation, spaces and a leading GB country code."""
    if not raw:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
    if cleaned.startswith("GB"):
        cleaned = cleaned[2:]
    return cleaned or None


def _mod97(vrn9: str) -> bool:
    weighted = sum(int(d) * w for d, w in zip(vrn9[:7], _WEIGHTS))
    check = int(vrn9[7:9])
    # The "9755" variant adds 55 before the modulus; either passing is valid.
    return any((weighted + base + check) % 97 == 0 for base in (0, 55))


def check_uk_vat(raw: str | None) -> bool | None:
    """Return True/False for a checkable VRN, or None if the format is unknown.

    None matters: a foreign or malformed-but-plausible number is not evidence
    of fraud, so it should read as "cannot verify", not "failed".
    """
    vrn = normalise(raw)
    if not vrn:
        return None
    if _GD_HA.match(vrn):
        return True
    # 12-digit numbers are a 9-digit VRN plus a 3-digit branch suffix.
    if len(vrn) == 12 and vrn.isdigit():
        vrn = vrn[:9]
    if len(vrn) == 9 and vrn.isdigit():
        return _mod97(vrn)
    return None
