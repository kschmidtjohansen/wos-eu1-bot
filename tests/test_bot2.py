import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, types
from unittest.mock import MagicMock, AsyncMock
sys.path.insert(0, (ROOT + ''))
import discord, store, bot as B

B.asyncio.sleep = AsyncMock()
mod_channel = MagicMock(); sent = MagicMock(); sent.id = 555; sent.add_reaction = AsyncMock()
mod_channel.send = AsyncMock(return_value=sent)
admin_channel = MagicMock(); admin_channel.send = AsyncMock(return_value=MagicMock(id=777, add_reaction=AsyncMock()))
chans = {3: mod_channel, 4: admin_channel}
B.bot.get_channel = lambda i: chans.get(i)
store.set_cfg("mod_channel_id", 3); store.set_cfg("ticket_details_required", False)
USER = 42; THREAD = 1000
store.db.execute("INSERT INTO tickets (thread_id, user_id) VALUES (?,?)", (THREAD, USER)); store.db.commit()

def thread(tid=THREAD):
    t = MagicMock(); t.id = tid; t.send = AsyncMock(); t.delete = AsyncMock(); t.edit = AsyncMock(); t.add_user = AsyncMock()
    t.get_partial_message = MagicMock(return_value=MagicMock(edit=AsyncMock())); return t
def interaction(t, msg, uid=USER):
    i = MagicMock(); i.channel = t; i.channel_id = t.id; i.message = msg
    i.user = MagicMock(spec=discord.Member); i.user.id = uid; i.user.display_name = "Mira"; i.user.guild.filesize_limit = 10_000_000
    i.response.send_message = AsyncMock(); i.response.defer = AsyncMock(); i.response.edit_message = AsyncMock(); return i

async def main():
    t = thread()
    att = MagicMock(); att.filename = "s.png"; att.size = 1000; att.to_file = AsyncMock(return_value=MagicMock())
    draft = MagicMock(); draft.id = 77; draft.author.id = USER; draft.channel = t
    draft.content = "The chest vanishes. No idea why. It should stay."; draft.attachments = [att]
    preview = MagicMock(); preview.id = 88; preview.edit = AsyncMock(); preview.embeds = [B.preview_embed(draft.content, [att])]
    draft.reply = AsyncMock(return_value=preview)
    await B.handle_ticket_message(draft)
    assert store.get_ticket(THREAD)["state"] == "preview"
    view = B.PreviewView()
    # Submit while mod channel is missing -> graceful failure, state back to preview
    store.set_cfg("mod_channel_id", None)
    t.fetch_message = AsyncMock(return_value=draft)
    await view.submit.callback(interaction(t, preview))
    assert store.get_ticket(THREAD)["state"] == "preview" and t.delete.await_count == 0 and store.get_bug(1) is None
    assert any(l["kind"] == "system" for l in store.query_logs()[0])
    store.set_cfg("mod_channel_id", 3)
    # Submit ok; investigate toggle off -> only 2 reactions
    store.set_cfg("investigate_enabled", False)
    await view.submit.callback(interaction(t, preview))
    bug = store.get_bug(1); assert bug and bug["created_at"] and bug["msg_id"] == 555
    assert sent.add_reaction.await_count == 2 and t.delete.await_count == 1
    assert store.query_logs(kind="bug")[1] == 1
    # delete_ticket_on_close off -> archive instead
    store.set_cfg("investigate_enabled", True); store.set_cfg("delete_ticket_on_close", False)
    store.db.execute("INSERT INTO tickets (thread_id, user_id, state, draft_msg_id, preview_msg_id) VALUES (3000,?, 'preview', 77, 88)", (USER,)); store.db.commit()
    t3 = thread(3000); t3.fetch_message = AsyncMock(return_value=draft)
    await B.PreviewView().submit.callback(interaction(t3, preview))
    assert t3.delete.await_count == 0 and t3.edit.await_count == 1
    print("submit paths ok")

    # open_ticket gating
    ch = MagicMock(); ch.send = AsyncMock(); ch.create_thread = AsyncMock(return_value=thread(4000))
    member = MagicMock(spec=discord.Member); member.id = 50; member.mention = "<@50>"; member.display_name = "Jonas"
    store.set_cfg("bugs_enabled", False); await B.open_ticket(member, ch)
    assert "turned off" in ch.send.call_args.args[0] and ch.create_thread.await_count == 0
    store.set_cfg("bugs_enabled", True); store.set_cfg("mod_channel_id", None); await B.open_ticket(member, ch)
    assert "isn't fully set up" in ch.send.call_args.args[0]
    store.set_cfg("mod_channel_id", 3)
    store.set_cfg("report_cooldown_minutes", 10)
    store.db.execute("INSERT INTO bug_reports (reporter_id, text, created_at) VALUES (50,'x',?)", (int(time.time()) - 120,)); store.db.commit()
    await B.open_ticket(member, ch); assert "wait 8 more" in ch.send.call_args.args[0], ch.send.call_args
    store.set_cfg("report_cooldown_minutes", 0)
    B.get_open_ticket_thread = AsyncMock(return_value=None)
    await B.open_ticket(member, ch); assert ch.create_thread.await_count == 1
    print("ticket gating ok")

    # mod handling: pass without admin channel, then with
    store.db.execute("INSERT INTO bug_reports (reporter_id, text, msg_id, created_at) VALUES (60,'bug text',900,?)", (int(time.time()),)); store.db.commit()
    rid = store.db.execute("SELECT id FROM bug_reports WHERE msg_id=900").fetchone()["id"]
    modc = MagicMock(); modc.send = AsyncMock()
    fetched = MagicMock(); fetched.attachments = []; fetched.edit = AsyncMock(); fetched.clear_reactions = AsyncMock()
    modc.get_partial_message = MagicMock(return_value=MagicMock(remove_reaction=AsyncMock(), fetch=AsyncMock(return_value=fetched)))
    chans[3] = modc
    payload = types.SimpleNamespace(channel_id=3, message_id=900, user_id=1, emoji=discord.PartialEmoji(name="✅"), member=MagicMock(spec=discord.Member))
    payload.member.display_name = "Sofie"; payload.member.id = 1; payload.member.roles = [types.SimpleNamespace(id=B.MOD_ROLE_ID)]
    B.dm = AsyncMock()
    await B.handle_mod(payload, "✅"); assert store.get_bug(rid)["status"] == "new" and "admin channel" in modc.send.call_args.args[0]
    store.set_cfg("admin_channel_id", 4)
    await B.handle_mod(payload, "✅"); assert store.get_bug(rid)["status"] == "passed" and admin_channel.send.await_count == 1
    assert store.query_logs(kind="mod")[1] == 1
    print("mod flow ok")

    # panel publish: edits in place when same channel
    pch = MagicMock(spec=discord.TextChannel); pch.id = 7; pch.name = "report-here"
    pch.permissions_for = lambda me: types.SimpleNamespace(view_channel=True, send_messages=True, embed_links=True, add_reactions=True, read_message_history=True, manage_messages=True)
    pch.guild.me = object()
    newmsg = MagicMock(); newmsg.id = 321; newmsg.add_reaction = AsyncMock(); newmsg.edit = AsyncMock(); newmsg.clear_reactions = AsyncMock()
    pch.send = AsyncMock(return_value=newmsg); pch.fetch_message = AsyncMock(return_value=newmsg)
    chans[7] = pch
    m = await B.publish_panel("Title", "Text", 7)
    assert pch.send.await_count == 1 and store.get_raw("panel_msg_id") == "321" and store.cfg("report_channel_id") == 7 and B.bot.panel_msg_id == 321
    await B.publish_panel("Title2", "Text2", 7)
    assert pch.send.await_count == 1 and newmsg.edit.await_count == 1 and store.cfg("panel_title") == "Title2"   # edited, not re-posted
    pch.permissions_for = lambda me: types.SimpleNamespace(view_channel=True, send_messages=False, embed_links=True, add_reactions=True, read_message_history=True, manage_messages=True)
    try: await B.publish_panel("a", "b", 7); assert False
    except ValueError as e: assert "Send Messages" in str(e)
    assert "view" in pch.send.call_args.kwargs and newmsg.add_reaction.await_count == 0   # buttons instead of reactions
    print("panel ok")

    # profile
    B.bot._connection = MagicMock()
    print("all bot tests passed")
asyncio.run(main())
