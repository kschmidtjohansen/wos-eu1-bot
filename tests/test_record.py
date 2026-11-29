import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, time
sys.path.insert(0, (ROOT + ''))
import store
def add(status, dup=None, who=5):
    store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,status,duplicate_of) VALUES (?,?,?,?,?)", (who, "x", int(time.time()), status, dup)); store.db.commit()
assert store.reporter_record(5)["total"] == 0 and store.reporter_record(5)["label"] is None
for s in ("passed", "fixed", "fixed", "being_investigated"): add(s)
add("rejected", dup=1); add("new")
r = store.reporter_record(5)
assert (r["total"], r["accepted"], r["fixed"], r["duplicates"], r["rejected"], r["waiting"], r["accepted_pct"]) == (6, 4, 2, 1, 0, 1, 80), r
assert r["label"] == "reliable"
for _ in range(6): add("rejected", who=6)
add("passed", who=6)
assert store.reporter_record(6)["label"] == "often_rejected"
print("record ok")
