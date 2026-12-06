import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""Who gets which staff notification, checked at sending time."""
import sys, json, asyncio, types
sys.path.insert(0, ROOT)
from unittest.mock import MagicMock
import store, bot

ROLES = {100: [6], 200: [7], 300: []}            # 6 = moderator role, 7 = admin role (from the test environment)
ROLE = {6: types.SimpleNamespace(id=6, name="Moderator"), 7: types.SimpleNamespace(id=7, name="Admin")}
def member(uid):
    if uid not in ROLES: return None
    m = MagicMock(spec=__import__("discord").Member); m.id = uid; m.roles = [ROLE[x] for x in ROLES[uid]]
    m.guild_permissions.administrator = False; m.guild = g; return m
g = MagicMock(); g.id = 1; g.get_member = member; g.owner_id = 1; g.roles = list(ROLE.values()); g.get_role = lambda i: ROLE.get(i)
bot.bot.get_guild = lambda i: g
got = []
async def fake_deliver(rows, data, forget):
    got.append(([r["uid"] for r in rows], json.loads(data))); return {"sent": len(rows), "gone": 0, "failed": 0}
bot.push_deliver = fake_deliver
bot.webpush = object()                           # pretend pywebpush is installed
SUB = lambda n: {"endpoint": f"https://fcm.googleapis.com/fcm/send/d{n}", "keys": {"p256dh": "p" * 40, "auth": "a" * 16}}
acc, _ = store.add_dev_account("developers", "Developer login", "K")
store.staff_push_save(SUB(1), ["new_bug", "admin_queue"], "100", "Sofie", "mod")      # admin_queue not allowed for a mod
store.staff_push_save(SUB(2), ["new_bug", "admin_queue"], "200", "Kasper", "admin")
store.staff_push_save(SUB(3), ["new_bug"], "300", "Bob", "mod")                      # lost the role since
store.staff_push_save(SUB(4), ["admin_queue"], "dev:%d" % acc, "Developer login", "dev")
bug = store.db.execute("INSERT INTO bug_reports (reporter_id, text, created_at, status, summary) VALUES (1,'The horse sinks',1,'new','Horse sinks')").lastrowid
store.db.commit()


async def main():
    r = store.get_bug(bug)
    await bot.staff_push_send("new_bug", f"New bug #{bug}", "Horse sinks", f"./#bug-{bug}", f"bug-{bug}")
    uids, d = got[-1]
    assert sorted(uids) == ["100", "200"] and d["url"] == f"./#bug-{bug}" and d["tag"] == f"bug-{bug}" and d["staff"], got[-1]
    assert store.staff_push_get(SUB(3)["endpoint"]) is None                # no longer staff: removed
    await bot.staff_push_send("admin_queue", "x", "y", "./#bug-1", "t")
    assert sorted(got[-1][0]) == ["200", "dev:%d" % acc]
    store.remove_dev_account(acc)
    await bot.staff_push_send("admin_queue", "x", "y", "./#bug-1", "t")
    assert got[-1][0] == ["200"]
    # the text a notification gets
    sent = []
    bot.staff_push_soon = lambda *a: sent.append(a)
    bot.staff_push_bug("admin_queue", r)
    assert sent[-1] == ("admin_queue", f"For the admins: bug #{bug}", "Horse sinks", f"./#bug-{bug}", f"bug-{bug}"), sent
    # every place that starts one
    src = __import__("tests_src").bot_source(ROOT)
    assert src.count('staff_push_bug("new_bug", r)') == 2                 # Discord form + website form
    assert src.count('staff_push_bug("admin_queue"') == 2                 # dashboard / command + the ✅ reaction
    assert src.count('staff_push_soon("reports"') == 2                    # reported message + appeal
    assert 'run_step("staff notifications: deadlines", staff_push_due_check)' in src
    print("staff push bot ok")

asyncio.run(main())
