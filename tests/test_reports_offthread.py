import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""Reports run in helper threads on their own read-only connection, so the bot's thread keeps answering."""
import sys, time, asyncio, random, sqlite3, threading
sys.path.insert(0, ROOT)
from unittest.mock import MagicMock
from aiohttp.test_utils import TestServer, TestClient
import store, api

R, now = random.Random(3), int(time.time())
store.db.executemany("INSERT INTO bug_reports (reporter_id, text, created_at, status, summary) VALUES (?,?,?,?,?)",
                     [(R.randint(1, 900), "t", now - R.randint(0, 86400 * 300), R.choice(["new", "passed", "fixed", "rejected"]), "b") for _ in range(6000)])
store.db.executemany("INSERT INTO actions (kind, item_id, action, actor_id, actor_name, ts) VALUES ('bug',?,?,?,?,?)",
                     [(R.randint(1, 6000), R.choice(["passed", "fixed", "rejected"]), R.randint(1, 6), "m", now - R.randint(0, 86400 * 300)) for _ in range(150000)])
store.db.commit()

# the same answers from a helper thread as from the bot's thread
assert store.insights()["fix_count"] == asyncio.run(asyncio.to_thread(lambda: store.insights()["fix_count"]))
# helper threads can read but never write
def write_from_thread():
    try:
        store.db.execute("UPDATE bug_reports SET summary='x' WHERE id=1"); return "wrote"
    except sqlite3.OperationalError as e:
        return str(e)
r = []; t = threading.Thread(target=lambda: r.append(write_from_thread())); t.start(); t.join()
assert "readonly" in r[0], r
# a helper thread sees what the bot committed a moment ago
store.db.execute("INSERT INTO bug_reports (reporter_id, text, created_at, status, summary) VALUES (1,'fresh',?,'new','fresh one')", (now,)); store.db.commit()
assert asyncio.run(asyncio.to_thread(lambda: store.db.execute("SELECT COUNT(*) FROM bug_reports WHERE summary='fresh one'").fetchone()[0])) == 1


async def main():
    g = MagicMock(); g.get_member = lambda i: None
    app = api.build_app(MagicMock(get_guild=lambda i: g), 1, "k" * 32, [], {}, {})
    K = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(app)) as c:
        # how long does the bot's own thread go without a turn while Insights and Team are built?
        gaps, stop = [], False
        async def ticker():
            last = time.perf_counter()
            while not stop:
                await asyncio.sleep(0.005); t2 = time.perf_counter(); gaps.append(t2 - last); last = t2
        tk = asyncio.create_task(ticker())
        a = time.perf_counter()
        r1, r2 = await asyncio.gather(c.get("/api/insights", headers=K), c.get("/api/modstats?days=365", headers=K))
        took = time.perf_counter() - a
        stop = True; await tk
        assert r1.status == 200 and r2.status == 200
        assert (await r1.json())["fix_count"] > 0
        worst = max(gaps)
        print(f"reports took {took * 1000:.0f} ms, the bot's longest wait {worst * 1000:.0f} ms")
        assert worst < max(0.06, took / 3), (worst, took)          # the reports ran beside the bot, not on it
    print("reports off-thread ok")

asyncio.run(main())
