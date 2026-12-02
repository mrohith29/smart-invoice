"""Persistence for processed invoices, fields and document alike.

The extracted fields live in the `invoices` collection; the uploaded file
itself goes into GridFS under the invoice's own id. GridFS rather than a bytes
field on the document because BSON caps a document at 16 MB and uploads are
allowed up to 15 MB -- inline storage would fail on exactly the large scans
that matter. GridFS chunks instead, so the limit is the database's.

Keeping the document is the right call for an approver: they are releasing
public money against a figure, and "show me the paper" is the first thing an
auditor asks. It does mean the council is now retaining personal data from
sole traders' invoices, so retention is a real question for them rather than
one this prototype can answer -- see the README's known limits.

Two implementations: Mongo for anything deployed, and an in-memory store so
the app boots without a database. The in-memory one loses the duplicate ledger
on restart, which on free hosting that sleeps means it loses it often -- hence
Atlas for the deployed instance.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

from app.schemas.invoice import InvoiceRecord

logger = logging.getLogger(__name__)

# Scanning every prior invoice is fine at a few thousand records and is how
# the near-match tier stays simple. Beyond that it needs indexed queries on
# (vendor key, total, date) instead.
_MAX_LEDGER_SCAN = 5000


class InvoiceRepository(Protocol):
    async def add(self, record: InvoiceRecord) -> None: ...
    async def get(self, invoice_id: str) -> InvoiceRecord | None: ...
    async def replace(self, record: InvoiceRecord) -> None: ...
    async def list_all(self) -> list[InvoiceRecord]: ...
    async def put_document(self, invoice_id: str, data: bytes, filename: str) -> None: ...
    async def get_document(self, invoice_id: str) -> bytes | None: ...


class MemoryRepository:
    """Process-local store. Fine for tests and local work; loses data on exit."""

    def __init__(self) -> None:
        self._items: dict[str, InvoiceRecord] = {}
        self._documents: dict[str, bytes] = {}

    async def add(self, record: InvoiceRecord) -> None:
        self._items[record.id] = record

    async def get(self, invoice_id: str) -> InvoiceRecord | None:
        return self._items.get(invoice_id)

    async def replace(self, record: InvoiceRecord) -> None:
        self._items[record.id] = record

    async def list_all(self) -> list[InvoiceRecord]:
        return sorted(self._items.values(), key=lambda r: r.created_at, reverse=True)

    async def put_document(self, invoice_id: str, data: bytes, filename: str) -> None:
        self._documents[invoice_id] = data

    async def get_document(self, invoice_id: str) -> bytes | None:
        return self._documents.get(invoice_id)


class InvalidMongoUri(RuntimeError):
    """MONGODB_URI is malformed, with a message saying how to fix it."""


class MongoRepository:
    def __init__(self, uri: str, database: str) -> None:
        from motor.motor_asyncio import AsyncIOMotorClient
        from pymongo.errors import ConfigurationError, InvalidURI

        # Deliberately fail fast rather than quietly falling back to the
        # in-memory store: this tool's main job is spotting invoices it has
        # seen before, and a duplicate ledger that silently stopped persisting
        # is more dangerous than an app that refuses to start.
        try:
            self._client = AsyncIOMotorClient(uri, tz_aware=True)
        except (InvalidURI, ConfigurationError) as exc:
            raise InvalidMongoUri(
                "MONGODB_URI could not be parsed. If the username or password "
                "contains any of  @ : / ? # [ ] %  then each of those "
                "characters must be percent-encoded "
                "(Python: urllib.parse.quote_plus). "
                f"Underlying error: {exc}"
            ) from exc
        self._collection = self._client[database]["invoices"]
        self._database = self._client[database]
        self._bucket: Any | None = None

    def _documents(self) -> Any:
        """The GridFS bucket, built on first use.

        Lazily, because a bucket binds to the running event loop: building it
        in `__init__` would mean this repository could only be constructed
        from inside a loop, which the app does not guarantee and the tests
        deliberately do not do.
        """
        if self._bucket is None:
            from motor.motor_asyncio import AsyncIOMotorGridFSBucket

            # Bucket name kept explicit so the chunks are obvious in Atlas:
            # `documents.files` / `documents.chunks`.
            self._bucket = AsyncIOMotorGridFSBucket(
                self._database, bucket_name="documents"
            )
        return self._bucket

    async def ensure_indexes(self) -> None:
        await self._collection.create_index("file_sha256")
        await self._collection.create_index("created_at")

    @staticmethod
    def _to_doc(record: InvoiceRecord) -> dict[str, Any]:
        doc = record.model_dump(mode="python")
        doc["_id"] = doc.pop("id")
        return doc

    @staticmethod
    def _from_doc(doc: dict[str, Any]) -> InvoiceRecord:
        doc = dict(doc)
        doc["id"] = str(doc.pop("_id"))
        return InvoiceRecord.model_validate(doc)

    async def add(self, record: InvoiceRecord) -> None:
        await self._collection.insert_one(self._to_doc(record))

    async def get(self, invoice_id: str) -> InvoiceRecord | None:
        doc = await self._collection.find_one({"_id": invoice_id})
        return self._from_doc(doc) if doc else None

    async def replace(self, record: InvoiceRecord) -> None:
        await self._collection.replace_one({"_id": record.id}, self._to_doc(record))

    async def list_all(self) -> list[InvoiceRecord]:
        cursor = self._collection.find().sort("created_at", -1).limit(_MAX_LEDGER_SCAN)
        return [self._from_doc(doc) async for doc in cursor]

    async def put_document(self, invoice_id: str, data: bytes, filename: str) -> None:
        """Store the uploaded bytes under the invoice's own id.

        Storing the document must never cost us the extraction: if GridFS
        refuses, the record is still there and the preview is simply missing,
        which the UI explains.
        """
        try:
            await self._documents().upload_from_stream_with_id(
                invoice_id, filename, data
            )
        except Exception:  # noqa: BLE001 - any GridFS failure, logged not raised
            logger.exception("Could not store the document for invoice %s", invoice_id)

    async def get_document(self, invoice_id: str) -> bytes | None:
        from gridfs.errors import NoFile

        try:
            stream = await self._documents().open_download_stream(invoice_id)
        except NoFile:
            # Uploaded before documents were kept, or the write above failed.
            return None
        return await stream.read()
