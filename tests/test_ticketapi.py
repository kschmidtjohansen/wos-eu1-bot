import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
import aiohttp
from aiohttp.test_utils import TestClient, TestServer
import api
async def main():
    hooks = {"ticket_messages": AsyncMock(return_value={"messages": [], "thread_url": "u", "archived": False}),
             "ticket_send": AsyncMock(return_value={"ok": True, "id": "1"}), "ticket_close": AsyncMock(return_value={"messages": 2, "files": 0})}
    g = MagicMock(); cl = MagicMock(); cl.get_guild = lambda i: g; KEY = "k" * 32; H = {"Authorization": "Bearer " + KEY}
    app = api.build_app(cl, 1, KEY, [], hooks, {})
    async with TestClient(TestServer(app)) as c:
        r = await c.get("/api/bugs/5/ticket", headers=H); assert r.status == 200 and hooks["ticket_messages"].await_args.args[0] == 5
        r = await c.post("/api/bugs/5/ticket/send", headers=H, json={"text": "hi"}); assert r.status == 200 and hooks["ticket_send"].await_args.args[2] == "hi"
        fd = aiohttp.FormData(); fd.add_field("text", "pic"); fd.add_field("files", b"\x89PNG", filename="a.png", content_type="image/png")
        r = await c.post("/api/bugs/5/ticket/send", headers=H, data=fd); assert r.status == 200
        a = hooks["ticket_send"].await_args.args; assert a[2] == "pic" and a[3] == [("a.png", b"\x89PNG")]
        r = await c.post("/api/bugs/5/ticket/close", headers=H, json={"note": "n"}); assert r.status == 200 and (await r.json())["messages"] == 2
        hooks["ticket_send"].side_effect = ValueError("Write a message first.")
        r = await c.post("/api/bugs/5/ticket/send", headers=H, json={"text": ""}); assert r.status == 400
    assert api is not None
    import re
    # moderators may use these
    src = __import__('tests_src').api_source(ROOT)
    assert 'r"/api/bugs/\\d+/ticket", r"/api/bugs/\\d+/files' in src and '("POST", r"/api/bugs/\\d+/ticket/send")' in src
    print("ticket api ok")
asyncio.run(main())
