"""FastAPI entrypoint.

The built frontend is served from `app/static` by the same process, so there
is one service, one URL and no CORS in production. CORS is enabled only for
the Vite dev server.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.deps import get_repository
from app.api.v1 import invoices
from app.core.config import get_settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    repository = get_repository()
    ensure_indexes = getattr(repository, "ensure_indexes", None)
    if ensure_indexes is not None:
        try:
            await ensure_indexes()
        except Exception:  # noqa: BLE001 - never block startup on index creation
            logger.warning("Could not create Mongo indexes", exc_info=True)
    yield


app = FastAPI(
    title="Smart Invoice",
    description="Reads a supplier invoice and shows a clerk what is safe to approve.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(invoices.router)


@app.get("/api/health", tags=["meta"])
async def health() -> dict[str, object]:
    """Deployment smoke check: is the model key present, where is data going?"""
    settings = get_settings()
    return {
        "status": "ok",
        "gemini_configured": bool(settings.gemini_api_key),
        "model": settings.gemini_model,
        "storage": "mongodb" if settings.mongodb_uri else "memory (not persistent)",
    }


# Mounted last so it never shadows an API route.
if STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="ui")
else:
    logger.info("No built frontend at %s - serving the API only.", STATIC_DIR)
