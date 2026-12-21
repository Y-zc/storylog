"""Documents and the job queue, in one SQLite file that the API and the worker share.

The queue behaves like a real broker: at least once. A job stays invisible while a
worker holds it, comes back if it is not acknowledged in time, and, for documents
whose scenario asks for it, comes back once more after it was acknowledged, as when
an acknowledgement times out.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import cast

from docflow.infrastructure.scenario import Scenario

SCHEMA = """
create table if not exists documents (
    id text primary key,
    tenant_id text not null,
    content_type text not null,
    body blob not null,
    status text not null,
    page_count integer,
    failure text
);
create table if not exists jobs (
    id integer primary key autoincrement,
    document_id text not null,
    headers text not null,
    enqueued_at real not null,
    visible_at real not null,
    deliveries integer not null default 0,
    done integer not null default 0,
    ack_lost integer not null default 0
);
"""


class Status(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    PROCESSED = "processed"
    FAILED = "failed"

    @property
    def finished(self) -> bool:
        return self in (Status.PROCESSED, Status.FAILED)


@dataclass(frozen=True, slots=True)
class Document:
    id: str
    tenant_id: str
    content_type: str
    body: bytes
    status: Status = Status.QUEUED
    page_count: int | None = None
    failure: str | None = None


@dataclass(frozen=True, slots=True)
class Message:
    """A job as the worker receives it."""

    job_id: int
    document_id: str
    headers: dict[str, str]
    enqueued_at: float
    delivery_count: int


class Store:
    def __init__(self, path: Path, *, visibility_s: float = 30.0) -> None:
        self.path = path
        self.visibility_s = visibility_s
        with self._connect() as connection:
            connection.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            connection.execute("pragma journal_mode = wal")
            yield connection
        finally:
            connection.close()

    def add(self, document: Document) -> None:
        with self._connect() as connection:
            connection.execute(
                "insert into documents values (?, ?, ?, ?, ?, ?, ?)",
                (
                    document.id,
                    document.tenant_id,
                    document.content_type,
                    document.body,
                    document.status,
                    document.page_count,
                    document.failure,
                ),
            )

    def get(self, document_id: str) -> Document | None:
        with self._connect() as connection:
            row = connection.execute(
                "select * from documents where id = ?", (document_id,)
            ).fetchone()
        if row is None:
            return None
        return Document(
            id=row[0],
            tenant_id=row[1],
            content_type=row[2],
            body=row[3],
            status=Status(row[4]),
            page_count=row[5],
            failure=row[6],
        )

    def update(
        self,
        document_id: str,
        status: Status,
        *,
        page_count: int | None = None,
        failure: str | None = None,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                "update documents set status = ?, page_count = ?, failure = ? where id = ?",
                (status, page_count, failure, document_id),
            )

    def enqueue(self, document_id: str, headers: Mapping[str, str], now: float) -> None:
        with self._connect() as connection:
            connection.execute(
                "insert into jobs (document_id, headers, enqueued_at, visible_at)"
                " values (?, ?, ?, ?)",
                (document_id, json.dumps(dict(headers)), now, now),
            )

    def receive(self, now: float) -> Message | None:
        """The oldest visible job, hidden from other workers for ``visibility_s``."""
        with self._connect() as connection:
            connection.execute("begin immediate")
            row = connection.execute(
                "select id, document_id, headers, enqueued_at, deliveries from jobs"
                " where done = 0 and visible_at <= ? order by id limit 1",
                (now,),
            ).fetchone()
            if row is not None:
                connection.execute(
                    "update jobs set visible_at = ?, deliveries = deliveries + 1 where id = ?",
                    (now + self.visibility_s, row[0]),
                )
            connection.execute("commit")
        if row is None:
            return None
        return Message(
            job_id=row[0],
            document_id=row[1],
            headers=cast("dict[str, str]", json.loads(row[2])),
            enqueued_at=row[3],
            delivery_count=row[4] + 1,
        )

    def ack(self, message: Message, now: float) -> None:
        """The job is done. A scenario with ``lost_ack`` loses the first acknowledgement."""
        document = self.get(message.document_id)
        with self._connect() as connection:
            lost = connection.execute(
                "select ack_lost from jobs where id = ?", (message.job_id,)
            ).fetchone()
            if document is not None and Scenario.of(document.body).lost_ack and not lost[0]:
                connection.execute(
                    "update jobs set ack_lost = 1, visible_at = ? where id = ?",
                    (now, message.job_id),
                )
            else:
                connection.execute("update jobs set done = 1 where id = ?", (message.job_id,))

    def pending(self) -> int:
        """Jobs not done yet."""
        with self._connect() as connection:
            row = connection.execute("select count(*) from jobs where done = 0").fetchone()
        return int(row[0])
