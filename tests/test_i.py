import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, datetime
from unittest.mock import MagicMock, AsyncMock
sys.path.insert(0, (ROOT + ''))
import discord, store, bot as B, api
from aiohttp.test_utils import TestClient, TestServer

def mkbug(uid, status="new", ts=None, area="City", sev=None, src="discord"):
    c = store.db.execute("INSERT INTO bug_reports (reporter_id,text,status,created_at,area,severity,source,summary) VALUES (?,?,?,?,?,?,?,?)",
                         (uid, "t", status, ts or int(time.time()), area, sev, src, f"Bug of {uid}")); store.db.commit(); return c.lastrowid
async def main():
    # --- points are gone
    b1, b2 = mkbug(10), mkbug(10)
    store.set_bug(b1, status="fixed")
    assert not hasattr(B, "points_cmd") and not hasattr(B, "leaderboard_cmd") and not hasattr(store, "points_of")
    assert store.db.execute("SELECT name FROM sqlite_master WHERE name='points'").fetchone() is None
    assert "bounty_enabled" not in store.SCHEMA and "dm.points" not in store.T.__globals__.get("_texts").DEFAULTS["en"]
    assert all(c.name not in ("points", "leaderboard") for c in B.bot.tree.get_commands(guild=B._GUILD))
    # --- digest
    now = int(time.time()); store.db.execute("DELETE FROM actions"); 
    for bid in (b1,): store.record_action("bug", bid, "fixed", 1, "x")
    store.db.execute("UPDATE bug_reports SET created_at=? WHERE id=?", (now - 5 * 3600, b1)); store.db.commit()
    c1 = mkbug(15, "passed", now - 20 * 86400, "Combat", "critical"); mkbug(16, "new", now - 3600, "Combat")
    d = store.digest_data(); assert d["fixed"] == 1 and d["fix_hours"] == 5.0 and d["open"]["passed"] >= 1 and d["critical"][0]["id"] == c1 and d["oldest"][0]["age_days"] >= 20 and d["areas"][0][0] in ("City", "Combat")
    em = B.digest_embed(d); assert "Weekly bug digest" in em.title and any("Critical" in f.name for f in em.fields) and any("longest" in f.name for f in em.fields)
    ps = {}
    def chan(cid):
        c = MagicMock(); c.id = cid; c.name = f"chan{cid}"; c.mention = f"<#{cid}>"; c.send = AsyncMock(return_value=MagicMock(id=1)); return c
    adm, dig, bnt = chan(4), chan(5), chan(6); chans = {4: adm, 5: dig, 6: bnt}; B.bot.get_channel = lambda i: chans.get(i)
    store.set_cfg("admin_channel_id", 4)
    await B.post_digest(); assert adm.send.await_count == 1
    store.set_cfg("digest_channel_id", 5); await B.post_digest(); assert dig.send.await_count == 1 and adm.send.await_count == 1
    # --- schedule: Monday 09:00 default, Copenhagen
    tzc = store.tz(); mon9 = datetime.datetime(2026, 11, 9, 9, 5, tzinfo=tzc)
    dig.send.reset_mock(); store.db.execute("DELETE FROM settings WHERE key='digest_last'"); store.db.commit()
    assert [x for x in await B.run_schedules(datetime.datetime(2026, 11, 9, 8, 0, tzinfo=tzc)) if x != 'duplicates'] == []                 # too early
    assert [x for x in await B.run_schedules(datetime.datetime(2026, 11, 8, 12, 0, tzinfo=tzc)) if x != 'duplicates'] == []                # wrong day (Sunday)
    assert [x for x in await B.run_schedules(mon9) if x != 'duplicates'] == ["digest"] and dig.send.await_count == 1
    assert [x for x in await B.run_schedules(mon9 + datetime.timedelta(minutes=30)) if x != 'duplicates'] == []                            # once per week
    assert [x for x in await B.run_schedules(datetime.datetime(2026, 11, 16, 9, 1, tzinfo=tzc)) if x != 'duplicates'] == ["digest"]        # next week
    store.set_cfg("digest_enabled", False); assert [x for x in await B.run_schedules(datetime.datetime(2026, 11, 23, 9, 1, tzinfo=tzc)) if x != 'duplicates'] == []; store.set_cfg("digest_enabled", True)
    store.db.execute("DELETE FROM settings WHERE key='digest_last'"); store.db.commit()
    assert [x for x in await B.run_schedules(datetime.datetime(2026, 11, 11, 9, 0, tzinfo=tzc)) if x != 'duplicates'] == []                # >36 h late: skipped, no stale digest
    assert [x for x in await B.run_schedules(datetime.datetime(2026, 11, 10, 9, 0, tzinfo=tzc)) if x != 'duplicates'] == ["digest"]       # bot was down Monday: catch-up within 36 h
    assert "leaderboard" not in await B.run_schedules(datetime.datetime(2026, 12, 1, 11, 0, tzinfo=tzc))
    # --- API
    store.set_cfg("web_form_enabled", False)
    g = MagicMock(); g.get_member = lambda i: types_member(i); cl = MagicMock(); cl.get_guild = lambda i: g
    hooks = {"post_digest": B.post_digest}; KEY = "k" * 32; H = {"Authorization": "Bearer " + KEY}
    app = api.build_app(cl, 1, KEY, [], hooks, {})
    async with TestClient(TestServer(app)) as c:
        assert (await c.get("/api/leaderboard?period=all", headers=H)).status == 404
        r = await c.post("/api/digest", headers=H); assert r.status == 200, await r.text()
        s = await (await c.get("/api/settings", headers=H)).json(); txt = str(s); assert "digest_weekday" in txt and "points_fixed" not in txt
        r = await c.put("/api/settings", headers=H, json={"digest_weekday": "friday", "digest_hour": 30}); assert r.status == 400
        r = await c.put("/api/settings", headers=H, json={"digest_weekday": "friday", "digest_hour": 17}); assert r.status == 200 and store.cfg("digest_weekday") == "friday"
    print("I ok")
def types_choice(v):
    import types; return types.SimpleNamespace(value=v)
def types_member(i):
    m = MagicMock(); m.display_name = f"Member{i}"; return m
asyncio.run(main())
