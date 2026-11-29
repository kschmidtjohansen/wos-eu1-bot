import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, types
from unittest.mock import MagicMock, AsyncMock
sys.path.insert(0, (ROOT + ''))
import discord, store, bot as B

def member(uid, name, roles=()):
    m = MagicMock(spec=discord.Member); m.id = uid; m.display_name = name; m.mention = f"<@{uid}>"
    m.roles = [types.SimpleNamespace(id=r) for r in roles]; m.bot = False
    m.guild_permissions = types.SimpleNamespace(administrator=False)
    m.guild = types.SimpleNamespace(id=1, name="WOS Server", member_count=413); return m
def partial(fetched=None):
    p = MagicMock(); p.remove_reaction = AsyncMock(); p.edit = AsyncMock(); p.clear_reaction = AsyncMock(); p.clear_reactions = AsyncMock()
    p.fetch = AsyncMock(return_value=fetched); return p
def chan_with(p):
    c = MagicMock(); c.get_partial_message = MagicMock(return_value=p); c.send = AsyncMock(return_value=MagicMock(id=5, add_reaction=AsyncMock())); return c
def payload(ch, msg, uid, emoji, mem): return types.SimpleNamespace(channel_id=ch, message_id=msg, user_id=uid, emoji=discord.PartialEmoji(name=emoji), member=mem)

async def main():
    B.dm = AsyncMock()
    # ---- admin channel reactions
    store.db.execute("INSERT INTO bug_reports (reporter_id, text, status, msg_id, admin_msg_id, created_at) VALUES (60,'bug','passed',900,901,?)", (int(time.time()),)); store.db.commit()
    rid = store.db.execute("SELECT id FROM bug_reports WHERE admin_msg_id=901").fetchone()["id"]
    ap, mp = partial(), partial()
    admin_ch, mod_ch = chan_with(ap), chan_with(mp)
    chans = {4: admin_ch, 3: mod_ch}; B.bot.get_channel = lambda i: chans.get(i)
    store.set_cfg("mod_channel_id", 3); store.set_cfg("admin_channel_id", 4)
    mod_member, admin_member = member(1, "Sofie", [B.MOD_ROLE_ID]), member(2, "Kasper", [B.ADMIN_ROLE_ID])
    await B.handle_admin(payload(4, 901, 1, "✅", mod_member), "✅")           # moderator is not an admin
    assert store.get_bug(rid)["status"] == "passed"
    await B.handle_admin(payload(4, 901, 2, "🔍", admin_member), "🔍")
    assert store.get_bug(rid)["status"] == "being_investigated"; ap.clear_reaction.assert_awaited(); mp.edit.assert_awaited()
    await B.handle_admin(payload(4, 901, 2, "✅", admin_member), "✅")
    assert store.get_bug(rid)["status"] == "fixed" and ap.clear_reactions.await_count == 1
    await B.handle_admin(payload(4, 901, 2, "❌", admin_member), "❌")           # final: ignored
    assert store.get_bug(rid)["status"] == "fixed"
    assert B.dm.await_count == 2 and "fixed" in B.dm.await_args.args[1]
    # moderators can no longer act on it
    mp2 = partial(MagicMock(attachments=[], edit=AsyncMock(), clear_reactions=AsyncMock())); mod_ch.get_partial_message = MagicMock(return_value=mp2)
    await B.handle_mod(payload(3, 900, 1, "❌", mod_member), "❌"); assert store.get_bug(rid)["status"] == "fixed"
    print("admin reactions ok")

    # ---- suggestions accept / reject
    store.db.execute("INSERT INTO suggestions (author_id, text, msg_id, created_at) VALUES (70,'idea',950,?)", (int(time.time()),))
    store.db.execute("INSERT INTO suggestions (author_id, text, msg_id, created_at) VALUES (71,'idea2',951,?)", (int(time.time()),)); store.db.commit()
    sp = partial(); chans[3] = chan_with(sp); sug_ch = chan_with(partial()); chans[5] = sug_ch; store.set_cfg("suggestions_channel_id", 5)
    player = member(9, "Player")
    await B.handle_suggestion(payload(3, 950, 9, "✅", player), "✅")
    assert store.get_suggestion_by_msg(950)["status"] == "new" and sp.remove_reaction.await_count == 1   # players can't decide
    await B.handle_suggestion(payload(3, 950, 1, "✅", mod_member), "✅")
    assert store.get_suggestion_by_msg(950)["status"] == "accepted" and sp.edit.await_count == 1
    assert sug_ch.send.await_count == 1 and store.get_suggestion_by_msg(950)["public_msg_id"] == 5   # published for everyone
    await B.handle_suggestion(payload(3, 951, 1, "❌", mod_member), "❌")
    assert store.get_suggestion_by_msg(951)["status"] == "new"                       # ❌ first asks the mod for a reason
    sid = store.get_suggestion_by_msg(951)["id"]
    await B.close_with_reason("suggestion", sid, "rejected", "not_now", "", None, 1, "Mod")
    assert store.get_suggestion_by_msg(951)["status"] == "rejected" and sug_ch.send.await_count == 1   # rejected: not published
    await B.handle_suggestion(payload(3, 951, 1, "✅", mod_member), "✅")     # already decided
    assert store.get_suggestion_by_msg(951)["status"] == "rejected"
    st = store.stats()
    assert st["suggestions"] == {"total": 2, "pending": 0, "accepted": 1, "rejected": 1}, st
    assert st["bugs"]["fixed"] == 1 and st["bugs"]["total"] == 1 and st["bugs"]["rejected"] == 0, st
    # new suggestion goes to the MOD channel with accept/reject reactions (no DM)
    mod_msg = MagicMock(id=960, add_reaction=AsyncMock()); chans[3].send = AsyncMock(return_value=mod_msg)
    s = await B.submit_suggestion(player, "more horses")
    assert s["msg_id"] == 960 and s["status"] == "new" and mod_msg.add_reaction.await_count == 2
    store.set_cfg("mod_channel_id", None)
    try: await B.submit_suggestion(player, "x"); assert False
    except B.NotConfigured: pass
    store.set_cfg("mod_channel_id", 3)
    # suggestion tickets: private thread, kind stored, no cooldown
    ch = MagicMock(); th = MagicMock(id=800); th.add_user = AsyncMock(); th.send = AsyncMock(); ch.create_thread = AsyncMock(return_value=th); ch.send = AsyncMock()
    await B.open_ticket(player, ch, "suggestion")
    assert store.get_ticket(800)["kind"] == "suggestion" and "idea-" in ch.create_thread.call_args.kwargs["name"]
    store.set_cfg("suggestions_enabled", False); store.set_ticket(800, closed=1); ch.create_thread.reset_mock()
    await B.open_ticket(player, ch, "suggestion"); assert ch.create_thread.await_count == 0 and "turned off" in ch.send.call_args.args[0]
    store.set_cfg("suggestions_enabled", True)
    print("suggestions ok", st["suggestions"])

    # ---- welcome
    wch = MagicMock(); wch.send = AsyncMock(); chans[6] = wch
    new = member(99, "Mira"); new.bot = False
    assert await B.send_welcome(new) is False                    # off by default
    store.set_cfg("welcome_enabled", True); assert await B.send_welcome(new) is False   # no channel yet
    store.set_cfg("welcome_channel_id", 6)
    assert await B.send_welcome(new) is True
    text = wch.send.call_args.args[0]; assert "<@99>" in text and "WOS Server" in text and "#413" in text, text
    kw = wch.send.call_args.kwargs; assert kw["allowed_mentions"].users == [new]
    store.set_cfg("welcome_message", "Hi {username}, welcome to {server}!")       # no {user} -> still tagged
    await B.send_welcome(new); assert wch.send.call_args.args[0] == "<@99> Hi Mira, welcome to WOS Server!"
    await B.bot.on_member_join(new)
    assert store.query_logs(kind="welcome")[1] >= 1
    bot_member = member(100, "SomeBot"); bot_member.bot = True; n = wch.send.await_count
    await B.bot.on_member_join(bot_member); assert wch.send.await_count == n      # bots are not welcomed
    try: store.set_cfg("welcome_message", "   "); assert False
    except ValueError: pass
    # slash command: preview shows rendered text, only admins
    inter = MagicMock(); inter.user = admin_member; inter.response.send_message = AsyncMock()
    await B.welcome_toggle.callback(inter, False); assert store.cfg("welcome_enabled") is False
    inter2 = MagicMock(); inter2.user = player; inter2.response.send_message = AsyncMock()
    await B.welcome_toggle.callback(inter2, True); assert store.cfg("welcome_enabled") is False and "Admins only" in inter2.response.send_message.call_args.args[0]
    print("welcome ok; commands:", [c.name for c in B.welcome.commands])
asyncio.run(main())
