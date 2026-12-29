import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""Players are asked for the steps (the Discord form's text has two parts; the ticket's details form has a field),
and staff add a note for the developers with a button under the bug post."""
import sys, asyncio, time
sys.path.insert(0, ROOT)
from unittest.mock import MagicMock, AsyncMock
import bot, store


def main():
    # the form's two parts: what happened / the steps
    tpl = bot.T("form.desc_tpl", None)
    assert tpl.startswith("What happened:") and "Steps to make it happen:" in tpl
    assert store.split_steps(tpl) == ("", None), "an untouched form is empty"
    t, s = store.split_steps(tpl.replace("What happened:\n", "What happened:\nThe bear trap shows no timer\n") + "Open the trap\n2. Wait")
    assert t == "The bear trap shows no timer" and s == "1. Open the trap\n2. Wait", (t, s)
    assert store.split_steps("Just my own text, headings deleted") == ("Just my own text, headings deleted", None)
    t, s = store.split_steps("Co się stało:\nZegar stoi\n\nKroki, jak to wywołać:\n1. Otwórz pułapkę")
    assert (t, s) == ("Zegar stoi", "1. Otwórz pułapkę"), "Polish headings too"
    # steps and note on the bug post
    bid = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,summary,status,steps) VALUES (1,'x',?,'T','new','1. a\n2. b')",
                           (int(time.time()),)).lastrowid; store.db.commit()
    names = [f.name for f in bot.bug_embed(store.get_bug(bid)).fields]
    assert "🔁 Steps to make it happen" in names and "📝 Note for the developers" not in names
    r = bot.set_dev_note(bid, "  Happens only after a relog ", "Sofie", 5)
    assert r["staff_note"] == "Happens only after a relog" and any("note for the developers added by Sofie" in x["text"]
                                                                   for x in store.db.execute("SELECT text FROM logs").fetchall())
    assert "📝 Note for the developers" in [f.name for f in bot.bug_embed(r).fields]
    assert bot.set_dev_note(bid, None, "Sofie")["staff_note"] is None
    # the 📝 button opens a form for moderators only, filled with the current note
    async def press(mod):
        it = MagicMock(); it.user.display_name = "Sofie"; it.user.id = 5
        it.response.send_message = AsyncMock(); it.response.send_modal = AsyncMock()
        bot.is_mod = lambda u: mod
        bot.item_for_message = lambda mid: ("bug", store.get_bug(bid))
        await bot.handle_note_button(it); return it
    it = asyncio.run(press(False)); assert it.response.send_message.call_args[0][0].startswith("Only moderators")
    store.set_bug(bid, staff_note="old note")
    it = asyncio.run(press(True)); modal = it.response.send_modal.call_args[0][0]
    assert isinstance(modal, bot.DevNoteModal) and modal.note.default == "old note"
    # the developers' text list carries the note and the steps
    item = {"r": store.get_bug(bid), "new": True}
    msg = "\n".join(bot.dev_list_messages([item], __import__("datetime").datetime.now()))
    assert "*Team:* old note" in msg and "*Steps:* 1. a" in msg, msg
    print("steps + note ok")


main()
