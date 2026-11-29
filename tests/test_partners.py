import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, json, asyncio, time, json
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
from aiohttp import web
import discord
import bot, store, api
from aiohttp.test_utils import TestClient, TestServer
PG = 900000000000000001
class Chan:
    def __init__(self, cid, name, ok=True):
        self.id, self.name, self.ok, self.sent, self.position, self.category = cid, name, ok, [], cid, None
        self.type = discord.ChannelType.text
    perm_everyone = False
    def permissions_for(self, m): return MagicMock(view_channel=True, send_messages=self.ok, embed_links=self.ok, mention_everyone=self.perm_everyone)
    async def send(self, content=None, **kw):
        if not self.ok: raise discord.Forbidden(MagicMock(status=403), "no")
        m = MagicMock(); m.id = 5000 + len(self.sent); self.sent.append((content, kw)); return m
    def get_partial_message(self, mid): m = MagicMock(); m.delete = AsyncMock(); self.deleted = m; return m
async def main():
    ann, gift, chat, locked = Chan(11, "announcements"), Chan(12, "gift-codes"), Chan(13, "chat"), Chan(14, "staff", ok=False)
    g = MagicMock(); g.id = PG; g.name = "Nordic Alliance"; g.icon = None; g.member_count = 1840; g.owner_id = 77; g.me = MagicMock()
    g.channels = [chat, ann, gift, locked]; g.get_channel = lambda i: {11: ann, 12: gift, 13: chat, 14: locked}.get(i); g.leave = AsyncMock()
    adder = MagicMock(); adder.guild_permissions = MagicMock(manage_guild=True, administrator=False)
    g.get_member = lambda u: adder if u == 42 else None
    home = MagicMock(); home.id = 1
    bot.bot.get_guild = lambda i: g if i == PG else None
    dms = []
    user = MagicMock(); user.send = AsyncMock(side_effect=lambda *a, **k: dms.append((a, k)))
    bot.bot.get_user = lambda u: user if u in (42, 77) else None
    bot.bot.fetch_user = AsyncMock(return_value=user)
    # channel list: every text channel in Discord's order; postable=True only where the bot can post
    assert [c.name for c in bot.partner_channels(g)] == ["announcements", "gift-codes", "chat", "staff"]
    assert [c.name for c in bot.partner_channels(g, postable=True)] == ["announcements", "gift-codes", "chat"]
    # unknown server is left
    bot.PARTNER_GRACE = 5
    await bot.partner_joined(g); g.leave.assert_awaited(); assert "personal link" in dms[-1][0][0]
    g.leave.reset_mock(); dms.clear()
    # promoter link: invite → claim → join → DM with pickers
    tok = store.partner_invite_new("Nordic Alliance", "Kasper"); assert store.partner_invite(tok)
    await bot.partner_claim(PG, "Nordic Alliance", 42, "Freya")
    p = store.get_partner(PG); assert p["promoter"] == "Nordic Alliance" and p["added_by"] == 42 and not p["left_ts"]
    view = dms[-1][1]["view"]; ids = [c.custom_id for c in view.children]
    assert ids == [f"pt:ann:{PG}:0", f"pt:gift:{PG}:0", f"pt:bug:{PG}:0", f"pt:ping:{PG}:0", f"pt:test:{PG}:0"], ids
    A = "📢 Announcements → "
    assert [o.label for o in view.children[0].options] == [A + "Don't post this", A + "#announcements", A + "#gift-codes", A + "#chat", A + "#staff"]
    assert view.children[1].options[1].label == "🎁 Gift codes → #announcements" and view.children[2].options[0].label.startswith("🐞 Bugs & ideas")
    assert view.children[0].placeholder.startswith("1. 📢") and view.children[1].placeholder.startswith("2. 🎁")
    assert "can't post here" in view.children[0].options[-1].description
    await bot.partner_joined(g); g.leave.assert_not_awaited()                          # known server stays
    # pick channels through the DM
    def inter(cid, values=None, uid=42):
        it = MagicMock(); it.data = {"custom_id": cid, "values": values or []}; it.user.id = uid; it.user.display_name = "Freya"; it.locale = "en-US"
        it.response.edit_message = AsyncMock(); it.response.send_message = AsyncMock(); it.response.defer = AsyncMock(); it.followup.send = AsyncMock(); return it
    it = inter(f"pt:ann:{PG}", ["11"]); await bot.handle_partner_setup(it); assert store.get_partner(PG)["ann_channel"] == 11 and "#announcements" in it.followup.send.await_args.args[0]
    store.add_gift_code("WARM2026", "500 gems", 48, "Kasper")
    it = inter(f"pt:gift:{PG}", ["12"]); await bot.handle_partner_setup(it); await asyncio.sleep(0.2)
    assert store.get_partner(PG)["gift_channel"] == 12 and "WARM2026" in gift.sent[-1][0]                 # active codes posted once
    it = inter(f"pt:gift:{PG}", ["14"]); await bot.handle_partner_setup(it); assert "can't post" in it.response.send_message.await_args.args[0]
    it = inter(f"pt:ann:{PG}", ["13"], uid=99); await bot.handle_partner_setup(it); assert "Manage Server" in it.response.send_message.await_args.args[0]
    it = inter(f"pt:test:{PG}"); await bot.handle_partner_setup(it); assert "Test post sent" in it.followup.send.await_args.args[0] and "test post" in ann.sent[-1][0]
    # big server: every channel reachable with ◀ ▶, the chosen one stays visible on other pages
    many = [Chan(100 + i, f"room-{i}") for i in range(60)]
    g.channels = [chat, ann, gift, locked] + many
    big = {c.id: c for c in g.channels}; g.get_channel = lambda i: big.get(i)
    v0 = bot.PartnerSetupView(g); ids = [c.custom_id for c in v0.children]
    assert f"pt:page:{PG}:1" in ids and len(v0.children[0].options) <= 25, ids
    seen = set()
    for pg_ in range(3):
        v = bot.PartnerSetupView(g, None, pg_); seen |= {o.value for o in v.children[0].options}
    assert {str(c.id) for c in g.channels} <= seen
    it = inter(f"pt:page:{PG}:2"); await bot.handle_partner_setup(it)
    v2 = it.response.edit_message.await_args.kwargs["view"]; assert v2.children[0].custom_id == f"pt:ann:{PG}:2"
    assert any(o.label == "📢 Announcements → #announcements" and o.default for o in v2.children[0].options)
    it = inter(f"pt:ann:{PG}:2", ["159"]); await bot.handle_partner_setup(it); assert store.get_partner(PG)["ann_channel"] == 159
    assert "◀ ▶" in bot.partner_setup_text(g)
    it = inter(f"pt:ann:{PG}:2", ["11"]); await bot.handle_partner_setup(it)
    # new gift codes and patch notes are copied
    n0 = len(gift.sent)
    bot.chan = lambda k: None; bot.safe_refresh_gift_list = AsyncMock(); bot.start_redeem = lambda: None; bot.push_soon = lambda *a, **k: None
    rows, skipped, warn = await bot.add_gift_codes([("FROST99", "Speedups", 24)], "Kasper")
    assert len(gift.sent) == n0 + 1 and "FROST99" in gift.sent[-1][0] and isinstance(gift.sent[-1][1]["view"], bot.GiftCopyView)
    assert gift.sent[-1][1]["allowed_mentions"].everyone is False
    # promoter wants @everyone on new codes: tagged only once the bot may mention everyone
    store.save_partner(PG, gift_ping="everyone")
    gift.perm_everyone = False
    await bot.add_gift_codes([("FROST98", "", 24)], "Kasper"); assert not gift.sent[-1][0].startswith("@everyone")
    assert any("tag @everyone" in x for x in bot.partner_issues(store.get_partner(PG), g))
    gift.perm_everyone = True
    await bot.add_gift_codes([("FROST97", "", 24)], "Kasper")
    assert gift.sent[-1][0].startswith("@everyone ") and gift.sent[-1][1]["allowed_mentions"].everyone is True
    store.save_partner(PG, gift_ping=None)
    # announcements can be tagged too, also when the post is only an embed
    ann.perm_everyone = True; store.save_partner(PG, ann_ping="here")
    await bot.partner_send("ann", lambda gg: {"embed": discord.Embed(title="Patch")})
    assert ann.sent[-1][0] == "@here" and ann.sent[-1][1]["allowed_mentions"].everyone is True
    # the DM list: several ticks at once; @everyone wins over @here; nothing ticked = no tags
    await bot.handle_partner_setup(inter(f"pt:ping:{PG}:0", ["ann:here", "gift:here", "gift:everyone"]))
    p_ = store.get_partner(PG); assert (p_["ann_ping"], p_["gift_ping"]) == ("here", "everyone")
    v = bot.PartnerSetupView(g); sel = [c for c in v.children if getattr(c, "custom_id", "").startswith("pt:ping")][0]
    assert sel.max_values == 4 and sel.min_values == 0 and [o.value for o in sel.options if o.default] == ["ann:here", "gift:everyone"]
    assert sel.options[0].label == "📢 Announcements → tag @everyone"
    it = inter(f"pt:ping:{PG}:0", []); it.data["values"] = []; await bot.handle_partner_setup(it)
    p_ = store.get_partner(PG); assert (p_["ann_ping"], p_["gift_ping"]) == (None, None)
    ann.perm_everyone = False
    for c in ("FROST98", "FROST97"):
        r_ = store.db.execute("SELECT id FROM gift_codes WHERE code=?", (c,)).fetchone()
        store.db.execute("DELETE FROM partner_posts WHERE kind='gift' AND ref=?", (json.dumps([r_[0]]),))
        store.db.execute("DELETE FROM gift_codes WHERE id=?", (r_[0],))
    store.db.commit()
    n = await bot.partner_send("ann", lambda gg: {"embeds": [discord.Embed(title="Update 1.4")]}); assert n == 1 and ann.sent[-1][1]["embeds"][0].title == "Update 1.4"
    # paused → nothing
    store.save_partner(PG, paused=1); assert await bot.partner_send("ann", lambda gg: {"content": "x"}) == 0; store.save_partner(PG, paused=0)
    # channel loses permission → problem + DM once
    ann.ok = False; dms.clear()
    assert await bot.partner_send("ann", lambda gg: {"content": "x"}) == 0
    assert "no permission" in store.get_partner(PG)["problem"] and len(dms) == 1
    await bot.partner_send("ann", lambda gg: {"content": "x"}); assert len(dms) == 1                       # not again the same day
    ann.ok = True; assert await bot.partner_send("ann", lambda gg: {"content": "x"}) == 1 and store.get_partner(PG)["problem"] is None
    # expired codes are removed from their channel
    n_posts = len(store.partner_gift_posts()); assert n_posts == 1, n_posts      # the new code's own post (the rest is in the list)
    assert await bot.partner_clean_codes(int(time.time()) + 3 * 86400) == 1 and store.partner_gift_posts() == []
    # dashboard API
    cl = MagicMock(); cl.get_guild = lambda i: g if i == PG else home; cl.application_id = 555
    hooks = {k: getattr(bot, k) for k in ("partner_claim", "partner_info", "partner_set", "partner_remove", "partner_test", "send_partner_setup")}
    app = api.build_app(cl, 1, "k" * 32, [], hooks, {"Moderator role": 6, "Admin role": 7})
    K = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(app)) as c:
        r = await c.post("/api/partners/invite", headers=K, json={"promoter": "Iron Wolves"}); assert r.status == 400   # login not set up
        await c.put("/api/auth/settings", headers=K, json={"secret": "S" * 32, "redirect": "http://site/api/auth/callback", "return_to": "/staff/"})
        j = await (await c.post("/api/partners/invite", headers=K, json={"promoter": "Iron Wolves"})).json()
        assert "scope=bot+identify" in j["url"] and "permissions=379904" in j["url"] and "state=p." in j["url"] and "Iron Wolves" in [i["promoter"] for i in j["invites"]]
        j = await (await c.get("/api/partners", headers=K)).json()
        x = j["items"][0]; assert x["name"] == "Nordic Alliance" and x["ann"]["name"] == "announcements" and x["status"] == "ok" and len(x["channels"]) == 64 and [c["ok"] for c in x["channels"]].count(False) == 1
        j = await (await c.put(f"/api/partners/{PG}", headers=K, json={"ann": "13"})).json(); assert j["items"][0]["ann"]["name"] == "chat"
        assert (await c.put(f"/api/partners/{PG}", headers=K, json={"ann": "999"})).status == 400
        j = await (await c.post(f"/api/partners/{PG}/test", headers=K)).json(); assert j["ok"]
        # an expired/used link is refused on the way back from Discord
        r = await c.get("/api/auth/callback?state=p.nope&code=x"); assert r.status == 400 and "expired" in await r.text()
        j = await (await c.delete(f"/api/partners/{PG}", headers=K)).json(); assert j["items"] == [] and j["left"][0]["name"] == "Nordic Alliance"
        g.leave.assert_awaited()
    # partner servers get no moderation: on_message ignores them
    msg = MagicMock(); msg.author.bot = False; msg.guild.id = PG
    bot.guard_message = AsyncMock(); await bot.bot.on_message(msg); bot.guard_message.assert_not_awaited()
    print("partners ok")
asyncio.run(main())
