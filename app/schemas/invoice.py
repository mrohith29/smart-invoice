"""Models for extraction, validation and the HTTP API.

The `Extracted*` models double as the Gemini `response_schema`, so they stay
deliberately flat and use plain scalar types. Two consequences worth knowing:

* Dates arrive as strings, not `date`. Suppliers print dates in wildly
  different formats and we want an explicit, visible validation failure when
  one cannot be parsed -- not a silent coercion inside the SDK.
* Money arrives as `float`, because that is what the JSON Schema subset
  offers. Arithmetic checks convert to `Decimal` before comparing; see
  `app.domains.validation.validators`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

DocumentType = Literal["invoice", "credit_note", "other"]
Severity = Literal["info", "warning", "blocker"]
Verdict = Literal["safe_to_approve", "needs_review", "blocked"]
FieldState = Literal["ok", "review", "missing"]
InvoiceStatus = Literal["pending", "awaiting_approval", "approved", "rejected"]
Role = Literal["clerk", "admin"]
WorkflowAction = Literal["correct", "submit", "approve", "reject", "return"]
DuplicateKind = Literal["identical_file", "same_invoice_number", "near_match"]

# Fields a clerk cannot pay an invoice without.
CRITICAL_FIELDS = ("vendor_name", "invoice_number", "total_amount")


class LineItem(BaseModel):
    description: str = Field(description="Item or service description as printed")
    quantity: float | None = Field(default=None, description="Quantity if shown")
    unit_price: float | None = Field(default=None, description="Price per unit if shown")
    amount: float | None = Field(default=None, description="Line total as printed")


class FieldConfidence(BaseModel):
    """The model's own confidence in one field, plus what it claims it read.

    `source_text` is the useful half: a clerk can check a verbatim quote
    against the document far faster than they can interpret a number.
    """

    field: str = Field(description="Field name, e.g. 'total_amount'")
    confidence: float = Field(description="0.0 to 1.0")
    source_text: str = Field(description="The exact text read from the document")


class ExtractedInvoice(BaseModel):
    document_type: DocumentType = Field(
        description="'invoice' for a payable invoice, 'credit_note' for a refund "
        "or credit, 'other' for anything that is not either"
    )
    vendor_name: str | None = Field(default=None, description="Supplier's trading name")
    vendor_vat_number: str | None = Field(default=None, description="VAT number as printed")
    vendor_address: str | None = Field(default=None, description="Supplier's address")
    invoice_number: str | None = Field(default=None, description="Supplier's invoice reference")
    purchase_order_number: str | None = Field(
        default=None, description="Customer PO number if quoted"
    )
    invoice_date: str | None = Field(default=None, description="Date of issue, as printed")
    due_date: str | None = Field(default=None, description="Payment due date, as printed")
    currency: str | None = Field(default=None, description="ISO 4217 code, e.g. GBP")
    line_items: list[LineItem] = Field(default_factory=list)
    subtotal: float | None = Field(default=None, description="Net total before tax")
    tax_amount: float | None = Field(default=None, description="VAT or other tax total")
    total_amount: float | None = Field(default=None, description="Gross total payable")
    field_confidences: list[FieldConfidence] = Field(default_factory=list)
    extraction_notes: str | None = Field(
        default=None,
        description="Anything ambiguous, illegible or unusual about the document",
    )


class Check(BaseModel):
    """One deterministic validation result."""

    code: str
    severity: Severity
    message: str
    fields: list[str] = Field(default_factory=list)


class ValidationReport(BaseModel):
    verdict: Verdict
    checks: list[Check] = Field(default_factory=list)
    field_states: dict[str, FieldState] = Field(default_factory=dict)


class DuplicateMatch(BaseModel):
    kind: DuplicateKind
    invoice_id: str
    message: str
    vendor_name: str | None = None
    invoice_number: str | None = None
    total_amount: float | None = None
    invoice_date: str | None = None
    status: InvoiceStatus | None = None
    processed_at: datetime | None = None


class Correction(BaseModel):
    """A clerk's edit to an extracted field.

    Kept for two reasons: it is the audit trail a council needs, and the
    distribution of corrected fields shows where the model is actually weak.
    `by` also enforces segregation of duties -- whoever corrected a figure is
    barred from approving it.
    """

    field: str
    previous: Any | None = None
    new: Any | None = None
    at: datetime
    by: str | None = None


class WorkflowEvent(BaseModel):
    """One step in an invoice's journey, for the audit trail.

    A council has to be able to answer "who approved this payment, and on what
    basis" long after the fact, so every transition is recorded with the actor,
    their role, and any reason they gave.
    """

    action: WorkflowAction
    role: Role
    actor: str
    at: datetime
    from_status: InvoiceStatus
    to_status: InvoiceStatus
    reason: str | None = None


class ExtractionMeta(BaseModel):
    # Not `model_name`: Pydantic reserves the `model_` prefix and warns on it.
    provider_model: str
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    # How many model calls it took, counting retries and fallbacks. Anything
    # above 1 means the provider was struggling, which is worth seeing.
    attempts: int = 1


class InvoiceRecord(BaseModel):
    id: str
    filename: str
    content_type: str
    file_sha256: str
    extracted: ExtractedInvoice
    validation: ValidationReport
    duplicates: list[DuplicateMatch] = Field(default_factory=list)
    status: InvoiceStatus = "pending"
    corrections: list[Correction] = Field(default_factory=list)
    events: list[WorkflowEvent] = Field(default_factory=list)
    extraction: ExtractionMeta
    created_at: datetime
    submitted_by: str | None = None
    submitted_at: datetime | None = None
    approved_by: str | None = None
    approved_at: datetime | None = None
    override_reason: str | None = None


class InvoiceSummary(BaseModel):
    """Row shape for the history list."""

    id: str
    filename: str
    vendor_name: str | None
    invoice_number: str | None
    total_amount: float | None
    currency: str | None
    invoice_date: str | None
    verdict: Verdict
    status: InvoiceStatus
    created_at: datetime


class CorrectionRequest(BaseModel):
    """Clerk field edits: a partial map of extracted-field name to new value."""

    fields: dict[str, Any]


class SubmitRequest(BaseModel):
    """A clerk sending an invoice on for approval."""

    note: str | None = None


class ApprovalRequest(BaseModel):
    override_reason: str | None = None


class ReasonRequest(BaseModel):
    """Rejecting or returning an invoice always needs a stated reason."""

    reason: str
