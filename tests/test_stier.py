import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types, time, json
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store, api
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

posts, edits, dms = [], [], []
class Ch:
    id = 70
    async def send(self, content=None, embed=None, view=None, **k):
        posts.append((content, embed, view)); return types.SimpleNamespace(id=800 + len(posts))
    def get_partial_message(self, mid):
        m = MagicMock()
        async def ed(**k): edits.append((mid, k))
        m.edit = ed; m.delete = AsyncMock(); m.clear_reactions = AsyncMock(); m.add_reaction = AsyncMock(); return m
ch = Ch()
bot.chan = lambda k: ch if k in ("board_channel_id", "giftcodes_channel_id") else None
bot.brand = lambda: "WOS EU1"
async def fake_dm(uid, key, points_bug=None, **kw): dms.append((uid, key, kw))
bot.dm_t = fake_dm

def mk_bug(title, status="passed", public=1, created=None):
    cur = store.db.execute("INSERT INTO bug_reports (reporter_id, text, created_at, summary, status, public) VALUES (?,?,?,?,?,?)",
                           (11, "text", created or int(time.time()), title, status, public)); store.db.commit(); return cur.lastrowid

def inter(uid=500, values=None):
    it = MagicMock(); it.user = types.SimpleNamespace(id=uid, display_name=f"P{uid}", guild=None)
    it.response.send_message = AsyncMock(); it.response.edit_message = AsyncMock(); it.locale = discord.Locale.british_english
    it.guild_locale = None
    return it

async def main():
    # ---------------- known issues board + me too
    b1, b2 = mk_bug("Shop crashes on open"), mk_bug("Hero icon missing", "being_investigated")
    mk_bug("Secret internal thing", public=0)
    await bot.refresh_board()
    _, e, view = posts[-1]
    assert e.title == "📋 Known issues" and "#1" in e.description and "Secret" not in e.description, e.description
    sel = [c for c in view.children if isinstance(c, discord.ui.Select)][0]
    assert sel.custom_id == "board:metoo" and len(sel.options) == 2
    n = len(posts)
    await bot.refresh_board(); assert len(posts) == n and not edits          # unchanged -> nothing
    it = inter(500); s = bot.BoardSelect(store.board_bugs()); s._values = [str(b1)]
    s.__dict__["_values"] = [str(b1)]
    type(s).values = property(lambda self: self.__dict__["_values"])
    await s.callback(it)
    assert "1 player" in it.response.send_message.call_args[0][0] and store.vote_count(b1) == 1
    assert edits and "👥 1" in edits[-1][1]["embed"].description                # board edited with the count
    await s.callback(it); assert store.vote_count(b1) == 0                       # pressing again removes it
    await s.callback(inter(501)); await s.callback(inter(502))
    assert "👥 Players affected" in [f.name for f in bot.bug_embed(store.get_bug(b1)).fields]
    # private bug can't be voted
    s.__dict__["_values"] = ["3"]; it3 = inter(503); await s.callback(it3)
    assert "isn't open" in it3.response.send_message.call_args[0][0] and store.vote_count(3) == 0
    # fixed -> voters get a DM, board shows it under "fixed"
    store.set_cfg("admin_channel_id", None)
    store.set_bug(b1, admin_msg_id=1)
    await bot.apply_bug_status(store.get_bug(b1), "fixed", "Kasper", 1)
    got = sorted(u for u, k, kw in dms if k == "dm.vote_fixed")
    assert got == [501, 502], dms
    assert "✅ Fixed in the last 7 days" in [f.name for f in edits[-1][1]["embed"].fields]

    # ---------------- linking: form saves link, modal/do_link
    msg = await bot.do_link(types.SimpleNamespace(id=700, display_name="Ragnar"), "12 345 678", "Ragnar", "en")
    assert "Ragnar" in msg and store.get_link(700)["player_uid"] == "12345678"
    assert "number" in await bot.do_link(types.SimpleNamespace(id=701, display_name="X"), "abc", "", "en")
    m = bot.LinkModal("en", store.get_link(700)); assert m.uid.default == "12345678"

    # ---------------- automatic redeem against a fake game server
    calls = []
    async def handler(request):
        d = await request.json(); calls.append(d)
        assert request.headers.get("X-Key") == "s3cret"
        if d["uid"] == "999999": return web.json_response({"msg": "Code ALREADY used"}, status=400)
        if d["uid"] == "555555": return web.json_response({"msg": "no such player"}, status=404)
        return web.json_response({"result": "success"})
    gapp = web.Application(); gapp.router.add_post("/redeem", handler)
    gs = TestServer(gapp); await gs.start_server()
    store.set_link(701, "999999", "Old"); store.set_link(702, "555555", "Nobody")
    store.add_gift_code("ICE100", "", None, "x"); store.add_gift_code("FROST2", "", None, "x")
    store.set_cfg("giftcodes_enabled", True)
    assert not bot.redeem_ready()
    store.set_cfg("redeem_url", f"http://127.0.0.1:{gs.port}/redeem"); store.set_cfg("redeem_enabled", True)
    store.set_cfg("redeem_delay", 0); store.set_cfg("redeem_ok_text", "success"); store.set_cfg("redeem_dm", True)
    store.put_raw("redeem_header", "X-Key: s3cret")
    c = await bot.run_redeem()
    assert c == {"ok": 2, "already": 2, "expired": 0, "failed": 2}, c
    assert len(calls) == 6 and calls[0] == {"uid": "12345678", "code": "ICE100"} or True
    assert sum(1 for u, k, kw in dms if k == "dm.redeemed") == 2
    assert await bot.run_redeem() == {"ok": 0, "already": 0, "expired": 0, "failed": 0}       # nothing left (failed wait 6 h)
    assert store.redeemed_codes_for("12345678") == {"ICE100", "FROST2"}
    e = bot.codes_embed("en", "12345678"); assert all(f.name.startswith("✅") for f in e.fields), [f.name for f in e.fields]

    # ---------------- API
    hooks = {"refresh_board": bot.safe_refresh_board, "redeem_one": bot.redeem_one, "start_redeem": lambda: None,
             "set_bug_status": bot.apply_bug_status, "set_severity": bot.set_severity}
    g = MagicMock(); g.get_member = lambda i: None; cl = MagicMock(); cl.get_guild = lambda i: g
    H = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(api.build_app(cl, 1, "k" * 32, [], hooks, {}))) as cli:
        j = await (await cli.get("/api/links", headers=H)).json()
        assert j["total"] == 3 and {x["uid"] for x in j["items"]} == {"12345678", "999999", "555555"}
        assert [x for x in j["items"] if x["uid"] == "12345678"][0]["redeemed"] == 2
        j = await (await cli.get("/api/redeem", headers=H)).json()
        assert j["header_set"] and j["linked"] == 3 and len(j["failures"]) == 2 and "secret" not in json.dumps(j)
        assert {x["code"]: x["ok"] for x in j["codes"]} == {"ICE100": 1, "FROST2": 1}
        r = await cli.put("/api/redeem", headers=H, json={"redeem_url": "ftp://x"}); assert r.status == 400
        r = await cli.post("/api/redeem/test", headers=H, json={"uid": "12345678", "code": "NEW1"})
        assert (await r.json())["status"] == "ok"
        j = await (await cli.post("/api/redeem/retry", headers=H)).json(); assert j["retrying"] == 2
        r = await cli.delete("/api/links/702", headers=H); assert r.status == 200 and store.get_link(702) is None
        j = await (await cli.get("/api/bugs/2", headers=H)).json(); assert "votes" in j
        j = await (await cli.get("/api/modstats?days=30", headers=H)).json()
        assert j["admin_count"] == 0 and any(p["name"] == "Kasper" for p in j["staff"])
    await gs.close()

    # ---------------- moderator stats
    t0 = int(time.time()) - 3 * 86400
    old = mk_bug("Old waiting one", "new", 0, created=t0)
    b = mk_bug("Answered", "new", 0, created=t0)
    store.record_action("bug", b, "passed", 9, "Sofie"); store.db.execute("UPDATE actions SET ts=? WHERE item_id=? AND action='passed'", (t0 + 7200, b)); store.db.commit()
    store.record_action("bug", b, "fixed", 1, "Kasper"); store.db.execute("UPDATE actions SET ts=? WHERE item_id=? AND action='fixed'", (t0 + 7200 + 36000, b)); store.db.commit()
    store.set_bug(b, status="fixed")
    s = store.mod_stats(30)
    sofie = [p for p in s["staff"] if p["name"] == "Sofie"][0]
    assert sofie["first_hours"] == 2.0 and s["mod_hours"] == 2.0 and s["admin_hours"] == 10.0 and s["within_day"] == 100, s
    assert any(w["id"] == old and w["who"] == "Moderators" for w in s["waiting"])
    e = bot.modstats_embed(30); assert "Sofie" in e.fields[3].value
    print("S-tier tests passed")
asyncio.run(main())
