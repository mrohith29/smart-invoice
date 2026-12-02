"""Guards around the extraction boundary that need no API key."""

from __future__ import annotations

import json

import pytest
from fastapi import HTTPException
from google.genai import errors as genai_errors

from app.api import deps
from app.domains.extraction.gemini import ExtractionError, InvoiceExtractor
from app.schemas.invoice import ExtractedInvoice, ExtractionMeta


def test_missing_api_key_raises_a_clear_error():
    with pytest.raises(ExtractionError, match="GEMINI_API_KEY"):
        InvoiceExtractor("", "gemini-2.5-flash")


def test_missing_api_key_surfaces_as_503_not_500(monkeypatch):
    def boom() -> InvoiceExtractor:
        raise ExtractionError("GEMINI_API_KEY is not set.")

    monkeypatch.setattr(deps, "_build_extractor", boom)
    with pytest.raises(HTTPException) as caught:
        deps.get_extractor()
    assert caught.value.status_code == 503


@pytest.mark.asyncio
async def test_unsupported_file_type_is_refused_before_any_api_call():
    extractor = InvoiceExtractor("fake-key-not-used", "gemini-2.5-flash")
    with pytest.raises(ExtractionError, match="not a supported file type"):
        await extractor.extract(b"PK\x03\x04", "application/zip")


def _api_error(code: int) -> genai_errors.APIError:
    return genai_errors.APIError(code, {"error": {"message": "boom", "status": "X"}})


def _extractor(**kwargs) -> InvoiceExtractor:
    defaults = {"max_attempts": 2, "retry_base_delay": 0.0}
    defaults.update(kwargs)
    return InvoiceExtractor("fake-key-not-used", "primary-model", **defaults)


@pytest.mark.asyncio
async def test_a_transient_503_is_retried_then_succeeds(monkeypatch):
    extractor = _extractor()
    calls: list[str] = []

    async def flaky(model, data, mime_type, attempts):
        calls.append(model)
        if len(calls) == 1:
            raise _api_error(503)
        return ExtractedInvoice(document_type="invoice"), ExtractionMeta(
            provider_model=model, latency_ms=1, attempts=attempts
        )

    monkeypatch.setattr(extractor, "_generate", flaky)
    _, meta = await extractor.extract(b"%PDF", "application/pdf")

    assert calls == ["primary-model", "primary-model"]
    assert meta.attempts == 2


@pytest.mark.asyncio
async def test_an_overloaded_model_falls_back_to_the_next_one(monkeypatch):
    extractor = _extractor(fallback_models=["backup-model"])
    calls: list[str] = []

    async def only_backup_works(model, data, mime_type, attempts):
        calls.append(model)
        if model == "primary-model":
            raise _api_error(503)
        return ExtractedInvoice(document_type="invoice"), ExtractionMeta(
            provider_model=model, latency_ms=1, attempts=attempts
        )

    monkeypatch.setattr(extractor, "_generate", only_backup_works)
    _, meta = await extractor.extract(b"%PDF", "application/pdf")

    # Primary exhausts its attempts, then the fallback answers.
    assert calls == ["primary-model", "primary-model", "backup-model"]
    assert meta.provider_model == "backup-model"


@pytest.mark.asyncio
async def test_rate_limiting_also_falls_back(monkeypatch):
    extractor = _extractor(fallback_models=["backup-model"])

    async def rate_limited(model, data, mime_type, attempts):
        if model == "primary-model":
            raise _api_error(429)
        return ExtractedInvoice(document_type="invoice"), ExtractionMeta(
            provider_model=model, latency_ms=1, attempts=attempts
        )

    monkeypatch.setattr(extractor, "_generate", rate_limited)
    _, meta = await extractor.extract(b"%PDF", "application/pdf")
    assert meta.provider_model == "backup-model"


@pytest.mark.asyncio
async def test_a_bad_api_key_is_not_retried(monkeypatch):
    """403 will never succeed on retry, so failing fast is the kindness."""
    extractor = _extractor(fallback_models=["backup-model"])
    calls: list[str] = []

    async def forbidden(model, data, mime_type, attempts):
        calls.append(model)
        raise _api_error(403)

    monkeypatch.setattr(extractor, "_generate", forbidden)
    with pytest.raises(ExtractionError, match="not permitted"):
        await extractor.extract(b"%PDF", "application/pdf")
    assert calls == ["primary-model"]


@pytest.mark.asyncio
async def test_exhausting_every_model_names_what_was_tried(monkeypatch):
    extractor = _extractor(fallback_models=["backup-model"])

    async def always_overloaded(model, data, mime_type, attempts):
        raise _api_error(503)

    monkeypatch.setattr(extractor, "_generate", always_overloaded)
    with pytest.raises(ExtractionError) as caught:
        await extractor.extract(b"%PDF", "application/pdf")

    message = str(caught.value)
    assert "primary-model" in message and "backup-model" in message
    assert "4 attempts" in message


def test_the_primary_model_is_not_duplicated_in_the_chain():
    extractor = _extractor(fallback_models=["primary-model", "backup-model"])
    assert extractor.candidates == ["primary-model", "backup-model"]


class _FakeResponse:
    """Stands in for GenerateContentResponse in the parser tests."""

    def __init__(self, parsed=None, text=None, candidates=None):
        self.parsed = parsed
        self.text = text
        self.candidates = candidates or []


def test_parser_prefers_the_sdk_parsed_object():
    expected = ExtractedInvoice(document_type="invoice", invoice_number="A-1")
    result = InvoiceExtractor._parse(_FakeResponse(parsed=expected))
    assert result is expected


def test_parser_falls_back_to_raw_json_text():
    payload = {"document_type": "invoice", "invoice_number": "A-2"}
    result = InvoiceExtractor._parse(_FakeResponse(text=json.dumps(payload)))
    assert result.invoice_number == "A-2"


def test_parser_reports_a_blocked_or_empty_response():
    class _Candidate:
        finish_reason = "SAFETY"

    with pytest.raises(ExtractionError, match="SAFETY"):
        InvoiceExtractor._parse(_FakeResponse(candidates=[_Candidate()]))


def test_parser_reports_malformed_json():
    with pytest.raises(ExtractionError, match="did not match"):
        InvoiceExtractor._parse(_FakeResponse(text="{not json"))
