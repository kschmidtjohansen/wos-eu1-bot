import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, types, io, csv
from unittest.mock import MagicMock, AsyncMock
sys.path.insert(0, (ROOT + ''))
import discord, store, bot as B, api
from aiohttp.test_utils import TestClient, TestServer

def member(uid, name, roles=(), bot=False):
    m = MagicMock(spec=discord.Member); m.id = uid; m.display_name = name; m.mention = f"<@{uid}>"
    m.roles = [types.SimpleNamespace(id=r) for r in roles]; m.bot = bot
    m.guild_permissions = types.SimpleNamespace(administrator=False); m.guild = types.SimpleNamespace(id=1, name="S", member_count=9); return m
def partial():
    p = MagicMock()
    for n in ("edit", "clear_reactions", "add_reaction", "remove_reaction", "clear_reaction"): setattr(p, n, AsyncMock())
    p.fetch = AsyncMock(return_value=MagicMock(attachments=[])); return p
def chan(cid, ps):
    c = MagicMock(); c.id = cid; c.get_partial_message = lambda mid: ps.setdefault((cid, mid), partial())
    c.fetch_message = AsyncMock(return_value=MagicMock(attachments=[]))
    c.send = AsyncMock(return_value=MagicMock(id=5000 + cid, jump_url="http://j", add_reaction=AsyncMock())); return c
def inter(user):
    i = MagicMock(); i.user = user; i.response.send_message = AsyncMock(); i.response.defer = AsyncMock(); i.followup.send = AsyncMock(); return i
def bug(uid, text, status="new", age=0, msg=None, admin=None, name="P"):
    cur = store.db.execute("INSERT INTO bug_reports (reporter_id,text,status,msg_id,admin_msg_id,created_at,reporter_name) VALUES (?,?,?,?,?,?,?)",
                           (uid, text, status, msg, admin, int(time.time()) - age, name)); store.db.commit(); return cur.lastrowid

async def main():
    B.dm = AsyncMock(); ps = {}
    mod_ch, admin_ch, patch_ch = chan(3, ps), chan(4, ps), chan(8, ps)
    chans = {3: mod_ch, 4: admin_ch, 8: patch_ch}; B.bot.get_channel = lambda i: chans.get(i)
    for k, v in (("mod_channel_id", 3), ("admin_channel_id", 4)): store.set_cfg(k, v)
    mod, adm = member(1, "Sofie", [B.MOD_ROLE_ID]), member(2, "Kasper", [B.ADMIN_ROLE_ID]); player = member(9, "Player")

    # --- summaries
    assert store.bug_summary({"summary": None, "text": "What is the bug?\nHorse sinks\nWhy?"}) == "Horse sinks"
    assert store.bug_summary({"summary": "Custom", "text": "x"}) == "Custom"

    # --- apply_bug_status: new -> passed creates the admin copy with buttons
    a = bug(60, "Horse sinks", msg=900)
    r = await B.apply_bug_status(store.get_bug(a), "passed", "Kasper", 2)
    assert r["status"] == "passed" and r["admin_msg_id"] == 5004 and admin_ch.send.await_count == 1
    assert [c.args[0] for c in ps[(4, 5004)].add_reaction.await_args_list] == ["🔍", "✅", "❌"] and ps[(3, 900)].clear_reactions.await_count == 1
    r = await B.apply_bug_status(r, "being_investigated", "Kasper", 2)
    assert [c.args[0] for c in ps[(4, 5004)].add_reaction.await_args_list][-2:] == ["✅", "❌"]
    try: await B.apply_bug_status(r, "being_investigated", "K"); assert False
    except ValueError: pass
    r = await B.apply_bug_status(r, "fixed", "Kasper", 2); assert r["status"] == "fixed" and B.dm.await_args.args[1].startswith("✔️")
    assert [x["action"] for x in store.bug_actions(a)] == ["passed", "being_investigated", "fixed"]
    # no admin channel -> clean error, nothing changed
    b2 = bug(61, "x", msg=901); store.set_cfg("admin_channel_id", None)
    try: await B.apply_bug_status(store.get_bug(b2), "fixed", "K"); assert False
    except ValueError as e: assert "admin channel" in str(e) and store.get_bug(b2)["status"] == "new"
    store.set_cfg("admin_channel_id", 4)

    # --- /duplicate
    orig, dupe = bug(62, "orig", "passed", msg=902, admin=903), bug(63, "same thing", msg=904)
    i = inter(player); await B.duplicate_cmd.callback(i, dupe, orig); assert "Moderators only" in i.response.send_message.call_args.args[0]
    i = inter(mod); await B.duplicate_cmd.callback(i, dupe, orig)
    d = store.get_bug(dupe); assert d["status"] == "rejected" and d["duplicate_of"] == orig, dict(d)
    assert "duplicate of **#%d**" % orig in B.dm.await_args.args[1] and "With the admins" in B.dm.await_args.args[1]
    i = inter(mod); await B.duplicate_cmd.callback(i, dupe, orig); assert "already been handled" in i.response.send_message.call_args.args[0]
    i = inter(mod); await B.duplicate_cmd.callback(i, orig, orig); assert "nope"  # self
    b3 = bug(64, "z", msg=905); i = inter(mod); await B.duplicate_cmd.callback(i, b3, b3); assert "another" in i.followup.send.call_args.args[0]
    i = inter(mod); await B.duplicate_cmd.callback(i, 9999, 1); assert "doesn't exist" in i.response.send_message.call_args.args[0]
    assert "Duplicate of" in [f.name for f in B.bug_embed(store.get_bug(dupe)).fields]

    # --- block
    i = inter(player); await B.block_cmd.callback(i, member(70, "Troll"), "spam", 3); assert "Moderators only" in i.response.send_message.call_args.args[0]
    troll = member(70, "Troll"); i = inter(mod); await B.block_cmd.callback(i, troll, "spam", 3)
    assert store.get_block(70) and store.get_block(70)["until"] > time.time()
    i = inter(mod); await B.block_cmd.callback(i, member(3, "OtherMod", [B.MOD_ROLE_ID]), None, None); assert "can't block" in i.response.send_message.call_args.args[0] and not store.get_block(3)
    ch = MagicMock(); ch.send = AsyncMock(); ch.create_thread = AsyncMock()
    await B.open_ticket(troll, ch, "bug"); assert ch.create_thread.await_count == 0 and "can't send reports" in ch.send.call_args.args[0]
    store.db.execute("UPDATE blocked SET until=? WHERE user_id=70", (int(time.time()) - 5,)); store.db.commit()
    assert store.get_block(70) is None                       # expired blocks disappear
    store.block_user(71, "r", None, "x"); i = inter(mod); await B.blocklist_cmd.callback(i); assert "<@71>" in i.response.send_message.call_args.args[0]
    i = inter(mod); await B.unblock_cmd.callback(i, types.SimpleNamespace(id=71, mention="<@71>", display_name="V")); assert store.get_block(71) is None

    # --- /reply + canned replies
    rid = store.add_reply("Need more info", "Hi! Could you tell us more about {bug}?")
    assert [c.name for c in await B.reply_autocomplete(inter(mod), "need")] == ["Need more info"]
    u = MagicMock(); u.send = AsyncMock(); B.bot.fetch_user = AsyncMock(return_value=u)
    i = inter(mod); await B.reply_cmd.callback(i, orig, str(rid), "Thanks!")
    sent = u.send.call_args.args[0]; assert f"#{orig}" in sent and "Thanks!" in sent and "{bug}" not in sent, sent
    i = inter(mod); await B.reply_cmd.callback(i, orig, None, None); assert "Pick" in i.response.send_message.call_args.args[0]
    u.send = AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403), "x")); i = inter(mod); await B.reply_cmd.callback(i, orig, None, "hi")
    assert "closed" in i.followup.send.call_args.args[0]

    # --- /mybugs
    i = inter(member(60, "Reporter")); await B.mybugs_cmd.callback(i)
    emb = i.response.send_message.call_args.kwargs["embed"]; assert "Horse sinks" in emb.fields[0].value and "Fixed" in emb.fields[0].value
    i = inter(member(12345, "Nobody")); await B.mybugs_cmd.callback(i); assert "haven't sent" in i.response.send_message.call_args.args[0]

    # --- patch notes
    assert [x["id"] for x in store.unreleased_fixed()] == [a]
    i = inter(mod); await B.patchnotes_publish.callback(i, "x"); assert "Admins only" in i.response.send_message.call_args.args[0]
    i = inter(adm); await B.patchnotes_publish.callback(i, None); assert "patch notes channel" in i.followup.send.call_args.args[0]
    store.set_cfg("patchnotes_channel_id", 8)
    i = inter(adm); await B.patchnotes_preview.callback(i); assert "Horse sinks" in i.response.send_message.call_args.kwargs["embeds"][0].description
    i = inter(adm); await B.patchnotes_publish.callback(i, "Update 1.4")
    e = patch_ch.send.call_args.kwargs["embeds"][0]; assert e.title == "🛠️ Bug Fixes & Patch Notes" and "Horse sinks" in e.description
    assert patch_ch.send.call_args.kwargs["embeds"][-1].footer.text.startswith("Update 1.4 · ")
    assert store.unreleased_fixed() == [] and store.get_bug(a)["patched_at"]
    i = inter(adm); await B.patchnotes_publish.callback(i, None); assert "no fixed bugs" in i.followup.send.call_args.args[0]
    many = [bug(80 + n, f"bug number {n} " + "x" * 120, "fixed") for n in range(60)]
    store.set_cfg("patch_window_hours", 0)                          # these were never marked fixed through the bot
    assert len(B.patchnotes_embeds(store.unreleased_fixed(), "T")) >= 2

    # --- reminders
    for t in ("reminder_mod_ts", "reminder_admin_ts"): store.put_raw(t, "0")
    old_mod = bug(90, "Old unhandled bug", "new", age=30 * 3600, msg=911); fresh = bug(91, "fresh", "new", age=3600, msg=912)
    old_admin = bug(92, "Stuck with admins", "passed", age=100 * 3600, msg=913, admin=914)
    store.db.execute("INSERT INTO suggestions (author_id,text,msg_id,created_at,status) VALUES (5,'old idea',915,?, 'new')", (int(time.time()) - 40 * 3600,)); store.db.commit()
    mod_ch.send.reset_mock(); admin_ch.send.reset_mock()
    sent = await B.run_reminders()
    assert len(sent) == 2, sent
    mod_text, admin_text = mod_ch.send.call_args.args[0], admin_ch.send.call_args.args[0]
    assert f"#{old_mod}" in mod_text and f"#{fresh}" not in mod_text and "Suggestion #" in mod_text and f"<@&{B.MOD_ROLE_ID}>" in mod_text, mod_text
    assert f"#{old_admin}" in admin_text and f"<@&{B.ADMIN_ROLE_ID}>" in admin_text
    assert mod_ch.send.call_args.kwargs["allowed_mentions"].roles
    assert await B.run_reminders() == []                     # throttled: no spam
    store.put_raw("reminder_mod_ts", "0"); store.set_cfg("reminders_enabled", False); assert await B.run_reminders() == []
    store.set_cfg("reminders_enabled", True); store.set_cfg("reminder_mod_hours", 720); store.put_raw("reminder_mod_ts", "0")
    assert await B.run_reminders() == []                     # nothing older than the limit
    for k, lo, hi in (("reminder_mod_hours", 0, 721), ("reminder_admin_hours", 0, 721)):
        for bad in (lo, hi):
            try: store.set_cfg(k, bad); assert False
            except ValueError: pass

    # --- insights / staff / reporters
    ins = store.insights()
    print({k: ins[k] for k in ("fix_hours","fix_count")}, ins["weeks"][-1]); assert len(ins["weeks"]) == 8 and ins["weeks"][-1]["reported"] >= 5 and ins["fix_count"] == 1 and ins["fix_hours"] is not None
    assert ins["duplicates"] == 1 and ins["reporters"][0]["total"] >= 1
    kas = next(s for s in ins["staff"] if s["name"] == "Kasper"); assert kas["counts"]["fixed"] == 1 and kas["counts"]["passed"] == 1
    print("bot features ok")

    # --- API
    class Perms:
        def __getattr__(self, n): return True
    g = MagicMock(); g.name = "T"; g.member_count = 1; g.icon = None; g.me = object(); g.text_channels = []
    g.get_channel = lambda i: MagicMock(permissions_for=lambda me: Perms(), name="x") if i else None
    g.get_member = lambda i: member(i, "Reporter") if i == 60 else (member(i, "StaffGuy", [B.MOD_ROLE_ID]) if i == 555555555555555555 else None)
    cl = MagicMock(); cl.get_guild = lambda i: g
    hooks = {"set_bug_status": B.apply_bug_status, "send_reply": B.send_bug_reply, "publish_patchnotes": B.publish_patchnotes,
             "default_patch_title": B.default_patch_title, "apply_presence": AsyncMock()}
    KEY = "k" * 32; H = {"Authorization": "Bearer " + KEY}
    app = api.build_app(cl, 1, KEY, [], hooks, {"Moderator role": B.MOD_ROLE_ID, "Admin role": B.ADMIN_ROLE_ID})
    async with TestClient(TestServer(app)) as c:
        j = await (await c.get("/api/bugs?limit=5", headers=H)).json(); assert j["total"] >= 8 and len(j["items"]) == 5 and j["counts"]["fixed"] >= 1
        assert j["items"][0]["id"] > j["items"][1]["id"]
        j = await (await c.get(f"/api/bugs?q=horse&status=fixed", headers=H)).json(); assert [x["id"] for x in j["items"]] == [a] and j["items"][0]["reporter"] == "Reporter"
        assert (await c.get("/api/bugs?status=zzz", headers=H)).status == 400
        j = await (await c.get(f"/api/bugs?q=%23{a}", headers=H)).json(); assert j["items"][0]["id"] == a
        j = await (await c.get(f"/api/bugs/{a}", headers=H)).json(); assert j["text"] == "Horse sinks" and [h["action"] for h in j["history"]] == ["passed", "being_investigated", "fixed"] and j["history"][0]["actor"] == "Kasper"
        assert (await c.get("/api/bugs/99999", headers=H)).status == 404 and (await c.get("/api/bugs/abc", headers=H)).status == 400
        nb = bug(95, "Another", msg=950)
        r = await c.put(f"/api/bugs/{nb}", headers=H, json={"summary": "Nice short title"}); j = await r.json(); assert r.status == 200 and j["summary"] == "Nice short title" and j["status"] == "new"
        r = await c.put(f"/api/bugs/{nb}", headers=H, json={"summary": "x" * 101}); assert r.status == 400
        r = await c.put(f"/api/bugs/{nb}", headers=H, json={"status": "fixed"}); j = await r.json(); assert r.status == 200 and j["status"] == "fixed", j
        r = await c.put(f"/api/bugs/{nb}", headers=H, json={"status": "bogus"}); assert r.status == 400
        r = await c.put(f"/api/bugs/{nb}", headers=H, json={"duplicate_of": "#" + str(a)}); j = await r.json(); assert r.status == 200 and j["duplicate_of"] == a and j["status"] == "rejected", j
        r = await c.put(f"/api/bugs/{nb}", headers=H, json={"duplicate_of": "abc"}); assert r.status == 400
        assert any("Dashboard" in x["text"] for x in store.query_logs(kind="admin")[0])
        u.send = AsyncMock(); r = await c.post(f"/api/bugs/{a}/reply", headers=H, json={"text": "Hello {bug}"}); j = await r.json(); assert j["ok"] and "#%d" % a in u.send.call_args.args[0]
        assert (await c.post(f"/api/bugs/{a}/reply", headers=H, json={"text": " "})).status == 400
        j = await (await c.get("/api/insights", headers=H)).json(); assert j["reporters"][0]["name"] and len(j["weeks"]) == 8 and any(s["name"] == "Kasper" for s in j["staff"])
        r = await c.get("/api/export/bugs.csv", headers=H); body = (await r.read()).decode("utf-8-sig"); rows = list(csv.reader(io.StringIO(body)))
        assert r.status == 200 and "attachment" in r.headers["Content-Disposition"] and rows[0][0] == "id" and len(rows) > 8
        evil = bug(96, "=HYPERLINK(\"http://x\")"); body = (await (await c.get("/api/export/bugs.csv", headers=H)).read()).decode("utf-8-sig")
        assert "'=HYPERLINK" in body.replace('""', '"') and '\n"=HYP' not in body and ",=HYP" not in body
        r = await c.get("/api/export/suggestions.csv", headers=H); assert r.status == 200 and "old idea" in (await r.text())
        assert (await c.get("/api/export/evil", headers=H)).status == 404 and (await c.get("/api/export/bugs.csv")).status == 401
        # replies
        r = await c.post("/api/replies", headers=H, json={"title": "Duplicate", "text": "This is a duplicate."}); assert r.status == 200; rid2 = (await r.json())["id"]
        assert (await c.post("/api/replies", headers=H, json={"title": "", "text": "x"})).status == 400
        assert (await c.put(f"/api/replies/{rid2}", headers=H, json={"title": "Dup", "text": "dup!"})).status == 200 and (await c.put("/api/replies/9999", headers=H, json={"title": "a", "text": "b"})).status == 404
        j = await (await c.get("/api/replies", headers=H)).json(); assert {x["title"] for x in j["items"]} == {"Need more info", "Dup"}
        assert (await c.delete(f"/api/replies/{rid2}", headers=H)).status == 200 and len((await (await c.get("/api/replies", headers=H)).json())["items"]) == 1
        # blocklist
        r = await c.post("/api/blocklist", headers=H, json={"user_id": "123456789012345678", "reason": "spam", "days": 7}); assert r.status == 200
        j = await (await c.get("/api/blocklist", headers=H)).json(); assert j["items"][0]["user_id"] == "123456789012345678" and j["items"][0]["until"] and j["items"][0]["reason"] == "spam"
        for bad in ({"user_id": "abc"}, {"user_id": "123456789012345678", "days": 0}, {"user_id": "123456789012345678", "days": "x"}, {"user_id": "555555555555555555"}):
            assert (await c.post("/api/blocklist", headers=H, json=bad)).status == 400, bad
        assert (await c.delete("/api/blocklist/123456789012345678", headers=H)).status == 200 and (await (await c.get("/api/blocklist", headers=H)).json())["items"] == []
        # patch notes
        f = bug(97, "Fixed one", "fixed"); store.set_bug(f, summary="Boat no longer sinks"); store.record_action("bug", f, "fixed")
        j = await (await c.get("/api/patchnotes", headers=H)).json(); assert f in [x["id"] for x in j["unreleased"]] and j["default_title"].startswith("Maintenance fixes – ") and j["history"][0]["title"] == "Update 1.4"
        patch_ch.send.reset_mock(); r = await c.post("/api/patchnotes/publish", headers=H, json={"title": "Update 1.5"}); j = await r.json(); assert r.status == 200 and j["count"] >= 61, j
        assert "Boat no longer sinks" in " ".join(e.description for e in patch_ch.send.call_args.kwargs["embeds"])
        r = await c.post("/api/patchnotes/publish", headers=H, json={}); assert r.status == 400 and "no fixed bugs" in (await r.json())["error"]
    print("API ok")
asyncio.run(main())
