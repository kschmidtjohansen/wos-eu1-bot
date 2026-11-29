import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, json
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
import aiohttp
from aiohttp.test_utils import TestClient, TestServer
import bot, store, api

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
async def main():
    sent = []
    msg = MagicMock(id=77); msg.add_reaction = AsyncMock(); msg.edit = AsyncMock(); msg.clear_reaction = AsyncMock()
    ch = MagicMock(id=9); ch.send = AsyncMock(side_effect=lambda *a, **k: (sent.append((a[0] if a else k.get("content"), k)), msg)[1])
    ch.get_partial_message = lambda i: msg
    bot.chan = lambda k: ch if k in ("mod_channel_id", "suggestions_channel_id") else None
    g = MagicMock(); mod = MagicMock(id=6, display_name="Freya"); g.get_member = lambda i: mod if i == 6 else None
    bot.bot.get_guild = lambda i: g
    store.set_cfg("mod_channel_id", 5)
    KEY = "k" * 32
    hooks = {k: getattr(bot, k) for k in ("submit_web_idea", "idea_chat_view", "idea_can_write", "idea_reply", "idea_staff_send")}
    app = api.build_app(MagicMock(), 1, KEY, [], hooks, {})
    async with TestClient(TestServer(app)) as c:
        cfg = await (await c.get("/public/config")).json(); assert cfg["send_ideas"] is True
        r = await c.post("/public/idea", json={"text": "short", "chief_name": "Ombrya"}); assert r.status == 400
        r = await c.post("/public/idea", json={"text": "Bear Trap warning in alliance chat 10 minutes before", "chief_name": "Ombrya", "uid": "48213377", "t": 9000})
        d = await r.json(); assert r.status == 200 and d["id"] and len(d["token"]) > 20, d
        sid, tok = d["id"], d["token"]
        s = store.get_suggestion(sid)
        assert s["source"] == "web" and s["author_id"] == 0 and s["author_name"] == "Ombrya" and s["player_uid"] == "48213377" and s["msg_id"] == 77
        emb = ch.send.call_args_list[0].kwargs["embed"]; assert "Ombrya" in emb.fields[0].value and "website" in emb.fields[0].value
        # player's page: welcome message, can write
        p = await (await c.get(f"/public/idea-chat?i={sid}&t={tok}")).json()
        assert p["status"] == "new" and p["can_write"] and p["messages"][0]["event"] == "welcome"
        assert (await c.get(f"/public/idea-chat?i={sid}&t=nope")).status == 404
        assert (await c.get(f"/public/ticket?b={sid}&t={tok}")).status == 404          # an idea token is not a bug token
        # staff ask from the dashboard, with a picture
        r = await c.post(f"/api/suggestions/{sid}/chat", json={"text": "All members or only R4/R5?"}, headers={"Authorization": "Bearer " + KEY})
        assert r.status == 200, await r.text()
        fd = aiohttp.FormData(); fd.add_field("text", "Like this?"); fd.add_field("files", PNG, filename="mock.png", content_type="image/png")
        r = await c.post(f"/api/suggestions/{sid}/chat", data=fd, headers={"Authorization": "Bearer " + KEY}); assert r.status == 200, await r.text()
        p = await (await c.get(f"/public/idea-chat?i={sid}&t={tok}")).json()
        img = p["messages"][-1]["files"][0]["id"]
        assert (await c.get(f"/public/idea-chat/file?i={sid}&t={tok}&f={img}")).status == 200
        assert (await c.get(f"/api/suggestions/{sid}/files/{img}", headers={"Authorization": "Bearer " + KEY})).status == 200
        assert (await c.get(f"/api/bugs/{sid}/files/{img}", headers={"Authorization": "Bearer " + KEY})).status == 404
        # player answers → mod channel note + unread badge for staff
        fd = aiohttp.FormData(); fd.add_field("i", str(sid)); fd.add_field("t", tok); fd.add_field("text", "All members please")
        r = await c.post("/public/idea-chat", data=fd); assert r.status == 200, await r.text()
        assert "wrote on the website about suggestion" in sent[-1][0]
        lst = await (await c.get("/api/suggestions", headers={"Authorization": "Bearer " + KEY})).json()
        it = [x for x in lst["items"] if x["id"] == sid][0]; assert it["web_chat"] and it["unread"] == 1 and it["source"] == "web"
        st = await (await c.get(f"/api/suggestions/{sid}/chat", headers={"Authorization": "Bearer " + KEY})).json()
        assert [m["kind"] for m in st["messages"]] == ["system", "staff", "staff", "player"]
        lst = await (await c.get("/api/suggestions", headers={"Authorization": "Bearer " + KEY})).json()
        assert [x for x in lst["items"] if x["id"] == sid][0]["unread"] == 0
        # accept → player told; "what we changed" → player told; then closed for writing
        await bot.decide_suggestion(store.get_suggestion(sid), "accepted", 6, "Freya")
        await bot.post_suggestion_changes(sid, "Bear Trap warning added in 1.34", 6, "Freya")
        p = await (await c.get(f"/public/idea-chat?i={sid}&t={tok}")).json()
        evs = [m["event"] for m in p["messages"] if m["kind"] == "system"]
        assert evs == ["welcome", "status:accepted", "status:added"] and p["status"] == "added" and not p["can_write"], (evs, p["status"])
        assert p["messages"][-1]["text"] == "Bear Trap warning added in 1.34"
        assert not [x for x in sent if x[0] and "<@0>" in str(x[0])]
        fd = aiohttp.FormData(); fd.add_field("i", str(sid)); fd.add_field("t", tok); fd.add_field("text", "thanks")
        assert (await c.post("/public/idea-chat", data=fd)).status == 400
        # rejected idea shows the reason
        r = await c.post("/public/idea", json={"text": "Please give everyone free gems every day forever", "t": 9000}); d2 = await r.json()
        await bot.decide_suggestion(store.get_suggestion(d2["id"]), "rejected", 6, "Freya", "Not possible")
        p2 = await (await c.get(f"/public/idea-chat?i={d2['id']}&t={d2['token']}")).json()
        assert p2["messages"][-1]["event"] == "status:rejected" and p2["messages"][-1]["text"] == "Not possible" and not p2["can_write"]
        # a Discord suggestion has no website chat
        member = MagicMock(id=55, display_name="Mira")
        ds = await bot.submit_suggestion(member, "A Discord idea for testing the dashboard")
        assert (await c.get(f"/api/suggestions/{ds['id']}/chat", headers={"Authorization": "Bearer " + KEY})).status == 404
        # switched off
        store.set_cfg("web_ideas_enabled", False)
        assert (await c.post("/public/idea", json={"text": "Another idea that is long enough", "t": 9000})).status == 503
        assert (await (await c.get("/public/config")).json())["send_ideas"] is False
    # deleting the idea removes its conversation and files
    key = store.idea_key(sid); assert store.web_msgs(key)
    store.delete_suggestions([sid]); assert store.web_msgs(key) == [] and store.bug_files(key) == []
    print("web idea ok")
asyncio.run(main())
