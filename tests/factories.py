"""Builders for test fixtures.

`make_extracted()` returns an invoice that passes every check, so each test can
break exactly one thing and assert on that.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.schemas.invoice import (
    ExtractedInvoice,
    ExtractionMeta,
    InvoiceRecord,
    LineItem,
    ValidationReport,
)

# A real VAT number shape that passes the mod-97 check.
VALID_VAT = "GB 980780684"


def make_extracted(**overrides: Any) -> ExtractedInvoice:
    defaults: dict[str, Any] = {
        "document_type": "invoice",
        "vendor_name": "Acme Ltd",
        "vendor_vat_number": VALID_VAT,
        "vendor_address": "1 High Street, Leeds LS1 1AA",
        "invoice_number": "INV-1042",
        "purchase_order_number": "PO-5567",
        "invoice_date": "2025-11-10",
        "due_date": "2025-12-10",
        "currency": "GBP",
        "line_items": [
            LineItem(description="Consultancy", quantity=2, unit_price=1000.00, amount=2000.00)
        ],
        "subtotal": 2000.00,
        "tax_amount": 400.00,
        "total_amount": 2400.00,
        "field_confidences": [],
        "extraction_notes": None,
    }
    defaults.update(overrides)
    return ExtractedInvoice(**defaults)


def make_record(
    record_id: str = "rec-1",
    file_sha256: str = "hash-1",
    created_at: datetime | None = None,
    status: str = "approved",
    **overrides: Any,
) -> InvoiceRecord:
    return InvoiceRecord(
        id=record_id,
        filename=f"{record_id}.pdf",
        content_type="application/pdf",
        file_sha256=file_sha256,
        extracted=make_extracted(**overrides),
        validation=ValidationReport(verdict="safe_to_approve"),
        extraction=ExtractionMeta(provider_model="test-model", latency_ms=1),
        created_at=created_at or datetime(2025, 11, 14, 9, 30),
        status=status,  # type: ignore[arg-type]
    )
