import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS tests(
  id TEXT PRIMARY KEY, secret_hash TEXT NOT NULL,
  created_at REAL NOT NULL, expires_at REAL NOT NULL,
  config TEXT NOT NULL, candidates TEXT NOT NULL, feed TEXT NOT NULL,
  feed_purged INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS tests_created ON tests(created_at);
CREATE TABLE IF NOT EXISTS sessions(
  id TEXT PRIMARY KEY, test_id TEXT NOT NULL REFERENCES tests(id),
  created_at REAL NOT NULL, completed_at REAL,
  is_repeat INTEGER NOT NULL, is_preview INTEGER NOT NULL,
  device TEXT NOT NULL, plan TEXT NOT NULL,
  vote TEXT, comment TEXT, choice_order TEXT);
CREATE INDEX IF NOT EXISTS sessions_test ON sessions(test_id);
CREATE TABLE IF NOT EXISTS rounds(
  session_id TEXT NOT NULL REFERENCES sessions(id), round_index INTEGER NOT NULL,
  data TEXT NOT NULL, PRIMARY KEY(session_id, round_index));
"""


class DB:
    def __init__(self, path: Path):
        self.path = path
        with self.tx() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)

    @contextmanager
    def tx(self, immediate: bool = False):
        c = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        try:
            if immediate:
                c.execute("BEGIN IMMEDIATE")
            yield c
            if c.in_transaction:
                c.execute("COMMIT")
        except BaseException:
            if c.in_transaction:
                c.execute("ROLLBACK")
            raise
        finally:
            c.close()


def dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False)
