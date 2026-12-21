import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""Daily developers' list as text: after the file, every open bug passed to the admins (duplicates left out) as
"**#id · title**" + its full description (English if translated) – no UIDs, areas, versions or counts – with the
developers' answer if they gave one; split between bugs into messages that fit Discord (≤ 2000); player text can't
format, ping or make headings; a too-long report is cut with a pointer to the developers' page. Off = file only."""
import sys, asyncio, time, re
sys.path.insert(0, ROOT)
from unittest.mock import AsyncMock, MagicMock
import bot, store


def add(text, summary, status="passed"):
    c = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,summary,status,area,chief_name,player_uid,game_version) "
                         "VALUES (1,?,?,?,?,'Events','Ragnar','932025126','EU1 1.0.0')", (text, int(time.time()) - 5000, summary, status))
    store.db.commit(); return c.lastrowid


async def main():
    sent = []
    ch = MagicMock(); ch.name = "dev-bugs"; ch.guild.filesize_limit = 10 * 1024 * 1024
    ch.send = AsyncMock(side_effect=lambda *a, **k: sent.append((a, k)))
    bot.chan = lambda k: ch if k == "devlist_channel_id" else None
    store.set_cfg("devlist_files", False)
    a = add("The battle start notification shows in the last 2 minutes.\n\n\n\nRewards don't reset per phase.", "Stronghold Battle notification")
    b = add("Шахта не даёт ресурсы", "Шахта")
    store.set_bug(b, match_en="The mine gives no resources")
    c = add("# HUGE @everyone **bold** > quote\n-# small <@123456789012345678>", "Leaderboard shows nonsense")
    d = add("x " * 1500, "Very long report")
    e = add("Sold out after one exchange", "Nomadic Merchant sold out")
    store.set_bug(e, dev_state="working", dev_note="Looking at the shop table")
    dup = add("same", "dup", "rejected"); store.set_bug(dup, duplicate_of=a)
    add("waiting with mods", "Not passed", "new")
    for i in range(12):                                     # enough to need more than one message
        add(f"Report number {i} " + "with quite a lot of detail " * 8, f"Filler bug {i}")

    await bot.post_dev_list(True)
    first, rest = sent[0], sent[1:]
    assert first[1].get("files"), "the file message comes first"
    msgs = [x[0][0] for x in rest]
    assert len(msgs) >= 2 and all(len(m) <= 2000 for m in msgs), [len(m) for m in msgs]
    assert all(x[1]["allowed_mentions"].everyone is False for x in rest)
    assert msgs[0].startswith("🐞 **") and "open bugs (" in msgs[0] and "developers' page" in msgs[0], msgs[0][:200]
    allt = "\n\n".join(msgs)
    ids = [int(x) for x in re.findall(r"\*\*#(\d+) · ", allt)]
    assert ids == sorted(ids) and a in ids and b in ids and e in ids and dup not in ids and len(ids) == 17, ids
    # every message starts with a whole bug (or the header) – never split inside one
    assert all(m.startswith("**#") for m in msgs[1:]), [m[:20] for m in msgs]
    # no UIDs, areas, versions, chief names, counts
    for bad in ("932025126", "Events", "EU1 1.0.0", "Ragnar", "affected", "UID"):
        assert bad not in allt, bad
    # full description, blank lines squeezed; English when translated
    assert "shows in the last 2 minutes.\n\nRewards don't reset per phase." in allt
    assert f"**#{b} · " in allt and "The mine gives no resources" in allt and "Шахта не даёт" not in allt
    # the developers' answer
    assert "*Developers: Working on it – Looking at the shop table*" in allt
    # player text can't format, ping or make headings
    blk = allt[allt.index(f"**#{c} · "):].split("\n\n**#")[0]
    assert "\\# HUGE" in blk and "@\u200beveryone" in blk and "\\*\\*bold\\*\\*" in blk and "\\-# small" in blk or "\\-\\# small" in blk, blk
    assert "<@123456789012345678>" not in blk
    # too long: cut with a pointer
    assert "(the rest is on the developers' page)" in allt

    # off: just the file
    store.set_cfg("devlist_text", False); sent.clear()
    await bot.post_dev_list(True)
    assert len(sent) == 1 and sent[0][1].get("files")
    # nothing open: one message, no text list
    store.db.execute("UPDATE bug_reports SET status='fixed'"); store.db.commit()
    store.set_cfg("devlist_text", True); sent.clear()
    await bot.post_dev_list(True)
    assert len(sent) == 1 and "Nothing is waiting" in sent[0][0][0]
    print("devlist text ok")


asyncio.run(main())
