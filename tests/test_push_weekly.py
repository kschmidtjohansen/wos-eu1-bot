import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store, api
from aiohttp.test_utils import TestClient, TestServer
sent = []
class Ch:
    id = 5; name = "announcements"
    async def send(self, content=None, embed=None, **k): sent.append((content, embed)); return types.SimpleNamespace(id=1)
bot.chan = lambda k: Ch() if k in ("weekly_channel_id", "invites_channel_id") else None
async def main():
    # ---------- weekly
    now = int(time.time())
    b = store.db.execute("INSERT INTO bug_reports (reporter_id, text, created_at, summary, status, public) VALUES (1,'x',?, 'Furnace stuck at 99%', 'fixed', 1)", (now,)).lastrowid
    store.record_action("bug", b, "fixed", 1, "Kasper"); store.add_gift_code("WEEKCODE", "300 gems", 72, "K")
    store.db.execute("INSERT INTO suggestions (author_id, text, created_at, status, changes, changed_at) VALUES (1,'idea',1,'accepted','Bear Trap now warns 10 minutes early.',?)", (now,)); store.db.commit()
    d = store.weekly_data(); assert d["fixed_total"] == 1 and d["codes"][0]["code"] == "WEEKCODE" and d["ideas"]
    e = bot.weekly_embed(d); names = [f.name for f in e.fields]
    assert "This week in" in e.title and "🩹 Fixes" in names and "🎁 New gift codes" in names and "💡 Your ideas we added" in names
    assert "Furnace stuck" in e.fields[0].value and "`WEEKCODE`" in e.fields[1].value
    from datetime import datetime
    tz = store.tz(); store.set_cfg("weekly_enabled", True); store.set_cfg("weekly_channel_id", 5); store.set_cfg("digest_enabled", False)
    sun = datetime(2026, 11, 15, 18, 5, tzinfo=tz)
    assert await bot.run_schedules(sun) == ["weekly"] and await bot.run_schedules(sun) == [] and len(sent) == 1
    # ---------- push
    assert store.push_endpoint_ok("https://fcm.googleapis.com/fcm/send/abc") and store.push_endpoint_ok("https://web.push.apple.com/QK")
    assert not store.push_endpoint_ok("https://evil.example/x") and not store.push_endpoint_ok("http://fcm.googleapis.com/x")
    assert not store.push_endpoint_ok("https://fcm.googleapis.com.evil.com/x")
    sub = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": {"p256dh": "B" * 87, "auth": "a" * 22}}
    store.push_subscribe(sub, ["codes"], "pl")
    store.push_subscribe({"endpoint": "https://updates.push.services.mozilla.com/wpush/v2/x", "keys": {"p256dh": "B" * 87, "auth": "a" * 22}}, ["codes", "news"], "en")
    assert store.push_count() == {"total": 2, "codes": 2, "news": 1}
    pem, pub = bot.vapid_keys(); assert pem.startswith("-----BEGIN PRIVATE KEY") and len(pub) == 87 and bot.vapid_keys()[1] == pub
    calls = []
    class Gone(bot.WebPushException):
        pass
    def fake(info, data, **kw):
        calls.append((info["endpoint"], data))
        if "mozilla" in info["endpoint"]:
            ex = bot.WebPushException("gone"); ex.response = types.SimpleNamespace(status_code=410); raise ex
    bot.webpush = fake
    r = await bot.push_send("codes", "🎁 New gift code!", "WEEKCODE – 300 gems", "codes.html")
    assert r == {"sent": 1, "gone": 1, "failed": 0} and store.push_count()["total"] == 1 and '"url": "codes.html"' in calls[0][1]
    r = await bot.push_send("news", "x", "y"); assert r["sent"] == 0
    # new codes trigger a push
    calls.clear(); keep = bot.chan; bot.chan = lambda k: None
    await bot.add_gift_codes([("PUSHME1", "", 24)], "K", announce=True); await asyncio.sleep(0.2); bot.chan = keep
    assert calls and "PUSHME1" in calls[-1][1]
    # API
    hooks = {"push_key": lambda: bot.vapid_keys()[1], "push_send": bot.push_send, "post_weekly": bot.post_weekly}
    g = MagicMock(); cl = MagicMock(); cl.get_guild = lambda i: g; H = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(api.build_app(cl, 1, "k" * 32, [], hooks, {}))) as c:
        j = await (await c.get("/public/push/key")).json(); assert j["enabled"] and j["key"] == pub
        r = await c.post("/public/push/subscribe", json={"subscription": {"endpoint": "https://evil.example/x", "keys": {"p256dh": "B" * 87, "auth": "a" * 22}}}); assert r.status == 400
        r = await c.post("/public/push/subscribe", json={"subscription": {"endpoint": "https://fcm.googleapis.com/fcm/send/zzz", "keys": {"p256dh": "B" * 87, "auth": "a" * 22}}, "topics": ["codes", "news"]}); assert r.status == 200
        j = await (await c.get("/api/push", headers=H)).json(); assert j["total"] == 2
        r = await c.post("/api/push/send", headers=H, json={"title": "Maintenance at 14:00", "body": "Back at 15:00"}); assert r.status == 200
        r = await c.post("/api/weekly", headers=H); assert r.status == 200 and len(sent) == 2
        r = await c.post("/public/push/unsubscribe", json={"endpoint": "https://fcm.googleapis.com/fcm/send/zzz"}); assert (await r.json())["ok"]
        for _ in range(25): rr = await c.post("/public/push/subscribe", json={})
        assert rr.status == 429
    # ---------- invites
    g = MagicMock(); g.features = []; g.id = bot.GUILD_ID
    inv = lambda code, uses, who, mx=0: types.SimpleNamespace(code=code, uses=uses, inviter=types.SimpleNamespace(id=who), max_uses=mx)
    state = [[inv("abc", 3, 100), inv("xyz", 1, 200), inv("one", 0, 300, 1)]]
    async def invites(): return state[0]
    g.invites = invites; g.get_member = lambda i: types.SimpleNamespace(display_name=f"M{i}")
    bot.bot.get_guild = lambda i: g
    assert await bot.cache_invites()
    def member(mid, days=400):
        m = MagicMock(); m.id = mid; m.display_name = f"New{mid}"; m.guild = g; m.mention = f"<@{mid}>"
        m.created_at = discord.utils.utcnow() - __import__("datetime").timedelta(days=days); return m
    state[0] = [inv("abc", 4, 100), inv("xyz", 1, 200), inv("one", 0, 300, 1)]
    await bot.track_join(member(1)); assert store.invite_counts(100)["regular"] == 1
    state[0] = [inv("abc", 4, 100), inv("xyz", 1, 200)]          # one-time link used up and gone
    await bot.track_join(member(2)); assert store.invite_counts(300)["regular"] == 1
    state[0] = [inv("abc", 5, 100), inv("xyz", 1, 200)]
    await bot.track_join(member(3, days=1)); c = store.invite_counts(100); assert c["total"] == 2 and c["fake"] == 1 and c["regular"] == 1
    await bot.track_leave(member(1)); assert store.invite_counts(100) == {"total": 2, "left": 1, "fake": 1, "bonus": 0, "regular": 0}
    assert store.invite_top()[0]["inviter_id"] == 300
    assert any("invited by <@100>" in (e.description or "") for _, e in sent if e)
    print("weekly + push + invites ok")
asyncio.run(main())
