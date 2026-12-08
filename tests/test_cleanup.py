import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""Daily clean-up: rejected bugs are compacted after 7 days and leave the lists (a number still finds them), files of
closed bugs and old records go after 30 days, backups after 14 days (3 always kept) – on the server and in the channel."""
import sys, asyncio, os, time, types
sys.path.insert(0, ROOT)
from datetime import timedelta
from unittest.mock import MagicMock, AsyncMock
import discord, store, bot as B

DAY, now = 86400, int(time.time())
def bug(status, age_days, text="Crash in the shop " * 60, **kw):
    cur = store.db.execute("INSERT INTO bug_reports (reporter_id, reporter_name, text, extra, status, created_at, summary, contact, ip_hash) "
                           "VALUES (5, 'Mira', ?, '{\"a\":1}', ?, ?, 'Shop crash', 'mira@example', 'h1')", (text, status, now - age_days * DAY))
    store.db.commit(); i = cur.lastrowid
    store.record_action("bug", i, status, 1, "Sofie")
    store.db.execute("UPDATE actions SET ts=? WHERE kind='bug' AND item_id=?", (now - age_days * DAY, i)); store.db.commit()
    return i

old_rej, new_rej, old_adm, old_fixed, open_bug = bug("rejected", 9), bug("rejected", 2), bug("admin_rejected", 20), bug("fixed", 40), bug("new", 40)
store.save_file(old_rej, "shot.png", b"\x89PNG" + b"0" * 50, always=True)
store.save_file(new_rej, "shot.png", b"\x89PNG" + b"0" * 50, always=True)
store.save_file(old_fixed, "old.png", b"\x89PNG" + b"0" * 50, always=True)
store.db.execute("UPDATE bug_files SET ts=? WHERE bug_id=?", (now - 40 * DAY, old_fixed)); store.db.commit()
store.web_msg_add(old_rej, "staff", "Sofie", "Can you send a video?")
store.web_msg_add(old_fixed, "staff", "Sofie", "Thanks!")
store.db.execute("UPDATE web_msgs SET ts=? WHERE bug_id=?", (now - 40 * DAY, old_fixed)); store.db.commit()
store.log_event("test", "old line", None, "x"); store.log_event("test", "new line", None, "x")
store.db.execute("UPDATE logs SET ts=? WHERE text='old line'", (now - 31 * DAY,)); store.db.commit()
r1, _ = store.add_msg_report(1, "A", "spam", 7, "T", 3, "chat", 111, "buy gold", [], [])
r2, _ = store.add_msg_report(1, "A", "spam", 7, "T", 3, "chat", 112, "buy gold", [], [])
store.db.execute("UPDATE msg_reports SET status='dismissed', handled_ts=? WHERE id=?", (now - 40 * DAY, r1["id"]))
store.db.execute("UPDATE msg_reports SET ts=? WHERE id=?", (now - 40 * DAY, r2["id"])); store.db.commit()   # still open: stays

# backups: 20 daily files; and a backup channel with old and new posts
for d in range(20):
    p = store.BACKUP_DIR / time.strftime("bugs-%Y%m%d-%H%M%S.db", time.localtime(now - d * DAY - 60))
    p.write_bytes(b"x"); os.utime(p, (now - d * DAY - 60,) * 2)
ME = types.SimpleNamespace(id=999, name="WOS EU1", display_name="WOS EU1")
def post(age_days, name, mine=True):
    m = MagicMock(); m.author = ME if mine else types.SimpleNamespace(id=5)
    m.attachments = [types.SimpleNamespace(filename=name)]; m.delete = AsyncMock(); m.age = age_days; return m
posts = [post(20, "bugs-20250101-000000.db.gz"), post(30, "bugs-20240101-000000.db.gz"), post(20, "notes.txt"), post(25, "bugs-20240301-000000.db.gz", mine=False)]
class Chan:
    def history(self, limit, before):
        assert before < discord.utils.utcnow() - timedelta(days=13)
        async def gen():
            for p in posts: yield p
        return gen()
B.chan = lambda k: Chan() if k == "backup_channel_id" else None

async def main():
    from unittest.mock import patch, PropertyMock
    with patch.object(type(B.bot), "user", new_callable=PropertyMock, return_value=ME):
        await B.daily_cleanup()
    # rejected: compacted after 7 days (admins' rejections too), the 2-day-old one untouched
    a = store.get_bug(old_rej)
    assert a["archived"] and a["extra"] is None and a["contact"] is None and len(a["text"]) == 500, dict(a)
    assert a["summary"] == "Shop crash" and a["ip_hash"] == "h1" and a["reporter_id"] == 5 and a["status"] == "rejected"
    assert store.bug_files(old_rej) == [] and not (store.ATTACH_DIR / str(old_rej)).exists()
    assert store.db.execute("SELECT COUNT(*) FROM web_msgs WHERE bug_id=?", (old_rej,)).fetchone()[0] == 0
    assert store.get_bug(old_adm)["archived"] and not store.get_bug(new_rej)["archived"] and len(store.bug_files(new_rej)) == 1
    assert not store.get_bug(old_fixed)["archived"] and not store.get_bug(open_bug)["archived"]
    # lists: gone, counts too; the number finds it
    rows, total, counts = store.query_bugs()
    ids = [r["id"] for r in rows]
    assert old_rej not in ids and old_adm not in ids and new_rej in ids and counts.get("rejected") == 1 and "admin_rejected" not in counts, (ids, counts)
    assert [r["id"] for r in store.query_bugs(status="closed")[0]] == [new_rej]
    assert [r["id"] for r in store.query_bugs(q=f"#{old_rej}")[0]] == [old_rej]
    # a month old: files of closed bugs, log, website chats of closed bugs, handled reports – open things stay
    assert store.bug_files(old_fixed) == []
    texts = [r["text"] for r in store.db.execute("SELECT text FROM logs")]
    assert "old line" not in texts and "new line" in texts
    assert store.db.execute("SELECT COUNT(*) FROM web_msgs WHERE bug_id=?", (old_fixed,)).fetchone()[0] == 0
    assert store.get_msg_report(r1["id"]) is None and store.get_msg_report(r2["id"]) is not None
    assert any("Daily clean-up:" in t and "compacted" in t for t in texts), texts
    # backup posts: the bot's own backups older than 14 days
    assert posts[0].delete.await_count == 1 and posts[1].delete.await_count == 1
    assert posts[2].delete.await_count == 0 and posts[3].delete.await_count == 0
    # backup files: 14 days by age, the 3 newest always
    store.prune_backups(14)
    left = sorted(p.name for p in store.BACKUP_DIR.iterdir() if store.BACKUP_RE.match(p.name))
    assert len(left) == 14, left
    for p in store.BACKUP_DIR.iterdir():
        if store.BACKUP_RE.match(p.name): os.utime(p, (now - 60 * DAY,) * 2)       # the bot was off for two months
    store.prune_backups(14)
    assert len([p for p in store.BACKUP_DIR.iterdir() if store.BACKUP_RE.match(p.name)]) == 3
    print("clean-up ok")

asyncio.run(main())
