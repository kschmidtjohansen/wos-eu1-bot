import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time
from unittest.mock import MagicMock, AsyncMock
sys.path.insert(0, (ROOT + ''))
import store, bot as B
store.db.execute("INSERT INTO bug_reports (reporter_id,text,status,public,summary,created_at) VALUES (1,'x','passed',1,'Horse sinks when mounted near water',1)"); store.db.commit()
async def main():
    B.refresh_preview = AsyncMock()
    store.db.execute("INSERT INTO tickets (thread_id,user_id,kind) VALUES (50,9,'bug')") if False else None
    B.set_ticket = MagicMock()
    t = {"title": None, "chief_name": None, "player_uid": None, "game_version": None}
    m = B.DetailsModal(t); m.title_in._value = "my horse sinks in water"; m.chief._value = ""; m.uid._value = ""; m.version._value = ""
    i = MagicMock(); i.response.send_message = AsyncMock(); i.channel = MagicMock(); i.channel_id = 50
    await m.on_submit(i); msg = i.response.send_message.call_args.args[0]
    assert "may already be reported" in msg and "Horse sinks" in msg, msg
    m.title_in._value = "totally different thing here"; await m.on_submit(i); assert "already" not in i.response.send_message.call_args.args[0]
    print("G ok")
asyncio.run(main())
