import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""Patch notes after the daily maintenance: titled by date (UTC), never a game version; every fix is announced once
(the next notes only have what was fixed since); a fix is dated by the maintenance it went out in; staff can reword a
line (only fixed, not yet announced bugs); a plain-text copy for the game launcher (no Discord formatting, no bug
numbers) goes to the admin channel and is on the staff page; automatic posting at the set UTC time – once a day,
nothing on a day without fixes, late after an outage only within 6 hours, admins told when it can't post."""
import sys, asyncio, time, calendar, types
sys.path.insert(0, ROOT)
from unittest.mock import AsyncMock, MagicMock
from aiohttp.test_utils import TestClient, TestServer
import bot, store, api

H = {"Authorization": "Bearer " + "k" * 32}
cl = MagicMock(); g = MagicMock(); g.name = "WOS EU1"; g.get_member = lambda i: None; g.get_channel = lambda i: None; cl.get_guild = lambda i: g; cl.get_user = lambda i: None


def chan_mock():
    c = MagicMock(); c.sent = []
    async def send(content=None, **kw):
        c.sent.append((content, kw)); return types.SimpleNamespace(id=1, jump_url="https://discord.com/x")
    c.send = send
    return c


def bug(summary, status="fixed", fixed_at=None):
    cur = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,summary,status) VALUES (1,'x',?,?,?)",
                           (int(time.time()) - 900, summary, status))
    store.db.commit()
    if status == "fixed":                                   # marked fixed (a quarter of an hour ago unless told)
        store.db.execute("INSERT INTO actions (ts, kind, item_id, action) VALUES (?, 'bug', ?, 'fixed')",
                         (fixed_at or int(time.time()) - 900, cur.lastrowid)); store.db.commit()
    return cur.lastrowid


def at(y, mo, d, h, mi):
    return calendar.timegm((y, mo, d, h, mi, 0))


async def main():
    patch_ch, admin_ch, alerts = chan_mock(), chan_mock(), chan_mock()
    admin_ch.id = 555
    chans = {"patchnotes_channel_id": patch_ch, "admin_channel_id": admin_ch, "alerts_channel_id": alerts}
    bot.chan = lambda k: chans.get(k)
    bot.partner_send = AsyncMock(); bot.push_soon = lambda *a, **k: None
    hooks = {"default_patch_title": bot.default_patch_title, "publish_patchnotes": bot.publish_patchnotes, "repost_patchnotes": bot.repost_patchnotes}
    app = api.build_app(cl, 1, "k" * 32, [], hooks, {})
    async with TestClient(TestServer(app)) as c:
        a = bug("WiFi connection cannot work in V5"); b = bug("Wild Brawl Freeze the game"); x = bug("Still broken", "passed")
        j = await (await c.get("/api/patchnotes", headers=H)).json()
        assert "default_title" in j, j
        assert j["default_title"] == "Maintenance fixes – " + time.strftime("%d %b %Y", time.gmtime()), j["default_title"]
        assert [u["id"] for u in j["unreleased"]] == [a, b] and j["unreleased"][0]["line"] == "WiFi connection cannot work in V5"
        assert j["auto"] == {"on": False, "hour": 3, "minute": 0} and j["window_hours"] == 24
        assert j["unreleased"][0]["fixed_ts"] >= time.time() - 1000
        # only fixes from the last 24 hours (setting): an old, never-announced fix stays out; 0 = all of them
        old = bug("Fixed two days ago", fixed_at=int(time.time()) - 48 * 3600)
        assert old not in [u["id"] for u in store.unreleased_fixed()]
        store.set_cfg("patch_window_hours", 0); assert old in [u["id"] for u in store.unreleased_fixed()]
        store.set_cfg("patch_window_hours", 24)
        store.db.execute("UPDATE bug_reports SET status='rejected' WHERE id=?", (old,)); store.db.commit()
        # reword a line for players; only fixed, not yet announced bugs
        r = await c.put(f"/api/patchnotes/line/{a}", headers=H, json={"line": "  Fixed logging in   over WiFi "})
        assert (await r.json())["line"] == "Fixed logging in over WiFi"
        assert (await c.put(f"/api/patchnotes/line/{x}", headers=H, json={"line": "no"})).status == 409
        j = await (await c.get("/api/patchnotes", headers=H)).json()
        assert j["text"].splitlines() == ["1. 🛠️ Bug Fixes & Patch Notes", "   * Fixed logging in over WiFi", "   * Wild Brawl Freeze the game"], j["text"]
        # "Topic: what was fixed": staff wording as written; otherwise the bug's area goes in front of its title
        # the title is the topic; then what was fixed (developers' note / sheet), else the player's description
        assert store.patch_line(store.get_bug(b)) == "Wild Brawl Freeze the game", "a one-letter description adds nothing"
        store.set_bug(b, text="What is the bug?\nthe game freezes as soon as you open wild brawl. Then I have to restart.")
        assert store.patch_line(store.get_bug(b)) == "Wild Brawl Freeze the game: Fixed – the game freezes as soon as you open wild brawl.", store.patch_line(store.get_bug(b))
        store.set_bug(b, text_en="The UI freezes in Wild Brawl")
        assert store.patch_line(store.get_bug(b)) == "Wild Brawl Freeze the game: Fixed – UI freezes in Wild Brawl." or \
            store.patch_line(store.get_bug(b)) == "Wild Brawl Freeze the game: Fixed – the UI freezes in Wild Brawl.", store.patch_line(store.get_bug(b))
        store.set_bug(b, dev_state="fixed", dev_note="wild brawl no longer freezes the game")
        assert store.patch_line(store.get_bug(b)) == "Wild Brawl Freeze the game: Wild brawl no longer freezes the game."
        store.set_bug(b, fix_note="Wild Brawl: opening it no longer freezes the game")
        assert store.patch_line(store.get_bug(b)) == "Wild Brawl: opening it no longer freezes the game", "a whole line as written"
        store.set_bug(b, fix_note="Opening Wild Brawl no longer freezes the game")
        assert store.patch_line(store.get_bug(b)) == "Wild Brawl Freeze the game: Opening Wild Brawl no longer freezes the game."
        store.set_bug(x, summary="Bear Trap: Fixed slow marches"); assert store.patch_line(store.get_bug(x)) == "Bear Trap: Fixed slow marches"
        assert store.patch_split("Arena: Player cards now refresh.") == ("Arena", "Player cards now refresh.")
        assert store.patch_split("No topic here") == (None, "No topic here")
        r = await c.put(f"/api/patchnotes/line/{a}", headers=H, json={"line": "Login: Fixed logging in over WiFi."})
        assert (await r.json())["line"] == "Login: Fixed logging in over WiFi."
        assert "#" not in j["text"] and "**" not in j["text"]

        # publish: Discord post (with numbers) + launcher text in the admin channel; the fix is dated; no doubles
        r = await c.post("/api/patchnotes/publish", headers=H, json={"title": "Maintenance fixes – 22 Dec 2026"})
        assert r.status == 200 and (await r.json())["count"] == 2
        emb = " ".join(e.description for e in patch_ch.sent[-1][1]["embeds"])
        e0 = patch_ch.sent[-1][1]["embeds"][0]
        assert e0.title == "🛠️ Bug Fixes & Patch Notes" and "#" not in emb, emb
        assert emb.splitlines() == ["• **Login:** Fixed logging in over WiFi.", "• **Wild Brawl Freeze the game:** Opening Wild Brawl no longer freezes the game."], emb
        assert patch_ch.sent[-1][1]["embeds"][-1].footer.text.startswith("Maintenance fixes – 22 Dec 2026 · ")
        head, body = admin_ch.sent[-2][0], admin_ch.sent[-1][0]
        assert "for the game launcher" in head and "Copy Text" in head
        assert body == "1. 🛠️ Bug Fixes & Patch Notes\n   * Login: Fixed logging in over WiFi.\n   * Wild Brawl Freeze the game: Opening Wild Brawl no longer freezes the game.", body
        # deleted by mistake: post the same patch notes again – same lines, nothing marked again, no launcher text
        hist = (await (await c.get("/api/patchnotes", headers=H)).json())["history"]
        n_sent, n_adm, n_hist = len(patch_ch.sent), len(admin_ch.sent), len(hist)
        r = await c.post(f"/api/patchnotes/{hist[0]['id']}/repost", headers=H, json={})
        assert r.status == 200 and (await r.json())["count"] == 2, await r.text()
        assert len(patch_ch.sent) == n_sent + 1 and len(admin_ch.sent) == n_adm
        assert patch_ch.sent[-1][1]["embeds"][0].description == patch_ch.sent[-2][1]["embeds"][0].description
        assert len((await (await c.get("/api/patchnotes", headers=H)).json())["history"]) == n_hist
        assert any("posted again" in x["text"] for x in store.db.execute("SELECT text FROM logs").fetchall())
        assert (await c.post("/api/patchnotes/999/repost", headers=H, json={})).status in (400, 404, 409)
        assert store.get_bug(a)["fixed_version"] == store.patch_date() and "version" not in body.lower()
        r = await c.post("/api/patchnotes/publish", headers=H, json={}); assert r.status == 400
        j = await (await c.get("/api/patchnotes", headers=H)).json()
        assert j["unreleased"] == [] and j["text"] == "" and j["history"][0]["text"] == body
        assert (await c.put(f"/api/patchnotes/line/{a}", headers=H, json={"line": "late"})).status == 409

    store.set_cfg("patch_window_hours", 0)        # the rest runs on made-up dates: every fix not posted yet counts
    # automatic off → nothing posted, but the admins get the waiting fixes with a "Post patch notes" button
    c1 = bug("Bear trap rally warning missing")
    n, na = len(patch_ch.sent), len(admin_ch.sent)
    await bot.patch_auto_check(at(2026, 12, 22, 2, 59)); assert len(admin_ch.sent) == na, "not before the maintenance"
    await bot.patch_auto_check(at(2026, 12, 22, 3, 0)); assert len(patch_ch.sent) == n
    note, kw = admin_ch.sent[-1]
    assert len(admin_ch.sent) == na + 1 and "1 fixed bug ready for patch notes" in note and "automatic posting is off" in note
    assert f"• Bear trap rally warning missing (#{c1})" in note
    view = kw["view"]; assert isinstance(view, bot.PatchReadyView) and view.children[0].custom_id == "patch:post"
    await bot.patch_auto_check(at(2026, 12, 22, 5, 0)); assert len(admin_ch.sent) == na + 1, "asked once a day"
    assert bot.get_raw("patch_ready_msg") == "555:1", "remembered, so it can be closed once posted"
    pm = MagicMock(); pm.edit = AsyncMock(); admin_ch.get_partial_message = lambda mid: pm
    bot.bot.get_channel = lambda cid: admin_ch if cid == 555 else None
    # a moderator can't press it; an admin posts them
    def press(admin):
        it = MagicMock(); it.user.display_name = "Kasper"; it.user.id = 7
        it.response.send_message = AsyncMock(); it.response.defer = AsyncMock(); it.followup.send = AsyncMock()
        it.message.content = note; it.message.edit = AsyncMock()
        bot.is_admin = lambda u: admin
        return it
    it = press(False); await view.children[0].callback(it)
    assert it.response.send_message.call_args[0][0] == "Admins only." and len(patch_ch.sent) == n
    it = press(True); await view.children[0].callback(it)
    assert pm.edit.call_args.kwargs["view"] is None and "Patch notes posted by Kasper" in pm.edit.call_args.kwargs["content"]
    assert bot.get_raw("patch_ready_msg") == "", "closed: no stale list with a button left behind"
    assert len(patch_ch.sent) == n + 1 and "Bear trap rally warning missing" in patch_ch.sent[-1][1]["embeds"][0].description
    assert "✅ Posted by Kasper" in it.message.edit.call_args[1]["content"] and it.message.edit.call_args[1]["view"] is None
    assert "Posted 1 fixed bug" in it.followup.send.call_args[0][0]
    it = press(True); await view.children[0].callback(it)           # pressed again: nothing left
    assert "no fixed bugs waiting" in it.followup.send.call_args[0][0] and len(patch_ch.sent) == n + 1
    # nothing waiting → no message
    await bot.patch_auto_check(at(2026, 12, 23, 3, 0)); assert len(admin_ch.sent) == na + 1 + 2, "only the launcher text"
    n = len(patch_ch.sent)
    c1 = bug("Bear trap rally warning missing")
    store.set_cfg("patch_auto", True)
    await bot.patch_auto_check(at(2026, 12, 23, 2, 59)); assert len(patch_ch.sent) == n, "not before 03:00 UTC"
    await bot.patch_auto_check(at(2026, 12, 23, 3, 1)); assert len(patch_ch.sent) == n + 1, "posts at 03:00 UTC"
    assert any("Bear trap rally warning missing" in e.description for e in patch_ch.sent[-1][1]["embeds"])
    assert "Bear trap rally warning missing" in admin_ch.sent[-1][0]
    c2 = bug("Fixed later the same day")
    await bot.patch_auto_check(at(2026, 12, 23, 3, 2)); await bot.patch_auto_check(at(2026, 12, 23, 20, 0))
    assert len(patch_ch.sent) == n + 1, "once a day"
    await bot.patch_auto_check(at(2026, 12, 24, 3, 0))
    assert len(patch_ch.sent) == n + 2 and "Fixed later the same day" in patch_ch.sent[-1][1]["embeds"][0].description
    assert "Bear trap" not in patch_ch.sent[-1][1]["embeds"][0].description, "each fix announced once"
    # a day without fixes: nothing posted, noted in the log
    await bot.patch_auto_check(at(2026, 12, 25, 3, 0)); assert len(patch_ch.sent) == n + 2
    assert any("nothing posted at 03:00 UTC" in r["text"] for r in store.db.execute("SELECT text FROM logs").fetchall())
    # the bot was offline at 03:00: posts when it's back within 6 hours, not later
    bug("After an outage")
    await bot.patch_auto_check(at(2026, 12, 26, 9, 30)); assert len(patch_ch.sent) == n + 2, "more than 6 h late: skip"
    await bot.patch_auto_check(at(2026, 12, 27, 8, 0)); assert len(patch_ch.sent) == n + 3
    # another time; no patch notes channel → the admins are told
    store.set_cfg("patch_hour_utc", 4); store.set_cfg("patch_minute_utc", 30)
    bug("No channel")
    chans.pop("patchnotes_channel_id")
    await bot.patch_auto_check(at(2026, 12, 28, 4, 29)); assert not alerts.sent
    await bot.patch_auto_check(at(2026, 12, 28, 4, 31)); assert alerts.sent and "couldn't be posted" in alerts.sent[-1][0]
    print("patch auto ok")


asyncio.run(main())
