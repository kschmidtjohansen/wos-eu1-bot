import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""Work that used to freeze the bot: backups run in a helper thread, the message log is cleared in small steps,
the language of each report is guessed once."""
import sys, time, threading, sqlite3
sys.path.insert(0, ROOT)
import store

now = int(time.time())
store.db.executemany("INSERT INTO bug_reports (reporter_id, text, created_at, status, summary) VALUES (1,?,?,'new',?)",
                     [("Le cheval coule dans la rivière quand je monte dessus" if i % 2 else "The horse sinks into the river when I ride it", now - i, "b%d" % i) for i in range(40)])
store.db.executemany("INSERT INTO msg_log (message_id, channel_id, author_id, content, ts) VALUES (?,?,?,?,?)",
                     [(i, 1, 1, "hi", now - (20 * 86400 if i < 1300 else 60)) for i in range(1500)])
store.db.commit()

# backup in a helper thread while the main thread keeps writing
res = {}
t = threading.Thread(target=lambda: res.setdefault("dest", store.make_backup(keep=3)))
t.start()
for i in range(50):
    store.db.execute("INSERT INTO logs (ts, kind, text) VALUES (?,?,?)", (now, "system", "during backup %d" % i)); store.db.commit()
t.join(30)
b = sqlite3.connect(res["dest"])
assert b.execute("SELECT COUNT(*) FROM bug_reports").fetchone()[0] == 40 and b.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
b.close()

# message log: cleared in steps
steps = []
while True:
    n = store.purge_msg_log(14, batch=500); steps.append(n)
    if n < 500: break
assert steps == [500, 500, 300, 0] or steps == [500, 500, 300], steps
assert store.db.execute("SELECT COUNT(*) FROM msg_log").fetchone()[0] == 200
plan = " ".join(r[3] for r in store.db.execute("EXPLAIN QUERY PLAN SELECT message_id FROM msg_log WHERE ts<? LIMIT 5", (now,)))
assert "msglog_ts" in plan, plan

# languages: worked out once (pure function, so the API can run it in a helper thread)
rows = store.language_rows()
a = time.perf_counter(); s1 = store.language_stats(rows); first = time.perf_counter() - a
a = time.perf_counter(); s2 = store.language_stats(rows); second = time.perf_counter() - a
assert s1 == s2 and s1["total"] == 40 and {l["code"] for l in s1["languages"]} >= {"en", "fr"}, s1
assert second < first, (first, second)
assert "await asyncio.to_thread(store.language_stats" in __import__("tests_src").api_source(ROOT)
assert __import__("tests_src").bot_source(ROOT).count("await asyncio.to_thread(store.make_backup, cfg(\"backup_keep_days\"))") == 2
print("off-thread work ok")
