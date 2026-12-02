"""Invoice upload, correction and the clerk/approver workflow.

Endpoints map one-to-one onto the workflow actions in
`app.domains.workflow.transitions`, which holds the rules about who may do
what. This layer only translates HTTP to those calls and back.
"""

from __future__ import annotations

import hashlib
import logging
import mimetypes
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response

from app.api.deps import get_actor, get_extractor, get_repository
from app.core.config import Settings, get_settings
from app.domains.duplicates.detector import find_duplicates
from app.domains.extraction.gemini import ExtractionError, InvoiceExtractor
from app.domains.storage.repository import InvoiceRepository
from app.domains.validation.validators import build_report
from app.domains.workflow import transitions
from app.domains.workflow.transitions import Actor, WorkflowError
from app.schemas.invoice import (
    ApprovalRequest,
    Correction,
    CorrectionRequest,
    ExtractedInvoice,
    InvoiceRecord,
    InvoiceStatus,
    InvoiceSummary,
    ReasonRequest,
    SubmitRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/invoices", tags=["invoices"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _resolve_mime_type(upload: UploadFile) -> str:
    """Trust the declared type unless it is the generic fallback."""
    declared = (upload.content_type or "").lower()
    if declared and declared != "application/octet-stream":
        return declared
    guessed, _ = mimetypes.guess_type(upload.filename or "")
    return guessed or declared or "application/octet-stream"


def _safe_filename(filename: str) -> str:
    """Strip what would break -- or be injected into -- a response header.

    The name came from an upload, so it is user input: a quote or a newline in
    it would corrupt `Content-Disposition`.
    """
    cleaned = "".join(char for char in filename if char.isprintable() and char != '"')
    return cleaned.strip() or "invoice"


def _to_summary(record: InvoiceRecord) -> InvoiceSummary:
    return InvoiceSummary(
        id=record.id,
        filename=record.filename,
        vendor_name=record.extracted.vendor_name,
        invoice_number=record.extracted.invoice_number,
        total_amount=record.extracted.total_amount,
        currency=record.extracted.currency,
        invoice_date=record.extracted.invoice_date,
        verdict=record.validation.verdict,
        status=record.status,
        created_at=record.created_at,
    )


async def _load(invoice_id: str, repository: InvoiceRepository) -> InvoiceRecord:
    record = await repository.get(invoice_id)
    if record is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such invoice.")
    return record


def _guard(
    record: InvoiceRecord,
    action: str,
    actor: Actor,
    reason: str | None = None,
) -> None:
    """Apply the workflow rules, turning a refusal into the right HTTP code."""
    try:
        transitions.check(record, action, actor, reason=reason)  # type: ignore[arg-type]
    except WorkflowError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


async def _revalidate(
    record: InvoiceRecord, repository: InvoiceRepository, settings: Settings
) -> None:
    """Re-run duplicate detection and the checks, in place.

    Called after a clerk edits a field so the verdict reflects the corrected
    data -- fixing a mistyped total should visibly clear the blocker.
    """
    others = [other for other in await repository.list_all() if other.id != record.id]
    record.duplicates = find_duplicates(
        record.extracted,
        record.file_sha256,
        others,
        window_days=settings.near_duplicate_days,
    )
    record.validation = build_report(
        record.extracted, record.duplicates, tolerance=settings.amount_tolerance
    )


@router.post("", response_model=InvoiceRecord, status_code=status.HTTP_201_CREATED)
async def upload_invoice(
    file: UploadFile = File(...),
    actor: Actor = Depends(get_actor),
    repository: InvoiceRepository = Depends(get_repository),
    extractor: InvoiceExtractor = Depends(get_extractor),
    settings: Settings = Depends(get_settings),
) -> InvoiceRecord:
    # Clerks bring invoices in; approvers decide on them. Keeping upload out of
    # the approver's hands is the same separation as keeping editing out.
    if actor.role != "clerk":
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Only clerks upload invoices. Approvers review what clerks submit.",
        )

    data = await file.read()
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The uploaded file is empty.")
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"The file is larger than {settings.max_upload_mb} MB.",
        )

    mime_type = _resolve_mime_type(file)
    file_sha256 = hashlib.sha256(data).hexdigest()

    try:
        extracted, meta = await extractor.extract(data, mime_type)
    except ExtractionError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc

    existing = await repository.list_all()
    duplicates = find_duplicates(
        extracted, file_sha256, existing, window_days=settings.near_duplicate_days
    )
    report = build_report(extracted, duplicates, tolerance=settings.amount_tolerance)

    record = InvoiceRecord(
        id=uuid4().hex,
        filename=file.filename or "upload",
        content_type=mime_type,
        file_sha256=file_sha256,
        extracted=extracted,
        validation=report,
        duplicates=duplicates,
        extraction=meta,
        created_at=_now(),
    )
    # Duplicates are stored too: the ledger is the audit trail, and suppressing
    # the record would hide the fact that someone tried to process it twice.
    await repository.add(record)
    # The document is kept so an approver can see the paper behind the figures
    # every time the record is opened, not only in the session that read it.
    await repository.put_document(record.id, data, record.filename)
    return record


@router.get("", response_model=list[InvoiceSummary])
async def list_invoices(
    invoice_status: InvoiceStatus | None = Query(default=None, alias="status"),
    repository: InvoiceRepository = Depends(get_repository),
) -> list[InvoiceSummary]:
    """All invoices, or one queue.

    Approvers work from `?status=awaiting_approval`.
    """
    records = await repository.list_all()
    if invoice_status is not None:
        records = [record for record in records if record.status == invoice_status]
    return [_to_summary(record) for record in records]


@router.get("/{invoice_id}", response_model=InvoiceRecord)
async def get_invoice(
    invoice_id: str, repository: InvoiceRepository = Depends(get_repository)
) -> InvoiceRecord:
    return await _load(invoice_id, repository)


@router.get("/{invoice_id}/document")
async def get_invoice_document(
    invoice_id: str, repository: InvoiceRepository = Depends(get_repository)
) -> Response:
    """The stored upload, served for the preview pane.

    Returned inline with the type it arrived as, so the browser renders a PDF
    in its own viewer and an image as an image. A 404 here is a missing
    document rather than a missing invoice -- records created before documents
    were kept still open, just without a preview.
    """
    record = await _load(invoice_id, repository)
    data = await repository.get_document(invoice_id)
    if data is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "No document was stored for this invoice."
        )
    return Response(
        content=data,
        media_type=record.content_type,
        headers={
            # The bytes never change once uploaded, so let the browser keep them.
            "Cache-Control": "private, max-age=3600",
            "Content-Disposition": f'inline; filename="{_safe_filename(record.filename)}"',
        },
    )


@router.patch("/{invoice_id}", response_model=InvoiceRecord)
async def correct_invoice(
    invoice_id: str,
    payload: CorrectionRequest,
    actor: Actor = Depends(get_actor),
    repository: InvoiceRepository = Depends(get_repository),
    settings: Settings = Depends(get_settings),
) -> InvoiceRecord:
    """Apply a clerk's field edits, record them, and re-run every check.

    Clerks only. An approver who could edit the figures they approve would
    defeat the point of having two roles.
    """
    record = await _load(invoice_id, repository)
    _guard(record, "correct", actor)

    unknown = set(payload.fields) - set(ExtractedInvoice.model_fields)
    if unknown:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Unknown field(s): {', '.join(sorted(unknown))}.",
        )

    updated = record.extracted.model_dump()
    corrections: list[Correction] = []
    for field, value in payload.fields.items():
        if updated.get(field) == value:
            continue
        corrections.append(
            Correction(
                field=field,
                previous=updated.get(field),
                new=value,
                at=_now(),
                by=actor.name,
            )
        )
        updated[field] = value

    if not corrections:
        return record

    try:
        record.extracted = ExtractedInvoice.model_validate(updated)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc

    record.corrections.extend(corrections)
    transitions.apply(
        record,
        "correct",
        actor,
        reason=f"corrected {', '.join(c.field for c in corrections)}",
    )
    await _revalidate(record, repository, settings)
    await repository.replace(record)
    return record


@router.post("/{invoice_id}/submit", response_model=InvoiceRecord)
async def submit_invoice(
    invoice_id: str,
    payload: SubmitRequest,
    actor: Actor = Depends(get_actor),
    repository: InvoiceRepository = Depends(get_repository),
) -> InvoiceRecord:
    """Clerk hands the invoice to an approver."""
    record = await _load(invoice_id, repository)
    _guard(record, "submit", actor, payload.note)
    transitions.apply(record, "submit", actor, reason=payload.note)
    await repository.replace(record)
    return record


@router.post("/{invoice_id}/approve", response_model=InvoiceRecord)
async def approve_invoice(
    invoice_id: str,
    payload: ApprovalRequest,
    actor: Actor = Depends(get_actor),
    repository: InvoiceRepository = Depends(get_repository),
) -> InvoiceRecord:
    """Approver releases the invoice for payment.

    A blocked invoice can still be approved -- an approver may know something
    the tool does not -- but only deliberately, and the reason is kept.
    """
    record = await _load(invoice_id, repository)
    _guard(record, "approve", actor, payload.override_reason)
    transitions.apply(record, "approve", actor, reason=payload.override_reason)
    await repository.replace(record)
    return record


@router.post("/{invoice_id}/return", response_model=InvoiceRecord)
async def return_invoice(
    invoice_id: str,
    payload: ReasonRequest,
    actor: Actor = Depends(get_actor),
    repository: InvoiceRepository = Depends(get_repository),
) -> InvoiceRecord:
    """Approver sends it back to the clerk rather than editing it themselves."""
    record = await _load(invoice_id, repository)
    _guard(record, "return", actor, payload.reason)
    transitions.apply(record, "return", actor, reason=payload.reason)
    await repository.replace(record)
    return record


@router.post("/{invoice_id}/reject", response_model=InvoiceRecord)
async def reject_invoice(
    invoice_id: str,
    payload: ReasonRequest,
    actor: Actor = Depends(get_actor),
    repository: InvoiceRepository = Depends(get_repository),
) -> InvoiceRecord:
    """Either role can reject outright, with a reason, before payment."""
    record = await _load(invoice_id, repository)
    _guard(record, "reject", actor, payload.reason)
    transitions.apply(record, "reject", actor, reason=payload.reason)
    await repository.replace(record)
    return record
