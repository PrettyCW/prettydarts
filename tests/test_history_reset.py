import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient

from app import create_app

PRODUCTION = "bc82c2d8-7a88-48c9-9c77-e7f22a6b8c13"


def count(path, table):
    with closing(sqlite3.connect(path)) as c:
        return c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def start(path):
    with TestClient(create_app(path, base_path="")):
        pass


def seed(path):
    with closing(sqlite3.connect(path)) as c, c:
        c.execute("INSERT OR IGNORE INTO accounts(id,username,password_hash,display_name,created_at) VALUES(1,'a','x','A',1)")
        c.execute("INSERT INTO matches(owner_id,game_mode,created_at) VALUES(1,'501',1)")
        c.execute("INSERT INTO practice_attempts(owner_id,drill,version,config_json,state_json,status,seed,revision,created_at,updated_at,create_key,create_hash) "
                  "VALUES(1,'P01',1,'{}','{}','completed',1,0,1,1,hex(randomblob(8)),'x')")


def test_history_reset_runs_once_in_production_and_keeps_accounts(tmp_path, monkeypatch):
    path = tmp_path / "db.sqlite3"
    monkeypatch.delenv("RAILWAY_PROJECT_ID", raising=False)
    start(path)
    seed(path)
    start(path)
    assert count(path, "matches") == 1
    monkeypatch.setenv("RAILWAY_PROJECT_ID", PRODUCTION)
    start(path)
    assert (count(path, "accounts"), count(path, "matches"), count(path, "practice_attempts")) == (1, 0, 0)
    seed(path)
    start(path)
    assert (count(path, "matches"), count(path, "practice_attempts")) == (1, 1)
