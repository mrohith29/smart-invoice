"""Repository behaviour that does not need a live database."""

from __future__ import annotations

import pytest

from app.domains.storage.repository import InvalidMongoUri, MemoryRepository, MongoRepository
from tests.factories import make_record


def test_unescaped_credentials_give_an_actionable_error():
    # An unencoded '@' in the password is the single most common way a
    # connection string from Atlas fails, and pymongo's own message does not
    # say which variable is at fault.
    with pytest.raises(InvalidMongoUri, match="percent-encoded"):
        MongoRepository("mongodb+srv://user:p@ssw0rd@cluster.example.net/", "db")


def test_valid_uri_is_accepted_without_connecting():
    # Motor connects lazily, so constructing the client must not need a server.
    repository = MongoRepository(
        "mongodb+srv://user:p%40ssw0rd@cluster.example.net/", "db"
    )
    assert repository is not None


async def test_memory_repository_round_trips_a_record():
    repository = MemoryRepository()
    record = make_record(record_id="rec-1")
    await repository.add(record)

    assert (await repository.get("rec-1")) is not None
    assert await repository.get("missing") is None
    assert [r.id for r in await repository.list_all()] == ["rec-1"]


async def test_memory_repository_round_trips_a_document():
    repository = MemoryRepository()
    await repository.put_document("rec-1", b"%PDF-1.4 bytes", "invoice.pdf")

    assert await repository.get_document("rec-1") == b"%PDF-1.4 bytes"
    # A record uploaded before documents were kept must read as "no document"
    # rather than raising -- the preview pane explains it, the app carries on.
    assert await repository.get_document("rec-1-missing") is None


async def test_memory_repository_lists_newest_first():
    repository = MemoryRepository()
    from datetime import datetime

    await repository.add(
        make_record(record_id="older", created_at=datetime(2025, 11, 1, 9, 0))
    )
    await repository.add(
        make_record(record_id="newer", created_at=datetime(2025, 11, 20, 9, 0))
    )

    assert [r.id for r in await repository.list_all()] == ["newer", "older"]
