"""Deterministic checks over an extracted invoice.

This module is the reason a clerk can trust the output, and it is deliberately
free of any AI. The model's self-reported confidence is kept and shown, but it
is weak evidence: a language model reporting 0.95 is expressing a habit, not a
calibrated probability. What can actually be verified is arithmetic, date
sanity, VAT-number structure and whether we have seen the document before.

Every check returns a `Check` with a stable `code`, a severity and a message
written for a clerk rather than a developer. Severity rolls up to one verdict:

    blocker  -> blocked          (do not pay without a human decision)
    warning  -> needs_review     (a human should look at the flagged fields)
    none     -> safe_to_approve

`today` is injectable so the date checks are testable.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation

from app.domains.validation import vat
from app.domains.validation.dates import is_ambiguous_numeric, parse_loose
from app.schemas.invoice import (
    CRITICAL_FIELDS,
    Check,
    DuplicateMatch,
    ExtractedInvoice,
    FieldState,
    ValidationReport,
    Verdict,
)

_STALE_DAYS = 365
_LOW_CONFIDENCE = 0.70

_SYMBOLS = {"GBP": "£", "EUR": "€", "USD": "$"}

# Scalar fields that get a per-field state in the UI.
_TRACKED_FIELDS = (
    "vendor_name",
    "vendor_vat_number",
    "vendor_address",
    "invoice_number",
    "purchase_order_number",
    "invoice_date",
    "due_date",
    "currency",
    "subtotal",
    "tax_amount",
    "total_amount",
)

_FIELD_LABELS = {
    "vendor_name": "supplier name",
    "invoice_number": "invoice number",
    "total_amount": "invoice total",
}


def _money(value: float | int | str | None) -> Decimal | None:
    """Convert to Decimal for comparison. Floats arrive via JSON; str() first."""
    if value is None:
        return None
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, ArithmeticError):
        return None


def _fmt(value: Decimal | None, currency: str | None) -> str:
    if value is None:
        return "not found"
    code = (currency or "").upper().strip()
    symbol = _SYMBOLS.get(code)
    if symbol:
        return f"{symbol}{value:,.2f}"
    return f"{value:,.2f} {code}".strip()


def _check_document_type(extracted: ExtractedInvoice) -> list[Check]:
    if extracted.document_type == "credit_note":
        return [
            Check(
                code="DOC_CREDIT_NOTE",
                severity="blocker",
                message=(
                    "This is a credit note, not a payable invoice. It should reduce "
                    "what is owed to this supplier, not trigger a payment."
                ),
                fields=["document_type"],
            )
        ]
    if extracted.document_type == "other":
        return [
            Check(
                code="DOC_NOT_INVOICE",
                severity="blocker",
                message=(
                    "This document does not look like an invoice or a credit note, "
                    "so the fields below may be meaningless."
                ),
                fields=["document_type"],
            )
        ]
    return []


def _check_required(extracted: ExtractedInvoice) -> list[Check]:
    checks: list[Check] = []
    for field in CRITICAL_FIELDS:
        if getattr(extracted, field, None) in (None, "", []):
            label = _FIELD_LABELS.get(field, field.replace("_", " "))
            checks.append(
                Check(
                    code="MISSING_REQUIRED",
                    severity="blocker",
                    message=(
                        f"No {label} could be read from this document. It cannot be "
                        "paid or checked for duplicates without one."
                    ),
                    fields=[field],
                )
            )
    return checks


def _check_totals(extracted: ExtractedInvoice, tolerance: Decimal) -> list[Check]:
    checks: list[Check] = []
    subtotal = _money(extracted.subtotal)
    tax = _money(extracted.tax_amount)
    total = _money(extracted.total_amount)
    currency = extracted.currency

    if total is None:
        return checks  # covered by the required-field check

    if total < 0:
        checks.append(
            Check(
                code="NEGATIVE_TOTAL",
                severity="blocker",
                message=(
                    f"The total is negative ({_fmt(total, currency)}). This is "
                    "probably a credit note that is labelled as an invoice."
                ),
                fields=["total_amount"],
            )
        )
    elif total == 0:
        checks.append(
            Check(
                code="ZERO_TOTAL",
                severity="warning",
                message="The total reads as zero. Check whether a figure was missed.",
                fields=["total_amount"],
            )
        )

    if subtotal is not None and tax is not None:
        expected = subtotal + tax
        delta = abs(expected - total)
        if delta > tolerance:
            checks.append(
                Check(
                    code="TOTALS_MISMATCH",
                    severity="blocker",
                    message=(
                        f"The figures do not add up: {_fmt(subtotal, currency)} plus "
                        f"{_fmt(tax, currency)} VAT is {_fmt(expected, currency)}, but "
                        f"the total reads {_fmt(total, currency)} "
                        f"— out by {_fmt(delta, currency)}."
                    ),
                    fields=["subtotal", "tax_amount", "total_amount"],
                )
            )
    elif subtotal is not None and tax is None:
        delta = abs(subtotal - total)
        if delta > tolerance:
            checks.append(
                Check(
                    code="SUBTOTAL_MISMATCH",
                    severity="warning",
                    message=(
                        f"No VAT amount was found, but the subtotal "
                        f"({_fmt(subtotal, currency)}) and total "
                        f"({_fmt(total, currency)}) differ by {_fmt(delta, currency)}."
                    ),
                    fields=["subtotal", "total_amount"],
                )
            )
    return checks


def _check_line_items(extracted: ExtractedInvoice, tolerance: Decimal) -> list[Check]:
    checks: list[Check] = []
    currency = extracted.currency

    if not extracted.line_items:
        checks.append(
            Check(
                code="NO_LINE_ITEMS",
                severity="info",
                message=(
                    "No line items were found, so the total cannot be checked against "
                    "a breakdown."
                ),
                fields=["line_items"],
            )
        )
        return checks

    amounts = [_money(item.amount) for item in extracted.line_items]
    if any(amount is None for amount in amounts):
        checks.append(
            Check(
                code="LINE_ITEM_AMOUNT_MISSING",
                severity="warning",
                message=(
                    f"{sum(1 for a in amounts if a is None)} of "
                    f"{len(amounts)} line items have no amount, so the breakdown "
                    "cannot be fully checked."
                ),
                fields=["line_items"],
            )
        )

    # Per-line arithmetic, where the invoice shows enough to check it.
    for index, item in enumerate(extracted.line_items):
        quantity = _money(item.quantity)
        unit_price = _money(item.unit_price)
        amount = _money(item.amount)
        if quantity is None or unit_price is None or amount is None:
            continue
        expected = (quantity * unit_price).quantize(Decimal("0.01"))
        if abs(expected - amount) > tolerance:
            checks.append(
                Check(
                    code="LINE_MATH_MISMATCH",
                    severity="warning",
                    message=(
                        f'Line {index + 1} ("{item.description[:40]}"): '
                        f"{quantity} x {_fmt(unit_price, currency)} is "
                        f"{_fmt(expected, currency)}, but the line reads "
                        f"{_fmt(amount, currency)}."
                    ),
                    fields=["line_items"],
                )
            )

    summed = sum((a for a in amounts if a is not None), Decimal("0.00"))
    compare_to = _money(extracted.subtotal)
    compare_label = "subtotal"
    if compare_to is None:
        compare_to = _money(extracted.total_amount)
        compare_label = "total"
    if compare_to is not None:
        delta = abs(summed - compare_to)
        if delta > tolerance:
            checks.append(
                Check(
                    code="LINE_ITEMS_MISMATCH",
                    severity="warning",
                    message=(
                        f"The line items add up to {_fmt(summed, currency)}, but the "
                        f"{compare_label} reads {_fmt(compare_to, currency)} "
                        f"— out by {_fmt(delta, currency)}. This can be legitimate "
                        "(delivery or discount lines) but is worth a look."
                    ),
                    fields=["line_items", compare_label],
                )
            )
    return checks


def _check_dates(extracted: ExtractedInvoice, today: date) -> list[Check]:
    checks: list[Check] = []
    raw_invoice, raw_due = extracted.invoice_date, extracted.due_date
    invoice_date = parse_loose(raw_invoice)
    due_date = parse_loose(raw_due)

    if not raw_invoice:
        checks.append(
            Check(
                code="INVOICE_DATE_MISSING",
                severity="warning",
                message=(
                    "No invoice date was found. Payment terms and duplicate checks "
                    "both depend on it."
                ),
                fields=["invoice_date"],
            )
        )
    elif invoice_date is None:
        checks.append(
            Check(
                code="DATE_UNPARSEABLE",
                severity="warning",
                message=f'The invoice date "{raw_invoice}" could not be read as a date.',
                fields=["invoice_date"],
            )
        )
    else:
        if is_ambiguous_numeric(raw_invoice):
            checks.append(
                Check(
                    code="DATE_AMBIGUOUS",
                    severity="info",
                    message=(
                        f'"{raw_invoice}" could be read either day-first or '
                        f"month-first. Read as {invoice_date.isoformat()} "
                        "(UK day-first)."
                    ),
                    fields=["invoice_date"],
                )
            )
        if invoice_date > today:
            checks.append(
                Check(
                    code="FUTURE_INVOICE_DATE",
                    severity="warning",
                    message=(
                        f"The invoice is dated {invoice_date.isoformat()}, which is in "
                        "the future."
                    ),
                    fields=["invoice_date"],
                )
            )
        elif (today - invoice_date).days > _STALE_DAYS:
            checks.append(
                Check(
                    code="STALE_INVOICE",
                    severity="info",
                    message=(
                        f"The invoice is dated {invoice_date.isoformat()}, over a year "
                        "ago. Check it has not already been settled."
                    ),
                    fields=["invoice_date"],
                )
            )

    if raw_due and due_date is None:
        checks.append(
            Check(
                code="DATE_UNPARSEABLE",
                severity="warning",
                message=f'The due date "{raw_due}" could not be read as a date.',
                fields=["due_date"],
            )
        )
    if invoice_date and due_date and due_date < invoice_date:
        checks.append(
            Check(
                code="DUE_BEFORE_INVOICE",
                severity="warning",
                message=(
                    f"The due date ({due_date.isoformat()}) is before the invoice date "
                    f"({invoice_date.isoformat()})."
                ),
                fields=["due_date", "invoice_date"],
            )
        )
    return checks


def _check_currency(extracted: ExtractedInvoice) -> list[Check]:
    code = (extracted.currency or "").upper().strip()
    if not code:
        return [
            Check(
                code="CURRENCY_MISSING",
                severity="warning",
                message="No currency was found. Confirm the invoice is in sterling.",
                fields=["currency"],
            )
        ]
    if code != "GBP":
        return [
            Check(
                code="CURRENCY_NOT_GBP",
                severity="warning",
                message=(
                    f"This invoice is in {code}, not sterling. It needs a conversion "
                    "rate and probably a different payment route."
                ),
                fields=["currency", "total_amount"],
            )
        ]
    return []


def _check_vat(extracted: ExtractedInvoice) -> list[Check]:
    raw = extracted.vendor_vat_number
    tax = _money(extracted.tax_amount)
    result = vat.check_uk_vat(raw)

    if not raw:
        if tax is not None and tax > 0:
            return [
                Check(
                    code="VAT_CHARGED_WITHOUT_NUMBER",
                    severity="warning",
                    message=(
                        f"VAT of {_fmt(tax, extracted.currency)} is charged but no VAT "
                        "number was found. A valid VAT invoice must show one."
                    ),
                    fields=["vendor_vat_number", "tax_amount"],
                )
            ]
        return [
            Check(
                code="VAT_ABSENT",
                severity="info",
                message="No VAT number shown, and no VAT charged.",
                fields=["vendor_vat_number"],
            )
        ]
    if result is False:
        return [
            Check(
                code="VAT_CHECKSUM_FAILED",
                severity="warning",
                message=(
                    f'The VAT number "{raw}" is not a valid UK VAT number — it '
                    "fails the check-digit test, so it is mistyped or misread."
                ),
                fields=["vendor_vat_number"],
            )
        ]
    if result is None:
        return [
            Check(
                code="VAT_UNRECOGNISED",
                severity="info",
                message=(
                    f'"{raw}" is not in UK VAT number format, so it could not be '
                    "checked. It may be a valid overseas number."
                ),
                fields=["vendor_vat_number"],
            )
        ]
    return []


def _check_confidence(extracted: ExtractedInvoice) -> list[Check]:
    checks: list[Check] = []
    for entry in extracted.field_confidences:
        if entry.field in CRITICAL_FIELDS and entry.confidence < _LOW_CONFIDENCE:
            checks.append(
                Check(
                    code="LOW_CONFIDENCE",
                    severity="warning",
                    message=(
                        f"The model was unsure about "
                        f"{_FIELD_LABELS.get(entry.field, entry.field)} "
                        f"(reported {entry.confidence:.0%}"
                        + (f', read as "{entry.source_text}"' if entry.source_text else "")
                        + "). Check it against the document."
                    ),
                    fields=[entry.field],
                )
            )
    return checks


def _checks_from_duplicates(duplicates: Sequence[DuplicateMatch]) -> list[Check]:
    severity_by_kind = {
        "identical_file": "blocker",
        "same_invoice_number": "blocker",
        "near_match": "warning",
    }
    return [
        Check(
            code=f"DUPLICATE_{match.kind.upper()}",
            severity=severity_by_kind.get(match.kind, "warning"),
            message=match.message,
            fields=["invoice_number", "vendor_name", "total_amount"],
        )
        for match in duplicates
    ]


def rollup(checks: Iterable[Check]) -> Verdict:
    severities = {check.severity for check in checks}
    if "blocker" in severities:
        return "blocked"
    if "warning" in severities:
        return "needs_review"
    return "safe_to_approve"


def _field_states(
    extracted: ExtractedInvoice, checks: Sequence[Check]
) -> dict[str, FieldState]:
    flagged = {
        field
        for check in checks
        if check.severity in ("warning", "blocker")
        for field in check.fields
    }
    states: dict[str, FieldState] = {}
    for field in _TRACKED_FIELDS:
        if getattr(extracted, field, None) in (None, "", []):
            states[field] = "missing"
        elif field in flagged:
            states[field] = "review"
        else:
            states[field] = "ok"
    return states


def build_report(
    extracted: ExtractedInvoice,
    duplicates: Sequence[DuplicateMatch] = (),
    *,
    tolerance: float = 0.02,
    today: date | None = None,
) -> ValidationReport:
    """Run every check and roll the results up into one verdict."""
    today = today or date.today()
    tolerance_dec = _money(tolerance) or Decimal("0.02")

    checks: list[Check] = [
        *_check_document_type(extracted),
        *_check_required(extracted),
        *_check_totals(extracted, tolerance_dec),
        *_check_line_items(extracted, tolerance_dec),
        *_check_dates(extracted, today),
        *_check_currency(extracted),
        *_check_vat(extracted),
        *_check_confidence(extracted),
        *_checks_from_duplicates(duplicates),
    ]
    severity_order = {"blocker": 0, "warning": 1, "info": 2}
    checks.sort(key=lambda check: severity_order.get(check.severity, 3))

    return ValidationReport(
        verdict=rollup(checks),
        checks=checks,
        field_states=_field_states(extracted, checks),
    )
