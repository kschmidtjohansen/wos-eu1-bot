import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""Bugs with the admins (and being investigated) are listed oldest first – for admins and the developer login alike."""
import sys, asyncio, time
sys.path.insert(0, ROOT)
from unittest.mock import MagicMock
from aiohttp.test_utils import TestServer, TestClient
import store, api

now = int(time.time())
for age, st in ((3, "passed"), (9, "passed"), (1, "passed"), (5, "being_investigated"), (8, "being_investigated"), (2, "new"), (7, "new")):
    store.db.execute("INSERT INTO bug_reports (reporter_id, text, created_at, status, summary) VALUES (1,'x',?,?,'b')", (now - age * 86400, st))
store.db.commit()
ages = lambda rows: [round((now - r["created_at"]) / 86400) for r in rows]
assert ages(store.query_bugs(status="passed")[0]) == [9, 3, 1]
assert ages(store.query_bugs(status="being_investigated")[0]) == [8, 5]
assert [r["id"] for r in store.query_bugs()[0]] == [7, 6, 5, 4, 3, 2, 1]          # other lists: newest first
assert [r["id"] for r in store.query_bugs(status="new")[0]] == [7, 6]


async def main():
    acc, pw = store.add_dev_account("developers", "Developer login", "Kasper")
    app = api.build_app(MagicMock(get_guild=lambda i: None), 1, "k" * 32, [], {}, {})
    async with TestClient(TestServer(app)) as c:
        assert (await c.post("/api/auth/dev-login", headers={"X-Requested-With": "wos"}, json={"username": "developers", "password": pw})).status == 200
        j = await (await c.get("/api/bugs?status=passed")).json()
        assert [round((now - b["created_at"]) / 86400) for b in j["items"]] == [9, 3, 1], j["items"]
    print("admin queue order ok")

asyncio.run(main())
