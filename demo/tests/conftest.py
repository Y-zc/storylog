from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from docflow.api import create_app
from docflow.infrastructure.ocr import FakeOcr
from docflow.infrastructure.store import Store
from docflow.services.processing import install_retry_hooks

ROOT = Path(__file__).parents[1]


@pytest.fixture(autouse=True, scope="session")
def _retry_hooks() -> None:
    install_retry_hooks()


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "docflow.sqlite3")


@pytest.fixture
def ocr() -> FakeOcr:
    return FakeOcr(deadline_s=0.01)


@pytest.fixture
def api(store: Store) -> Iterator[TestClient]:
    with TestClient(create_app(store)) as client:
        yield client
