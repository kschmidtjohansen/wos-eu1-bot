import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, json
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime, timedelta, timezone
import discord
import bot, store

class Chan:
    def __init__(self, name="alerts"):
        self.name, self.sent, self.id = name, [], 555
        self.guild = MagicMock()
    async def send(self, content=None, **k):
        m = MagicMock(); m.id = 9000 + len(self.sent); m.content = content
        self.sent.append((content, k)); return m
    def get_partial_message(self, mid):
        m = MagicMock(); m.edit = AsyncMock(); m.delete = AsyncMock(); self.last = m; return m

def add(text, summary, status="new", reporter=1, area="City", ago=0):
    c = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,summary,status,area) VALUES (?,?,?,?,?,?)",
                         (reporter, text, int(time.time()) - ago, summary, status, area)); store.db.commit(); return c.lastrowid

def member(uid, name, mod=False, timed=None):
    m = MagicMock(spec=discord.Member); m.id, m.display_name, m.bot = uid, name, False
    r = MagicMock(); r.id = bot.MOD_ROLE_ID if mod else 1
    m.roles = [r]; m.timeout = AsyncMock(); m.ban = AsyncMock(); m.timed_out_until = timed
    m.guild_permissions = MagicMock(administrator=False)
    return m

async def main():
    al, adm = Chan(), Chan("admin")
    bot.chan = lambda k: {"alerts_channel_id": al, "admin_channel_id": adm}.get(k)
    bot.dm = AsyncMock(); dms = bot.dm
    bot.safe_refresh_board = AsyncMock(); bot.sync_bug_messages = AsyncMock()

    # ---------------- spike
    store.set_cfg("spike_count", 3)
    ids = [add(f"bank broken {i}", f"Bank broken {i}", reporter=i) for i in range(2)]
    assert not await bot.check_spike(store.get_bug(ids[-1]))
    ids.append(add("bank broken again", "Bank broken", reporter=9)); store.set_bug(ids[2], duplicate_of=ids[0], status="rejected")
    add("old one", "Old", ago=7200)                              # outside the hour
    add("heroes", "Heroes", area="Heroes")
    assert await bot.check_spike(store.get_bug(ids[-1]))
    txt, kw = al.sent[-1]
    assert "3 bug reports about “City”" in txt and f"<@&{bot.ADMIN_ROLE_ID}>" in txt
    cids = [c.custom_id for c in kw["view"].children]; assert cids[0] == f"spike:known:{ids[0]}", cids
    n = len(al.sent); add("bank 4", "Bank 4"); assert not await bot.check_spike(store.get_bug(ids[0])) and len(al.sent) == n   # one alert per area
    sp = bot.active_spikes(); assert sp[0]["count"] == 4 and sp[0]["bug"] == ids[0] and not sp[0]["known"]
    it = MagicMock(); it.user = member(5, "Mod", mod=True); it.data = {"custom_id": cids[0]}; it.response.defer = AsyncMock(); it.message.edit = AsyncMock(); it.message.content = txt
    it.response.send_message = AsyncMock()
    await bot.handle_spike_button(it)   # a new bug can't become a known issue yet
    assert store.get_bug(ids[0])["public"] == 0 and "accepted" in it.response.send_message.call_args.args[0]
    store.set_bug(ids[0], status="passed")
    await bot.handle_spike_button(it)
    assert store.get_bug(ids[0])["public"] == 1 and bot.active_spikes()[0]["known"]
    bot.spike_dismiss("City"); assert bot.active_spikes() == []

    # ---------------- message reports
    msg = MagicMock(); msg.id, msg.content = 777, "you are all idiots"; msg.author = member(20, "Rude"); msg.attachments = []
    msg.channel.id, msg.channel.name = 31, "general"
    async def hist(**k):
        for t in ("hi", "hello"):
            m = MagicMock(); m.author.display_name = "X"; m.content = t; m.created_at = datetime.now(timezone.utc); yield m
    msg.channel.history = hist
    r, new = await bot.file_msg_report(member(21, "Ann"), msg, "insult")
    assert new and r["status"] == "open" and len(json.loads(r["context"])) == 2 and al.sent[-1][1]["embed"].title.startswith("🚩")
    r2, new2 = await bot.file_msg_report(member(22, "Bob"), msg, "")
    assert not new2 and r2["id"] == r["id"] and len(json.loads(r2["reporters"])) == 2
    assert store.reports_by(21, 600) == 1 and store.open_counts()["reports"] == 1
    g = MagicMock(); target = member(20, "Rude"); g.get_member = lambda i: target if i == 20 else None
    ch = Chan("general"); g.get_channel_or_thread = lambda i: ch
    bot.bot.get_guild = lambda i: g
    store.put_raw("giftcodes_site_url", ""); store.set_cfg("giftcodes_site_url", "http://x.test/bugs/")
    out = await bot.act_on_report(r, "warn", 5, "Mod")
    assert out["status"] == "actioned" and "warned (1 active)" in out["action"].lower() and store.active_warnings(20) == 1, out["action"]
    ch.last.delete.assert_awaited()
    try:
        await bot.act_on_report(store.get_msg_report(r["id"]), "dismiss", 5, "Mod"); assert False
    except ValueError: pass
    msg.id = 778; r3, _ = await bot.file_msg_report(member(21, "Ann"), msg, "")
    out = await bot.act_on_report(r3, "timeout", 5, "Mod", minutes=30)
    target.timeout.assert_awaited(); assert "timed out for 30 min" in out["action"]
    assert any("appeal.html" in str(c.args[1]) for c in dms.await_args_list), dms.await_args_list
    msg.id = 779; r4, _ = await bot.file_msg_report(member(21, "Ann"), msg, "")
    assert (await bot.act_on_report(r4, "dismiss", 5, "Mod"))["status"] == "dismissed" and store.open_counts()["reports"] == 0

    # ---------------- appeals
    target.timed_out_until = datetime.now(timezone.utc) + timedelta(minutes=20)
    info = await bot.appeal_case(20); assert info["kind"] == "timeout" and info["case"]["minutes"] == 30
    try:
        await bot.submit_appeal(20, "Rude", "short"); assert False
    except ValueError: pass
    a = await bot.submit_appeal(20, "Rude", "I am sorry, it was a joke between friends and I will not do it again.")
    assert a["status"] == "open" and a["kind"] == "timeout" and store.open_counts()["appeals"] == 1
    try:
        await bot.submit_appeal(20, "Rude", "Second appeal for the very same timeout, please."); assert False
    except ValueError as e: assert "already" in str(e)
    a = await bot.decide_appeal(a, True, "ok, first time", 5, "Mod", admin=False)
    assert a["status"] == "accepted"; assert target.timeout.await_args.args[0] is None
    # ban appeal: admins only
    async def fetch_ban(o):
        b = MagicMock(); b.reason = "spam"; return b
    g.get_member = lambda i: None; g.fetch_ban = fetch_ban; g.unban = AsyncMock()
    assert (await bot.appeal_case(30))["kind"] == "ban"
    b = await bot.submit_appeal(30, "Spammer", "Please unban me, my account was hacked last week.")
    assert b["case_reason"] == "spam"
    try:
        await bot.decide_appeal(b, True, None, 5, "Mod", admin=False); assert False
    except ValueError as e: assert "admins" in str(e)
    b = await bot.decide_appeal(b, False, "no", 7, "Admin", admin=True); assert b["status"] == "declined"; g.unban.assert_not_awaited()
    async def nob(o): raise discord.NotFound(MagicMock(status=404), "x")
    g.fetch_ban = nob; assert await bot.appeal_case(31) is None

    # ---------------- raid mode
    store.set_cfg("raid_joins", 3); store.set_cfg("raid_minutes", 5)
    assert not await bot.raid_join(member(40, "a")) and not await bot.raid_join(member(41, "b"))
    assert await bot.raid_join(member(42, "c")) and store.raid_state()["active"]
    assert f"<@&{bot.MOD_ROLE_ID}>" in al.sent[-1][0] and "Raid mode is ON" in al.sent[-1][0]
    assert await bot.raid_join(member(43, "d")) and len(store.raid_state()["joins"]) == 4
    store.put_raw("access", json.dumps({"member_role": "99"}))
    gi = MagicMock(); gi.user = member(43, "d"); gi.guild = MagicMock(); gi.guild.get_role = lambda i: MagicMock()
    gi.data = {"custom_id": "gate:ios"}; gi.response.send_message = AsyncMock(); gi.locale = "en-US"
    await bot.handle_gate(gi); assert "checking new members" in gi.response.send_message.await_args.args[0]
    store.set_cfg("raid_auto_lift_minutes", 0); await bot.raid_tick(); assert store.raid_state()["active"]
    st = await bot.lift_raid("Mod", 5); assert not st["active"] and st["ended"]
    st = await bot.start_raid("Admin", 7); assert st["active"] and "switched ON by Admin" in al.sent[-1][0]
    store.set_cfg("raid_auto_lift_minutes", 1); d = store.raid_state(); d["since"] -= 120; store.save_raid(d)
    await bot.raid_tick(); assert not store.raid_state()["active"]

    # ---------------- developer page
    tok = store.dev_link_new(); assert store.dev_link_ok(tok) and not store.dev_link_ok("x") and not store.dev_link_ok("")
    tok2 = store.dev_link_new(); assert not store.dev_link_ok(tok) and store.dev_link_ok(tok2)
    bot.apply_bug_status = AsyncMock(side_effect=lambda r, new, *a, **k: store.set_bug(r["id"], status=new))
    p = add("mine gives nothing", "Mine", status="passed"); store.set_bug(p, admin_msg_id=1)
    r = await bot.dev_update(store.get_bug(p), "working"); assert r["status"] == "being_investigated" and r["dev_state"] == "working"
    try:
        await bot.dev_update(r, "need_info"); assert False
    except ValueError: pass
    r = await bot.dev_update(r, "need_info", note="Which mine level?")
    assert r["dev_note"] == "Which mine level?" and "need more info on bug" in adm.sent[-1][0]
    r = await bot.dev_update(r, "fixed", version="1.4.2"); assert r["status"] == "fixed" and r["fixed_version"] == "1.4.2" and r["dev_version"] == "1.4.2"
    try:
        await bot.dev_update(store.get_bug(ids[1]), "working"); assert False     # not with the admins
    except ValueError: pass
    store.dev_link_off(); assert not store.dev_link_ok(tok2)
    print("staff queue ok")
asyncio.run(main())
