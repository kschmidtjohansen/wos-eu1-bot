import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, time, asyncio, time
from unittest.mock import MagicMock, AsyncMock
sys.path.insert(0, (ROOT + ''))
import store, api
from aiohttp import FormData
from aiohttp.test_utils import TestClient, TestServer

def add(summary, status="passed", public=1, source="discord", uid=None, ip=None):
    c = store.db.execute("INSERT INTO bug_reports (reporter_id,text,status,public,summary,source,player_uid,ip_hash,created_at,area) VALUES (?,?,?,?,?,?,?,?,?, 'City')",
                         (0 if source == "web" else 5, "t", status, public, summary, source, uid, ip, int(time.time()))); store.db.commit(); return c.lastrowid

async def main():
    # similar
    a = add("Horse sinks when mounted near water"); add("Secret exploit duplicates gems", public=0); add("Dragon boss resets at 10% health", "fixed")
    r = store.similar_bugs("my horse sinks in the water"); assert [x["id"] for x in r] == [a], r
    assert store.similar_bugs("gems duplicate exploit") == []          # private bug never suggested
    assert store.similar_bugs("hi") == [] and store.similar_bugs("boss resets health")[0]["status"] == "fixed"
    # auto block: 3 rejected in a row from same ip
    ids = [add("spam %d" % i, "new", 0, "web", "123456", "iphash1") for i in range(3)]
    for i in ids[:2]: store.set_bug(i, status="rejected")
    assert store.web_blocked(["ip:iphash1"]) is None
    store.set_bug(ids[2], status="admin_rejected"); assert store.web_blocked(["ip:iphash1"]) and store.web_blocked([None, "uid:123456"])
    # duplicates don't count; other ip not blocked
    d = [add("dup %d" % i, "new", 0, "web", None, "iphash2") for i in range(3)]
    for i in d: store.set_bug(i, status="rejected", duplicate_of=a)
    assert store.web_blocked(["ip:iphash2"]) is None
    # one accepted report in between prevents block
    e = [add("e%d" % i, "new", 0, "web", None, "iphash3") for i in range(3)]
    store.set_bug(e[0], status="rejected"); store.set_bug(e[1], status="passed"); store.set_bug(e[2], status="rejected"); assert store.web_blocked(["ip:iphash3"]) is None
    store.set_cfg("auto_block_web", False); f = [add("f%d" % i, "new", 0, "web", None, "iphash4") for i in range(3)]
    for i in f: store.set_bug(i, status="rejected")
    assert store.web_blocked(["ip:iphash4"]) is None; store.set_cfg("auto_block_web", True)
    # changelog
    store.set_bug(a, status="fixed"); store.mark_patched([a], "Update 1.4", "Kasper")
    c = store.changelog(); assert c[0]["title"] == "Update 1.4" and c[0]["items"][0]["title"].startswith("Horse")

    hooks = {"submit_web_report": AsyncMock(return_value=99)}
    store.set_cfg("web_form_enabled", True); store.set_cfg("mod_channel_id", 3)
    g = MagicMock(); cl = MagicMock(); cl.get_guild = lambda i: g; KEY = "k" * 32; H = {"Authorization": "Bearer " + KEY}
    app = api.build_app(cl, 1, KEY, [], hooks, {})
    async with TestClient(TestServer(app)) as cli:
        j = await (await cli.get("/public/similar?q=horse+sinks+water")).json(); assert j["items"] and "text" not in j["items"][0]
        assert (await cli.get("/public/changelog")).status == 404
        store.set_cfg("changelog_enabled", True)
        j = await (await cli.get("/public/changelog")).json(); assert j["items"][0]["title"] == "Update 1.4"
        j = await (await cli.get("/public/config")).json(); assert j["changelog"] and not j["known_issues"]
        def form(**kw):
            fd = FormData(); d = dict(title="Chest vanishes", description="x" * 30, area="City", version="1", uid="", t="9000"); d.update(kw)
            for k, v in d.items(): fd.add_field(k, v)
            return fd
        r = await cli.post("/public/report", data=form()); assert r.status == 200 and "ip_hash" in hooks["submit_web_report"].call_args.args[0]
        h = hooks["submit_web_report"].call_args.args[0]["ip_hash"]; assert len(h) == 16 and "127.0.0.1" not in h
        assert "discord_id" not in hooks["submit_web_report"].call_args.args[0]
        # logged in with Discord on the website -> the report carries the account
        import base64, hmac as _h
        body = f"77.{int(time.time()) + 600}.{base64.urlsafe_b64encode('Ombrya'.encode()).decode()}"
        ck = body + "." + _h.new(KEY.encode(), ("appeal:" + body).encode(), "sha256").hexdigest()
        r = await cli.post("/public/report", data=form(), headers={"Cookie": "wos_appeal=" + ck, "X-Real-IP": "198.51.100.9"})
        a = hooks["submit_web_report"].call_args.args[0]; assert (a.get("discord_id"), a.get("discord_name")) == (77, "Ombrya"), a
        # block this ip hash -> 429
        store.db.execute("INSERT INTO web_blocks VALUES (?,?,?,?)", ("ip:" + h, int(time.time()) + 999, "x", 1)); store.db.commit()
        r = await cli.post("/public/report", data=form()); assert r.status == 429
        lst = await (await cli.get("/api/webblocks", headers=H)).json(); assert len(lst["items"]) >= 2
        assert (await cli.get("/api/webblocks")).status == 401
        r = await cli.delete("/api/webblocks?key=ip:" + h, headers=H); assert r.status == 200
        r = await cli.post("/public/report", data=form()); assert r.status == 200
        r = await cli.delete("/api/webblocks?key=nope", headers=H); assert r.status == 404
        # real visitor address comes from the proxy header (request is from localhost here)
        hs = hooks["submit_web_report"]
        await cli.post("/public/report", data=form(), headers={"X-Real-IP": "203.0.113.5"}); h1 = hs.call_args.args[0]["ip_hash"]
        await cli.post("/public/report", data=form(), headers={"X-Real-IP": "203.0.113.6"}); h2 = hs.call_args.args[0]["ip_hash"]
        assert h1 != h2 and h1 != h
        r = await cli.post("/public/report", data=form(uid="123456")); assert r.status == 429      # uid block from earlier
    print("F TESTS PASSED")
asyncio.run(main())
