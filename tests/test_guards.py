"""The shared local database is protected from tests and destructive CLI commands."""
import pytest

from genesis import db
from genesis.__main__ import main

SHARED = "dbname=genesis_engine"


@pytest.fixture
def no_allow(monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GENESIS_ALLOW_SHARED_DB", raising=False)


@pytest.mark.parametrize("url", [SHARED, "postgresql:///genesis_engine", "host=localhost dbname=genesis_engine"])
def test_shared_db_is_detected(no_allow, url):
    assert db.targets_shared_db(url)


@pytest.mark.parametrize("url", ["dbname=genesis_wt_x_abc123", "dbname=genesis_engine_copy"])
def test_other_databases_are_not_shared(no_allow, url):
    assert not db.targets_shared_db(url)


def test_explicit_allow_and_ci_lift_the_guard(no_allow, monkeypatch):
    monkeypatch.setenv("GENESIS_ALLOW_SHARED_DB", "1")
    assert not db.targets_shared_db(SHARED)
    monkeypatch.delenv("GENESIS_ALLOW_SHARED_DB")
    monkeypatch.setenv("CI", "true")
    assert not db.targets_shared_db(SHARED)


@pytest.mark.parametrize("argv", [["eval", "--lexical-only"], ["migrate", "--down"]])
def test_destructive_cli_refuses_shared_db_before_connecting(no_allow, monkeypatch, argv, capsys):
    monkeypatch.setenv("GENESIS_DATABASE_URL", SHARED)

    def must_not_connect(*a, **k):
        raise AssertionError("must not connect")
    monkeypatch.setattr(db, "connect", must_not_connect)
    assert main(argv) == 2
    assert "refusing" in capsys.readouterr().err
