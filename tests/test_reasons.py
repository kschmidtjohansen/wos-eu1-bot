import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store, api
from aiohttp.test_utils import TestClient, TestServer
dms, sent, edits = [], [], []
class Ch:
    id = 3
    async def send(self, content=None, embed=None, view=None, reference=None, **k):
        sent.append((content, embed, view, reference)); return types.SimpleNamespace(id=700 + len(sent))
    def get_partial_message(self, mid):
        m = MagicMock()
        async def ed(**k): edits.append((mid, k))
        m.edit = ed; m.clear_reactions = AsyncMock(); m.add_reaction = AsyncMock(); return m
ch = Ch()
bot.chan = lambda k: ch if k in ("mod_channel_id", "admin_channel_id", "suggestions_channel_id") else None
async def fdm(uid, text, *a, **k): dms.append((uid, text))
bot.dm = fdm
def mk(title, text, reporter, status="new", area="City", ago=0):
    c = store.db.execute("INSERT INTO bug_reports (reporter_id, text, created_at, summary, status, area, msg_id) VALUES (?,?,?,?,?,?,?)",
                         (reporter, text, int(time.time()) - ago, title, status, area, 900)); store.db.commit(); return c.lastrowid
async def main():
    # ---- reasons
    b = mk("Shop price wrong", "The shop shows 500 gems but takes 600", 11)
    msg = await bot.close_with_reason("bug", b, "rejected", "intended", "Prices change during events.", None, 1, "Sofie")
    r = store.get_bug(b); assert r["status"] == "rejected" and r["reject_reason"].startswith("This works as intended") and "events" in r["reject_reason"]
    assert any("Reason from the team" in t and "events" in t for u, t in dms if u == 11), dms
    assert any(f.name.startswith("💬 Reason") for f in bot.bug_embed(r).fields)
    s = store.db.execute("INSERT INTO suggestions (author_id, text, status, created_at) VALUES (12,'More bears','new',1)").lastrowid; store.db.commit()
    await bot.close_with_reason("suggestion", s, "rejected", "not_now", "", None, 1, "Sofie")
    assert store.get_suggestion(s)["reject_reason"].startswith("We won't") and any(u == 12 and "Reason" in t for u, t in dms)
    # reaction ❌ asks for a reason instead of closing silently
    b2 = mk("Hero card blank", "Hero card shows nothing", 13)
    member = MagicMock(); member.mention = "<@1>"
    await bot.prompt_reason(ch, "bug", b2, member, "rejected")
    assert "why are you rejecting **bug #" in sent[-1][0] and isinstance(sent[-1][2], bot.ReasonPromptView) and store.get_bug(b2)["status"] == "new"
    # ---- duplicates
    store.set_cfg("dup_mode", "auto")
    orig = mk("Bear trap rally timer is wrong", "When I join the bear trap rally the timer shows 10 minutes too long", 20, "passed", "Events", 3600)
    same = mk("Bear trap rally timer wrong", "Joined the bear trap rally and the timer is wrong, 10 minutes too long", 21, area="Events")
    assert await bot.check_duplicate(store.get_bug(same)) == "auto"
    r = store.get_bug(same); assert r["status"] == "rejected" and r["duplicate_of"] == orig and "Already reported" in r["reject_reason"]
    assert any(isinstance(k.get("view"), bot.DupView) for m, k in edits), "reopen button"
    assert any(u == 21 and f"#{orig}" in t for u, t in dms)
    # medium match -> only flagged
    maybe = mk("Rally timer shows strange numbers", "The rally window timer looks odd sometimes", 22, area="Events")
    res = await bot.check_duplicate(store.get_bug(maybe)); r = store.get_bug(maybe)
    print("medium:", res, r["dup_score"])
    assert res in ("flag", None) and r["status"] == "new"
    # unrelated -> nothing
    other = mk("Cannot log in after update", "The game crashes on the login screen since the update", 23, area="Login & connection")
    assert await bot.check_duplicate(store.get_bug(other)) is None
    # same player sending it twice -> closed
    again = mk("Cannot log in after the update", "Game crashes on login screen since update", 23, area="Login & connection")
    assert await bot.check_duplicate(store.get_bug(again)) == "auto" and store.get_bug(again)["duplicate_of"] == other
    # reopen
    await bot.reopen_bug(store.get_bug(same), "Sofie", 1)
    r = store.get_bug(same); assert r["status"] == "new" and r["duplicate_of"] is None and any(u == 21 and "opened again" in t for u, t in dms)
    # off
    store.set_cfg("dup_mode", "off"); assert await bot.check_duplicate(store.get_bug(again)) is None; store.set_cfg("dup_mode", "auto")
    # ---- tag moderators after 4 h
    old1 = mk("Old untouched one", "nobody looked", 30, ago=5 * 3600); old2 = mk("Another old one", "nobody looked", 31, ago=6 * 3600)
    store.db.execute("UPDATE bug_reports SET mod_pinged=1 WHERE id NOT IN (?,?)", (old1, old2)); store.db.commit()
    n0 = len(sent); assert await bot.ping_waiting_bugs() == 2
    c = sent[-1][0]; assert c.startswith(f"<@&{bot.MOD_ROLE_ID}>") and f"#{old1}" in c and "2 bugs" in c
    assert await bot.ping_waiting_bugs() == 0, "only once per bug"
    store.set_cfg("mod_ping_hours", 0); mk("x", "y", 1, ago=9 * 3600); assert await bot.ping_waiting_bugs() == 0
    # ---- API
    hooks = {"set_bug_status": bot.apply_bug_status, "decide_suggestion": bot.decide_suggestion, "set_severity": bot.set_severity}
    g = MagicMock(); g.get_member = lambda i: None; cl = MagicMock(); cl.get_guild = lambda i: g; H = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(api.build_app(cl, 1, "k" * 32, [], hooks, {}))) as cli:
        b3 = mk("Map icon", "map icon wrong", 40)
        j = await (await cli.put(f"/api/bugs/{b3}", headers=H, json={"status": "rejected", "reason": "Fixed in the next game update."})).json()
        assert j["status"] == "rejected" and j["reason"] == "Fixed in the next game update.", j
        s2 = store.db.execute("INSERT INTO suggestions (author_id, text, status, created_at) VALUES (41,'x','new',1)").lastrowid; store.db.commit()
        j = await (await cli.put(f"/api/suggestions/{s2}", headers=H, json={"status": "rejected", "reason": "Not possible on our server."})).json()
        assert j["reason"] == "Not possible on our server."
    print("reasons + duplicates + ping ok")
asyncio.run(main())
