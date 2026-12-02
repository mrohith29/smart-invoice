from app.domains.duplicates.detector import (
    find_duplicates,
    normalise_invoice_number,
    normalise_vendor,
)
from tests.factories import make_extracted, make_record


def test_vendor_normalisation_ignores_legal_suffixes():
    assert normalise_vendor("Acme Ltd") == normalise_vendor("ACME Limited")
    assert normalise_vendor("Acme Ltd") == normalise_vendor("acme")
    assert normalise_vendor("Acme Ltd") != normalise_vendor("Beta Ltd")


def test_vendor_normalisation_keeps_names_made_only_of_noise_words():
    # Must not collapse to an empty key that matches everything.
    assert normalise_vendor("The Co") == "theco"
    assert normalise_vendor("The Co") != normalise_vendor("The Group")


def test_invoice_number_normalisation_ignores_punctuation_and_case():
    assert normalise_invoice_number("INV-1042") == normalise_invoice_number("inv 1042")
    assert normalise_invoice_number("INV-1042") != normalise_invoice_number("INV-1043")


def test_unseen_invoice_has_no_duplicates():
    assert find_duplicates(make_extracted(), "fresh-hash", []) == []


def test_identical_file_is_detected():
    existing = [make_record(file_sha256="hash-1")]
    matches = find_duplicates(make_extracted(), "hash-1", existing)
    assert [m.kind for m in matches] == ["identical_file"]
    assert "same file" in matches[0].message


def test_same_invoice_number_from_a_rescan_is_detected():
    existing = [make_record(file_sha256="hash-1")]
    matches = find_duplicates(make_extracted(), "different-hash", existing)
    assert [m.kind for m in matches] == ["same_invoice_number"]
    assert "INV-1042" in matches[0].message


def test_same_invoice_number_matches_across_vendor_name_variants():
    existing = [make_record(file_sha256="hash-1", vendor_name="ACME LIMITED")]
    matches = find_duplicates(
        make_extracted(vendor_name="Acme Ltd"), "different-hash", existing
    )
    assert [m.kind for m in matches] == ["same_invoice_number"]


def test_reissued_invoice_under_a_new_reference_is_flagged_as_near_match():
    """The case that actually gets paid twice."""
    existing = [make_record(file_sha256="hash-1")]
    matches = find_duplicates(
        make_extracted(invoice_number="INV-1099", invoice_date="2025-11-12"),
        "different-hash",
        existing,
    )
    assert [m.kind for m in matches] == ["near_match"]
    assert "re-issued" in matches[0].message


def test_near_match_respects_the_date_window():
    existing = [make_record(file_sha256="hash-1")]
    matches = find_duplicates(
        make_extracted(invoice_number="INV-1099", invoice_date="2025-12-20"),
        "different-hash",
        existing,
        window_days=7,
    )
    assert matches == []


def test_near_match_requires_the_same_amount():
    existing = [make_record(file_sha256="hash-1")]
    matches = find_duplicates(
        make_extracted(
            invoice_number="INV-1099", invoice_date="2025-11-12", total_amount=2500.00
        ),
        "different-hash",
        existing,
    )
    assert matches == []


def test_a_different_supplier_is_not_a_duplicate():
    existing = [make_record(file_sha256="hash-1", vendor_name="Beta Services Ltd")]
    matches = find_duplicates(make_extracted(), "different-hash", existing)
    assert matches == []


def test_each_prior_invoice_is_reported_once_at_its_strongest_tier():
    # Same bytes *and* same invoice number: one match, the stronger kind.
    existing = [make_record(file_sha256="hash-1")]
    matches = find_duplicates(make_extracted(), "hash-1", existing)
    assert len(matches) == 1
    assert matches[0].kind == "identical_file"


def test_match_carries_the_prior_invoice_details_for_the_ui():
    existing = [make_record(record_id="rec-7", file_sha256="hash-1", status="approved")]
    matches = find_duplicates(make_extracted(), "hash-1", existing)
    match = matches[0]
    assert match.invoice_id == "rec-7"
    assert match.invoice_number == "INV-1042"
    assert match.total_amount == 2400.00
    assert match.status == "approved"
    assert match.processed_at is not None
