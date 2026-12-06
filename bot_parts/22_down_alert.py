# ============================================================ down alerts
# deploy/watch.py runs beside the bot (its own systemd timer, once a minute). It can't ask the bot anything when the
# bot is down, so the bot leaves two things in the database for it:
#   alive_ts       – written every minute while the bot is connected to Discord (a crash, a hang or a lost
#                    connection all stop it)
#   watch_webhook  – a Discord webhook in the staff alerts channel (else the admin channel), which works without the bot
# Staff devices with the "bot_down" topic also get a phone notification from the watcher.

WATCH_NAME = "WOS EU1 down alerts"
_alive_runs = [0]


def bot_connected() -> bool:
    return bot.is_ready() and not bot.is_closed() and bool(getattr(bot.ws, "open", False))


async def ensure_watch_webhook():
    ch = chan("alerts_channel_id") or chan("admin_channel_id")
    if ch is None:
        store.put_raw("watch_webhook", "")
        raise RuntimeError("No staff alerts channel or admin channel is set, so down alerts have nowhere to go.")
    wid = store.get_raw("watch_webhook_id")
    if store.get_raw("watch_channel") == str(ch.id) and store.get_raw("watch_webhook") and wid:
        try:
            await bot.fetch_webhook(int(wid))        # still there (someone may have deleted it in Discord)
            return
        except discord.NotFound:
            pass
    try:
        wh = next((w for w in await ch.webhooks() if w.name == WATCH_NAME and w.user and w.user.id == bot.user.id), None)
        if wh is None:
            wh = await ch.create_webhook(name=WATCH_NAME, reason="Tells the staff when the bot is down")
    except discord.Forbidden:
        store.put_raw("watch_webhook", "")
        raise RuntimeError(f"Give the bot the “Manage Webhooks” permission in #{ch.name} – down alerts are off until then.") from None
    if wid and wid != str(wh.id):                    # moved to another channel: remove the old one
        try:
            await (await bot.fetch_webhook(int(wid))).delete(reason="Down alerts moved to another channel")
        except (discord.HTTPException, ValueError):
            pass
    store.put_raw("watch_webhook", wh.url)
    store.put_raw("watch_webhook_id", str(wh.id))
    store.put_raw("watch_channel", str(ch.id))


def prune_down_alert_devices():
    """The watcher can't check roles (the bot may be down), so the bot keeps the list right: people who are no longer
    admins lose the topic, people who are no longer staff lose the device."""
    for r in store.staff_push_targets("bot_down"):
        if staff_push_allowed(r, "bot_down"):
            continue
        if staff_push_allowed(r, "new_bug"):
            store.staff_push_set_topics(r["endpoint"], [t for t in r["topics"].split(",") if t and t != "bot_down"])
        else:
            store.staff_push_drop(r["endpoint"])


@tasks.loop(seconds=60)
async def alive_loop():
    if bot_connected():
        store.put_raw("alive_ts", str(int(time.time())))
    _alive_runs[0] += 1
    if _alive_runs[0] % 10 == 1:                     # at start, then every 10 minutes
        await run_step("down alerts", ensure_watch_webhook)
        await run_step("down alerts: who gets them", prune_down_alert_devices)


@alive_loop.before_loop
async def _alive_wait():
    await bot.wait_until_ready()

alive_loop.add_exception_type(Exception)
