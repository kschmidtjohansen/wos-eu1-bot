import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, time
sys.path.insert(0, (ROOT + ''))
import store
now = time.time()
joins = [now - 86400*d for d in (0, 0, 1, 3, 3, 3, 10, 50)]
assert store.backfill_members(joins, 100) is True
assert store.backfill_members(joins, 100) is False
g = store.member_growth(90)
assert g['estimated'] and g['items'][-1]['members'] == 100 and len(g['items']) == 90, (g['items'][-1], len(g['items']))
assert g['items'][-1]['joins'] == 2 and g['items'][-2]['members'] == 98
store.record_members(101, joined=1); store.record_members(100, left=1)
g = store.member_growth(30)
t = g['items'][-1]
assert (t['members'], t['joins'], t['leaves'], t['est']) == (100, 3, 1, False), t
assert len(g['items']) == 30 and g['joined'] >= 3
print('ok')
