import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""Scheduled gift codes: saved secretly (not on the website, not in the code list, not auto-redeemed), posted by the
bot at the set time exactly like a code added by hand (its "ends after" counts from then), late if the bot was offline,
never twice, and a code that can't be posted is kept as "Not posted" with the reason and the admins are told.
Staff can cancel one or post it early; times in the past or more than 60 days ahead are refused."""
import sys, asyncio, types, time
sys.path.insert(0, ROOT)
from unittest.mock import MagicMock
import bot, store, api
from aiohttp.test_utils import TestClient, TestServer

sent, alerts = [], []
class Ch:
    def __init__(self, box): self.box = box
    async def send(self, content=None, embed=None, allowed_mentions=None, view=None):
        self.box.append(content); return types.SimpleNamespace(id=700 + len(sent) + len(alerts))
    def get_partial_message(self, mid):
        from unittest.mock import AsyncMock
        m = MagicMock(); m.edit = AsyncMock(); m.delete = AsyncMock(); return m
gch, ach = Ch(sent), Ch(alerts)
bot.chan = lambda k: gch if k == "giftcodes_channel_id" else ach if k == "alerts_channel_id" else None
bot.start_redeem = lambda: None
H = {"Authorization": "Bearer " + "k" * 32}
g = MagicMock(); cl = MagicMock(); cl.get_guild = lambda i: g


async def main():
    store.set_cfg("giftcodes_enabled", True); store.set_cfg("giftcodes_ping", "none")
    hooks = {"add_gift_code": bot.add_gift_code, "end_gift_code": bot.end_gift_code, "remove_gift_code": bot.remove_gift_code,
             "publish_scheduled_now": bot.publish_scheduled_now}
    app = api.build_app(cl, 1, "k" * 32, [], hooks, {})
    now = int(time.time())
    async with TestClient(TestServer(app)) as c:
        # schedule one for tomorrow 18:00-ish
        at = now + 86400
        j = await (await c.post("/api/giftcodes", headers=H, json={"code": "XMAS2026", "reward": "1000 gems", "hours": 72, "publish_at": at})).json()
        sid = j["scheduled"]["id"]
        assert j["scheduled"]["state"] == "waiting" and j["scheduled"]["publish_at"] == at and j["scheduled"]["hours"] == 72, j
        # kept secret: not a gift code, not on the website, nothing posted
        j = await (await c.get("/api/giftcodes", headers=H)).json()
        assert j["items"] == [] and [x["code"] for x in j["scheduled"]] == ["XMAS2026"], j
        assert (await (await c.get("/public/giftcodes")).json())["items"] == []
        assert sent == []
        # refused: same code twice, in the past, too far ahead, a code that is already active
        for body, why in (({"code": "xmas2026", "publish_at": at + 60}, "already scheduled"),
                          ({"code": "PAST1", "publish_at": now - 10}, "at least a minute"),
                          ({"code": "FAR1", "publish_at": now + 61 * 86400}, "60 days")):
            r = await c.post("/api/giftcodes", headers=H, json=body)
            assert r.status == 400 and why in (await r.json())["error"], (body, await r.text())
        await c.post("/api/giftcodes", headers=H, json={"code": "LIVE1", "hours": 24})
        r = await c.post("/api/giftcodes", headers=H, json={"code": "LIVE1", "publish_at": at})
        assert r.status == 400 and "already active" in (await r.json())["error"]
        sent.clear()

        # not yet due: nothing happens
        assert await bot.publish_scheduled_codes(now + 3600) == 0 and sent == []
        # due (here: the bot was offline and comes back 10 minutes late): posted like a normal code, ends 72 h after posting
        store.set_scheduled_code(sid, publish_at=now - 600)
        assert await bot.publish_scheduled_codes() == 1
        assert store.get_scheduled_code(sid) is None
        row = [r for r in store.gift_codes() if r["code"] == "XMAS2026"][0]
        assert row["created_by"].endswith("(scheduled)") and abs(row["expires_at"] - row["created_at"] - 72 * 3600) < 2, dict(row)
        assert len(sent) == 1 and "XMAS2026" in sent[0], sent
        assert any("XMAS2026 published (10 min late" in r["text"] for r in store.db.execute("SELECT text FROM logs").fetchall())
        # never twice
        assert await bot.publish_scheduled_codes() == 0 and len(sent) == 1

        # a code that became active meanwhile: kept as "Not posted" with the reason; the admins are told
        j = await (await c.post("/api/giftcodes", headers=H, json={"code": "DUPE7", "publish_at": now + 3600})).json()
        did = j["scheduled"]["id"]
        await c.post("/api/giftcodes", headers=H, json={"code": "DUPE7", "hours": 24})
        store.set_scheduled_code(did, publish_at=now - 5)
        assert await bot.publish_scheduled_codes() == 0
        r = store.get_scheduled_code(did)
        assert r["state"] == "failed" and "already active" in r["note"], dict(r)
        assert alerts and "DUPE7" in alerts[-1] and "not published" in alerts[-1], alerts
        j = await (await c.get("/api/giftcodes", headers=H)).json()
        assert [x["state"] for x in j["scheduled"] if x["code"] == "DUPE7"] == ["failed"], j
        r = await c.delete(f"/api/giftcodes/scheduled/{did}", headers=H); assert r.status == 200
        assert store.get_scheduled_code(did) is None

        # left half-way by a crash: finished once, never twice
        j = await (await c.post("/api/giftcodes", headers=H, json={"code": "CRASH1", "publish_at": now + 3600})).json()
        store.set_scheduled_code(j["scheduled"]["id"], state="publishing", publish_at=now - 5)
        assert await bot.publish_scheduled_codes() == 1 and any(r["code"] == "CRASH1" for r in store.active_gift_codes())
        j = await (await c.post("/api/giftcodes", headers=H, json={"code": "CRASH2", "publish_at": now + 3600})).json()
        await c.post("/api/giftcodes", headers=H, json={"code": "CRASH2", "hours": 24})     # it did get posted before the crash
        store.set_scheduled_code(j["scheduled"]["id"], state="publishing")
        n = len(sent)
        assert await bot.publish_scheduled_codes() == 0 and store.get_scheduled_code(j["scheduled"]["id"]) is None and len(sent) == n

        # post early, cancel
        j = await (await c.post("/api/giftcodes", headers=H, json={"code": "EARLY1", "hours": 48, "publish_at": now + 7200})).json()
        r = await c.post(f"/api/giftcodes/scheduled/{j['scheduled']['id']}/now", headers=H); assert r.status == 200, await r.text()
        assert any(r["code"] == "EARLY1" for r in store.active_gift_codes())
        r = await c.post(f"/api/giftcodes/scheduled/{j['scheduled']['id']}/now", headers=H); assert r.status == 404
        j = await (await c.post("/api/giftcodes", headers=H, json={"code": "GONE1", "publish_at": now + 7200})).json()
        r = await c.delete(f"/api/giftcodes/scheduled/{j['scheduled']['id']}", headers=H); assert r.status == 200
        assert await bot.publish_scheduled_codes(now + 9999) == 0 and not any(r["code"] == "GONE1" for r in store.gift_codes())

        # the daily clean-up removes old "Not posted" ones
        j = await (await c.post("/api/giftcodes", headers=H, json={"code": "OLDFAIL", "publish_at": now + 3600})).json()
        store.set_scheduled_code(j["scheduled"]["id"], state="failed", publish_at=now - 40 * 86400)
        assert store.cleanup_old_data(30)["gift_schedule"] == 1
    print("gift schedule ok")


asyncio.run(main())
