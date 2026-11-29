import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import bot, store, api
from aiohttp.test_utils import TestClient, TestServer
bot.chan = lambda k: None
g = MagicMock(); cl = MagicMock(); cl.get_guild = lambda i: g
H = {"Authorization": "Bearer " + "k"*32}
async def main():
    app = api.build_app(cl, 1, "k"*32, [], {"add_gift_code": bot.add_gift_code, "end_gift_code": bot.end_gift_code, "remove_gift_code": bot.remove_gift_code}, {})
    async with TestClient(TestServer(app)) as c:
        r = await c.get("/public/giftcodes"); assert r.status == 404
        j = await (await c.post("/api/giftcodes", headers=H, json={"code": "XYZ999", "reward": "gems", "hours": 48})).json()
        assert j["item"]["state"] == "new" and "no gift-codes channel" in j["warning"], j
        r = await c.post("/api/giftcodes", headers=H, json={"code": "XYZ999", "hours": 48}); assert r.status == 400
        r = await c.post("/api/giftcodes", headers=H, json={"code": "PERM", "hours": None}); assert r.status == 200
        j = await (await c.get("/api/giftcodes", headers=H)).json(); assert len(j["items"]) == 2 and j["durations"][-1]["label"] == "Permanent"
        store.set_cfg("giftcodes_enabled", True)
        j = await (await c.get("/public/giftcodes")).json(); assert [x["code"] for x in j["items"]] == ["PERM", "XYZ999"] or len(j["items"]) == 2, j
        cid = j["items"][0]["id"]
        j = await (await c.put(f"/api/giftcodes/{cid}", headers=H, json={"action": "end"})).json(); assert j["item"]["state"] == "expired"
        j = await (await c.get("/public/giftcodes")).json(); assert len(j["items"]) == 1
        r = await c.delete(f"/api/giftcodes/{cid}", headers=H); assert r.status == 200
        j = await (await c.get("/public/config")).json(); assert j["giftcodes"] is True
    print("codes api ok")
asyncio.run(main())
