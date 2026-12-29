import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""Shared Google Sheet for the developers: Google is connected from the staff page (Client ID + secret, then the code
at google.com/device – the secret is never sent back), the bot makes one sheet anyone with the link can edit, and
every daily list updates it. Columns: Bug, Reported, Title, What happened, English, Chief name, Player UID +
"Developer notes" + "Action" (Investigating / Fixed / Close – carried out like the developers' page, read every 10
minutes and before each update; players are told). Player text is
plain text; notes and the developers' own columns travel with their bug by number – also after sorting, and into
the "Closed" tab (with why) when a bug is fixed or closed, and back when it reopens; their own lines stay; a sheet
from the old layout is converted keeping notes; a deleted sheet is made again; "Sheets API off" explained."""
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

G = {"polls": 0, "tabs": {}, "ids": {}, "perms": [], "formats": 0, "gone": False, "disabled": False, "made": 0, "cleared": [], "reqs": [], "formulas": []}

def tab(t):
    return G["tabs"].setdefault(t, {})

def a1(ref):
    t, rng = ref.split("!")
    t = t.strip("'")
    start = rng.split(":")[0]
    col = "".join(ch for ch in start if ch.isalpha()); row = "".join(ch for ch in start if ch.isdigit())
    ci = 0
    for ch in col: ci = ci * 26 + ord(ch) - 64
    return t, (int(row) if row else 1), ci

def put(ref, values):
    t, r0, c0 = a1(ref)
    g = tab(t)
    for i, row in enumerate(values):
        for j, v in enumerate(row):
            g[(r0 + i, c0 + j)] = v

def values_of(t):
    g = tab(t)
    cells = {k: v for k, v in g.items() if v != ""}
    if not cells: return []
    nr = max(r for r, _ in cells); out = []
    for r in range(1, nr + 1):
        cols = [c for (rr, c) in cells if rr == r]
        out.append([cells.get((r, c), "") for c in range(1, max(cols) + 1)] if cols else [])
    return out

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
        G["made"] += 1; G["tabs"] = {}; G["gone"] = False
        b = await request.json()
        G["ids"] = {sh["properties"]["title"]: i for i, sh in enumerate(b["sheets"])}
        return web.json_response({"spreadsheetId": f"S{G['made']}", "sheets": [{"properties": {"sheetId": i, "title": t}} for t, i in G["ids"].items()]})
    if p.startswith("/drive/v3/files/") and p.endswith("/permissions"):
        G["perms"].append(await request.json()); return web.json_response({"id": "p"})
    if p.startswith("/drive/v3/files/") and m == "PATCH":
        assert request.query["addParents"] == "F1"; return web.json_response({"id": "x"})
    if p.startswith("/v4/spreadsheets/"):
        rest = p[len("/v4/spreadsheets/"):]
        if G["gone"]:
            return web.json_response({"error": {"message": "Requested entity was not found."}}, status=404)
        if "/" not in rest and ":" not in rest and m == "GET":
            return web.json_response({"sheets": [{"properties": {"sheetId": i, "title": t}} for t, i in G["ids"].items()]})
        if rest.endswith(":batchUpdate") and "/values" not in rest:
            b = await request.json(); replies = []
            for q in b["requests"]:
                if "addSheet" in q:
                    t = q["addSheet"]["properties"]["title"]; G["ids"][t] = len(G["ids"]) + 10
                    replies.append({"addSheet": {"properties": {"sheetId": G["ids"][t], "title": t}}})
                else:
                    replies.append({})
            if any("repeatCell" in q for q in b["requests"]): G["formats"] += 1
            G["reqs"].extend(b["requests"])
            return web.json_response({"replies": replies})
        if "/values/" in rest and m == "GET":
            return web.json_response({"values": values_of(a1(rest.split("/values/")[1])[0])})
        if rest.endswith("/values:batchGet"):
            return web.json_response({"valueRanges": [{"values": values_of(a1(rg)[0])} for rg in request.query.getall("ranges")]})
        if rest.endswith("/values:batchUpdate"):
            b = await request.json()
            if b["valueInputOption"] == "USER_ENTERED":         # only the screenshot pictures, nothing a player wrote
                assert all(d["values"][0][0].startswith('=IMAGE("http') for d in b["data"]), b
                G["formulas"].extend((d["range"], d["values"][0][0]) for d in b["data"])
            else:
                assert b["valueInputOption"] == "RAW"
            for d in b["data"]:
                put(d["range"], d["values"])
            return web.json_response({})
        if rest.endswith("/values:batchClear"):
            for rg in (await request.json())["ranges"]:
                G["cleared"].append(rg); t, r0, c0 = a1(rg)
                for k in [k for k in tab(t) if k[0] >= r0 and k[1] >= c0]: del tab(t)[k]
            return web.json_response({})
    return web.json_response({"error": {"message": f"unexpected {m} {p}"}}, status=500)

def table(t):
    v = values_of(t); head = v[0] if v else []
    return head, [dict(zip(head, r + [""] * (len(head) - len(r)))) for r in v[1:]]

def row(t, bid):
    return next(r for r in table(t)[1] if r.get("Bug") == str(bid))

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
    import types as _types
    adm = MagicMock(); adm.send = AsyncMock(return_value=_types.SimpleNamespace(id=4242)); adm.fetch_message = AsyncMock(return_value=MagicMock(attachments=[]))
    adm.get_partial_message = lambda i: AsyncMock()
    dms = []
    async def fake_dm(uid, *a, **k):
        dms.append(uid); return True
    bot.dm = fake_dm
    bot.chan = lambda k: ch if k == "devlist_channel_id" else adm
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
        b = add("=IMPORTXML(\"http://evil\")", "Formula in report", "being_investigated")
        x = add("not passed yet", "with mods", "new")
        await bot.post_dev_list(True)
        assert G["made"] == 1 and G["perms"] == [{"role": "writer", "type": "anyone"}] and G["formats"] == 1
        url = drive.sheet_status()["url"]
        assert url == "https://docs.google.com/spreadsheets/d/S1/edit" and url in sent[-1][0][0], sent[-1][0][0]
        head, rows = table("Bugs")
        assert head == ["Bug", "Action", "Priority", "Type", "Reproduced", "Title", "Detailed description", "Steps (player)", "What happened (player)", "English translation", "Preview", "Files", "Reported", "Chief name", "Player UID", "What was fixed"], head
        for gone in ("Status", "Area", "Game version", "Players affected", "Screenshots / videos", "Developer status"):
            assert gone not in head
        assert [r["Bug"] for r in rows] == [str(a), str(b)]
        assert row("Bugs", a)["Title"] == "Stronghold notification" and row("Bugs", a)["Player UID"] == "932025126"
        assert row("Bugs", b)["What happened (player)"].startswith("=IMPORTXML")          # written RAW: stays text
        assert row("Bugs", b)["Action"] == "Investigating" and row("Bugs", a)["Action"] == "", (row("Bugs", a), row("Bugs", b))
        assert table("Closed")[0][:2] == ["Bug", "Closed"] and table("Closed")[1] == []

        # the developers write notes, add a column of their own and a line without a bug number, and sort b before a
        hd = table("Bugs")[0]
        put("Bugs!Q1", [["Assigned to"]])
        rA = [i for i, r in enumerate(table("Bugs")[1], start=2) if r["Bug"] == str(a)][0]
        rB = [i for i, r in enumerate(table("Bugs")[1], start=2) if r["Bug"] == str(b)][0]
        put(f"Bugs!G{rA}", [["fixed in 1.0.1"]]); put(f"Bugs!Q{rA}", [["Li"]]); put(f"Bugs!G{rB}", [["looking"]])
        put("Bugs!G9", [["General: next patch on Friday"]])
        ga, gb = dict((k, v) for k, v in tab("Bugs").items() if k[0] == rA), dict((k, v) for k, v in tab("Bugs").items() if k[0] == rB)
        for k in ga: del tab("Bugs")[k]
        for k in gb: del tab("Bugs")[k]
        for (r_, c_), v in ga.items(): tab("Bugs")[(rB, c_)] = v
        for (r_, c_), v in gb.items(): tab("Bugs")[(rA, c_)] = v
        # a is fixed, a new bug c is passed; update now from the staff page
        store.set_bug(a, status="fixed"); store.record_action("bug", a, "fixed")
        cc = add("Merchant sold out", "Merchant", "passed")
        j = await (await c.post("/api/drive/sheet", headers=H)).json()
        assert j["ok"] and j["sheet"]["rows"] == 2, j
        head, rows = table("Bugs")
        assert head[6] == "Detailed description" and head[-2:] == ["What was fixed", "Assigned to"], head
        assert [r["Bug"] for r in rows] == [str(b), str(cc), ""], rows                       # open, oldest first; own lines at the end
        assert row("Bugs", b)["Detailed description"] == "looking" and rows[-1]["Detailed description"] == "General: next patch on Friday"
        ca = row("Closed", a)
        assert ca["Closed"].startswith("Fixed ") and ca["Detailed description"] == "fixed in 1.0.1" and ca["Assigned to"] == "Li" and ca["Title"] == "Stronghold notification", ca
        assert len(table("Bugs")[1]) == 3, "nothing left over below"
        # a closed bug comes back: its notes come with it
        store.set_bug(a, status="passed"); store.record_action("bug", a, "passed")
        await bot.sync_dev_sheet()
        assert row("Bugs", a)["Detailed description"] == "fixed in 1.0.1" and table("Closed")[1] == []
        store.set_bug(a, status="fixed"); await bot.sync_dev_sheet()

        # the Action column: what people pick is carried out (like the developers' page) and the sheet follows
        d1 = add("Shop price wrong", "Shop price", "passed"); d2 = add("Map freezes", "Map freeze", "passed"); d3 = add("Lag", "Lag", "passed")
        await bot.sync_dev_sheet()
        def act(bid, v):
            n = [i for i, r_ in enumerate(table("Bugs")[1], start=2) if r_["Bug"] == str(bid)][0]
            put(f"Bugs!B{n}", [[v]])
        act(d1, "Fixed"); act(d2, "Investigating"); act(d3, "Close"); act(cc, "nonsense")
        await bot.sheet_action_check()
        assert store.get_bug(d1)["status"] == "fixed" and store.get_bug(d2)["status"] == "being_investigated", (store.get_bug(d1)["status"], store.get_bug(d2)["status"])
        assert store.get_bug(d3)["status"] == "admin_rejected" and store.get_bug(cc)["status"] == "passed"
        assert row("Closed", d1)["Closed"].startswith("Fixed ") and row("Closed", d3)["Closed"] == "Closed"
        assert dms, "the players were told, like from the developers' page"
        assert row("Bugs", d2)["Action"] == "Investigating" and row("Bugs", cc)["Action"] == ""
        logs = [x["text"] for x in store.db.execute("SELECT text FROM logs").fetchall()]
        assert any(f"Bug sheet: #{d1} marked Fixed" in x for x in logs) and any(f"#{d3} marked Close" in x for x in logs)
        # picked again before the daily list: carried out first, never overwritten
        act(cc, "Fixed")
        await bot.sync_dev_sheet()
        assert store.get_bug(cc)["status"] == "fixed" and row("Closed", cc)
        # nothing picked: nothing changes
        n_logs = store.db.execute("SELECT COUNT(*) FROM logs").fetchone()[0]
        await bot.sheet_action_check()
        assert store.db.execute("SELECT COUNT(*) FROM logs").fetchone()[0] == n_logs

        # bugs the team found themselves: a row at the bottom with a Title (no number) becomes a bug
        nrows = len(values_of("Bugs"))
        newrow = lambda **kw: [[kw.get(h_.replace(" ", "_").replace("(", "").replace(")", "").lower(), "") for h_ in table("Bugs")[0]]]
        put(f"Bugs!A{nrows + 1}", newrow(action="Fixed", title="Bear trap march too slow", what_happened_player="Marches took 20 s from the 3rd row",
                                         detailed_description="tested by Sofie"))
        put(f"Bugs!A{nrows + 2}", newrow(title="Shop icon missing"))
        put(f"Bugs!A{nrows + 3}", newrow(action="Close", title="Not a real bug"))
        await bot.sheet_action_check()
        found = {r_["title"] if "title" in r_.keys() else r_["summary"]: r_ for r_ in store.db.execute("SELECT * FROM bug_reports WHERE source='sheet'").fetchall()}
        assert set(found) == {"Bear trap march too slow", "Shop icon missing"}, list(found)
        fx, op = found["Bear trap march too slow"], found["Shop icon missing"]
        assert fx["status"] == "fixed" and fx["reporter_id"] == 0 and not fx["reporter_name"] and fx["text"] == "Marches took 20 s from the 3rd row"
        assert op["status"] == "passed" and op["text"] == "Shop icon missing"
        assert fx["id"] in [x["id"] for x in store.unreleased_fixed()], "in the next patch notes"
        cf = row("Closed", fx["id"]); assert cf["Closed"].startswith("Fixed ") and cf["Detailed description"] == "tested by Sofie", cf
        assert row("Bugs", op["id"])["Title"] == "Shop icon missing"
        assert any(r_.get("Title") == "Not a real bug" for r_ in table("Bugs")[1]), "Close: left alone"
        assert any(f"#{fx['id']} added by the team (fixed)" in x["text"] for x in store.db.execute("SELECT text FROM logs").fetchall())
        # "What was fixed": the team writes it, and that bug's patch-notes line says it
        assert store.patch_line(fx) == "Bear trap march too slow: Fixed – marches took 20 s from the 3rd row.", store.patch_line(fx)
        nrows2 = len(values_of("Bugs"))
        put(f"Bugs!A{nrows2 + 1}", newrow(action="Fixed", title="Shield timer", what_happened_player="Timer showed the wrong time",
                                          what_was_fixed="Shield timers now show the right time"))
        await bot.sheet_action_check()
        sh = store.db.execute("SELECT * FROM bug_reports WHERE summary='Shield timer'").fetchone()
        assert store.patch_line(sh) == "Shield timer: Shield timers now show the right time.", store.patch_line(sh)
        crow = [i for i, r_ in enumerate(table("Closed")[1], start=2) if r_["Bug"] == str(fx["id"])][0]
        col = chr(ord("A") + table("Closed")[0].index("What was fixed"))
        put(f"Closed!{col}{crow}", [["Bear Trap marches are back to normal speed"]])
        await bot.sheet_action_check()
        assert store.patch_line(store.get_bug(fx["id"])) == "Bear trap march too slow: Bear Trap marches are back to normal speed."
        n_bugs = store.db.execute("SELECT COUNT(*) FROM bug_reports").fetchone()[0]
        await bot.sheet_action_check(); await bot.sync_dev_sheet()
        assert store.db.execute("SELECT COUNT(*) FROM bug_reports").fetchone()[0] == n_bugs, "never added twice"
        # the number didn't reach the sheet (e.g. Google hiccup): the same bug is reused, not made again
        rowno = [i for i, r_ in enumerate(table("Bugs")[1], start=2) if r_["Bug"] == str(op["id"])][0]
        put(f"Bugs!A{rowno}", [[""]])
        await bot.sheet_action_check()
        assert store.db.execute("SELECT COUNT(*) FROM bug_reports").fetchone()[0] == n_bugs and row("Bugs", op["id"])

        # every hour at half past (setting): new bugs passed to the admins reach the sheet without the daily list
        import calendar
        at = lambda h, m: calendar.timegm((2026, 12, 29, h, m, 0, 0, 0, 0))
        late = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,summary,status) VALUES (1,'x',?,'Hourly newcomer','passed')",
                                (int(time.time()),)).lastrowid; store.db.commit()
        n_logs = store.db.execute("SELECT COUNT(*) FROM logs").fetchone()[0]
        await bot.sheet_hourly_check(at(7, 29)); assert not any(r_["Bug"] == str(late) for r_ in table("Bugs")[1]), "not before half past"
        store.set_cfg("devsheet_every_hours", 0); await bot.sheet_hourly_check(at(7, 30))
        assert not any(r_["Bug"] == str(late) for r_ in table("Bugs")[1]), "0 = only with the daily list"
        store.set_cfg("devsheet_every_hours", 2); await bot.sheet_hourly_check(at(7, 30))
        assert not any(r_["Bug"] == str(late) for r_ in table("Bugs")[1]), "every 2 hours: not at 7:30"
        store.set_cfg("devsheet_every_hours", 1); await bot.sheet_hourly_check(at(7, 30))
        assert row("Bugs", late)["Title"] == "Hourly newcomer"
        assert store.db.execute("SELECT COUNT(*) FROM logs").fetchone()[0] == n_logs, "no activity-log line every hour"

        # dropdowns (Priority / Type / Reproduced), row colours, the template, notes, steps, sorting and pictures
        reqs = json.dumps(G["reqs"])
        for vals in (["Critical", "High", "Normal", "Low"], ["Bug", "Question", "Not a bug"], ["Yes", "No", "Not tried"]):
            assert json.dumps([{"userEnteredValue": v} for v in vals]) in reqs, vals
        assert sum(1 for q in G["reqs"] if "addConditionalFormatRule" in q) >= 4 and '=$C2=\\"Critical\\"' in reqs and '=$D2=\\"Question\\"' in reqs
        store.put_raw("oauth_redirect", "http://9.9.9.9/api/auth/callback"); store.set_cfg("keep_attachments", True)
        p1 = add("Crash on login", "Login crash", "passed"); q1 = add("How do I join an alliance?", "Joining question", "passed")
        store.set_bug(p1, severity="critical", steps="1. Open the game\n2. Log in", staff_note="Reproduced on 2 accounts")
        store.save_file(p1, "shot.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64); store.save_file(p1, "clip.mp4", b"0" * 64)
        await bot.sync_dev_sheet()
        assert row("Bugs", q1)["Detailed description"] == "Where: \nSteps: \nExpected: \nActual:", repr(row("Bugs", q1)["Detailed description"])
        bugs_ = [r_ for r_ in table("Bugs")[1] if r_["Bug"]]
        assert bugs_[0]["Bug"] == str(p1) and bugs_[0]["Priority"] == "Critical", "Critical first, from the bug's severity"
        assert row("Bugs", p1)["Steps (player)"] == "1. Open the game\n2. Log in"
        assert row("Bugs", p1)["Detailed description"].startswith("Team note: Reproduced on 2 accounts\nWhere: ")
        assert "clip.mp4: http://9.9.9.9/public/sheet-file/" in row("Bugs", p1)["Files"]
        pr = [r_ for r_ in G["formulas"] if "/sheet-file/" + str(p1) + "/" in r_[1]]
        assert pr and pr[-1][0] == "'Bugs'!K2", pr                                   # the screenshot, not the video, in row 2
        assert sum(1 for q in G["reqs"] if q.get("updateDimensionProperties", {}).get("properties", {}).get("pixelSize") == 110) >= 1
        # the team picks a type and a priority, and fills in the description; a later note only changes its first line
        nq = [i for i, r_ in enumerate(table("Bugs")[1], start=2) if r_["Bug"] == str(q1)][0]
        put(f"Bugs!D{nq}", [["Question"]])
        n1 = [i for i, r_ in enumerate(table("Bugs")[1], start=2) if r_["Bug"] == str(p1)][0]
        put(f"Bugs!G{n1}", [["Team note: Reproduced on 2 accounts\nWhere: Login screen\nSteps: log in twice"]])
        store.set_bug(p1, staff_note="Only on Android")
        await bot.sync_dev_sheet()
        bugs_ = [r_ for r_ in table("Bugs")[1] if r_["Bug"]]
        assert bugs_[-1]["Bug"] == str(q1) and bugs_[-1]["Type"] == "Question", "questions go last"
        assert row("Bugs", p1)["Detailed description"] == "Team note: Only on Android\nWhere: Login screen\nSteps: log in twice"
        n1 = [i for i, r_ in enumerate(table("Bugs")[1], start=2) if r_["Bug"] == str(p1)][0]
        put(f"Bugs!C{n1}", [["Low"]]); store.set_bug(p1, staff_note=None)
        await bot.sync_dev_sheet()
        assert row("Bugs", p1)["Priority"] == "Low", "what the team picked isn't overwritten by the severity"
        assert row("Bugs", p1)["Detailed description"] == "Where: Login screen\nSteps: log in twice", "note removed → its line goes"
        for x_ in (p1, q1):
            store.set_bug(x_, status="rejected")
        await bot.sync_dev_sheet()

        # a sheet made with the old layout (Status, Area … Developer status): brought up to date, notes kept
        G["tabs"] = {}; G["ids"] = {"Bugs": 0}; drive_conf = json.loads(drive.conf_path().read_text()); drive_conf.pop("sheet_layout", None)
        drive.conf_path().write_text(json.dumps(drive_conf))
        old = ["Bug", "Status", "Reported", "Title", "What happened (player)", "English translation", "Area", "Game version",
               "Players affected", "Chief name", "Player UID", "Screenshots / videos", "Developer status", "Developer notes"]
        put("Bugs!A1", [old, [str(b), "Open – being investigated", "x", "Formula in report", "t", "", "Events", "1.0", "1", "Ragnar", "932025126", "", "Working on it", "old note"]])
        G["formats"] = 0
        await bot.sync_dev_sheet()
        head, rows = table("Bugs")
        assert head == ["Bug", "Action", "Priority", "Type", "Reproduced", "Title", "Detailed description", "Steps (player)", "What happened (player)", "English translation", "Preview", "Files", "Reported", "Chief name", "Player UID", "What was fixed"], head
        assert row("Bugs", b)["Detailed description"] == "old note" and "Closed" in G["ids"] and G["formats"] == 1
        assert max(c_ for (_, c_) in tab("Bugs")) == 16, "old columns cleared"

        # the sheet was deleted in Google Drive: a new one is made
        G["gone"] = True; G["perms"].clear()
        await bot.sync_dev_sheet()
        assert drive.sheet_status()["url"].endswith("/S2/edit") and G["perms"] and row("Bugs", b)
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
