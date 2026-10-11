"""Shared pytest fixtures.

Living at the project root is deliberate: pytest inserts the directory holding
conftest.py onto sys.path, which is what makes `import database.db` work from
tests/ under both `pytest` and `python -m pytest`.
"""

import sys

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


@pytest.fixture
def flask_app(db_path):
    """The app module, imported fresh against the throwaway database.

    app.py calls init_db() and seed_db() at import time, so the import has to
    happen *after* db_path has redirected DB_PATH. It also has to happen
    fresh: a module left in sys.modules by an earlier test still holds a
    connection story about that test's tmp_path, so every test here drops the
    cached module and re-imports. Popped on the way out too, so no later test
    can import an app still pointed at a deleted temp file.

    The import seeds the temp database as a side effect, which is why route
    tests can rely on demo@spendly.com already existing.
    """
    sys.modules.pop("app", None)
    import app as appmod

    appmod.app.config["TESTING"] = True
    yield appmod
    sys.modules.pop("app", None)


@pytest.fixture
def client(flask_app):
    """A Flask test client that writes only to the throwaway database."""
    return flask_app.app.test_client()
