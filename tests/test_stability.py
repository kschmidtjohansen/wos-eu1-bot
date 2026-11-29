import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
import discord, bot, store

async def main():
    calls = []
    async def bad(): calls.append("bad"); raise RuntimeError("boom")
    async def good(): calls.append("good"); return 5
    bot.log_event = MagicMock()
    assert await bot.run_step("job a", bad) is None and await bot.run_step("job b", good) == 5
    assert calls == ["bad", "good"]
    h = {j["name"]: j for j in bot.job_health()}
    assert h["job a"]["fails"] == 1 and "boom" in h["job a"]["error"] and h["job b"]["fails"] == 0 and h["job b"]["ok"]
    await bot.run_step("job a", bad); assert bot.log_event.call_count == 1          # logged once an hour, not every time
    await bot.run_step("job a", good); assert {j["name"]: j for j in bot.job_health()}["job a"]["fails"] == 0
    bot.run_step("sync", lambda: 1)                                              # plain functions work too
    assert await bot.run_step("sync", lambda: 7) == 7
    # one failing step doesn't stop the 10-minute loop
    ran = []
    for name in ("snapshot_members", "safe_refresh_board", "start_redeem", "ping_waiting_bugs", "check_info_tickets", "run_schedules"):
        f = (lambda n: (lambda: ran.append(n)))(name) if name in ("snapshot_members", "start_redeem") else AsyncMock(side_effect=(lambda n: (lambda: ran.append(n)))(name))
        setattr(bot, name, f)
    bot.snapshot_members = MagicMock(side_effect=RuntimeError("db"))
    await bot.schedule_loop.coro()
    assert "run_schedules" in ran and "safe_refresh_board" in ran
    # loops never stop for good
    for lp in (bot.reminder_loop, bot.schedule_loop, bot.gift_loop, bot.backup_loop, bot.log_loop):
        assert Exception in lp._valid_exception
    # spawned tasks are kept alive and their errors recorded
    t = bot.spawn(bad(), "spawned"); assert t in bot._bg_tasks; await t; await asyncio.sleep(0)
    assert t not in bot._bg_tasks and {j["name"]: j for j in bot.job_health()}["spawned"]["fails"] == 1
    # a crashing button / command gets a clear answer
    i = MagicMock(); i.response.is_done = MagicMock(return_value=False); i.response.send_message = AsyncMock()
    await discord.ui.View.on_error(MagicMock(), i, RuntimeError("x"), None)
    assert "Something went wrong" in i.response.send_message.call_args.args[0]
    i.response.is_done = MagicMock(return_value=True); i.followup.send = AsyncMock()
    await discord.ui.Modal.on_error(MagicMock(), i, discord.Forbidden(MagicMock(status=403), "no"))
    assert "permission" in i.followup.send.call_args.args[0]
    # caches are pruned
    now = time.time()
    bot._recent_posts[1] = [(now - 9999, 1, 1, "x")]; bot._recent_posts[2] = [(now, 1, 1, "x")]
    bot._honey_seen[3] = now - 9999; bot._honey_seen[4] = now
    bot.prune_caches()
    assert 1 not in bot._recent_posts and 2 in bot._recent_posts and 3 not in bot._honey_seen and 4 in bot._honey_seen
    # the database runs in WAL mode; backups are single files
    assert store.db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    import sqlite3
    dest = store.make_backup(); assert sqlite3.connect(dest).execute("PRAGMA journal_mode").fetchone()[0].lower() == "delete"
    print("stability ok")
asyncio.run(main())
