"""End-to-end API tests with the model stubbed out.

The Gemini call is replaced by a fake so the whole upload -> correct ->
submit -> approve path is covered without an API key or any quota.

Identity comes from the `X-Role` and `X-Actor` headers, which is asserted
rather than authenticated -- see the README's known limits. The tests use it
the way the UI does.
"""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_extractor, get_repository
from app.domains.storage.repository import MemoryRepository
from app.main import app
from app.schemas.invoice import ExtractedInvoice, ExtractionMeta
from tests.factories import make_extracted

PDF = ("invoice.pdf", b"%PDF-1.4 fake bytes", "application/pdf")
OTHER_PDF = ("rescan.pdf", b"%PDF-1.4 different bytes", "application/pdf")


def clerk(name: str = "Sam Clerk") -> dict[str, str]:
    return {"X-Role": "clerk", "X-Actor": name}


def admin(name: str = "Dana Approver") -> dict[str, str]:
    return {"X-Role": "admin", "X-Actor": name}


class FakeExtractor:
    """Returns queued extractions in order, so each upload can differ."""

    def __init__(self, extractions: Sequence[ExtractedInvoice]) -> None:
        self._queue = list(extractions)

    async def extract(self, data: bytes, mime_type: str):
        extracted = self._queue.pop(0) if self._queue else make_extracted()
        return extracted, ExtractionMeta(provider_model="fake", latency_ms=1)


@pytest.fixture
def make_client():
    created: list[TestClient] = []

    def factory(extractions: Sequence[ExtractedInvoice] = ()):
        repository = MemoryRepository()
        # One instance for the whole client, mirroring the real singleton:
        # rebuilding it per request would reset the queue every upload.
        extractor = FakeExtractor(extractions)
        app.dependency_overrides[get_repository] = lambda: repository
        app.dependency_overrides[get_extractor] = lambda: extractor
        client = TestClient(app)
        created.append(client)
        return client

    yield factory
    app.dependency_overrides.clear()
    for client in created:
        client.close()


def upload(client: TestClient, file_tuple=PDF, headers=None):
    return client.post(
        "/api/invoices", files={"file": file_tuple}, headers=headers or clerk()
    )


# --- extraction and validation -------------------------------------------


def test_health_reports_configuration():
    client = TestClient(app)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_clean_upload_is_safe_to_approve(make_client):
    client = make_client([make_extracted()])
    response = upload(client)
    assert response.status_code == 201
    body = response.json()
    assert body["validation"]["verdict"] == "safe_to_approve"
    assert body["duplicates"] == []
    assert body["status"] == "pending"
    assert body["extracted"]["invoice_number"] == "INV-1042"


def test_empty_file_is_rejected(make_client):
    client = make_client([make_extracted()])
    response = client.post(
        "/api/invoices",
        files={"file": ("empty.pdf", b"", "application/pdf")},
        headers=clerk(),
    )
    assert response.status_code == 400


def test_missing_invoice_returns_404(make_client):
    client = make_client()
    assert client.get("/api/invoices/nope").status_code == 404


# --- duplicates ----------------------------------------------------------


def test_reuploading_the_same_file_is_blocked_as_a_duplicate(make_client):
    client = make_client([make_extracted(), make_extracted()])
    assert upload(client).status_code == 201

    second = upload(client).json()
    assert second["validation"]["verdict"] == "blocked"
    assert [d["kind"] for d in second["duplicates"]] == ["identical_file"]


def test_rescanned_invoice_with_same_number_is_blocked(make_client):
    client = make_client([make_extracted(), make_extracted()])
    upload(client, PDF)

    second = upload(client, OTHER_PDF).json()
    assert second["validation"]["verdict"] == "blocked"
    assert [d["kind"] for d in second["duplicates"]] == ["same_invoice_number"]


def test_reissued_invoice_is_flagged_for_review_not_blocked(make_client):
    client = make_client(
        [
            make_extracted(),
            make_extracted(invoice_number="INV-1099", invoice_date="2025-11-12"),
        ]
    )
    upload(client, PDF)

    second = upload(client, OTHER_PDF).json()
    assert [d["kind"] for d in second["duplicates"]] == ["near_match"]
    assert second["validation"]["verdict"] == "needs_review"


# --- corrections ---------------------------------------------------------


def test_correcting_a_total_clears_the_blocker_and_is_recorded(make_client):
    client = make_client([make_extracted(total_amount=2500.00)])
    created = upload(client).json()
    assert created["validation"]["verdict"] == "blocked"

    patched = client.patch(
        f"/api/invoices/{created['id']}",
        json={"fields": {"total_amount": 2400.00}},
        headers=clerk(),
    )
    assert patched.status_code == 200
    body = patched.json()
    assert body["validation"]["verdict"] == "safe_to_approve"
    assert len(body["corrections"]) == 1
    assert body["corrections"][0]["field"] == "total_amount"
    assert body["corrections"][0]["previous"] == 2500.00
    assert body["corrections"][0]["new"] == 2400.00
    assert body["corrections"][0]["by"] == "Sam Clerk"


def test_patching_an_unknown_field_is_rejected(make_client):
    client = make_client([make_extracted()])
    created = upload(client).json()
    response = client.patch(
        f"/api/invoices/{created['id']}",
        json={"fields": {"not_a_field": 1}},
        headers=clerk(),
    )
    assert response.status_code == 400


# --- roles ---------------------------------------------------------------


def test_an_approver_cannot_upload(make_client):
    client = make_client([make_extracted()])
    response = upload(client, PDF, headers=admin())
    assert response.status_code == 403
    assert "clerk" in response.json()["detail"].lower()


def test_an_approver_cannot_edit_the_figures_they_approve(make_client):
    """The whole point of two roles: no editing by the approver."""
    client = make_client([make_extracted()])
    created = upload(client).json()

    response = client.patch(
        f"/api/invoices/{created['id']}",
        json={"fields": {"total_amount": 1.00}},
        headers=admin(),
    )
    assert response.status_code == 403


def test_a_clerk_cannot_approve(make_client):
    client = make_client([make_extracted()])
    created = upload(client).json()
    client.post(f"/api/invoices/{created['id']}/submit", json={}, headers=clerk())

    response = client.post(
        f"/api/invoices/{created['id']}/approve", json={}, headers=clerk()
    )
    assert response.status_code == 403


def test_an_unknown_role_is_rejected(make_client):
    client = make_client([make_extracted()])
    response = client.post(
        "/api/invoices",
        files={"file": PDF},
        headers={"X-Role": "mayor", "X-Actor": "Someone"},
    )
    assert response.status_code == 400


# --- the approval flow ---------------------------------------------------


def test_the_happy_path_from_upload_to_approval(make_client):
    client = make_client([make_extracted()])
    created = upload(client).json()
    assert created["status"] == "pending"

    submitted = client.post(
        f"/api/invoices/{created['id']}/submit", json={}, headers=clerk()
    ).json()
    assert submitted["status"] == "awaiting_approval"
    assert submitted["submitted_by"] == "Sam Clerk"

    approved = client.post(
        f"/api/invoices/{created['id']}/approve", json={}, headers=admin()
    ).json()
    assert approved["status"] == "approved"
    assert approved["approved_by"] == "Dana Approver"
    assert approved["approved_at"] is not None

    # The audit trail tells the whole story in order.
    assert [e["action"] for e in approved["events"]] == ["submit", "approve"]
    assert [e["role"] for e in approved["events"]] == ["clerk", "admin"]


def test_an_invoice_cannot_be_approved_before_it_is_submitted(make_client):
    client = make_client([make_extracted()])
    created = upload(client).json()

    response = client.post(
        f"/api/invoices/{created['id']}/approve", json={}, headers=admin()
    )
    assert response.status_code == 409
    assert "with the clerk" in response.json()["detail"]


def test_a_submitted_invoice_can_no_longer_be_edited(make_client):
    client = make_client([make_extracted()])
    created = upload(client).json()
    client.post(f"/api/invoices/{created['id']}/submit", json={}, headers=clerk())

    response = client.patch(
        f"/api/invoices/{created['id']}",
        json={"fields": {"total_amount": 1.00}},
        headers=clerk(),
    )
    assert response.status_code == 409


def test_a_blocked_invoice_needs_a_note_to_be_submitted(make_client):
    client = make_client([make_extracted(document_type="credit_note")])
    created = upload(client).json()
    assert created["validation"]["verdict"] == "blocked"

    refused = client.post(
        f"/api/invoices/{created['id']}/submit", json={}, headers=clerk()
    )
    assert refused.status_code == 409

    allowed = client.post(
        f"/api/invoices/{created['id']}/submit",
        json={"note": "Supplier confirms this offsets INV-1042."},
        headers=clerk(),
    )
    assert allowed.status_code == 200
    assert allowed.json()["status"] == "awaiting_approval"


def test_a_blocked_invoice_needs_a_written_override_to_be_approved(make_client):
    client = make_client([make_extracted(document_type="credit_note")])
    created = upload(client).json()
    client.post(
        f"/api/invoices/{created['id']}/submit",
        json={"note": "Checked with the supplier."},
        headers=clerk(),
    )

    refused = client.post(
        f"/api/invoices/{created['id']}/approve", json={}, headers=admin()
    )
    assert refused.status_code == 409

    allowed = client.post(
        f"/api/invoices/{created['id']}/approve",
        json={"override_reason": "Credit applied manually in the ledger."},
        headers=admin(),
    )
    assert allowed.status_code == 200
    assert allowed.json()["override_reason"] == "Credit applied manually in the ledger."


def test_an_approver_returns_an_invoice_instead_of_fixing_it(make_client):
    client = make_client([make_extracted()])
    created = upload(client).json()
    client.post(f"/api/invoices/{created['id']}/submit", json={}, headers=clerk())

    returned = client.post(
        f"/api/invoices/{created['id']}/return",
        json={"reason": "The PO number does not match our order."},
        headers=admin(),
    )
    assert returned.status_code == 200
    body = returned.json()
    assert body["status"] == "pending"
    assert body["submitted_by"] is None

    # Back with the clerk, who can edit again.
    patched = client.patch(
        f"/api/invoices/{created['id']}",
        json={"fields": {"purchase_order_number": "PO-9999"}},
        headers=clerk(),
    )
    assert patched.status_code == 200


def test_returning_without_a_reason_is_refused(make_client):
    client = make_client([make_extracted()])
    created = upload(client).json()
    client.post(f"/api/invoices/{created['id']}/submit", json={}, headers=clerk())

    response = client.post(
        f"/api/invoices/{created['id']}/return", json={"reason": "   "}, headers=admin()
    )
    assert response.status_code == 400


def test_rejection_requires_a_reason_and_works_for_either_role(make_client):
    client = make_client([make_extracted(), make_extracted(invoice_number="INV-2")])

    first = upload(client, PDF).json()
    assert (
        client.post(
            f"/api/invoices/{first['id']}/reject", json={"reason": ""}, headers=clerk()
        ).status_code
        == 400
    )
    rejected = client.post(
        f"/api/invoices/{first['id']}/reject",
        json={"reason": "Not our supplier."},
        headers=clerk(),
    )
    assert rejected.json()["status"] == "rejected"

    second = upload(client, OTHER_PDF).json()
    client.post(f"/api/invoices/{second['id']}/submit", json={}, headers=clerk())
    by_admin = client.post(
        f"/api/invoices/{second['id']}/reject",
        json={"reason": "Service was never delivered."},
        headers=admin(),
    )
    assert by_admin.json()["status"] == "rejected"


def test_whoever_corrected_the_invoice_cannot_also_approve_it(make_client):
    """Maker-checker, enforced rather than merely documented."""
    client = make_client([make_extracted(total_amount=2500.00)])
    created = upload(client, PDF, headers=clerk("Alex Both")).json()

    client.patch(
        f"/api/invoices/{created['id']}",
        json={"fields": {"total_amount": 2400.00}},
        headers=clerk("Alex Both"),
    )
    client.post(
        f"/api/invoices/{created['id']}/submit", json={}, headers=clerk("Alex Both")
    )

    refused = client.post(
        f"/api/invoices/{created['id']}/approve", json={}, headers=admin("Alex Both")
    )
    assert refused.status_code == 409
    assert "cannot also approve" in refused.json()["detail"]

    # A different approver is fine.
    allowed = client.post(
        f"/api/invoices/{created['id']}/approve", json={}, headers=admin("Dana Approver")
    )
    assert allowed.status_code == 200


# --- queues --------------------------------------------------------------


def test_history_lists_processed_invoices(make_client):
    client = make_client([make_extracted(), make_extracted(invoice_number="INV-2000")])
    upload(client, PDF)
    upload(client, OTHER_PDF)

    rows = client.get("/api/invoices").json()
    assert len(rows) == 2
    assert {row["invoice_number"] for row in rows} == {"INV-1042", "INV-2000"}


def test_the_approval_queue_shows_only_submitted_invoices(make_client):
    client = make_client([make_extracted(), make_extracted(invoice_number="INV-2000")])
    first = upload(client, PDF).json()
    upload(client, OTHER_PDF)

    client.post(f"/api/invoices/{first['id']}/submit", json={}, headers=clerk())

    queue = client.get("/api/invoices?status=awaiting_approval").json()
    assert [row["invoice_number"] for row in queue] == ["INV-1042"]


# --- the stored document -------------------------------------------------


def test_the_uploaded_document_is_served_back_for_the_preview(make_client):
    client = make_client([make_extracted()])
    created = upload(client, PDF).json()

    response = client.get(f"/api/invoices/{created['id']}/document")

    assert response.status_code == 200
    assert response.content == PDF[1]
    assert response.headers["content-type"].startswith("application/pdf")
    assert "invoice.pdf" in response.headers["content-disposition"]


def test_an_approver_can_see_the_document_without_being_able_to_edit_it(make_client):
    # The point of keeping the file: the person releasing the money can look
    # at the paper, which is not the same as being able to change the figures.
    client = make_client([make_extracted()])
    created = upload(client, PDF).json()
    client.post(f"/api/invoices/{created['id']}/submit", json={}, headers=clerk())

    seen = client.get(f"/api/invoices/{created['id']}/document", headers=admin())
    edit = client.patch(
        f"/api/invoices/{created['id']}",
        json={"fields": {"total_amount": 1.0}},
        headers=admin(),
    )

    assert seen.status_code == 200
    assert edit.status_code == 403


def test_a_missing_document_is_a_404_not_a_broken_invoice(make_client):
    client = make_client([make_extracted()])
    created = upload(client, PDF).json()

    # Stand in for a record stored before documents were kept.
    app.dependency_overrides[get_repository]()._documents.clear()

    assert client.get(f"/api/invoices/{created['id']}/document").status_code == 404
    assert client.get(f"/api/invoices/{created['id']}").status_code == 200


def test_the_document_endpoint_404s_for_an_unknown_invoice(make_client):
    client = make_client([make_extracted()])
    assert client.get("/api/invoices/nope/document").status_code == 404


def test_a_saved_but_unsubmitted_invoice_stays_in_the_clerks_queue(make_client):
    # The clerk's worklist is `status=pending`. An invoice that was corrected
    # but never submitted must still be in it -- otherwise it is invisible to
    # everyone, and an invoice nobody can see is one the supplier re-issues.
    client = make_client([make_extracted()])
    created = upload(client, PDF).json()

    saved = client.patch(
        f"/api/invoices/{created['id']}",
        json={"fields": {"vendor_name": "Corrected Ltd"}},
        headers=clerk(),
    ).json()
    assert saved["status"] == "pending"

    queue = client.get("/api/invoices?status=pending").json()
    assert [row["id"] for row in queue] == [created["id"]]

    # ...and leaves that queue only once it has been submitted.
    client.post(f"/api/invoices/{created['id']}/submit", json={}, headers=clerk())
    assert client.get("/api/invoices?status=pending").json() == []
