import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys
sys.path.insert(0, (ROOT + ''))
import store, time
ids = []
for st in ("new", "rejected", "admin_rejected", "fixed"):
    c = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,status) VALUES (1,'x',?,?)", (int(time.time()), st)); ids.append(c.lastrowid)
store.db.commit()
rows, total, counts = store.query_bugs("closed")
assert total == 2 and {r["status"] for r in rows} == {"rejected", "admin_rejected"}, (total, [r["status"] for r in rows])
rows, total, _ = store.query_bugs("rejected"); assert total == 1
print("closed filter ok")
