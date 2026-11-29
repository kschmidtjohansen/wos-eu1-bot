import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord
from aiohttp.test_utils import TestServer, TestClient
import store, api, bot
K = {"Authorization": "Bearer " + "k" * 32}
def role(i, name):
    r = MagicMock(); r.id = i; r.name = name; r.members = [1, 2]; r.position = i; r.managed = False; r.is_default = lambda: False; r.color = MagicMock(value=0); r.color.__bool__ = lambda s: False
    return r
R = {6: role(6, "🛡️ Senior Moderator"), 7: role(7, "Admin"), 11: role(11, "Moderator"), 12: role(12, "Trial Mod"), 13: role(13, "Member")}
g = MagicMock(); g.id = 1; g.roles = list(R.values()); g.owner_id = 999; g.get_role = lambda i: R.get(i)
def member(uid, *rids):
    m = MagicMock(spec=discord.Member); m.id = uid; m.roles = [R[i] for i in rids]; m.guild = g; return m
async def main():
    bot.bot.get_guild = lambda i: g
    sr, mod, trial, plain, adm = member(1, 6), member(2, 11), member(3, 12), member(4, 13), member(5, 7)
    # defaults: Senior Moderator (install role) and “Moderator” by name
    assert bot.is_mod(sr) and bot.is_mod(mod) and not bot.is_mod(trial) and not bot.is_mod(plain) and bot.is_admin(adm) and not bot.is_admin(mod)
    # pick roles by id in the dashboard
    cl = MagicMock(); cl.get_guild = lambda i: g
    app = api.build_app(cl, 1, "k" * 32, [], {}, {"Moderator role": 6, "Admin role": 7})
    async with TestClient(TestServer(app)) as c:
        j = await (await c.get("/api/auth/settings", headers=K)).json()
        assert {r["name"] for r in j["roles"]} >= {"Moderator", "Trial Mod"} and [r["id"] for r in j["matched"]["mod"]] == ["6", "11"], j["matched"]
        r = await c.put("/api/auth/settings", headers=K, json={"role_ids": {"admin": ["7"], "mod": ["11", "12", "7", "999"]}}); assert r.status == 200
        j = await r.json(); assert sorted(x["id"] for x in j["matched"]["mod"]) == ["11", "12", "6"], j["matched"]   # 7 is admin, 999 isn't a role
    assert bot.is_mod(trial) and bot.is_mod(mod) and not bot.is_mod(plain)
    R[11].name = "Mods ✨"; assert bot.is_mod(mod), "renaming the role changes nothing"
    ping, allow = bot.staff_ping("mod"); assert all(f"<@&{i}>" in ping for i in (6, 11, 12)) and len(allow.roles) == 3, ping
    assert bot.staff_ping("admin")[0] == "<@&7>"
    # promoter servers never count
    other = MagicMock(); other.id = 2; other.roles = g.roles; other.owner_id = 1
    m2 = MagicMock(spec=discord.Member); m2.id = 2; m2.roles = [R[11]]; m2.guild = other
    assert not bot.is_mod(m2)
    print("staff roles ok")
asyncio.run(main())
