"""Invoice extraction with Gemini.

Gemini reads PDFs natively, so there is no separate OCR step: the bytes go up
as an inline part and the schema comes back filled in. Three decisions in here
are deliberate and worth reading before changing anything.

**The model is told not to do arithmetic.** It transcribes what is printed,
even when the printed figures are wrong. This feels backwards, but it is the
whole point: if the model silently "corrects" a subtotal so the invoice adds
up, the deterministic checks in `app.domains.validation` can no longer see
that the supplier's document was inconsistent -- and that inconsistency is
exactly what a clerk needs to be shown.

**Temperature is zero.** Not because it guarantees identical output, but
because a verification log is worthless if the same invoice produces different
figures on each run.

**Nulls are preferred to guesses.** A missing field becomes a visible gap the
clerk fills in; a guessed field becomes a plausible wrong number that nobody
checks.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Sequence

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.schemas.invoice import ExtractedInvoice, ExtractionMeta

logger = logging.getLogger(__name__)

# Transient on the provider's side: worth retrying, then worth trying another
# model. 429 is included because a per-model rate limit is usually cleared by
# falling back to a different model rather than by waiting.
RETRYABLE_CODES = frozenset({429, 500, 502, 503, 504})

_FRIENDLY_CODES = {
    400: "The request was rejected as malformed. The file may be corrupt.",
    401: "The API key was rejected. Check GEMINI_API_KEY in .env.",
    403: "The API key is not permitted to use this model.",
    404: "That model does not exist for this key. Run scripts/list_models.py.",
    429: "The quota or rate limit for this model has been reached.",
    503: "The model is overloaded. This is usually temporary.",
}

SUPPORTED_MIME_TYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp",
    "image/heic",
    "image/heif",
}

# The schema is supplied via `response_schema`, not repeated here: Google's
# docs warn that duplicating it in the prompt degrades output quality.
_PROMPT = """You are reading a supplier invoice on behalf of a UK local authority's accounts payable team. A clerk will check your output before any money moves, so your job is accurate transcription, not interpretation.

Rules, in order of importance:

1. Transcribe only what is printed on the document. Do not infer, derive or calculate any value.

2. Do NOT correct arithmetic. If the line items do not add up to the subtotal, or the subtotal plus VAT does not equal the total, report the figures exactly as printed. A document that does not add up is important information and separate checks depend on seeing it. Never adjust a figure to make the invoice consistent.

3. If a field is not present on the document, return null for it. Never guess, and never carry a value over from a different field. A missing value is safe; an invented one is not.

4. Copy dates exactly as printed, as a string, without reformatting them. Write "14/03/2025" as "14/03/2025", not as "2025-03-14".

5. Amounts must be plain numbers with no currency symbol or thousands separator. Keep the sign as printed.

6. Classify document_type:
   - "invoice" for a document requesting payment,
   - "credit_note" for a credit note, refund or any document reducing what is owed (these often say "Credit Note" and may show negative amounts),
   - "other" for anything that is not either, such as a statement, purchase order, delivery note, receipt or letter.

7. For each of vendor_name, invoice_number, invoice_date and total_amount, add an entry to field_confidences with your genuine confidence from 0.0 to 1.0 and, in source_text, the exact characters you read from the document. Be honest: report low confidence where the scan is unclear, a figure is ambiguous, or you are uncertain which number on the page is the one being asked for.

8. Use extraction_notes for anything a clerk should know: illegible regions, handwritten annotations, multiple candidate totals, pages that appear to be missing, or a document that looks altered.

If the document is rotated, skewed, low quality or photographed at an angle, read it as best you can and say so in extraction_notes."""


class ExtractionError(RuntimeError):
    """Raised when the document could not be turned into structured fields."""


class InvoiceExtractor:
    def __init__(
        self,
        api_key: str,
        model: str,
        fallback_models: Sequence[str] = (),
        max_attempts: int = 3,
        retry_base_delay: float = 1.0,
    ) -> None:
        if not api_key:
            raise ExtractionError(
                "GEMINI_API_KEY is not set. Add it to .env; see .env.example."
            )
        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._fallbacks = [name for name in fallback_models if name and name != model]
        self._max_attempts = max(1, max_attempts)
        self._retry_base_delay = retry_base_delay

    @property
    def candidates(self) -> list[str]:
        """Models to try, in order."""
        return [self._model, *self._fallbacks]

    async def extract(self, data: bytes, mime_type: str) -> tuple[ExtractedInvoice, ExtractionMeta]:
        """Extract, retrying a struggling provider before giving up.

        Model overload (503) and rate limiting (429) are facts of life on a
        shared endpoint and say nothing about the invoice. Surfacing them to a
        clerk as "extraction failed" would teach them to distrust a tool that
        is working fine, so each model is retried with exponential backoff and
        then the next model in the chain is tried.
        """
        if mime_type not in SUPPORTED_MIME_TYPES:
            raise ExtractionError(
                f"{mime_type} is not a supported file type. Upload a PDF, PNG or JPEG."
            )

        attempts = 0
        last_error: genai_errors.APIError | None = None

        for model in self.candidates:
            for attempt in range(1, self._max_attempts + 1):
                attempts += 1
                try:
                    return await self._generate(model, data, mime_type, attempts)
                except genai_errors.APIError as exc:
                    code = getattr(exc, "code", None)
                    if code not in RETRYABLE_CODES:
                        detail = _FRIENDLY_CODES.get(
                            code, "The extraction service rejected the request."
                        )
                        raise ExtractionError(f"{detail} ({code} from {model})") from exc

                    last_error = exc
                    logger.warning(
                        "Model %s returned %s (attempt %d/%d)",
                        model,
                        code,
                        attempt,
                        self._max_attempts,
                    )
                    if attempt < self._max_attempts:
                        await asyncio.sleep(self._retry_base_delay * 2 ** (attempt - 1))
                except Exception as exc:  # noqa: BLE001 - network or client faults
                    logger.exception("Gemini call failed on %s", model)
                    raise ExtractionError(f"The extraction service failed: {exc}") from exc

        code = getattr(last_error, "code", None)
        detail = _FRIENDLY_CODES.get(code, "The extraction service was unavailable.")
        raise ExtractionError(
            f"{detail} Tried {', '.join(self.candidates)} "
            f"({attempts} attempts). Set GEMINI_FALLBACK_MODELS in .env to add "
            "alternatives, or try again shortly."
        )

    async def _generate(
        self, model: str, data: bytes, mime_type: str, attempts: int
    ) -> tuple[ExtractedInvoice, ExtractionMeta]:
        started = time.perf_counter()
        response = await self._client.aio.models.generate_content(
            model=model,
            contents=[
                types.Part.from_bytes(data=data, mime_type=mime_type),
                _PROMPT,
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=ExtractedInvoice,
                temperature=0.0,
            ),
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        extracted = self._parse(response)

        usage = getattr(response, "usage_metadata", None)
        meta = ExtractionMeta(
            # The model that actually answered, which may not be the primary.
            provider_model=model,
            latency_ms=latency_ms,
            input_tokens=getattr(usage, "prompt_token_count", None),
            output_tokens=getattr(usage, "candidates_token_count", None),
            attempts=attempts,
        )
        return extracted, meta

    @staticmethod
    def _parse(response: types.GenerateContentResponse) -> ExtractedInvoice:
        """Prefer the SDK's parsed object; fall back to the raw JSON text."""
        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, ExtractedInvoice):
            return parsed
        if isinstance(parsed, dict):
            return ExtractedInvoice.model_validate(parsed)

        text = getattr(response, "text", None)
        if not text:
            # Usually a safety block or a truncated response.
            reason = "no reason given"
            candidates = getattr(response, "candidates", None) or []
            if candidates and getattr(candidates[0], "finish_reason", None):
                reason = str(candidates[0].finish_reason)
            raise ExtractionError(
                f"The model returned no usable output ({reason}). "
                "The file may be unreadable, encrypted or too large."
            )
        try:
            return ExtractedInvoice.model_validate(json.loads(text))
        except (json.JSONDecodeError, ValueError) as exc:
            raise ExtractionError(
                f"The model's response did not match the expected shape: {exc}"
            ) from exc
