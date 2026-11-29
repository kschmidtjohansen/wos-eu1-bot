import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock, MagicMock
import bot, store

async def main():
    msg = MagicMock(id=5); msg.add_reaction = AsyncMock(); msg.edit = AsyncMock()
    ch = MagicMock(); ch.send = AsyncMock(return_value=msg); ch.get_partial_message = lambda i: msg
    bot.chan = lambda k: ch if k == "mod_channel_id" else None
    bot.safe_check_duplicate = AsyncMock(); bot.safe_refresh_board = AsyncMock()
    g = MagicMock(); g.get_member = lambda i: None; bot.bot.get_guild = lambda i: g
    store.set_cfg("web_form_enabled", True)
    f = {"description": "Pets don't hatch at all", "title": "Pets", "area": "Other", "version": "1.0", "chief_name": "Ombrya", "uid": None, "contact": None, "ip_hash": "x"}
    b = await bot.submit_web_report(dict(f), [])
    tok = store.get_bug(b)["web_token"]
    # unread badge: player writes → 1 new, staff open the chat → 0
    await bot.web_ticket_reply(b, tok, "More info", [])
    assert store.web_unread().get(b) == 1
    store.web_msgs_seen(b, "player"); assert not store.web_unread().get(b)
    # status changes show up once in the player's conversation
    store.set_bug(b, status="passed"); store.set_bug(b, status="passed")
    ev = [m["name"] for m in store.web_msgs(b) if m["author"] == "system"]
    assert ev.count("status:passed") == 1, ev
    store.set_bug(b, status="being_investigated")          # same message as passed → not repeated
    assert [m["name"] for m in store.web_msgs(b)].count("status:passed") == 1
    store.set_bug(b, status="rejected", reject_reason="Not a bug")
    last = store.web_msgs(b)[-1]; assert last["name"] == "status:rejected" and last["text"] == "Not a bug"
    staff = await bot.ticket_messages(b); assert "closed – Not a bug" in staff["messages"][-1]["text"], staff["messages"][-1]
    pv = bot.web_ticket_view(store.get_bug(b), False); pm = pv["messages"] if isinstance(pv, dict) else pv
    assert pm[-1]["event"] == "status:rejected" and pm[-1]["text"] == "Not a bug", pm[-1]
    # Discord reporters get DMs, not web notes
    d = await bot.submit_web_report(dict(f, description="Another thing breaks here"), [])
    store.set_bug(d, reporter_id=123); store.set_bug(d, status="passed")
    assert not [m for m in store.web_msgs(d) if (m["name"] or "").startswith("status:")]
    # deleting a bug removes its conversation
    store.delete_bugs([b]); assert store.web_msgs(b) == []
    print("ok")
asyncio.run(main())
