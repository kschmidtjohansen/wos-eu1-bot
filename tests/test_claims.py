import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""Inbox claims ("I'm on it") and the developer login's Inbox."""
import sys, asyncio, time
sys.path.insert(0, ROOT)
from unittest.mock import MagicMock
from aiohttp.test_utils import TestServer, TestClient
import store, api
import tests_src

K = {"Authorization": "Bearer " + "k" * 32, "X-Requested-With": "wos"}
H = {"X-Requested-With": "wos"}


def item(todo, kind, i):
    return next(x for x in todo["items"] if x["kind"] == kind and x["id"] == i)


async def main():
    now = int(time.time())
    store.db.execute("INSERT INTO bug_reports (reporter_id, reporter_name, text, created_at, status, summary) VALUES (5,'Mira','Horse sinks',?,'new','Horse sinks')", (now - 600,))
    store.db.execute("INSERT INTO bug_reports (reporter_id, reporter_name, text, created_at, status, summary) VALUES (6,'Lars','Rod breaks',?,'passed','Rod breaks')", (now - 86400,))
    store.db.execute("INSERT INTO suggestions (author_id, text, created_at, author_name) VALUES (7, 'Rename pets', ?, 'Ida')", (now - 300,))
    store.db.commit()
    cl = MagicMock(); cl.get_guild = lambda i: None
    app = api.build_app(cl, 1, "k" * 32, [], {}, {})
    async with TestClient(TestServer(app)) as c:
        t = await (await c.get("/api/todo", headers=K)).json()
        b1 = item(t, "bug_new", 1)
        assert b1["claim_key"] == "bug:1" and b1["claim_stage"] == "mod" and "claim" not in b1["ref"]
        assert item(t, "bug_admin", 2)["claim_stage"] == "admin" and item(t, "idea_new", 1)["claim_key"] == "idea:1"
        # claim: the API key's user ("Dashboard") is on it; the payload comes back with it
        r = await c.post("/api/claims", headers=K, json={"key": "bug:1", "stage": "mod", "on": True}); assert r.status == 200
        cl1 = item(await r.json(), "bug_new", 1)["ref"]["claim"]
        assert cl1["mine"] and cl1["name"] == "Dashboard", cl1
        # bad keys are refused
        for bad in ({"key": "bug:x", "stage": "mod"}, {"key": "spike:1", "stage": "mod"}, {"key": "bug:1", "stage": "boss"}):
            assert (await c.post("/api/claims", headers=K, json=bad)).status == 400, bad
        # someone else's claim: shown with their name, not "mine"
        store.set_claim("bug:2", "admin", "123", "Sofie")
        t = await (await c.get("/api/todo", headers=K)).json()
        assert item(t, "bug_admin", 2)["ref"]["claim"] == {"name": "Sofie", "mine": False, "ts": item(t, "bug_admin", 2)["ref"]["claim"]["ts"]}
        # a moderator's claim on a new bug doesn't follow it to the admins
        store.set_claim("bug:2", "mod", "123", "Sofie")
        t = await (await c.get("/api/todo", headers=K)).json()
        assert "claim" not in item(t, "bug_admin", 2)["ref"]
        # old claims run out
        store.db.execute("UPDATE claims SET ts=? WHERE key='bug:1'", (now - store.CLAIM_HOURS * 3600 - 5,)); store.db.commit()
        t = await (await c.get("/api/todo", headers=K)).json()
        assert "claim" not in item(t, "bug_new", 1)["ref"]
        # release
        await c.post("/api/claims", headers=K, json={"key": "bug:1", "stage": "mod", "on": True})
        r = await c.post("/api/claims", headers=K, json={"key": "bug:1", "stage": "mod", "on": False})
        assert "claim" not in item(await r.json(), "bug_new", 1)["ref"]
        # the developer login sees the admins' Inbox (ideas, bugs with the admins) and can claim
        acc, pw = store.add_dev_account("developers", "Developer login", "Kasper")
        assert (await c.post("/api/auth/dev-login", headers=H, json={"username": "developers", "password": pw})).status == 200
        t = await (await c.get("/api/todo", headers=H)).json()
        kinds = {x["kind"] for x in t["items"]}
        assert {"bug_new", "bug_admin", "idea_new"} <= kinds, kinds
        r = await c.post("/api/claims", headers=H, json={"key": "idea:1", "stage": "admin", "on": True}); assert r.status == 200
        cl2 = item(await r.json(), "idea_new", 1)["ref"]["claim"]
        assert cl2["mine"] and cl2["name"] == "Developer login", cl2
    # moderators may claim (the dashboard lets them; the server's moderator allow-list must too)
    assert '("POST", r"/api/claims")' in tests_src.api_source(ROOT)
    print("claims ok")

asyncio.run(main())
