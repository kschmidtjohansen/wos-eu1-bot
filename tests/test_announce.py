import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord
import bot, store, api
from aiohttp.test_utils import TestClient, TestServer
async def main():
    sent = []
    ch = MagicMock(); ch.name = "announcements"; ch.id = 21
    async def send(content=None, **kw): sent.append((content, kw)); m = MagicMock(); m.jump_url = "https://discord.com/x"; return m
    ch.send = send
    role = MagicMock(); role.mention = "<@&5>"
    g = MagicMock(); g.get_channel = lambda i: ch if i == 21 else None; g.get_role = lambda i: role if i == 5 else None
    bot.bot.get_guild = lambda i: g
    bot.partner_send = AsyncMock(return_value=2); bot.push_soon = lambda *a, **k: None
    bot.chan = lambda k: ch if k == "patchnotes_channel_id" else None
    r = await bot.post_announcement("Maintenance", "Down 22–23", None, 5, True, "Kasper", image_url="https://x/y.png")
    c, kw = sent[-1]; assert c == "<@&5>" and kw["embed"].title == "Maintenance" and kw["embed"].image.url == "https://x/y.png" and r == {"url": "https://discord.com/x", "channel": "announcements", "partners": 2}
    assert kw["allowed_mentions"].everyone is False
    built = bot.partner_send.await_args.args[1](None)["embed"]; assert built.description == "Down 22–23"
    await bot.post_announcement("", "Hi all", 21, None, False, "Kasper"); assert sent[-1][0] is None and bot.partner_send.await_count == 1
    await bot.post_announcement("", "Big news", 21, "everyone", True, "Kasper")
    assert sent[-1][0] == "@everyone" and sent[-1][1]["allowed_mentions"].everyone is True
    await bot.post_announcement("", "Online now", 21, "here", False, "Kasper")
    assert sent[-1][0] == "@here" and sent[-1][1]["allowed_mentions"].everyone is True
    try:
        await bot.post_announcement("", " ", 21, None, False, "K"); assert False
    except ValueError: pass
    cl = MagicMock(); cl.get_guild = lambda i: g
    app = api.build_app(cl, 1, "k" * 32, [], {"post_announcement": bot.post_announcement}, {"Moderator role": 6, "Admin role": 7})
    K = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(app)) as cc:
        j = await (await cc.post("/api/announce", headers=K, json={"title": "T", "text": "Hello", "channel_id": "21", "role_id": "", "partners": False})).json()
        j2 = await (await cc.post("/api/announce", headers=K, json={"title": "T", "text": "Hello", "channel_id": "21", "role_id": "here", "partners": False})).json(); assert sent[-1][0] == "@here", j2
        assert j["channel"] == "announcements"
        assert (await cc.post("/api/announce", headers=K, json={"text": ""})).status == 400
    print("announce ok")
asyncio.run(main())
