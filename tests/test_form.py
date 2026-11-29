import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import bot, store
NS = types.SimpleNamespace
def inter(uid=5, locale="en-US"):
    i = MagicMock(); i.user = MagicMock(); i.user.id = uid; i.user.display_name = "Mira"; i.locale = locale
    i.response.send_message = AsyncMock(); i.response.send_modal = AsyncMock(); i.response.edit_message = AsyncMock()
    i.response.defer = AsyncMock(); i.edit_original_response = AsyncMock(); i.followup.send = AsyncMock()
    return i
async def main():
    assert bot.split_who("Ragnar 123456789") == ("Ragnar", "123456789")
    assert bot.split_who("123 456 789") == (None, "123456789")
    assert bot.split_who("") == (None, None) and bot.split_who("Ragnar") == ("Ragnar", None)
    store.set_cfg("mod_channel_id", 3)
    bot.chan = lambda k: object() if k == "mod_channel_id" else None
    got = []
    async def fake_submit(member, text, atts, details):
        got.append((text, atts, dict(details))); return {"id": 41}, False
    bot.submit_bug = fake_submit
    # panel button opens the form in the player's Discord language
    v = bot.PanelView("en"); i = inter(locale="pl")
    await v._start(i, "bug"); m = i.response.send_modal.call_args.args[0]
    assert isinstance(m, bot.BugFormModal) and m.title == "Zgłoś błąd" and len(m.children) == 5, m.title
    # submit without similar bugs -> sent straight away
    m.area = NS(values=["City"]); m.title_in = NS(value="Horse sinks in the lake"); m.desc = NS(value="I mounted my horse near water and it sank.")
    m.who = NS(value="Ragnar 123456789"); m.files = NS(values=["file1"])
    i = inter(locale="pl"); await m.on_submit(i)
    assert got[-1][0].startswith("I mounted") and got[-1][1] == ["file1"] and got[-1][2]["area"] == "City" and got[-1][2]["player_uid"] == "123456789"
    assert "#41" in i.edit_original_response.call_args.kwargs["content"] and "błąd" in i.edit_original_response.call_args.kwargs["content"]
    # bad UID
    m.who = NS(value="Ragnar 12ab3456x"); i = inter(); await m.on_submit(i)
    assert "UID" in i.response.send_message.call_args.args[0] or len(got) == 2
    # similar bug -> asked first, then "send anyway"
    store.db.execute("INSERT INTO bug_reports (reporter_id,text,status,public,summary,created_at) VALUES (1,'x','passed',1,'Horse sinks in the lake near the mill',%d)" % int(__import__('time').time())); store.db.commit()
    m.who = NS(value=""); n = len(got); i = inter(); await m.on_submit(i)
    c = i.edit_original_response.call_args.kwargs["content"]
    assert "🔎" in c and "U administratorów" in c and len(got) == n, c
    sv = i.edit_original_response.call_args.kwargs["view"]; assert isinstance(sv, bot.MatchView) and any(isinstance(x, bot.MatchButton) for x in sv.children)
    i2 = inter(); await sv.send.callback(i2)
    assert len(got) == n + 1
    # blocked player -> told immediately, no form
    store.block_user(9, "spam"); i = inter(uid=9); await v._start(i, "bug")
    assert i.response.send_modal.await_count == 0 and i.response.send_message.call_args.args[0].startswith("You can't")
    # suggestions form
    i = inter(); await v._start(i, "suggestion"); im = i.response.send_modal.call_args.args[0]; assert isinstance(im, bot.IdeaFormModal)
    async def fake_sug(member, text, via=None): return {"id": 7}
    bot.submit_suggestion = fake_sug; im.idea = NS(value="Let us rename pets please"); i = inter(); await im.on_submit(i)
    assert "#7" in i.followup.send.call_args.args[0]
    # ticket style still works
    store.set_cfg("report_style", "ticket"); bot.get_open_ticket_thread = AsyncMock(return_value=None); bot.open_ticket = AsyncMock()
    i = inter(); await v._start(i, "bug"); assert bot.open_ticket.await_count == 1
    print("form tests passed")
asyncio.run(main())
