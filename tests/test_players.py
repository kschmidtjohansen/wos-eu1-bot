import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types, time, json
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
from datetime import datetime, timezone, timedelta
from aiohttp import web
import discord
import store, api, bot
from aiohttp.test_utils import TestClient, TestServer
P = 111111111111111111; STAFF = 222222222222222222; GONE = 333333333333333333
def mk(uid, name, roles):
    m = MagicMock(); m.id = uid; m.display_name = m.name = name; m.bot = False
    rs = []
    for i, n in roles:
        r = MagicMock(); r.id = i; r.name = n; r.position = i; r.is_default = lambda: False; rs.append(r)
    m.roles = rs; m.guild_permissions.administrator = False; m.display_avatar.replace.return_value.url = "http://a/x.png"
    m.joined_at = datetime.now(timezone.utc) - timedelta(days=30); m.created_at = datetime.now(timezone.utc) - timedelta(days=400)
    m.timed_out_until = None; m.timeout = AsyncMock(); return m
MEM = {P: mk(P, "Grimnir", [(1, "Member")]), STAFF: mk(STAFF, "Sofie", [(6, "Moderator")])}
g = MagicMock(); g.get_member = lambda u: MEM.get(u); g.fetch_member = AsyncMock(side_effect=lambda u: MEM.get(u)); g.members = list(MEM.values()); g.roles = []
async def fetch_ban(o):
    if o.id == GONE:
        b = MagicMock(); b.reason = "spam"; b.user.name = "spammer"; return b
    raise discord.NotFound(MagicMock(status=404), "x")
g.fetch_ban = fetch_ban; g.ban = AsyncMock(); g.unban = AsyncMock()
cl = MagicMock(); cl.get_guild = lambda i: g; cl.application_id = 5
async def main():
    bot.bot.get_guild = lambda i: g; bot.dm = AsyncMock()
    now = int(time.time())
    # ---- message log
    def msg(mid, text, author=MEM[P]):
        m = MagicMock(); m.id = mid; m.content = text; m.author = author; m.guild.id = 1; m.attachments = []
        m.channel = MagicMock(spec=discord.TextChannel); m.channel.id = 9; m.channel.name = "general"; m.created_at = datetime.now(timezone.utc); return m
    bot.remember_message(msg(1, "first version")); bot.remember_message(msg(2, "delete me")); bot.remember_message(msg(3, "scam link"))
    assert store.log_message_edit(1, "second version") and not store.log_message_edit(1, "second version") and not store.log_message_edit(99, "x")
    assert store.log_message_deleted([2]) == 1 and store.log_message_deleted([2, 99]) == 0
    store.mark_bot_delete(3); store.log_message_deleted([3])
    d = store.changed_messages("deleted"); assert [x["message_id"] for x in d] == [3, 2] or {x["message_id"] for x in d} == {2, 3}
    assert {x["message_id"]: x["deleted_by"] for x in d}[3] == "bot" and {x["message_id"]: x["deleted_by"] for x in d}[2] is None
    e = store.changed_messages("edited"); assert len(e) == 1 and json.loads(e[0]["edits"])[0]["text"] == "first version" and e[0]["content"] == "second version"
    assert store.changed_messages("deleted", q="scam")[0]["message_id"] == 3 and store.changed_messages("deleted", user_id=5) == []
    store.set_cfg("msglog_enabled", False); bot.remember_message(msg(4, "not kept")); store.set_cfg("msglog_enabled", True)
    assert store.db.execute("SELECT COUNT(*) FROM msg_log").fetchone()[0] == 3
    store.db.execute("UPDATE msg_log SET ts=? WHERE message_id=1", (now - 9 * 86400,)); store.db.commit()
    assert store.purge_msg_log(7) == 1
    # ---- temporary bans
    c = await bot.ban_user(MEM[P], "cheating", 7, "Kasper", days=3)
    tb = store.temp_ban(P); assert tb and abs(tb["until"] - now - 3 * 86400) < 5 and tb["case_id"] == c
    assert "3 day" in bot.dm.await_args_list[0].args[1], bot.dm.await_args_list
    assert await bot.lift_temp_bans() == 0 and await bot.lift_temp_bans(now + 4 * 86400) == 1
    g.unban.assert_awaited(); assert store.temp_ban(P) is None and store.cases_for(P)[0]["kind"] == "unban"
    await bot.ban_user(discord.Object(id=GONE), "spam", 7, "Kasper"); assert store.temp_ban(GONE) is None
    # ---- player card API
    store.db.execute("INSERT INTO bug_reports (reporter_id,reporter_name,text,created_at,status,summary) VALUES (?,?,?,?,?,?)", (P, "Grimnir", "bank", now, "passed", "Bank bug"))
    store.db.execute("INSERT INTO suggestions (author_id,text,created_at,status) VALUES (?,?,?,'new')", (P, "more heroes", now)); store.db.commit()
    store.record_action("bug", 1, "passed", STAFF, "Sofie")
    async def warn(m, reason, by, name): store.add_case(m.id, m.display_name, "warn", reason, by, name); return {"case": 1, "warnings": 1, "action": None}
    tm = AsyncMock(); bu = AsyncMock(); kk = AsyncMock()
    app = api.build_app(cl, 1, "k" * 32, [], {"warn_member": warn, "timeout_member": tm, "ban_user": bu, "kick_member": kk}, {"Moderator role": 6, "Admin role": 7})
    K = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(app)) as c:
        j = await (await c.get(f"/api/players/{P}", headers=K)).json()
        assert j["name"] == "Grimnir" and j["on_server"] and j["roles"] == ["Member"] and j["bugs"][0]["summary"] == "Bank bug" and j["bug_counts"] == {"passed": 1}
        assert j["suggestions"][0]["text"] == "more heroes" and len(j["deleted"]) == 2 and j["banned"] is None and not j["staff"]
        assert [x["kind"] for x in j["cases"]][:2] == ["unban", "ban"]
        j = await (await c.post(f"/api/players/{P}/notes", headers=K, json={"text": "Was polite in voice chat about it"})).json()
        assert j["notes"][0]["text"].startswith("Was polite"); nid = j["notes"][0]["id"]
        assert (await c.post(f"/api/players/{P}/notes", headers=K, json={"text": ""})).status == 400
        j = await (await c.delete(f"/api/players/{P}/notes/{nid}", headers=K)).json(); assert j["notes"] == []
        assert (await c.post(f"/api/players/{P}/action", headers=K, json={"action": "warn", "reason": "x"})).status == 400
        j = await (await c.post(f"/api/players/{P}/action", headers=K, json={"action": "warn", "reason": "spamming"})).json(); assert j["warnings"] == 1
        await c.post(f"/api/players/{P}/action", headers=K, json={"action": "timeout", "reason": "spamming", "minutes": 30}); assert tm.await_args.args[1] == 30
        assert (await c.post(f"/api/players/{P}/action", headers=K, json={"action": "kick", "reason": ""})).status == 400 and not kk.await_count
        assert (await c.post(f"/api/players/{P}/action", headers=K, json={"action": "kick", "reason": "scam links"})).status == 200
        assert kk.await_args.args[0].id == P and kk.await_args.args[1] == "scam links"
        await c.post(f"/api/players/{P}/action", headers=K, json={"action": "ban", "reason": "spamming", "days": 7}); assert bu.await_args.args[4] == 7
        r = await c.post(f"/api/players/{STAFF}/action", headers=K, json={"action": "warn", "reason": "spamming"}); assert r.status == 400 and "staff" in (await r.json())["error"]
        j = await (await c.get(f"/api/players/{GONE}", headers=K)).json(); assert not j["on_server"] and j["banned"]["reason"] == "spam" and j["name"] == "spammer"
        r = await c.post(f"/api/players/{GONE}/action", headers=K, json={"action": "unban"}); assert r.status == 200; g.unban.assert_awaited()
        assert (await c.get("/api/players/12", headers=K)).status == 400
        j = await (await c.get("/api/players/find?q=grim", headers=K)).json(); assert j["items"][0]["name"] == "Grimnir"
        j = await (await c.get("/api/players/find?q=" + str(GONE), headers=K)).json(); assert j["items"][0]["id"] == str(GONE)
        j = await (await c.get("/api/msglog", headers=K)).json(); assert len(j["items"]) == 2 and j["items"][0]["author"] == "Grimnir" and j["days"] == 7
        j = await (await c.get("/api/msglog?kind=edited", headers=K)).json(); assert j["items"] == []
        # ---- my reports (player cookie)
        assert (await (await c.get("/public/my")).json())["logged_in"] is False
    print("players ok")
asyncio.run(main())
