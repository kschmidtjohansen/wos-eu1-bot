import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""The bot's side of the down alert: a heartbeat only while connected, and its own webhook in the alerts channel
(re-made if deleted, moved with the channel, a clear message without the permission). Plus who keeps the topic."""
import sys, asyncio, types
sys.path.insert(0, ROOT)
from unittest.mock import MagicMock, AsyncMock, PropertyMock, patch
import discord, store, bot

B = bot.bot
ME = types.SimpleNamespace(id=999)

def http_err(cls, status):
    r = MagicMock(); r.status = status; r.reason = "x"
    return cls(r, "nope")

class Chan:
    def __init__(self, cid, name, allowed=True):
        self.id, self.name, self.allowed, self.hooks = cid, name, allowed, []
    async def webhooks(self):
        if not self.allowed: raise http_err(discord.Forbidden, 403)
        return list(self.hooks)
    async def create_webhook(self, name, reason=None):
        if not self.allowed: raise http_err(discord.Forbidden, 403)
        N[0] += 1; n = N[0]
        wh = types.SimpleNamespace(id=n, name=name, user=ME, url=f"https://discord.com/api/webhooks/{n}/tok", channel=self)
        async def delete(reason=None): ALL.pop(wh.id, None); self.hooks.remove(wh)
        wh.delete = delete
        self.hooks.append(wh); ALL[n] = wh; return wh
ALL, N = {}, [0]
async def fetch_webhook(i):
    if i not in ALL: raise http_err(discord.NotFound, 404)
    return ALL[i]

alerts, admin = Chan(1, "staff-alerts"), Chan(2, "admins")
where = {"alerts_channel_id": alerts, "admin_channel_id": admin}
bot.chan = lambda k: where.get(k)
B.fetch_webhook = fetch_webhook

async def main():
    with patch.object(type(B), "user", new_callable=PropertyMock, return_value=ME):
        await bot.ensure_watch_webhook()
        url = store.get_raw("watch_webhook")
        assert url.startswith("https://discord.com/api/webhooks/") and store.get_raw("watch_channel") == "1", url
        await bot.ensure_watch_webhook()                                   # nothing to do: same one kept
        assert len(alerts.hooks) == 1 and store.get_raw("watch_webhook") == url
        ALL.clear(); alerts.hooks.clear()                                  # someone deleted it in Discord
        await bot.ensure_watch_webhook()
        assert len(alerts.hooks) == 1 and store.get_raw("watch_webhook") != url
        where["alerts_channel_id"] = None                                  # alerts channel removed: admin channel
        await bot.ensure_watch_webhook()
        assert store.get_raw("watch_channel") == "2" and len(admin.hooks) == 1 and alerts.hooks == [], (alerts.hooks, admin.hooks)
        admin.allowed = False; store.put_raw("watch_channel", "")         # no permission there
        try:
            await bot.ensure_watch_webhook(); raise AssertionError("should fail")
        except RuntimeError as e:
            assert "Manage Webhooks" in str(e) and "#admins" in str(e), e
        assert store.get_raw("watch_webhook") == ""
        where["admin_channel_id"] = None
        try:
            await bot.ensure_watch_webhook(); raise AssertionError("should fail")
        except RuntimeError as e:
            assert "nowhere" in str(e), e

    # heartbeat only while connected
    store.put_raw("alive_ts", "")
    B.is_ready = lambda: True; B.is_closed = lambda: False
    B.ws = types.SimpleNamespace(open=False)
    bot._alive_runs[0] = 1                    # skip the 10-minute part
    await bot.alive_loop.coro()
    assert store.get_raw("alive_ts") == "", "no heartbeat while disconnected"
    B.ws = types.SimpleNamespace(open=True)
    await bot.alive_loop.coro()
    assert (store.get_raw("alive_ts") or "").isdigit()

    # who keeps "The bot goes down or comes back"
    SUB = lambda n: {"endpoint": f"https://fcm.googleapis.com/fcm/send/w{n}", "keys": {"p256dh": "p" * 40, "auth": "a" * 16}}
    assert store.staff_push_save(SUB(1), ["new_bug", "bot_down"], "1", "Mod", "mod") == ["new_bug"]   # mods can't pick it
    store.staff_push_save(SUB(2), ["new_bug", "bot_down"], "2", "Was admin", "admin")
    store.staff_push_save(SUB(3), ["bot_down"], "3", "Gone", "admin")
    store.staff_push_save(SUB(4), ["bot_down"], "4", "Admin", "admin")
    status = {"2": "mod", "3": None, "4": "admin"}
    with patch.object(bot, "staff_push_allowed", lambda r, t: bool(status[r["uid"]]) and (t != "bot_down" or status[r["uid"]] == "admin")):
        bot.prune_down_alert_devices()
    rows = {r["uid"]: r["topics"] for r in store.db.execute("SELECT uid, topics FROM staff_push")}
    assert rows == {"1": "new_bug", "2": "new_bug", "4": "bot_down"}, rows
    print("down alert bot side ok")

asyncio.run(main())
