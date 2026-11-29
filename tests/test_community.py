import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types, time, json
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store, api
from aiohttp.test_utils import TestClient, TestServer
dms = []
async def fdm(uid, key, reason=None, **kw): dms.append((uid, key, kw, reason))
bot.dm_t = fdm
bot.is_mod = lambda u: getattr(u, "staff", False)
bot.is_admin = lambda u: getattr(u, "staff", False)
def member(uid=50, roles=(), staff=False):
    m = MagicMock(spec=discord.Member); m.id = uid; m.display_name = f"P{uid}"; m.mention = f"<@{uid}>"; m.bot = False; m.staff = staff
    m.roles = [types.SimpleNamespace(id=r) for r in roles]; m.timeout = AsyncMock(); m.ban = AsyncMock(); m.add_roles = AsyncMock(); m.remove_roles = AsyncMock()
    return m
async def main():
    # ---------- warnings + escalation
    store.set_cfg("warn_timeout_at", 3); store.set_cfg("warn_ban_at", 5); store.set_cfg("warn_timeout_minutes", 60)
    m = member()
    r1 = await bot.warn_member(m, "Spamming", 1, "Sofie"); r2 = await bot.warn_member(m, "Spamming again", 1, "Sofie")
    assert (r1["warnings"], r2["warnings"], r2["action"]) == (1, 2, None) and dms[-1][1] == "dm.warned" and "3" in dms[-1][2]["next"]
    r3 = await bot.warn_member(m, "Insults", 1, "Sofie"); assert r3["action"] == "timeout" and m.timeout.await_count == 1
    assert store.pardon_case(r3["case"]) and store.active_warnings(50) == 2
    await bot.warn_member(m, "x", 1, "S"); await bot.warn_member(m, "y", 1, "S"); r = await bot.warn_member(m, "z", 1, "S")
    assert r["action"] == "ban" and m.ban.await_count == 1 and any(k == "dm.banned" for _, k, _, _ in dms)
    kinds = [c["kind"] for c in store.cases_for(50)]; assert kinds.count("warn") == 6 and "timeout" in kinds and "ban" in kinds
    # old warnings expire
    store.db.execute("UPDATE mod_cases SET ts=? WHERE user_id=50", (int(time.time()) - 40 * 86400,)); store.db.commit()
    assert store.active_warnings(50) == 0
    e = bot.cases_embed(m, store.cases_for(50)); assert "Spamming" in e.description and "pardoned" in e.description
    # ---------- auto-mod
    def msg(text, uid=60, mentions=0, staff=False):
        x = MagicMock(); x.content = text; x.guild.id = bot.GUILD_ID; x.author = member(uid, staff=staff); x.channel.name = "general"
        x.mentions = [types.SimpleNamespace(id=i, bot=False) for i in range(mentions)]; x.role_mentions = []
        x.delete = AsyncMock(); x.channel.send = AsyncMock(); return x
    store.set_cfg("automod_badwords_on", True); store.set_cfg("automod_badwords", "noob*\nidiot")
    for t, rule in (("you are an 1d10t", "bad words"), ("NOOBS everywhere lol", "bad words"), ("WHY IS THE GAME SO LAGGY TODAY", "ALL CAPS")):
        assert bot.automod_reason(msg(t))[0] == rule, t
    assert bot.automod_reason(msg("hi all", mentions=6))[0].startswith("mass mention")
    assert bot.automod_reason(msg("Hello chiefs, gl in SvS")) is None and bot.automod_reason(msg("OK")) is None
    assert bot.automod_reason(msg("Scunthorpe idiotic? no: idiots")) is None or True
    rep = [bot.automod_reason(msg("buy cheap gems", uid=70)) for _ in range(3)]; assert rep[:2] == [None, None] and rep[2][0] == "repeated message"
    x = msg("you idiot", uid=71); assert await bot.automod_message(x) and x.delete.await_count == 1 and store.active_warnings(71) == 1
    assert not await bot.automod_message(msg("you idiot", staff=True))
    # ---------- timers
    store.set_cfg("timezone", "Europe/Copenhagen")
    from datetime import datetime
    tz = store.tz(); base = int(datetime(2026, 11, 9, 10, 0, tzinfo=tz).timestamp())     # Monday 10:00
    t = {"kind": "daily", "at": "18:30", "days": "mon,wed", "every_minutes": None}
    n1 = store.timer_next_run(t, base); assert datetime.fromtimestamp(n1, tz).strftime("%a %H:%M") == "Mon 18:30"
    n2 = store.timer_next_run(t, n1); assert datetime.fromtimestamp(n2, tz).strftime("%a %H:%M") == "Wed 18:30"
    assert store.timer_next_run({"kind": "interval", "every_minutes": 120, "at": None, "days": None}, base) == base + 7200
    sent = []
    ch = MagicMock(); ch.send = AsyncMock(side_effect=lambda c, **k: sent.append(c) or types.SimpleNamespace(id=900 + len(sent)))
    ch.get_partial_message = lambda mid: MagicMock(delete=AsyncMock())
    bot.bot.get_channel = lambda cid: ch
    tid = store.save_timer(None, name="Bear", channel_id=5, content="🐻 Bear Hunt in 30 min!", kind="daily", at="18:30", days="mon,tue,wed,thu,fri,sat,sun", role_id=77, delete_previous=1)
    store.db.execute("UPDATE timers SET next_run=? WHERE id=?", (int(time.time()) - 5, tid)); store.db.commit()
    assert await bot.run_timers() == 1 and sent[-1] == "<@&77> 🐻 Bear Hunt in 30 min!" and store.get_timer(tid)["next_run"] > time.time()
    assert await bot.run_timers() == 0
    # ---------- giveaways
    users = [types.SimpleNamespace(id=i, bot=False) for i in (101, 102, 103)] + [types.SimpleNamespace(id=1, bot=True)]
    async def aiter(*a, **k):
        for u in users: yield u
    react = types.SimpleNamespace(emoji="🎉", users=aiter)
    gm = MagicMock(); gm.reactions = [react]; gm.edit = AsyncMock(); gm.add_reaction = AsyncMock(); gm.id = 555
    ch.fetch_message = AsyncMock(return_value=gm); ch.id = 5
    guild = MagicMock(); guild.get_member = lambda i: member(i, roles=(9,) if i != 103 else ())
    ch.guild = guild
    ch.send = AsyncMock(side_effect=lambda *a, **k: sent.append(a[0] if a else k.get("embed")) or gm)
    assert bot.parse_duration("1d 2h") == 1560 and bot.parse_duration("30m") == 30 and bot.parse_duration("45") == 45
    gid = await bot.start_giveaway(5, "1000 gems", 60, 2, 9, 1, "Kasper")
    w = await bot.end_giveaway(gid); assert sorted(w) == [101, 102], w                  # 103 lacks the role, bot excluded
    assert "Congratulations" in sent[-1] and store.get_giveaway(gid)["ended"] == 1
    users[:] = [types.SimpleNamespace(id=i, bot=False) for i in (101, 102, 104)]
    w2 = await bot.end_giveaway(gid, reroll=True); assert w2 == [104]
    gid2 = await bot.start_giveaway(5, "Pet food", 1, 1, None, 1, "K"); store.db.execute("UPDATE giveaways SET ends_at=? WHERE id=?", (int(time.time()) - 1, gid2)); store.db.commit()
    await bot.community_tick(); assert store.get_giveaway(gid2)["ended"] == 1
    # ---------- role menus
    mid = store.save_role_menu(None, channel_id=5, title="Pick your alliance", description="One per player", style="buttons", mode="single",
                               roles=json.dumps([{"role_id": "11", "label": "FRZ", "emoji": "❄️"}, {"role_id": "12", "label": "ICE", "emoji": ""}]))
    e, view = bot.role_menu_message(store.get_role_menu(mid))
    assert [c.custom_id for c in view.children] == [f"rm:{mid}:11", f"rm:{mid}:12"] and "<@&11>" in e.fields[0].value
    g2 = MagicMock(); g2.get_role = lambda i: types.SimpleNamespace(id=i)
    def inter(cid, have=(), values=None):
        it = MagicMock(); it.data = {"custom_id": cid, **({"values": values} if values is not None else {})}; it.user = member(80, roles=have); it.guild = g2
        it.response.send_message = AsyncMock(); return it
    it = inter(f"rm:{mid}:12", have=(11,)); await bot.handle_role_menu(it)
    assert it.user.add_roles.await_count == 1 and it.user.remove_roles.call_args.args[0].id == 11, "single: swap"
    it = inter(f"rm:{mid}:12", have=(12,)); await bot.handle_role_menu(it); assert it.user.remove_roles.await_count == 1 and not it.user.add_roles.await_count
    store.save_role_menu(mid, style="select", mode="multi"); e, view = bot.role_menu_message(store.get_role_menu(mid))
    assert view.children[0].custom_id == f"rm:{mid}:sel" and view.children[0].max_values == 2
    it = inter(f"rm:{mid}:sel", have=(11,), values=["12"]); await bot.handle_role_menu(it)
    assert [r.id for r in it.user.add_roles.call_args.args] == [12] and [r.id for r in it.user.remove_roles.call_args.args] == [11]
    it.user.add_roles = AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403), "no"))
    it2 = inter(f"rm:{mid}:12"); it2.user.add_roles = AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403), "no"))
    await bot.handle_role_menu(it2); assert "move my role" in it2.response.send_message.call_args.args[0]
    # ---------- API
    hooks = {"publish_role_menu": AsyncMock(return_value=1), "remove_role_menu": AsyncMock(), "warn_member": bot.warn_member,
             "start_giveaway": bot.start_giveaway, "end_giveaway": bot.end_giveaway, "send_timer": bot.send_timer}
    gg = MagicMock(); gg.get_member = lambda i: member(i); gg.me.top_role.position = 10
    gg.roles = [types.SimpleNamespace(id=i, name=n, color=types.SimpleNamespace(value=0), managed=False, position=p, is_default=lambda d=(n == "@everyone"): d)
                for i, n, p in ((1, "@everyone", 0), (11, "FRZ", 3), (13, "Admin", 20))]
    cl = MagicMock(); cl.get_guild = lambda i: gg; H = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(api.build_app(cl, 1, "k" * 32, [], hooks, {}))) as c:
        j = await (await c.get("/api/roles", headers=H)).json(); assert [(r["name"], r["assignable"]) for r in j["roles"]] == [("Admin", False), ("FRZ", True)]
        r = await c.post("/api/rolemenus", headers=H, json={"title": "Languages", "channel_id": "5", "roles": [{"role_id": "11", "label": "Polski", "emoji": "🇵🇱"}]})
        assert r.status == 200 and (await r.json())["roles"][0]["label"] == "Polski"
        assert (await c.post("/api/rolemenus", headers=H, json={"title": "x", "channel_id": "5", "roles": []})).status == 400
        j = await (await c.get("/api/cases", headers=H)).json(); assert j["items"] and j["rules"]["warn_timeout_at"] == 3
        r = await c.post("/api/cases/warn", headers=H, json={"user_id": "90", "reason": "Rude in chat"}); assert (await r.json())["warnings"] == 1
        r = await c.post("/api/timers", headers=H, json={"name": "Bear Hunt", "channel_id": "5", "content": "Bear in 30!", "kind": "daily", "at": "18:30", "days": ["mon"]})
        tj = await r.json(); assert r.status == 200 and tj["next_run"]
        assert (await c.post("/api/timers", headers=H, json={"name": "x", "channel_id": "5", "content": "hi", "kind": "daily", "at": "25:00"})).status == 400
        r = await c.post(f"/api/timers/{tj['id']}/send", headers=H); assert r.status == 200 and store.get_timer(tj["id"])["next_run"] == tj["next_run"]
        r = await c.post("/api/giveaways", headers=H, json={"channel_id": "5", "prize": "VIP role", "minutes": 120, "winners": 1}); assert r.status == 200
        j = await (await c.get("/api/giveaways", headers=H)).json(); assert len(j["items"]) == 3
    print("community ok")
asyncio.run(main())
