import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord
import bot, store, api
from aiohttp.test_utils import TestClient, TestServer
def role(i, name, admin=False, default=False):
    r = MagicMock(); r.id = i; r.name = name; r.managed = False; r.is_default = lambda: default; r.permissions = MagicMock(administrator=admin); r.members = []; return r
def mem(uid, roles, gid=1, owner=0):
    m = MagicMock(spec=discord.Member); m.id = uid; m.roles = roles; m.bot = False; m.display_name = f"u{uid}"
    m.guild = MagicMock(); m.guild.id = gid; m.guild.owner_id = owner; return m
async def main():
    ADM, MOD, EVERY, HELP, BOSS = role(7, "Admin"), role(6, "Moderator"), role(1, "@everyone", default=True), role(50, "Event Helper"), role(60, "Server Admin", admin=True)
    # bot checks: Administrator permission alone no longer counts, other servers never count
    rich = mem(10, [BOSS]); rich.guild_permissions = MagicMock(administrator=True)
    assert not bot.is_admin(rich) and not bot.is_mod(rich)
    assert bot.is_admin(mem(11, [ADM])) and bot.is_mod(mem(12, [MOD])) and not bot.is_admin(mem(12, [MOD]))
    assert bot.is_admin(mem(13, [], owner=13))                                  # the server owner
    assert not bot.is_mod(mem(14, [MOD], gid=999)) and not bot.is_admin(mem(15, [ADM], gid=999, owner=15))   # promoter servers
    # audit
    HELP.members = [mem(20, [HELP]), mem(21, [HELP, MOD])]
    def ch(name, open_to):
        c = MagicMock(); c.name = name
        c.permissions_for = lambda r: MagicMock(view_channel=r.id in open_to or r.permissions.administrator, manage_threads=r.id in open_to)
        c.overwrites = {}; c.set_permissions = AsyncMock(); c.overwrites_for = lambda r: discord.PermissionOverwrite(); return c
    mods, sugg, rep = ch("mod-bugs", {6, 7}), ch("suggestions", {1, 6, 7}), ch("report-a-bug", {50, 6, 7})
    g = MagicMock(); g.roles = [EVERY, HELP, MOD, ADM, BOSS]; g.default_role = EVERY; g.get_role = lambda i: {r.id: r for r in g.roles}.get(i)
    g.get_channel = lambda i: {101: mods, 102: sugg, 103: rep}.get(i); g.me.guild_permissions = MagicMock(manage_roles=True, manage_channels=True)
    g.get_member = lambda u: None; g.owner_id = 0
    store.set_cfg("mod_channel_id", 101); store.set_cfg("suggestions_channel_id", 102); store.set_cfg("report_channel_id", 103)
    cl = MagicMock(); cl.get_guild = lambda i: g
    app = api.build_app(cl, 1, "k" * 32, [], {}, {"Moderator role": 6, "Admin role": 7})
    K = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(app)) as c:
        j = await (await c.get("/api/staff-audit", headers=K)).json()
        by = {x["key"]: x for x in j["channels"]}
        assert by["mod_channel_id"]["ok"] and by["mod_channel_id"]["admins"][0]["name"] == "Server Admin"
        assert not by["suggestions_channel_id"]["ok"] and by["suggestions_channel_id"]["roles"][0]["everyone"]
        assert by["report_channel_id"]["kind"] == "threads" and by["report_channel_id"]["roles"][0]["name"] == "Event Helper" and by["report_channel_id"]["roles"][0]["people"] == 1
        assert set(j["staff_roles"]) == {"Admin", "Moderator"}
        j = await (await c.post("/api/staff-audit/fix", headers=K)).json()
        calls = [(a.args[0].name, a.kwargs) for a in sugg.set_permissions.await_args_list]
        assert ("@everyone", {"view_channel": False, "reason": "Bug data is for staff only"}) in calls and any(n == "Moderator" and k.get("view_channel") for n, k in calls)
        ow = rep.set_permissions.await_args.kwargs["overwrite"]; assert rep.set_permissions.await_args.args[0].name == "Event Helper" and ow.manage_threads is False
        mods.set_permissions.assert_not_awaited()
        assert sorted(j["done"]) == ["Bug report channel – private tickets", "Suggestions channel"]
    print("staff only ok")
asyncio.run(main())
