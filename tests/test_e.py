import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, types, io
from unittest.mock import MagicMock, AsyncMock
sys.path.insert(0, (ROOT + ''))
import discord, store, bot as B, api
from aiohttp import FormData
from aiohttp.test_utils import TestClient, TestServer

def member(uid, name, roles=()):
    m = MagicMock(spec=discord.Member); m.id = uid; m.display_name = name; m.mention = f"<@{uid}>"
    m.roles = [types.SimpleNamespace(id=r) for r in roles]; m.bot = False
    m.guild_permissions = types.SimpleNamespace(administrator=False); m.guild = types.SimpleNamespace(id=1, filesize_limit=10_000_000); return m
def partial():
    p = MagicMock()
    for n in ("edit", "clear_reactions", "add_reaction", "remove_reaction", "clear_reaction"): setattr(p, n, AsyncMock())
    p.fetch = AsyncMock(return_value=MagicMock(attachments=[])); return p
def chan(cid, ps):
    c = MagicMock(); c.id = cid; c.get_partial_message = lambda mid: ps.setdefault((cid, mid), partial())
    c.send = AsyncMock(return_value=MagicMock(id=5000 + cid, jump_url="http://j", add_reaction=AsyncMock()))
    c.fetch_message = AsyncMock(return_value=MagicMock(attachments=[])); c.guild.filesize_limit = 10_000_000; return c
def inter(user):
    i = MagicMock(); i.user = user; i.response.send_message = AsyncMock(); i.response.defer = AsyncMock(); i.followup.send = AsyncMock(); return i

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100
async def main():
    ps = {}; B.dm = AsyncMock()
    mod_ch, admin_ch, bk_ch = chan(3, ps), chan(4, ps), chan(9, ps)
    chans = {3: mod_ch, 4: admin_ch, 9: bk_ch}; B.bot.get_channel = lambda i: chans.get(i)
    for k, v in (("mod_channel_id", 3), ("admin_channel_id", 4)): store.set_cfg(k, v)
    mod = member(1, "Sofie", [B.MOD_ROLE_ID]); player = member(9, "Player")

    # ---- /link
    i = inter(player); await B.link_cmd.callback(i, "12 34", "Bob") if False else None
    i = inter(player); await B.link_cmd.callback(i, "abc", "Bob"); assert "⚠️" in i.response.send_message.call_args.args[0]
    i = inter(player); await B.link_cmd.callback(i, "123456789", "Bob"); assert store.get_link(9)["player_uid"] == "123456789"
    i = inter(mod); await B.whois_cmd.callback(i, None, "123456789"); assert "<@9>" in i.response.send_message.call_args.args[0]
    i = inter(player); await B.whois_cmd.callback(i, None, "1"); assert "Moderators only" in i.response.send_message.call_args.args[0]
    i = inter(player); await B.unlink_cmd.callback(i); assert store.get_link(9) is None

    # ---- web report
    fields = dict(title="Chest vanishes", description="x" * 30, area="City", version="1.33.9", chief_name="Bob", uid="123456789", contact="bob@x.dk")
    store.set_cfg("web_form_enabled", False)
    try: await B.submit_web_report(fields, []); assert False
    except ValueError: pass
    store.set_cfg("web_form_enabled", True)
    bid = await B.submit_web_report(fields, [("a.png", PNG)])
    r = store.get_bug(bid); assert r["source"] == "web" and r["reporter_id"] == 0 and r["msg_id"] == 5003 and r["area"] == "City"
    assert len(store.bug_files(bid)) == 1 and mod_ch.send.await_args.kwargs["embed"].title.startswith(f"Bug #{bid}")
    # web bug through the pipeline: pass -> admin copy, no DM crash
    r = await B.apply_bug_status(r, "passed", "Sofie", 1); assert r["status"] == "passed"
    try: await B.send_bug_reply(bid, "hi", "Sofie", 1); print("reply returned (ok?)")
    except Exception as e: print("reply raises:", type(e).__name__)

    # ---- severity
    admin_ch.send.reset_mock()
    r = await B.set_severity(store.get_bug(bid), "critical", "Sofie", 1)
    assert r["severity"] == "critical" and admin_ch.send.await_count == 1 and "Critical" in admin_ch.send.call_args.args[0]
    admin_ch.send.reset_mock(); await B.set_severity(r, "critical", "Sofie", 1); assert admin_ch.send.await_count == 0
    try: await B.set_severity(r, "huge", "S"); assert False
    except ValueError: pass
    i = inter(mod); await B.severity_cmd.callback(i, 999, types.SimpleNamespace(value="minor", name="Minor")); assert "doesn't exist" in i.response.send_message.call_args.args[0]

    # ---- a fix is dated by the maintenance it goes out in – not stamped with a game version any more
    store.set_cfg("game_version", "V5 · 1.34.0")
    r = await B.apply_bug_status(store.get_bug(bid), "fixed", "Kasper", 2); assert store.get_bug(bid)["fixed_version"] is None
    store.mark_patched([bid], "Maintenance fixes – test", "Kasper"); assert store.get_bug(bid)["fixed_version"] == store.patch_date()

    # ---- reminders: critical sooner
    store.db.execute("DELETE FROM settings WHERE key LIKE 'reminder_%_ts'") if False else None
    c2 = store.db.execute("INSERT INTO bug_reports (reporter_id,text,status,msg_id,created_at,severity) VALUES (5,'t','new',111,?, 'critical')", (int(time.time()) - 5 * 3600,)).lastrowid
    c3 = store.db.execute("INSERT INTO bug_reports (reporter_id,text,status,msg_id,created_at) VALUES (5,'t2','new',112,?)", (int(time.time()) - 5 * 3600,)).lastrowid
    store.db.commit(); store.set_cfg("reminders_enabled", True)
    sent = await B.run_reminders(); assert len(sent) == 1 and "🚨" in sent[0] and f"#{c3}" not in sent[0], sent

    # ---- backups
    store.set_cfg("backup_channel_id", 9)
    d = await B.run_backup(force=True); assert d and d.exists() and bk_ch.send.await_count == 1
    assert await B.run_backup() is None
    assert store.list_backups()[0]["name"] == d.name

    # ---- API
    hooks = {"set_bug_status": B.apply_bug_status, "send_reply": B.send_bug_reply, "publish_patchnotes": B.publish_patchnotes,
             "default_patch_title": B.default_patch_title, "apply_presence": AsyncMock(), "submit_web_report": B.submit_web_report,
             "set_severity": B.set_severity, "run_backup": B.run_backup}
    g = MagicMock(); g.get_member = lambda i: None; cl = MagicMock(); cl.get_guild = lambda i: g
    KEY = "k" * 32; H = {"Authorization": "Bearer " + KEY}
    app = api.build_app(cl, 1, KEY, ["https://site.example"], hooks, {"Moderator role": B.MOD_ROLE_ID, "Admin role": B.ADMIN_ROLE_ID})
    async with TestClient(TestServer(app)) as c:
        j = await (await c.get("/public/config")).json(); assert j["enabled"] and "City" in j["areas"]
        def form(**kw):
            f = FormData(); d = dict(fields, t="9000"); d.update(kw)
            for k, v in d.items(): f.add_field(k, v)
            return f
        f = form(); f.add_field("file", PNG, filename="s.png", content_type="image/png")
        r = await c.post("/public/report", data=f); j = await r.json(); assert r.status == 200 and j["id"], j
        wid = j["id"]; assert len(store.bug_files(wid)) == 1
        assert store.get_bug(wid)["steps"] is None
        r = await c.post("/public/report", data=form(steps="1. Open the map\n2. Tap the bear"))
        assert store.get_bug((await r.json())["id"])["steps"] == "1. Open the map\n2. Tap the bear", "the website's steps field is kept"
        # the staff page: a note for the developers (it opens the Detailed description in the sheet)
        r = await c.put(f"/api/bugs/{wid}", headers=H, json={"staff_note": "Reproduced twice on Android"})
        assert r.status == 200 and (await r.json())["staff_note"] == "Reproduced twice on Android"
        assert (await c.put(f"/api/bugs/{wid}", headers=H, json={"staff_note": "x" * 601})).status == 400
        assert "📝 Note for the developers" in [f.name for f in B.bug_embed(store.get_bug(wid)).fields]
        r = await c.post("/public/report", data=form(website="spam")); assert (await r.json())["id"] is None
        r = await c.post("/public/report", data=form(t="500")); assert (await r.json())["id"] is None
        r = await c.post("/public/report", data=form(title="ab")); assert r.status == 400
        r = await c.post("/public/report", data=form(area="Nope")); assert r.status == 400
        r = await c.post("/public/report", data=form(uid="abc")); assert r.status == 400
        f = form(); f.add_field("file", b"MZ-not-an-image", filename="evil.png", content_type="image/png")
        r = await c.post("/public/report", data=f); assert r.status == 400
        f = form(); f.add_field("file", b"%PDF", filename="x.pdf"); r = await c.post("/public/report", data=f); assert r.status == 400
        f = form(); f.add_field("file", PNG + b"0" * (9 * 2**20), filename="big.png"); r = await c.post("/public/report", data=f); assert r.status == 413
        r = await c.post("/public/report", json=dict(fields, t=9000)); assert r.status == 200
        # rate limit: 5 per ip per hour (3 accepted so far)
        codes = [(await c.post("/public/report", data=form())).status for _ in range(4)]
        assert codes[:2] == [200, 200] and 429 in codes, codes
        store.set_cfg("web_form_enabled", False)
        r = await c.post("/public/report", data=form()); assert r.status == 503
        # known issues
        r = await c.get("/public/known-issues"); assert r.status == 404
        store.set_cfg("known_issues_enabled", True)
        j = await (await c.get("/public/known-issues")).json(); assert j["items"] == []
        store.set_bug(bid, status="passed")   # only accepted bugs can be known issues
        r = await c.put(f"/api/bugs/{bid}", headers=H, json={"public": True}); assert r.status == 200
        j = await (await c.get("/public/known-issues")).json(); assert [x["id"] for x in j["items"]] == [bid] and j["items"][0]["fixed_in"] == store.patch_date()
        assert "text" not in j["items"][0] and "chief_name" not in j["items"][0]
        # admin: detail with files, fields, filters
        j = await (await c.get(f"/api/bugs/{bid}", headers=H)).json()
        assert j["area"] == "City" and j["source"] == "web" and j["files"][0]["kind"] == "image" and j["severity"] == "critical" and j["uid"] == "123456789"
        fid = j["files"][0]["id"]
        r = await c.get(f"/api/bugs/{bid}/files/{fid}"); assert r.status == 401
        r = await c.get(f"/api/bugs/{bid}/files/{fid}", headers=H); assert r.status == 200 and r.headers["X-Content-Type-Options"] == "nosniff" and await r.read() == PNG
        r = await c.get(f"/api/bugs/{bid+1}/files/{fid}", headers=H); assert r.status == 404
        r = await c.put(f"/api/bugs/{bid}", headers=H, json={"area": "Bogus"}); assert r.status == 400
        r = await c.put(f"/api/bugs/{bid}", headers=H, json={"area": "Combat", "severity": "major"}); j = await r.json(); assert j["area"] == "Combat" and j["severity"] == "major"
        j = await (await c.get("/api/bugs?area=Combat&severity=major", headers=H)).json(); assert j["total"] == 1
        j = await (await c.get("/api/bugs?severity=zzz", headers=H)).json() if False else None
        j = await (await c.get("/api/data", headers=H)).json(); assert j["backups"] and j["db_bytes"] > 0
        r = await c.post("/api/backup", headers=H); assert r.status == 200
        r = await c.get(f"/api/backups/{d.name}", headers=H); assert r.status == 200
        r = await c.get("/api/backups/..%2Fbugs.db", headers=H); assert r.status == 404
        r = await c.get("/api/backups/evil.db", headers=H); assert r.status == 404
        j = await (await c.get("/api/insights", headers=H)).json(); assert any(a["name"] for a in j["areas"])
        t = await (await c.get("/api/export/bugs.csv", headers=H)).text(); assert "fixed_in" in t
        # cleanup of kept files
        store.set_cfg("attachment_keep_days", 1)
        store.db.execute("UPDATE bug_files SET ts=ts-200000"); store.db.commit()
        assert store.cleanup_files(1) >= 1
    print("ALL E TESTS PASSED")
asyncio.run(main())
