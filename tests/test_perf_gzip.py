import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock
from aiohttp.test_utils import TestServer, TestClient
import store, api
names = {r[0] for r in store.db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
for ix in ("actions_item", "bugs_msg", "bugs_admin_msg", "bug_files_bug", "sugg_msg", "cases_user"):
    assert ix in names, ix
plan = " ".join(r[3] for r in store.db.execute("EXPLAIN QUERY PLAN SELECT * FROM bug_reports WHERE msg_id=?", (1,)))
assert "USING INDEX" in plan, plan
plan = " ".join(r[3] for r in store.db.execute("EXPLAIN QUERY PLAN SELECT * FROM actions WHERE kind='bug' AND item_id=? ORDER BY id", (1,)))
assert "USING INDEX" in plan, plan
now = int(time.time())
store.db.executemany("INSERT INTO bug_reports (reporter_id, text, created_at, status, summary) VALUES (1,?,?,?,?)", [("t%d" % i, now - i * 60, "fixed", "bug %d" % i) for i in range(400)])
store.db.executemany("INSERT INTO actions (kind, item_id, action, actor_id, actor_name, ts) VALUES ('bug',?,?,1,'m',?)", [(i % 400 + 1, "passed", now - i) for i in range(4000)])
store.db.commit()
t = time.perf_counter(); store.mod_stats(30, 24); assert time.perf_counter() - t < 1.0
async def main():
    g = MagicMock(); g.get_member = lambda u: None; g.roles = []; cl = MagicMock(); cl.get_guild = lambda i: None; app = api.build_app(cl, 1, "k" * 32, [], {}, {})
    K = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(app)) as c:
        r = await c.get("/api/bugs?limit=200", headers=dict(K, **{"Accept-Encoding": "gzip"}), auto_decompress=False)
        assert r.status == 200 and r.headers.get("Content-Encoding") == "gzip", r.headers
        r = await c.get("/api/bugs?limit=200", headers=dict(K, **{"Accept-Encoding": "gzip"}))
        assert len((await r.json())["items"]) >= 50          # still readable after unpacking
        r = await c.get("/api/bugs?limit=200", headers=dict(K, **{"Accept-Encoding": "identity"}), auto_decompress=False)
        assert "Content-Encoding" not in r.headers
    print("perf + gzip ok")
asyncio.run(main())
