from datetime import date

from app.domains.validation.validators import build_report
from app.schemas.invoice import FieldConfidence
from tests.factories import make_extracted

TODAY = date(2025, 11, 20)


def codes(report) -> set[str]:
    return {check.code for check in report.checks}


def test_clean_invoice_is_safe_to_approve():
    report = build_report(make_extracted(), today=TODAY)
    assert report.verdict == "safe_to_approve"
    assert report.checks == []


def test_totals_mismatch_blocks_and_reports_the_difference():
    report = build_report(make_extracted(total_amount=2500.00), today=TODAY)
    assert report.verdict == "blocked"
    assert "TOTALS_MISMATCH" in codes(report)
    message = next(c.message for c in report.checks if c.code == "TOTALS_MISMATCH")
    assert "out by £100.00" in message


def test_arithmetic_overrides_high_model_confidence():
    """The point of the deterministic layer: a confident model is still wrong."""
    report = build_report(
        make_extracted(
            total_amount=2500.00,
            field_confidences=[
                FieldConfidence(field="total_amount", confidence=0.99, source_text="2,500.00")
            ],
        ),
        today=TODAY,
    )
    assert report.verdict == "blocked"
    assert "TOTALS_MISMATCH" in codes(report)


def test_rounding_inside_tolerance_is_not_flagged():
    report = build_report(make_extracted(total_amount=2400.01), today=TODAY)
    assert report.verdict == "safe_to_approve"


def test_line_items_not_summing_to_subtotal_warns():
    report = build_report(
        make_extracted(
            line_items=[{"description": "Consultancy", "amount": 1900.00}],
        ),
        today=TODAY,
    )
    assert report.verdict == "needs_review"
    assert "LINE_ITEMS_MISMATCH" in codes(report)


def test_per_line_arithmetic_is_checked():
    report = build_report(
        make_extracted(
            line_items=[
                {"description": "Consultancy", "quantity": 3, "unit_price": 1000.00, "amount": 2000.00}
            ],
        ),
        today=TODAY,
    )
    assert "LINE_MATH_MISMATCH" in codes(report)


def test_credit_note_is_blocked_from_payment():
    report = build_report(make_extracted(document_type="credit_note"), today=TODAY)
    assert report.verdict == "blocked"
    assert "DOC_CREDIT_NOTE" in codes(report)


def test_non_invoice_document_is_blocked():
    report = build_report(make_extracted(document_type="other"), today=TODAY)
    assert report.verdict == "blocked"
    assert "DOC_NOT_INVOICE" in codes(report)


def test_missing_critical_field_blocks():
    report = build_report(make_extracted(total_amount=None), today=TODAY)
    assert report.verdict == "blocked"
    assert "MISSING_REQUIRED" in codes(report)
    assert report.field_states["total_amount"] == "missing"


def test_negative_total_blocks_as_probable_credit_note():
    report = build_report(
        make_extracted(total_amount=-2400.00, subtotal=-2000.00, tax_amount=-400.00, line_items=[]),
        today=TODAY,
    )
    assert report.verdict == "blocked"
    assert "NEGATIVE_TOTAL" in codes(report)


def test_future_invoice_date_warns():
    report = build_report(
        make_extracted(invoice_date="2026-01-15", due_date=None), today=TODAY
    )
    assert report.verdict == "needs_review"
    assert "FUTURE_INVOICE_DATE" in codes(report)


def test_unparseable_date_warns():
    report = build_report(
        make_extracted(invoice_date="sometime in November", due_date=None), today=TODAY
    )
    assert "DATE_UNPARSEABLE" in codes(report)


def test_ambiguous_numeric_date_is_surfaced_as_info():
    report = build_report(
        make_extracted(invoice_date="03/04/2025", due_date=None), today=TODAY
    )
    assert "DATE_AMBIGUOUS" in codes(report)
    # Info alone must not drag the verdict down.
    assert report.verdict == "safe_to_approve"


def test_due_date_before_invoice_date_warns():
    report = build_report(
        make_extracted(invoice_date="2025-11-10", due_date="2025-10-01"), today=TODAY
    )
    assert "DUE_BEFORE_INVOICE" in codes(report)


def test_foreign_currency_warns():
    report = build_report(make_extracted(currency="EUR"), today=TODAY)
    assert report.verdict == "needs_review"
    assert "CURRENCY_NOT_GBP" in codes(report)


def test_mistyped_vat_number_warns():
    report = build_report(make_extracted(vendor_vat_number="GB123456789"), today=TODAY)
    assert "VAT_CHECKSUM_FAILED" in codes(report)


def test_vat_charged_without_a_vat_number_warns():
    report = build_report(make_extracted(vendor_vat_number=None), today=TODAY)
    assert "VAT_CHARGED_WITHOUT_NUMBER" in codes(report)


def test_overseas_vat_number_is_not_treated_as_a_failure():
    report = build_report(make_extracted(vendor_vat_number="DE123456789"), today=TODAY)
    assert "VAT_UNRECOGNISED" in codes(report)
    assert report.verdict == "safe_to_approve"


def test_low_model_confidence_on_a_critical_field_warns():
    report = build_report(
        make_extracted(
            field_confidences=[
                FieldConfidence(field="total_amount", confidence=0.42, source_text="2,400.00")
            ]
        ),
        today=TODAY,
    )
    assert report.verdict == "needs_review"
    assert "LOW_CONFIDENCE" in codes(report)


def test_field_states_mark_flagged_and_missing_fields():
    report = build_report(
        make_extracted(currency="EUR", vendor_address=None), today=TODAY
    )
    assert report.field_states["currency"] == "review"
    assert report.field_states["total_amount"] == "review"
    assert report.field_states["vendor_address"] == "missing"
    assert report.field_states["vendor_name"] == "ok"


def test_blockers_are_listed_before_warnings():
    report = build_report(
        make_extracted(total_amount=2500.00, currency="EUR"), today=TODAY
    )
    assert report.checks[0].severity == "blocker"
