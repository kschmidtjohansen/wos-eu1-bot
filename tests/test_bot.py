import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio
from unittest.mock import MagicMock, AsyncMock
sys.path.insert(0, (ROOT + ''))
import discord, bot as B

B.asyncio.sleep = AsyncMock()           # skip the waits
mod_channel = MagicMock(); sent = MagicMock(); sent.id = 555; sent.add_reaction = AsyncMock()
mod_channel.send = AsyncMock(return_value=sent)
B.bot.get_channel = MagicMock(return_value=mod_channel)
B.set_cfg("mod_channel_id", 5)

USER = 42; THREAD = 1000
B.db.execute("INSERT INTO tickets (thread_id, user_id) VALUES (?,?)", (THREAD, USER)); B.db.commit()

def thread():
    t = MagicMock(); t.id = THREAD
    t.send = AsyncMock(); t.delete = AsyncMock(); t.edit = AsyncMock()
    t.get_partial_message = MagicMock(return_value=MagicMock(edit=AsyncMock()))
    return t

def interaction(t, msg, user_id=USER):
    i = MagicMock(); i.channel = t; i.channel_id = THREAD; i.message = msg
    i.user = MagicMock(spec=discord.Member); i.user.id = user_id; i.user.display_name = "Mira"; i.user.guild.filesize_limit = 10_000_000
    i.response.send_message = AsyncMock(); i.response.defer = AsyncMock(); i.response.edit_message = AsyncMock()
    return i

async def main():
    t = thread()
    # 1. player sends answers -> preview
    att = MagicMock(); att.filename = "shot.png"; att.size = 1000; att.to_file = AsyncMock(return_value=MagicMock())
    draft = MagicMock(); draft.id = 77; draft.author.id = USER; draft.channel = t
    draft.content = "The chest vanishes.\nNo idea why.\nIt should stay."; draft.attachments = [att]
    preview = MagicMock(); preview.id = 88; preview.embeds = [B.preview_embed(draft.content, [att])]; preview.edit = AsyncMock()
    draft.reply = AsyncMock(return_value=preview)
    await B.handle_ticket_message(draft)
    row = B.get_ticket(THREAD); assert row["state"] == "preview" and row["draft_msg_id"] == 77 and row["preview_msg_id"] == 88, dict(row)
    print("1 preview ok")

    # 2. checks
    view = B.PreviewView()
    assert await view.interaction_check(interaction(t, preview)) is True
    assert await view.interaction_check(interaction(t, preview, user_id=99)) is False
    other = MagicMock(); other.id = 1
    assert await view.interaction_check(interaction(t, other)) is False
    print("2 checks ok")

    # 3. Edit -> state waiting, old text shown
    i = interaction(t, preview)
    await view.edit.callback(i)
    assert B.get_ticket(THREAD)["state"] == "waiting"
    embeds = t.send.call_args.kwargs["embeds"]; assert len(embeds) == 2 and "The chest vanishes" in embeds[1].description
    print("3 edit ok")

    # 4. send again -> new preview, then Submit (area and title are required before sending)
    await B.handle_ticket_message(draft)
    B.set_ticket(THREAD, area="City", title="The chest vanishes")
    assert B.get_ticket(THREAD)["state"] == "preview"
    t.fetch_message = AsyncMock(return_value=draft)
    i = interaction(t, preview)
    await view.submit.callback(i)
    bug = B.get_bug(1); assert bug and bug["text"].startswith("The chest") and bug["reporter_id"] == USER and bug["msg_id"] == 555
    assert mod_channel.send.await_count == 1 and sent.add_reaction.await_count == 3
    assert t.delete.await_count == 1 and B.get_ticket(THREAD)["closed"] == 1
    print("4 submit ok ->", B.bug_embed(bug).title)

    # 5. Delete path on a fresh ticket
    B.db.execute("INSERT INTO tickets (thread_id, user_id, state, preview_msg_id) VALUES (2000,?, 'preview', 88)", (USER,)); B.db.commit()
    t2 = thread(); t2.id = 2000
    i = interaction(t2, preview); i.channel_id = 2000
    await B.PreviewView().delete.callback(i)
    assert t2.delete.await_count == 1 and B.get_ticket(2000)["closed"] == 1
    assert mod_channel.send.await_count == 1   # nothing sent to mods
    print("5 delete ok")

asyncio.run(main())
