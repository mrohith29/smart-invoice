"""Lenient date parsing for dates as suppliers actually print them.

Day-first is assumed throughout: the customer is a UK council, so "03/04/2025"
is 3 April, not 3 March. This is a genuine ambiguity that cannot be resolved
from the document alone -- it is listed in the README's assumptions, and an
unparseable or ambiguous date surfaces to the clerk rather than being guessed
silently.
"""

from __future__ import annotations

import re
from datetime import date, datetime

# Ordered: day-first numeric formats before month-first, so the UK reading wins.
_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d %B %Y",
    "%d %b %Y",
    "%B %d, %Y",
    "%b %d, %Y",
    "%B %d %Y",
    "%b %d %Y",
    "%d/%m/%y",
    "%d-%m-%y",
    "%d %B %y",
    "%d %b %y",
)

# "1st April 2025" -> "1 April 2025"
_ORDINAL = re.compile(r"(\d{1,2})(st|nd|rd|th)\b", re.IGNORECASE)


def parse_loose(raw: str | None) -> date | None:
    """Parse a printed date, or return None if no known format matches."""
    if not raw:
        return None
    text = re.sub(r"\s+", " ", _ORDINAL.sub(r"\1", str(raw).strip()))
    text = re.sub(r"\s*,\s*", ", ", text).strip(" ,")
    for fmt in _FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    # Last resort: ISO-8601 with a time component attached.
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        return None


def is_ambiguous_numeric(raw: str | None) -> bool:
    """True when a numeric date could be read day-first or month-first.

    Used to warn the clerk that we picked the UK reading of, say, 03/04/2025.
    """
    if not raw:
        return False
    match = re.fullmatch(r"\s*(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})\s*", str(raw))
    if not match:
        return False
    first, second = int(match.group(1)), int(match.group(2))
    return 1 <= first <= 12 and 1 <= second <= 12 and first != second
