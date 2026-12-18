import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient

from app import create_app

PRODUCTION = "bc82c2d8-7a88-48c9-9c77-e7f22a6b8c13"


def count(path, table):
    with closing(sqlite3.connect(path)) as c:
        return c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_startup_never_deletes_history_even_in_production(tmp_path, monkeypatch):
    path = tmp_path / "db.sqlite3"
    with TestClient(create_app(path, base_path="")):
        pass
    with closing(sqlite3.connect(path)) as c, c:
        c.execute("INSERT INTO accounts(id,username,password_hash,display_name,created_at) VALUES(1,'a','x','A',1)")
        c.execute("INSERT INTO matches(owner_id,game_mode,created_at) VALUES(1,'501',1)")
    monkeypatch.setenv("RAILWAY_PROJECT_ID", PRODUCTION)
    for _ in range(2):
        with TestClient(create_app(path, base_path="")):
            pass
    assert (count(path, "accounts"), count(path, "matches")) == (1, 1)
