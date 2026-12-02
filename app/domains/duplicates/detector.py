"""Duplicate detection against invoices already seen.

The brief mentions an invoice that was paid twice, so this is treated as a
first-class feature rather than a nicety. Three tiers, because real duplicates
arrive in three different shapes:

1. `identical_file`      -- the same PDF forwarded or uploaded twice. Caught by
                            hashing the bytes, which is exact and free.
2. `same_invoice_number` -- the same supplier reference re-entered, perhaps
                            from a re-scan, so the bytes differ.
3. `near_match`          -- same supplier, same amount, dates close together,
                            but a different invoice number. This is the one
                            that gets paid twice in practice: a supplier chases
                            a late payment by re-issuing under a new reference.

Tiers 1 and 2 are treated as blockers, tier 3 as a warning, because tier 3 has
legitimate explanations (a genuine repeat order, a monthly retainer).

`find_duplicates` is a pure function over the candidate list so it can be
tested without a database. It scans every prior record, which is fine at a few
thousand invoices and would need indexed queries beyond that -- noted as a
known limit in the README.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from app.domains.validation.dates import parse_loose
from app.schemas.invoice import DuplicateMatch, ExtractedInvoice, InvoiceRecord

# Legal-form suffixes and noise words that differ between a supplier's own
# invoices: "Acme Ltd" and "ACME Limited" are the same supplier.
_VENDOR_NOISE = (
    "limited",
    "ltd",
    "plc",
    "llp",
    "lp",
    "incorporated",
    "inc",
    "company",
    "co",
    "group",
    "holdings",
    "uk",
    "the",
)

_SYMBOLS = {"GBP": "£", "EUR": "€", "USD": "$"}


def normalise_vendor(name: str | None) -> str | None:
    """Reduce a trading name to a comparison key."""
    if not name:
        return None
    words = re.findall(r"[a-z0-9]+", name.lower())
    kept = [word for word in words if word not in _VENDOR_NOISE]
    # If a name is nothing but noise words ("The Co"), keep it as-is rather
    # than collapsing it to an empty key that matches every other such name.
    return "".join(kept) or "".join(words) or None


def normalise_invoice_number(number: str | None) -> str | None:
    """Uppercase and strip punctuation: 'INV-1042' and 'inv 1042' match."""
    if not number:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9]", "", number).upper()
    return cleaned or None


def _money(value: float | int | None) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except ArithmeticError:
        return None


def _fmt(value: Decimal | None, currency: str | None) -> str:
    if value is None:
        return "an unknown amount"
    code = (currency or "").upper().strip()
    symbol = _SYMBOLS.get(code)
    return f"{symbol}{value:,.2f}" if symbol else f"{value:,.2f} {code}".strip()


def _human_date(value: date | None) -> str:
    if value is None:
        return "an unknown date"
    return f"{value.day} {value.strftime('%B %Y')}"


def _describe(record: InvoiceRecord) -> str:
    bits = []
    if record.extracted.invoice_number:
        bits.append(f"invoice {record.extracted.invoice_number}")
    if record.extracted.vendor_name:
        bits.append(f"from {record.extracted.vendor_name}")
    return " ".join(bits) or f"a previous upload ({record.filename})"


def find_duplicates(
    extracted: ExtractedInvoice,
    file_sha256: str,
    existing: Sequence[InvoiceRecord],
    *,
    window_days: int = 7,
    amount_tolerance: float = 0.01,
) -> list[DuplicateMatch]:
    """Return at most one match per prior invoice, strongest tier first."""
    vendor_key = normalise_vendor(extracted.vendor_name)
    number_key = normalise_invoice_number(extracted.invoice_number)
    total = _money(extracted.total_amount)
    invoice_date = parse_loose(extracted.invoice_date)
    tolerance = _money(amount_tolerance) or Decimal("0.01")

    matches: list[DuplicateMatch] = []
    seen_ids: set[str] = set()

    def add(kind: str, record: InvoiceRecord, message: str) -> None:
        if record.id in seen_ids:
            return
        seen_ids.add(record.id)
        matches.append(
            DuplicateMatch(
                kind=kind,  # type: ignore[arg-type]
                invoice_id=record.id,
                message=message,
                vendor_name=record.extracted.vendor_name,
                invoice_number=record.extracted.invoice_number,
                total_amount=record.extracted.total_amount,
                invoice_date=record.extracted.invoice_date,
                status=record.status,
                processed_at=record.created_at,
            )
        )

    # Tier 1: identical bytes.
    for record in existing:
        if record.file_sha256 == file_sha256:
            add(
                "identical_file",
                record,
                f"This is the same file as {_describe(record)}, uploaded on "
                f"{_human_date(record.created_at.date())} "
                f"(currently {record.status}).",
            )

    # Tier 2: same supplier reference.
    if vendor_key and number_key:
        for record in existing:
            if record.id in seen_ids:
                continue
            if (
                normalise_vendor(record.extracted.vendor_name) == vendor_key
                and normalise_invoice_number(record.extracted.invoice_number) == number_key
            ):
                add(
                    "same_invoice_number",
                    record,
                    f"{_describe(record)} was already processed on "
                    f"{_human_date(record.created_at.date())} for "
                    f"{_fmt(_money(record.extracted.total_amount), record.extracted.currency)} "
                    f"(currently {record.status}).",
                )

    # Tier 3: same supplier and amount, close in time, different reference.
    if vendor_key and total is not None and invoice_date is not None:
        for record in existing:
            if record.id in seen_ids:
                continue
            if normalise_vendor(record.extracted.vendor_name) != vendor_key:
                continue
            other_total = _money(record.extracted.total_amount)
            other_date = parse_loose(record.extracted.invoice_date)
            if other_total is None or other_date is None:
                continue
            if abs(other_total - total) > tolerance:
                continue
            if abs((other_date - invoice_date).days) > window_days:
                continue
            other_number = normalise_invoice_number(record.extracted.invoice_number)
            if number_key and other_number == number_key:
                continue  # already covered by tier 2
            add(
                "near_match",
                record,
                f"{_describe(record)}, dated {_human_date(other_date)}, is for the "
                f"same amount ({_fmt(total, extracted.currency)}) from the same "
                f"supplier within {window_days} days. It may be the same charge "
                f"re-issued under a new reference (currently {record.status}).",
            )

    return matches
