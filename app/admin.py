"""Ручное удаление: docker compose exec app python -m app.admin list | rm ID"""
import json
import shutil
import sys
from datetime import datetime

from .main import DATA, db

match sys.argv[1:]:
    case ["list"]:
        with db.tx() as c:
            for t in c.execute("SELECT t.*, (SELECT count(*) FROM sessions s WHERE s.test_id=t.id) n FROM tests t ORDER BY created_at"):
                size = sum(f.stat().st_size for f in (DATA / "media" / t["id"]).rglob("*") if f.is_file())
                print(t["id"], f"{datetime.fromtimestamp(t['created_at']):%Y-%m-%d}", f"{size / 1e6:.1f} МБ",
                      f"прохождений: {t['n']}", json.loads(t["config"])["tester_prompt"], sep="  ")
    case ["rm", test_id]:
        with db.tx(immediate=True) as c:
            if not c.execute("SELECT 1 FROM tests WHERE id=?", (test_id,)).fetchone():
                sys.exit("Такого теста нет")
            c.execute("DELETE FROM rounds WHERE session_id IN (SELECT id FROM sessions WHERE test_id=?)", (test_id,))
            c.execute("DELETE FROM sessions WHERE test_id=?", (test_id,))
            c.execute("DELETE FROM tests WHERE id=?", (test_id,))
        shutil.rmtree(DATA / "media" / test_id, ignore_errors=True)
        print("Удалён", test_id)
    case _:
        sys.exit(__doc__)
