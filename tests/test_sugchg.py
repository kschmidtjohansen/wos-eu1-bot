import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store, api
from aiohttp.test_utils import TestClient, TestServer
sent, edits, dms = [], [], []
class Ch:
    id = 5
    async def send(self, content=None, embed=None, reference=None, **k):
        sent.append((content, embed, reference)); return types.SimpleNamespace(id=900 + len(sent))
    def get_partial_message(self, mid):
        m = MagicMock()
        async def ed(**k): edits.append((mid, k))
        m.edit = ed; return m
ch = Ch(); bot.chan = lambda k: ch if k in ("suggestions_channel_id", "mod_channel_id") else None
async def fdm(uid, key, **kw): kw.pop("suggestion", None); kw.pop("bug", None); dms.append((uid, key, kw))
bot.dm_t = fdm
async def main():
    c = store.db.execute("INSERT INTO suggestions (author_id, text, status, created_at, msg_id, public_msg_id) VALUES (42,'Bear trap timer','accepted',1,11,12)"); store.db.commit()
    sid = c.lastrowid
    n = store.db.execute("INSERT INTO suggestions (author_id, text, status, created_at) VALUES (43,'x','new',1)").lastrowid; store.db.commit()
    try: await bot.post_suggestion_changes(n, "something", 1, "K"); raise SystemExit("new accepted")
    except ValueError: pass
    r = await bot.post_suggestion_changes(sid, "Added a 10-minute warning.", 1, "Kasper")
    assert r["changes"] == "Added a 10-minute warning." and r["changes_msg_id"] == 901
    content, e, ref = sent[-1]
    assert content == "<@42>" and ref.message_id == 12 and "in the game" in e.title and e.description == "Added a 10-minute warning."
    assert {m for m, k in edits} == {11, 12} and any(f.name == "🛠️ What we changed" for f in edits[-1][1]["embed"].fields)
    assert dms == [(42, "dm.sug_changed", {"id": sid, "changes": "Added a 10-minute warning."})]
    # updating edits the same reply, no second DM
    await bot.post_suggestion_changes(sid, "Added a 10-minute warning in alliance chat.", 1, "Kasper")
    assert len(sent) == 1 and edits[-1][0] == 901 and len(dms) == 1
    # API
    hooks = {"suggestion_changes": bot.post_suggestion_changes}
    g = MagicMock(); g.get_member = lambda i: None; cl = MagicMock(); cl.get_guild = lambda i: g; H = {"Authorization": "Bearer " + "k" * 32}
    async with TestClient(TestServer(api.build_app(cl, 1, "k" * 32, [], hooks, {}))) as cli:
        r = await cli.put(f"/api/suggestions/{sid}", headers=H, json={"changes": "Final text"}); j = await r.json()
        assert r.status == 200 and j["changes"] == "Final text", j
        r = await cli.put(f"/api/suggestions/{n}", headers=H, json={"changes": "nope nope"}); assert r.status == 400
        j = await (await cli.get("/api/suggestions?status=accepted", headers=H)).json(); assert j["items"][0]["changes"] == "Final text"
    assert "changed" in [c.name for c in bot.bot.tree.get_commands(guild=bot._GUILD)]
    print("suggestion changes ok")
asyncio.run(main())
