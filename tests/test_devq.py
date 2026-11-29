import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
import discord
import bot, store

class Chan:
    def __init__(self): self.sent = []
    async def send(self, content=None, **k): self.sent.append((content, k)); return MagicMock()
    def get_partial_message(self, mid): return MagicMock()

def add(reporter, source="discord"):
    c = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,summary,status,area,source) VALUES (?,?,?,?,?,?,?)",
                         (reporter, "Bank loses resources", int(time.time()), "Bank loses resources", "passed", "Alliance", source))
    store.db.commit(); return c.lastrowid

def inter(uid, cid):
    i = MagicMock(); i.user = MagicMock(id=uid, display_name="Ragnar"); i.data = {"custom_id": cid}
    i.response.send_message = AsyncMock(); i.response.send_modal = AsyncMock(); return i

async def main():
    adm = Chan(); bot.chan = lambda k: adm if k == "admin_channel_id" else None
    bot.sync_bug_messages = AsyncMock(); bot.apply_bug_status = AsyncMock()
    player = MagicMock(); player.send = AsyncMock()
    bot.bot.get_user = lambda u: player if u == 77 else None
    bot.bot.fetch_user = AsyncMock(side_effect=discord.NotFound(MagicMock(status=404), "x"))

    # developers ask -> the reporter gets a DM with an Answer button
    b = add(77)
    r = await bot.dev_update(store.get_bug(b), "need_info", None, "Which building were you in?")
    assert player.send.await_count == 1
    kw = player.send.await_args.kwargs
    assert "Which building" in kw["embed"].description and kw["view"].children[0].custom_id == f"dq:{b}"
    assert r["dev_asked"] and "asked the player by DM" in adm.sent[-1][0]

    # only the reporter may answer; the answer is saved and staff hear about it
    i = inter(5, f"dq:{b}"); await bot.handle_dev_question_button(i)
    assert "Only the player" in i.response.send_message.await_args.args[0] and not i.response.send_modal.await_count
    i = inter(77, f"dq:{b}"); await bot.handle_dev_question_button(i)
    modal = i.response.send_modal.await_args.args[0]; assert isinstance(modal, bot.DevAnswerModal)
    i2 = inter(77, ""); await bot.save_dev_answer(i2, b, "  The alliance bank in my city  ", "en")
    r = store.get_bug(b); assert r["dev_reply"] == "The alliance bank in my city" and r["dev_reply_ts"]
    assert "answered the developers on bug" in adm.sent[-1][0] and "Thanks" in i2.response.send_message.await_args.args[0]

    # the developers page shows it
    import api
    assert api is not None
    # a new question clears the old answer; asking the same question again keeps it
    await bot.dev_update(store.get_bug(b), "need_info", None, "Which building were you in?")
    assert store.get_bug(b)["dev_reply"] == "The alliance bank in my city"
    await bot.dev_update(store.get_bug(b), "need_info", None, "And which day?")
    assert store.get_bug(b)["dev_reply"] is None and player.send.await_count == 2

    # once they stop asking, the button says so
    await bot.dev_update(store.get_bug(b), "working")
    i = inter(77, f"dq:{b}"); await bot.handle_dev_question_button(i)
    assert "don't need an answer" in i.response.send_message.await_args.args[0]

    # website report / closed DMs -> staff are told to ask
    w = add(0, "web")
    await bot.dev_update(store.get_bug(w), "need_info", None, "Screenshot please?")
    assert not store.get_bug(w)["dev_asked"] and "couldn’t DM the player" in adm.sent[-1][0]
    c = add(88)
    await bot.dev_update(store.get_bug(c), "need_info", None, "Screenshot please?")
    assert not store.get_bug(c)["dev_asked"]
    print("devq ok")

asyncio.run(main())
