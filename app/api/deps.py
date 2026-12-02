"""Shared FastAPI dependencies.

Both the repository and the extractor are process-wide singletons: the Mongo
client pools connections and the Gemini client holds an HTTP session, so
rebuilding either per request would be wasteful.
"""

from __future__ import annotations

import logging
from functools import lru_cache

from fastapi import Header, HTTPException, status

from app.core.config import get_settings
from app.domains.workflow.transitions import Actor
from app.domains.extraction.gemini import ExtractionError, InvoiceExtractor
from app.domains.storage.repository import (
    InvoiceRepository,
    MemoryRepository,
    MongoRepository,
)

logger = logging.getLogger(__name__)


@lru_cache
def get_repository() -> InvoiceRepository:
    settings = get_settings()
    if settings.mongodb_uri:
        return MongoRepository(settings.mongodb_uri, settings.mongodb_db)
    logger.warning(
        "MONGODB_URI is not set - using the in-memory store. The duplicate "
        "ledger will be lost when this process restarts."
    )
    return MemoryRepository()


@lru_cache
def _build_extractor() -> InvoiceExtractor:
    settings = get_settings()
    return InvoiceExtractor(
        settings.gemini_api_key,
        settings.gemini_model,
        fallback_models=settings.fallback_models,
        max_attempts=settings.gemini_max_attempts,
        retry_base_delay=settings.gemini_retry_base_delay,
    )


def get_extractor() -> InvoiceExtractor:
    """Resolve the extractor, turning a missing key into a clear 503."""
    try:
        return _build_extractor()
    except ExtractionError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc


def get_actor(
    x_role: str = Header(default="clerk", alias="X-Role"),
    x_actor: str = Header(default="", alias="X-Actor"),
) -> Actor:
    """Who is acting, from request headers.

    This is asserted identity, not authentication: any caller can claim any
    role. It is enough to build and demonstrate the approval workflow, and it
    is called out plainly in the README's known limits. Real deployment needs
    the council's single sign-on behind this, and nothing else would change --
    the workflow rules already take an `Actor` and do not care where it came
    from.
    """
    role = (x_role or "clerk").strip().lower()
    if role not in ("clerk", "admin"):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Unknown role '{x_role}'. Use 'clerk' or 'admin'.",
        )
    name = (x_actor or "").strip() or f"unnamed {role}"
    return Actor(role=role, name=name)  # type: ignore[arg-type]
