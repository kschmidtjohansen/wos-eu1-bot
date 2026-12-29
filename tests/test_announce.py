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
    # with a video: a normal message – tag, bold title, text – and the video right under it (an embed can't hold one)
    g.filesize_limit = 10 * 2**20
    bot.partner_send = AsyncMock(return_value=1)
    await bot.post_announcement("🎰 New Mini-Game Coming Soon!", "Fruit Slots arrive tomorrow.", 21, "everyone", True, "Kasper",
                                media=("slots.mp4", b"0" * 1000))
    c, kw = sent[-1]
    assert c == "@everyone **🎰 New Mini-Game Coming Soon!**\n\nFruit Slots arrive tomorrow." and kw["file"].filename == "slots.mp4" and "embed" not in kw
    assert kw["allowed_mentions"].everyone is True
    gg = MagicMock(); gg.filesize_limit = 10 * 2**20
    pk = bot.partner_send.await_args.args[1](gg); assert pk["content"].startswith("**🎰") and pk["file"].filename == "slots.mp4"
    gg.filesize_limit = 500; assert "file" not in bot.partner_send.await_args.args[1](gg), "too big for that server: text only"
    assert any("with a video" in x["text"] for x in store.db.execute("SELECT text FROM logs").fetchall())
    n = len(sent)
    await bot.post_announcement("Long", "x" * 2500, 21, None, False, "Kasper", media=("pic.png", b"0" * 10))
    assert len(sent) == n + 2 and sent[-2][1]["embed"].description == "x" * 2500 and sent[-1][1]["file"].filename == "pic.png", "too long for a message: embed, then the file"
    try:
        await bot.post_announcement("", "Hi", 21, None, False, "K", media=("big.mp4", b"0" * (10 * 2**20 + 1))); assert False
    except ValueError as exc:
        assert "10 MB per upload" in str(exc)
    cl = MagicMock(); cl.get_guild = lambda i: g
    app = api.build_app(cl, 1, "k" * 32, [], {"post_announcement": bot.post_announcement}, {"Moderator role": 6, "Admin role": 7})
    K = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(app)) as cc:
        j = await (await cc.post("/api/announce", headers=K, json={"title": "T", "text": "Hello", "channel_id": "21", "role_id": "", "partners": False})).json()
        j2 = await (await cc.post("/api/announce", headers=K, json={"title": "T", "text": "Hello", "channel_id": "21", "role_id": "here", "partners": False})).json(); assert sent[-1][0] == "@here", j2
        assert j["channel"] == "announcements"
        assert (await cc.post("/api/announce", headers=K, json={"text": ""})).status == 400
        # from the staff page with a file: sent as a form, read in pieces (bigger than the usual 25 MB request limit)
        from aiohttp import FormData
        g.filesize_limit = 100 * 2**20
        f = FormData(); [f.add_field(k, v) for k, v in (("title", "Slots"), ("text", "Tomorrow!"), ("channel_id", "21"), ("role_id", "here"), ("partners", "false"))]
        f.add_field("file", b"0" * (30 * 2**20), filename="../slots video.mp4", content_type="video/mp4")
        r = await cc.post("/api/announce", headers=K, data=f); assert r.status == 200, await r.text()
        assert sent[-1][0] == "@here **Slots**\n\nTomorrow!" and sent[-1][1]["file"].filename.endswith(".mp4") and "/" not in sent[-1][1]["file"].filename, sent[-1][1]["file"].filename
        f = FormData(); f.add_field("text", "x"); f.add_field("file", b"0" * (101 * 2**20), filename="huge.mp4")
        assert (await cc.post("/api/announce", headers=K, data=f)).status == 413
    print("announce ok")
asyncio.run(main())
