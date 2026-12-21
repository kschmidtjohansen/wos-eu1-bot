import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""Shared Google Sheet for the developers: Google is connected from the staff page (Client ID + secret, then the code
at google.com/device – the secret is never sent back), the bot makes one sheet anyone with the link can edit, and
every daily list updates it: the bot writes only its own columns (A–L) in each bug's row, as plain text; the
developers' columns and notes are never touched – also after they sort the rows; new bugs are added at the bottom,
closed ones say so in Status; a deleted sheet is made again; "Sheets API switched off" is explained with the link."""
import socket
def _port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p
PORT = _port()
for k in ("WOS_GOOGLE_OAUTH", "WOS_GOOGLE_API", "WOS_GOOGLE_SHEETS"):
    _os.environ[k] = f"http://127.0.0.1:{PORT}"
import sys, asyncio, json, time, stat
sys.path.insert(0, ROOT)
from unittest.mock import AsyncMock, MagicMock
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import bot, store, api, drive

G = {"polls": 0, "grid": {}, "perms": [], "formats": 0, "writes": [], "gone": False, "disabled": False, "made": 0}

async def google(request):
    p, m = request.path, request.method
    if p == "/device/code":
        return web.json_response({"device_code": "dev1", "user_code": "ABCD-EFGH", "verification_url": "https://www.google.com/device", "interval": 0, "expires_in": 1800})
    if p == "/token":
        f = await request.post()
        if f["grant_type"].endswith("device_code"):
            G["polls"] += 1
            if G["polls"] == 1:
                return web.json_response({"error": "authorization_pending"}, status=428)
            return web.json_response({"access_token": "a1", "refresh_token": "r1"})
        return web.json_response({"access_token": "a2"})
    if request.headers.get("Authorization", "").split()[-1] not in ("a1", "a2"):
        return web.json_response({"error": {"message": "no auth"}}, status=401)
    if p == "/drive/v3/files" and m == "POST":
        return web.json_response({"id": "F1"})
    if p == "/drive/v3/about":
        return web.json_response({"user": {"emailAddress": "kasper@example.com"}})
    if p == "/v4/spreadsheets" and m == "POST":
        if G["disabled"]:
            return web.json_response({"error": {"code": 403, "message": "Google Sheets API has not been used in project 123 before or it is disabled. Enable it by visiting https://console.developers.google.com/apis/api/sheets.googleapis.com/overview?project=123 then retry.", "status": "PERMISSION_DENIED"}}, status=403)
        G["made"] += 1; G["grid"] = {}; G["gone"] = False
        return web.json_response({"spreadsheetId": f"S{G['made']}", "sheets": [{"properties": {"sheetId": 0}}]})
    if p.startswith("/drive/v3/files/") and p.endswith("/permissions"):
        G["perms"].append(await request.json()); return web.json_response({"id": "p"})
    if p.startswith("/drive/v3/files/") and m == "PATCH":
        assert request.query["addParents"] == "F1"; return web.json_response({"id": "x"})
    if p.startswith("/v4/spreadsheets/"):
        rest = p[len("/v4/spreadsheets/"):]
        if G["gone"]:
            return web.json_response({"error": {"message": "Requested entity was not found."}}, status=404)
        if rest.endswith(":batchUpdate") and "/values" not in rest:
            G["formats"] += 1; return web.json_response({})
        if rest.endswith("/values:batchUpdate"):
            b = await request.json(); assert b["valueInputOption"] == "RAW"
            for d in b["data"]:
                G["writes"].append(d["range"]); put(d["range"], d["values"][0])
            return web.json_response({})
        if "/values/" in rest and m == "PUT":
            put(rest.split("/values/")[1], (await request.json())["values"][0]); return web.json_response({})
        if "/values/" in rest and m == "GET":
            n = max(G["grid"] or [0])
            vals = [[(G["grid"].get(r) or {}).get(c, "") for c in "AB"] for r in range(1, n + 1)]
            vals = [[x for x in v] if any(v) else [] for v in vals]
            return web.json_response({"values": vals})
    return web.json_response({"error": {"message": f"unexpected {m} {p}"}}, status=500)

def put(rng, values):
    rng = rng.split("!")[1]
    start = rng.split(":")[0]
    col, row = start[0], int(start[1:])
    cells = G["grid"].setdefault(row, {})
    for i, v in enumerate(values):
        cells[chr(ord(col) + i)] = v

def row_of(bid):
    return next(r for r, c in G["grid"].items() if c.get("A") == str(bid))

H = {"Authorization": "Bearer " + "k" * 32}
cl = MagicMock(); g = MagicMock(); g.name = "WOS EU1"; cl.get_guild = lambda i: g
def add(text, summary, status="passed"):
    c = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,summary,status,area,chief_name,player_uid,game_version) "
                         "VALUES (1,?,?,?,?,'Events','Ragnar','932025126','EU1 1.0.0')", (text, int(time.time()) - 5000, summary, status))
    store.db.commit(); return c.lastrowid


async def main():
    gapp = web.Application(); gapp.router.add_route("*", "/{tail:.*}", google)
    runner = web.AppRunner(gapp); await runner.setup(); await web.TCPSite(runner, "127.0.0.1", PORT).start()
    sent = []
    ch = MagicMock(); ch.guild.filesize_limit = 10 * 1024 * 1024
    ch.send = AsyncMock(side_effect=lambda *a, **k: sent.append((a, k)))
    bot.chan = lambda k: ch if k == "devlist_channel_id" else None
    store.set_cfg("devlist_files", False); store.set_cfg("devlist_text", False)
    app = api.build_app(cl, 1, "k" * 32, [], {"sync_dev_sheet": bot.sync_dev_sheet, "drive_backup": AsyncMock()}, {})
    async with TestClient(TestServer(app)) as c:
        # connect from the staff page
        r = await c.post("/api/drive/connect", headers=H, json={"client_id": "nope", "client_secret": "x"})
        assert r.status == 400 and "apps.googleusercontent.com" in (await r.json())["error"]
        j = await (await c.post("/api/drive/connect", headers=H, json={"client_id": "1-a.apps.googleusercontent.com", "client_secret": "SECRET9"})).json()
        assert j["code"] == "ABCD-EFGH" and "google.com/device" in j["url"], j
        assert (await (await c.post("/api/drive/connect/poll", headers=H)).json())["state"] == "waiting"
        j = await (await c.post("/api/drive/connect/poll", headers=H)).json()
        assert j == {"state": "done", "account": "kasper@example.com"}, j
        assert stat.S_IMODE(_os.stat(drive.conf_path()).st_mode) == 0o600
        d = await (await c.get("/api/data", headers=H)).text()
        assert "SECRET9" not in d and "r1" not in json.loads(d)["drive"].values() and json.loads(d)["drive"]["configured"], d[:300]
        assert json.loads(d)["sheet"]["url"] is None

        # first daily list: the sheet is made, shared (anyone with the link can edit) and filled; the link is in the list
        a = add("Notification shows too late", "Stronghold notification")
        store.set_bug(a, dev_state="working")
        b = add("=IMPORTXML(\"http://evil\")", "Formula in report", "being_investigated")
        x = add("not passed yet", "with mods", "new")
        await bot.post_dev_list(True)
        assert G["made"] == 1 and G["perms"] == [{"role": "writer", "type": "anyone"}] and G["formats"] == 1
        url = drive.sheet_status()["url"]
        assert url == "https://docs.google.com/spreadsheets/d/S1/edit" and url in sent[-1][0][0], sent[-1][0][0]
        head = [G["grid"][1][chr(65 + i)] for i in range(14)]
        assert head == drive.BOT_COLS + drive.DEV_COLS, head
        ra, rb = G["grid"][row_of(a)], G["grid"][row_of(b)]
        assert ra["B"] == "Open – with the admins · developers' page: Working on it" and ra["D"] == "Stronghold notification", ra
        assert ra["E"] == "Notification shows too late" and ra["K"] == "932025126" and ra["I"] == "1", ra
        assert rb["B"] == "Open – being investigated" and rb["E"].startswith("=IMPORTXML"), rb      # written RAW: stays text
        assert not any(c_.get("A") == str(x) for c_ in G["grid"].values())

        # the developers write notes, then sort the sheet (b before a)
        G["grid"][row_of(a)].update({"M": "Fixed", "N": "fixed in 1.0.1"})
        G["grid"][row_of(b)].update({"N": "looking"})
        ra_, rb_ = row_of(a), row_of(b)
        G["grid"][ra_], G["grid"][rb_] = G["grid"][rb_], G["grid"][ra_]
        # a is fixed, a new bug c is passed; update now from the staff page
        store.set_bug(a, status="fixed"); store.record_action("bug", a, "fixed")
        cc = add("Merchant sold out", "Merchant", "passed")
        G["writes"].clear()
        j = await (await c.post("/api/drive/sheet", headers=H)).json()
        assert j["ok"] and j["sheet"]["rows"] == 2, j
        assert G["grid"][row_of(a)]["N"] == "fixed in 1.0.1" and G["grid"][row_of(a)]["M"] == "Fixed"
        assert G["grid"][row_of(a)]["B"].startswith("Fixed "), G["grid"][row_of(a)]
        assert G["grid"][row_of(b)]["N"] == "looking" and G["grid"][row_of(b)]["D"] == "Formula in report"
        assert row_of(cc) == max(G["grid"]), "new bugs go at the bottom"
        assert all(w.split("!")[1].split(":")[-1][0] <= "L" for w in G["writes"]), G["writes"]          # never the developers' columns
        # nothing changed: the closed bug's status isn't written again
        G["writes"].clear(); await bot.sync_dev_sheet()
        assert not any(w.startswith(f"Bugs!B{row_of(a)}") for w in G["writes"]), G["writes"]

        # the sheet was deleted in Google Drive: a new one is made
        G["gone"] = True; G["perms"].clear()
        await bot.sync_dev_sheet()
        assert drive.sheet_status()["url"].endswith("/S2/edit") and G["perms"] and str(cc) in [r_.get("A") for r_ in G["grid"].values()]
        # the Sheets API is switched off in the Google project: told how to fix it, with the link
        G["gone"] = True; G["disabled"] = True
        r = await c.post("/api/drive/sheet", headers=H); t = (await r.json())["error"]
        assert r.status == 502 and "Google Sheets API is switched off" in t and "console.developers.google.com/apis/api/sheets" in t, t
        assert "switched off" in drive.sheet_status()["last_error"]
        # the daily list still goes out when the sheet can't be updated
        sent.clear(); await bot.post_dev_list(True)
        assert sent and "Shared sheet" not in sent[0][0][0]
        G["disabled"] = False

        # disconnect
        r = await c.post("/api/drive/disconnect", headers=H); assert r.status == 200
        assert not drive.status()["configured"] and not drive.conf_path().exists()
    await runner.cleanup()
    print("devsheet ok")


asyncio.run(main())
