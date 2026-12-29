import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store, api, translate
from aiohttp.test_utils import TestClient, TestServer
calls = []
async def fake_text(t, target):
    calls.append((t, target))
    return ("[" + target + "] " + t, "da" if "fejl" in t else "en")
translate.text = fake_text
translate.key = lambda: "k"
edits = []
class Ch:
    id = 3
    def get_partial_message(self, mid):
        m = MagicMock()
        async def ed(**k): edits.append((mid, k))
        m.edit = ed; return m
ch = Ch(); bot.chan = lambda k: ch
def bug(text, msg, admin=None, status="new"):
    c = store.db.execute("INSERT INTO bug_reports (reporter_id, text, created_at, summary, status, msg_id, admin_msg_id) VALUES (1,?,?,?,?,?,?)",
                         (text, int(time.time()), "x", status, msg, admin)); store.db.commit(); return c.lastrowid
def inter(mid, locale="en-US"):
    i = MagicMock(); i.message = MagicMock(); i.message.id = mid; i.message.jump_url = "https://d/x"; i.locale = locale
    i.user = MagicMock(); i.user.id = 5
    i.response.send_message = AsyncMock(); i.response.defer = AsyncMock(); i.followup.send = AsyncMock(); return i
async def main():
    b = bug("Der er en fejl i butikken, prisen er forkert", 901, 951)
    i = inter(901); await bot.handle_translate_button(i)
    e = i.followup.send.call_args.kwargs["embed"]; assert e.description.startswith("[en-us] Der er") and "Bug #" in e.title and i.followup.send.call_args.kwargs["ephemeral"]
    i = inter(951, "de"); await bot.handle_translate_button(i)   # admin copy works too
    assert "[de]" in i.followup.send.call_args.kwargs["embed"].description
    bug("The shop is broken", 902); i = inter(902); await bot.handle_translate_button(i)
    assert "already" in i.followup.send.call_args.args[0].lower()
    s = store.db.execute("INSERT INTO suggestions (author_id, text, status, created_at, msg_id) VALUES (2,'Mere fejl bjørne','new',1,903)").lastrowid; store.db.commit()
    i = inter(903); await bot.handle_translate_button(i); assert "Suggestion #" in i.followup.send.call_args.kwargs["embed"].title
    i = inter(999); await bot.handle_translate_button(i); assert i.response.send_message.called
    # views
    v = bot.DupView(); assert [c.custom_id for c in v.children] == ["bug:known", "bug:note", "tr:item"]
    v = bot.DupView("confirm", 4); assert [c.custom_id for c in v.children] == ["dup:confirm", "bug:known", "bug:note", "tr:item"]
    assert len(bot.DupView("all").children) == 5
    # backfill once
    await bot.add_translate_buttons(); n = len(edits); assert n >= 4, edits
    await bot.add_translate_buttons(); assert len(edits) == n
    # API
    app = api.make_app({}) if hasattr(api, "make_app") else None
    print("discord ok", n)
asyncio.run(main())
