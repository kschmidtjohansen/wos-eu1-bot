import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
import aiohttp
from aiohttp.test_utils import TestClient, TestServer
import bot, store, api

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
async def main():
    sent = []
    msg = MagicMock(id=5); msg.add_reaction = AsyncMock(); msg.edit = AsyncMock()
    ch = MagicMock(); ch.send = AsyncMock(side_effect=lambda *a, **k: (sent.append((a[0] if a else k.get("content"), k)), msg)[1])
    ch.get_partial_message = lambda i: msg
    bot.chan = lambda k: ch if k == "mod_channel_id" else None
    bot.safe_check_duplicate = AsyncMock(); bot.safe_refresh_board = AsyncMock()
    g = MagicMock(); mod = MagicMock(id=6, display_name="Freya"); g.get_member = lambda i: mod if i == 6 else None
    bot.bot.get_guild = lambda i: g
    store.set_cfg("web_form_enabled", True); store.set_cfg("investigate_enabled", True)
    f = {"description": "Pets don't hatch at all", "title": "Pets", "area": "Other", "version": "1.0", "chief_name": "Ombrya", "uid": None, "contact": None, "ip_hash": "x"}
    b = await bot.submit_web_report(dict(f), [])
    r = store.get_bug(b); tok = r["web_token"]; assert tok and len(tok) > 20 and r["reporter_id"] == 0
    assert [m["author"] for m in store.web_msgs(b)] == ["system"], "standard welcome message"
    # the player can add details before anyone asked; staff see it in the bug window
    await bot.web_ticket_reply(b, tok, "Also on my second account", [])
    v0 = await bot.ticket_messages(b); assert [m["kind"] for m in v0["messages"]] == ["system", "player"] and "welcome" in v0["messages"][0]["text"]

    # staff open a ticket from the dashboard: it lives on the website
    res = await bot.ticket_from_dashboard(b, 6)
    assert res["web"] and store.get_bug(b)["web_ticket"] == 1 and store.get_bug(b)["status"] == "investigating"
    await bot.ticket_send(b, 6, "Which pet was it?", [("shot.png", PNG)])
    v = await bot.ticket_messages(b); assert v["web"] and v["messages"][2]["author"] == "Freya" and v["messages"][2]["files"][0]["type"] == "image"

    KEY = "k" * 32
    hooks = {"web_ticket_view": bot.web_ticket_view, "web_ticket_reply": bot.web_ticket_reply, "web_can_write": bot.web_can_write}
    app = api.build_app(MagicMock(), 1, KEY, [], hooks, {})
    async with TestClient(TestServer(app)) as c:
        r1 = await c.get(f"/public/ticket?b={b}&t={tok}"); d = await r1.json()
        assert r1.status == 200 and d["open"] and d["can_write"] and d["status"] == "investigating"
        assert d["messages"][0]["kind"] == "system" and d["messages"][0]["event"] == "welcome" and d["messages"][2]["text"] == "Which pet was it?"
        fid = d["messages"][2]["files"][0]["id"]
        assert (await c.get(f"/public/ticket/file?b={b}&t={tok}&f={fid}")).status == 200
        assert (await c.get(f"/public/ticket/file?b={b}&t=wrong&f={fid}")).status == 404
        assert (await c.get(f"/public/ticket?b={b}&t=wrong")).status == 404
        other = store.save_file(b, "secret.png", PNG, always=True)          # a bug file that isn't in the conversation
        assert (await c.get(f"/public/ticket/file?b={b}&t={tok}&f={other}")).status == 404
        fd = aiohttp.FormData(); fd.add_field("b", str(b)); fd.add_field("t", tok); fd.add_field("text", "The dragon pet")
        fd.add_field("files", PNG, filename="pet.png", content_type="image/png")
        r2 = await c.post("/public/ticket", data=fd); assert r2.status == 200, await r2.text()
        assert "answered on the website about bug" in sent[-1][0]
    v = await bot.ticket_messages(b); assert [m["kind"] for m in v["messages"]] == ["system", "player", "staff", "player"] and v["messages"][3]["files"]

    # close: saved with the bug, back to the moderators; the player can't answer any more
    res = await bot.ticket_close(b, 6, "Only dragon pets")
    r = store.get_bug(b); assert r["web_ticket"] == 0 and r["status"] == "new" and "Website ticket closed by Freya" in r["ticket_log"] and "The dragon pet" in r["ticket_log"]
    assert res["messages"] == 3 and res["files"] == 2 and "welcome" not in r["ticket_log"]
    await bot.web_ticket_reply(b, tok, "One more thing", [])          # still open (back to the moderators): may write
    store.set_bug(b, status="fixed")
    try:
        await bot.web_ticket_reply(b, tok, "more", []); assert False
    except ValueError as exc: assert "closed" in str(exc)

    # old website report without a follow link: clear message
    store.set_bug(b, web_token=None, status="new")
    try:
        await bot.ticket_from_dashboard(b, 6); assert False
    except ValueError as exc: assert "before private follow links" in str(exc)
    print("web ticket ok")
asyncio.run(main())
