"""Shared pytest fixtures.

Living at the project root is deliberate: pytest inserts the directory holding
conftest.py onto sys.path, which is what makes `import database.db` work from
tests/ under both `pytest` and `python -m pytest`.
"""

import pytest

import database.db as dbmod

# Captured before any fixture monkeypatches it, so tests can prove they are
# not pointed at the developer's real database.
REAL_DB_PATH = dbmod.DB_PATH


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    """Point the data layer at a throwaway file.

    DB_PATH is a module global that get_db() reads on every call, so replacing
    it here redirects get_db(), init_db() and seed_db() together. monkeypatch
    reverts it even if the test fails.
    """
    path = tmp_path / "test.db"
    monkeypatch.setattr(dbmod, "DB_PATH", str(path))
    return path


@pytest.fixture
def empty_conn(db_path):
    """An open connection to a schema-only database (no rows)."""
    dbmod.init_db()
    conn = dbmod.get_db()
    yield conn
    conn.close()


@pytest.fixture
def db(db_path):
    """An open connection to a fully initialised, seeded database."""
    dbmod.init_db()
    dbmod.seed_db()
    conn = dbmod.get_db()
    yield conn
    conn.close()
