import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types
from unittest.mock import MagicMock, AsyncMock
sys.path.insert(0, (ROOT + ''))
import discord, store, api
from aiohttp.test_utils import TestClient, TestServer

class Perms:  # everything allowed except manage_threads
    def __getattr__(self, n): return n != "manage_threads"
def chan(i, name):
    c = MagicMock(spec=discord.TextChannel); c.id = i; c.name = name; c.category = None; c.position = i
    c.permissions_for = lambda me: Perms(); return c
chans = [chan(1, "report-here"), chan(2, "mods"), chan(3, "suggestions"), chan(4, "admins")]
guild = MagicMock(); guild.name = "Test"; guild.member_count = 5; guild.icon = None; guild.me = object()
guild.text_channels = chans; guild.get_channel = lambda i: next((c for c in chans if c.id == i), None)
guild.get_role = lambda i: types.SimpleNamespace(name="Mod") if i == 6 else None
client = MagicMock(); client.get_guild = lambda i: guild; client.latency = 0.04
client.user = types.SimpleNamespace(id=9, name="WOS EU1", display_avatar=types.SimpleNamespace(replace=lambda size: types.SimpleNamespace(url="http://x/a.png")))
msg = types.SimpleNamespace(id=777, jump_url="http://jump")
hooks = {"publish_panel": AsyncMock(return_value=msg), "profile_info": lambda: {"username": "WOS EU1"},
         "update_profile": AsyncMock(return_value=["w"]), "apply_presence": AsyncMock()}
KEY = "k" * 32; H = {"Authorization": "Bearer " + KEY}

async def main():
    app = api.build_app(client, 1, KEY, ["https://site.example"], hooks, {"Moderator role": 6, "Admin role": 7})
    async with TestClient(TestServer(app)) as c:
        r = await c.get("/api/overview"); assert r.status == 401
        r = await c.get("/api/overview", headers=H); j = await r.json(); assert r.status == 200 and j["bot"]["name"] == "WOS EU1" and j["stats"]["bugs"]["total"] == 0, j
        j = await (await c.get("/api/channels", headers=H)).json(); assert [x["id"] for x in j["channels"]] == ["1","2","3","4"]
        j = await (await c.get("/api/settings", headers=H)).json(); assert j["settings"]["bugs_enabled"] is True and j["settings"]["mod_channel_id"] is None
        r = await c.put("/api/settings", headers=H, json={"mod_channel_id": "2", "admin_channel_id": "4", "suggestions_channel_id": "3", "report_channel_id": "1", "bugs_enabled": False, "report_cooldown_minutes": 5})
        j = await r.json(); assert r.status == 200 and j["settings"]["mod_channel_id"] == "2" and j["settings"]["bugs_enabled"] is False and j["settings"]["report_cooldown_minutes"] == 5, j
        assert store.cfg("mod_channel_id") == 2 and store.cfg("bugs_enabled") is False
        for bad in ({"mod_channel_id": "99"}, {"report_cooldown_minutes": 99999}, {"nope": 1}, {"bugs_enabled": "yes"}, {"panel_title": ""}):
            r = await c.put("/api/settings", headers=H, json=bad); assert r.status == 400, (bad, r.status)
        assert store.cfg("report_cooldown_minutes") == 5   # bad requests changed nothing
        j = await (await c.get("/api/health", headers=H)).json()
        assert j["channels"][1]["missing"] == ["Manage Threads"] and not j["channels"][1]["ok"] and j["channels"][2]["ok"], j; assert j["channels"][4]["key"] == "welcome_channel_id" and j["channels"][4]["optional"] and not j["channels"][4]["enabled"]
        assert j["roles"][0]["found"] and not j["roles"][1]["found"]
        j = await (await c.get("/api/logs", headers=H)).json(); assert j["total"] == 1 and "mod channel" in j["items"][0]["text"], j
        store.log_event("bug", "Bug #1 submitted by Ånders_100%", 5, "Ånders")
        j = await (await c.get("/api/logs?kind=bug", headers=H)).json(); assert j["total"] == 1
        j = await (await c.get("/api/logs?q=100%25", headers=H)).json(); assert j["total"] == 1
        j = await (await c.get("/api/logs?q=%25", headers=H)).json(); assert j["total"] == 1   # % is literal, not wildcard
        r = await c.get("/api/logs?kind=zzz", headers=H); assert r.status == 400
        r = await c.post("/api/panel", headers=H, json={"title": "T", "text": "Hello", "channel_id": "1"})
        j = await r.json(); assert r.status == 200 and j["message_id"] == "777" and j["channel_name"] == "#report-here", j
        hooks["publish_panel"].assert_awaited_with("T", "Hello", 1, None, "Dashboard")
        r = await c.post("/api/panel", headers=H, json={"title": "T", "text": "Hello"}); assert r.status == 400
        j = await (await c.put("/api/bot", headers=H, json={"username": "X"})).json(); assert j["warnings"] == ["w"]
        r = await c.put("/api/settings", headers=H, json={"bot_status": "dnd"}); assert r.status == 200; hooks["apply_presence"].assert_awaited()
        r = await c.get("/api/overview", headers=dict(H, Origin="https://site.example")); assert r.headers["Access-Control-Allow-Origin"] == "https://site.example"
        r = await c.get("/api/overview", headers=dict(H, Origin="https://evil.example")); assert "Access-Control-Allow-Origin" not in r.headers
        r = await c.options("/api/settings", headers={"Origin": "https://site.example"}); assert r.status == 204 and "PUT" in r.headers["Access-Control-Allow-Methods"]
        r = await c.get("/api/overview", headers={"Authorization": "Bearer wrong", "Origin": "https://site.example"})
        assert r.status == 401 and r.headers["Access-Control-Allow-Origin"] == "https://site.example"
        for _ in range(12): r = await c.get("/api/overview", headers={"Authorization": "Bearer wrong"})
        assert r.status == 429, r.status
    print("API tests passed")
asyncio.run(main())
