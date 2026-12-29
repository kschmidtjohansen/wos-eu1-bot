"""The bot's Google login: database backups to the admin's Google Drive, and the shared bug sheet for the developers.

Set up once on the staff page (Settings → Data & backups → Google Drive: paste the Client ID and secret, then type the
code at google.com/device) – or with  sudo bash /opt/wos-src/deploy/setup-drive.sh . The login is kept in data/drive.json.
The bot only has the "drive.file" permission: it can see and change the files it made itself, nothing else.
"""
import gzip
import json
import os
import time
from pathlib import Path

import aiohttp

import store

OAUTH = os.environ.get("WOS_GOOGLE_OAUTH", "https://oauth2.googleapis.com")      # changeable for the tests only
GAPI = os.environ.get("WOS_GOOGLE_API", "https://www.googleapis.com")
SHEETS = os.environ.get("WOS_GOOGLE_SHEETS", "https://sheets.googleapis.com") + "/v4/spreadsheets"
TOKEN_URL = OAUTH + "/token"
API = GAPI + "/drive/v3"
UPLOAD = GAPI + "/upload/drive/v3/files?uploadType=multipart&fields=id,name,size"
SCOPE = "https://www.googleapis.com/auth/drive.file"


def conf_path() -> Path:
    return store.DATA_DIR / "drive.json"


def load_conf():
    try:
        c = json.loads(conf_path().read_text())
        return c if all(c.get(k) for k in ("client_id", "client_secret", "refresh_token", "folder_id")) else None
    except (OSError, ValueError):
        return None


def status() -> dict:
    c = load_conf()
    try:
        last = json.loads(store.get_raw("drive_last") or "{}")
    except ValueError:
        last = {}
    return {"configured": c is not None, "account": (c or {}).get("account") or "",
            "folder_url": f"https://drive.google.com/drive/folders/{c['folder_id']}" if c else None,
            "last_ok": last.get("ok_ts"), "last_name": last.get("name"), "last_error": last.get("error"),
            "last_try": last.get("ts")}


def due() -> bool:
    if load_conf() is None or not store.cfg("drive_enabled"):
        return False
    last = status()["last_ok"] or 0
    return time.time() - last >= store.cfg("drive_every_days") * 86400 - 3600


class DriveError(Exception):
    pass


async def _token(s: aiohttp.ClientSession, c: dict) -> str:
    async with s.post(TOKEN_URL, data={"client_id": c["client_id"], "client_secret": c["client_secret"],
                                       "refresh_token": c["refresh_token"], "grant_type": "refresh_token"}) as r:
        j = await r.json(content_type=None)
        if r.status != 200 or "access_token" not in j:
            if j.get("error") in ("invalid_grant", "unauthorized_client", "invalid_client"):
                raise DriveError("The Google login has expired or was removed – connect Google again under Settings → Data & backups.")
            raise DriveError(f"Google refused the login ({j.get('error') or r.status}).")
        return j["access_token"]


async def upload(path: Path) -> str:
    """Upload a gzipped copy of the backup and keep only the newest N copies. Returns the uploaded file name."""
    c = load_conf()
    if c is None:
        raise DriveError("Google Drive is not set up.")
    name = path.name + ".gz"
    data = gzip.compress(path.read_bytes())
    meta = json.dumps({"name": name, "parents": [c["folder_id"]]})
    boundary = "wosbot" + str(int(time.time() * 1000))
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{meta}\r\n"
            f"--{boundary}\r\nContent-Type: application/gzip\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=300)) as s:
        h = {"Authorization": "Bearer " + await _token(s, c)}
        async with s.post(UPLOAD, data=body, headers=dict(h, **{"Content-Type": f"multipart/related; boundary={boundary}"})) as r:
            if r.status not in (200, 201):
                t = await r.text()
                if r.status == 404:
                    raise DriveError("The bot's folder is gone from Google Drive – connect Google again under Settings → Data & backups.")
                raise DriveError(f"Upload failed ({r.status}): {t[:200]}")
        # keep the newest N backups in the folder
        q = f"'{c['folder_id']}' in parents and trashed=false"
        async with s.get(f"{API}/files", params={"q": q, "orderBy": "createdTime desc", "pageSize": "100",
                                                  "fields": "files(id,name,createdTime)"}, headers=h) as r:
            files = (await r.json(content_type=None)).get("files", []) if r.status == 200 else []
        for f in [f for f in files if f["name"].startswith("bugs-")][store.cfg("drive_keep"):]:
            async with s.delete(f"{API}/files/{f['id']}", headers=h):
                pass
    return name


def remember(name=None, error=None):
    st = status()
    rec = {"ts": int(time.time()), "ok_ts": int(time.time()) if name else st["last_ok"],
           "name": name or st["last_name"], "error": error}
    store.put_raw("drive_last", json.dumps(rec))


# ------------------------------------------------------------------ connect from the staff page (device code)
def _save_conf(c: dict):
    p = conf_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(c))
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def _google_error(j: dict, status) -> str:
    e = j.get("error")
    if isinstance(e, dict):
        return e.get("message") or str(status)
    return j.get("error_description") or e or str(status)


async def connect_start(client_id: str, client_secret: str) -> dict:
    """Step 1: ask Google for a short code the admin types at google.com/device. Returns {code, url, expires_in}."""
    client_id, client_secret = (client_id or "").strip(), (client_secret or "").strip()
    if not client_id.endswith(".apps.googleusercontent.com") or not client_secret:
        raise DriveError("That doesn't look right: the Client ID ends with .apps.googleusercontent.com – copy both again.")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as s:
        async with s.post(OAUTH + "/device/code", data={"client_id": client_id, "scope": SCOPE}) as r:
            j = await r.json(content_type=None)
    if r.status != 200:
        raise DriveError(f"Google said: {_google_error(j, r.status)}. Check that the client type is “TVs and Limited "
                         "Input devices” and that the Google Drive API is enabled.")
    store.put_raw("drive_pending", json.dumps({"client_id": client_id, "client_secret": client_secret, "device_code": j["device_code"],
                                               "interval": j.get("interval", 5), "until": int(time.time()) + int(j.get("expires_in", 1800))}))
    return {"code": j["user_code"], "url": j.get("verification_url") or j.get("verification_uri") or "https://www.google.com/device",
            "expires_in": j.get("expires_in", 1800), "interval": j.get("interval", 5)}


async def connect_poll() -> dict:
    """Step 2 (the staff page asks every few seconds): {"state": "waiting" | "done", "account"}. Errors raise DriveError."""
    try:
        p = json.loads(store.get_raw("drive_pending") or "")
    except ValueError:
        raise DriveError("Start again: press Connect.")
    if time.time() > p["until"]:
        store.put_raw("drive_pending", "")
        raise DriveError("The code ran out – press Connect again.")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as s:
        async with s.post(TOKEN_URL, data={"client_id": p["client_id"], "client_secret": p["client_secret"], "device_code": p["device_code"],
                                           "grant_type": "urn:ietf:params:oauth:grant-type:device_code"}) as r:
            t = await r.json(content_type=None)
        if r.status != 200 or not t.get("refresh_token"):
            if t.get("error") in ("authorization_pending", "slow_down"):
                return {"state": "waiting"}
            store.put_raw("drive_pending", "")
            if t.get("error") == "access_denied":
                raise DriveError("Access was not allowed on the Google page. Press Connect to try again.")
            raise DriveError(f"Google said: {_google_error(t, r.status)}")
        h = {"Authorization": "Bearer " + t["access_token"]}
        old = load_conf() or {}
        folder = old.get("folder_id")
        if folder and not old.get("client_id") == p["client_id"]:
            folder = None                                     # a new Google app can't see the old folder
        if not folder:
            async with s.post(f"{API}/files?fields=id", json={"name": "WOS EU1", "mimeType": "application/vnd.google-apps.folder"}, headers=h) as r:
                f = await r.json(content_type=None)
            if r.status not in (200, 201):
                raise DriveError(f"Could not make the folder in Google Drive ({_google_error(f, r.status)}). "
                                 "Is the Google Drive API enabled in your Google Cloud project?")
            folder = f["id"]
        acct = ""
        async with s.get(f"{API}/about", params={"fields": "user"}, headers=h) as r:
            if r.status == 200:
                acct = ((await r.json(content_type=None)).get("user") or {}).get("emailAddress", "")
    conf = {"client_id": p["client_id"], "client_secret": p["client_secret"], "refresh_token": t["refresh_token"],
            "folder_id": folder, "account": acct}
    if old.get("sheet_id") and folder == old.get("folder_id"):
        conf["sheet_id"] = old["sheet_id"]
    _save_conf(conf)
    store.put_raw("drive_pending", "")
    return {"state": "done", "account": acct}


def disconnect():
    try:
        conf_path().unlink()
    except FileNotFoundError:
        pass
    store.put_raw("drive_pending", "")


# ------------------------------------------------------------------ the shared bug sheet for the developers
# Two tabs: "Bugs" (every open bug passed to the admins, oldest first) and "Closed" (bugs that were fixed or closed,
# newest first, with why). Each update rewrites the bot's own columns; every other column – "Detailed description", "What was fixed" and
# any column the developers add themselves – travels with its bug by the bug number, also when it moves to "Closed".
# Rows without a bug number (the developers' own lines) are kept at the end. Player text is written as plain text
# (RAW – a report starting with "=" can't become a formula).
SHEET_TAB, CLOSED_TAB = "Bugs", "Closed"
# what the bot sends per bug ("_…" are suggestions for the team's columns, never shown as columns themselves)
BOT_COLS = ["Bug", "Action", "Reported", "Title", "What happened (player)", "English translation", "Chief name", "Player UID", "Files",
            "Steps (player)", "Preview", "_note", "_priority"]
ACTIONS = ["Investigating", "Fixed", "Close"]                  # the Action dropdown – the bot carries them out
CLOSED_COLS = ["Bug", "Closed"] + BOT_COLS[2:11]
NOTES = "Detailed description"      # written by the staff who check the bug – the first thing the developers read
FIXED = "What was fixed"            # filled in by the team: the patch-notes line for that bug says this
PRIORITY, TYPE, REPRO = "Priority", "Type", "Reproduced"   # the team's dropdowns – one tap each
PICKS = {PRIORITY: ["Critical", "High", "Normal", "Low"], TYPE: ["Bug", "Question", "Not a bug"], REPRO: ["Yes", "No", "Not tried"]}
TEAM_COLS = {PRIORITY, TYPE, REPRO, NOTES, FIXED}
RENAMED = {"Developer notes": NOTES}  # earlier names of the staff columns: their text moves along
# the order people see: what the developers need first, the player's details after
OPEN_ORDER = ["Bug", "Action", PRIORITY, TYPE, REPRO, "Title", NOTES, "Steps (player)", "What happened (player)",
              "English translation", "Preview", "Files", "Reported", "Chief name", "Player UID", FIXED]
CLOSED_ORDER = ["Bug", "Closed"] + OPEN_ORDER[2:]
WIDTHS = {"Bug": 60, "Action": 120, "Closed": 150, PRIORITY: 100, TYPE: 110, REPRO: 110, "Title": 220, NOTES: 380,
          "Steps (player)": 300, "What happened (player)": 420, "English translation": 320, "Preview": 170, "Files": 280,
          "Reported": 95, "Chief name": 120, "Player UID": 110, FIXED: 300}
TEMPLATE = ["Where:", "Steps:", "Expected:", "Actual:"]      # the Detailed description starts as this – fill in the lines
NOTE_HEAD = "Team note:"


def describe(cell: str, note) -> str:
    """The Detailed description to write: what the team wrote, with the template when it's empty, and the moderator's
    note (from Discord / the staff page) kept up to date as its first line."""
    lines = (cell or "").replace("\r", "").split("\n")
    if lines and lines[0].startswith(NOTE_HEAD):
        lines = lines[1:]
    body = "\n".join(lines).strip("\n")
    if not body.strip():
        body = "\n".join(x + " " for x in TEMPLATE).rstrip()
    return (f"{NOTE_HEAD} {' '.join(note.split())}\n" if note else "") + body


def _rank(cells: dict) -> tuple:
    """Sort order: real bugs before questions, then Critical → High → Normal → not set → Low."""
    pr = {"critical": 0, "high": 1, "normal": 2, "": 3, "low": 4}.get(str(cells.get(PRIORITY, "")).strip().lower(), 3)
    return (1 if str(cells.get(TYPE, "")).strip().lower() in ("question", "not a bug") else 0, pr)
# columns of earlier layouts: dropped when an older sheet is brought up to date (not developers' columns)
OLD_COLS = {"Status", "Area", "Game version", "Players affected", "Screenshots / videos", "Developer status"}
LAYOUT = 5


def sheet_status() -> dict:
    c = load_conf() or {}
    try:
        last = json.loads(store.get_raw("devsheet_last") or "{}")
    except ValueError:
        last = {}
    sid = c.get("sheet_id")
    return {"url": f"https://docs.google.com/spreadsheets/d/{sid}/edit" if sid else None, "last_ok": last.get("ok_ts"),
            "last_error": last.get("error"), "last_try": last.get("ts"), "rows": last.get("rows")}


def _sheet_remember(rows=None, error=None):
    st = sheet_status()
    store.put_raw("devsheet_last", json.dumps({"ts": int(time.time()), "ok_ts": int(time.time()) if error is None else st["last_ok"],
                                               "error": error, "rows": rows if rows is not None else st["rows"]}))


async def _gjson(r):
    try:
        return await r.json(content_type=None)
    except ValueError:
        return {}


def _sheets_disabled(j: dict) -> str:
    """Google's "Sheets API has not been used in project … / it is disabled" → a plain sentence with the link."""
    msg = _google_error(j, "")
    if "has not been used" in msg or "is disabled" in msg or "SERVICE_DISABLED" in json.dumps(j):
        import re
        m = re.search(r"https://console\.developers\.google\.com/\S+|https://console\.cloud\.google\.com/\S+", msg)
        return ("The Google Sheets API is switched off in your Google Cloud project. Open "
                + (m.group(0).rstrip(".") if m else "console.cloud.google.com → APIs → Google Sheets API")
                + " and press Enable, wait a minute, then press Update now.")
    return ""


def _col(n: int) -> str:
    """1 → A, 27 → AA."""
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _bug_no(v) -> int:
    v = str(v or "").strip().lstrip("#")
    return int(v) if v.isdigit() else 0


def _read_tab(values: list):
    """→ (header, {bug: {header: value}}, [rows without a bug number as {header: value}])"""
    if not values:
        return [], {}, []
    head = [RENAMED.get(str(h).strip(), str(h).strip()) for h in values[0]]
    rows, loose = {}, []
    for raw in values[1:]:
        cells = {head[i]: v for i, v in enumerate(raw) if i < len(head) and head[i] and str(v).strip() != ""}
        if not cells:
            continue
        no = _bug_no(raw[0] if raw else "")
        if no:
            rows[no] = cells
        else:
            loose.append(cells)
    return head, rows, loose


def _format_requests(gid: int, ncols: int, widths: list, action_col=None, picks=None, colour=None) -> list:
    wrap = {"repeatCell": {"range": {"sheetId": gid, "startColumnIndex": 0, "endColumnIndex": ncols},
                           "cell": {"userEnteredFormat": {"wrapStrategy": "WRAP", "verticalAlignment": "TOP",
                                                          "textFormat": {"fontSize": 11}}},
                           "fields": "userEnteredFormat(wrapStrategy,verticalAlignment,textFormat.fontSize)"}}
    bold = {"repeatCell": {"range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": 1},
                           "cell": {"userEnteredFormat": {"textFormat": {"bold": True}, "backgroundColor": {"red": .9, "green": .93, "blue": .98}}},
                           "fields": "userEnteredFormat(textFormat,backgroundColor)"}}
    clear_rules = {"setDataValidation": {"range": {"sheetId": gid}}}          # the old "Developer status" dropdown
    freeze = {"updateSheetProperties": {"properties": {"sheetId": gid, "gridProperties": {"frozenRowCount": 1, "frozenColumnCount": 1}},
                                        "fields": "gridProperties(frozenRowCount,frozenColumnCount)"}}
    sizes = [{"updateDimensionProperties": {"range": {"sheetId": gid, "dimension": "COLUMNS", "startIndex": i, "endIndex": i + 1},
                                            "properties": {"pixelSize": w}, "fields": "pixelSize"}} for i, w in enumerate(widths)]
    out = [wrap, bold, clear_rules, freeze] + sizes
    if action_col is not None:
        out.append({"setDataValidation": {"range": {"sheetId": gid, "startRowIndex": 1, "startColumnIndex": action_col, "endColumnIndex": action_col + 1},
                                          "rule": {"condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": v} for v in ACTIONS]},
                                                   "showCustomUi": True, "strict": False}}})
        out.append({"repeatCell": {"range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": 1, "startColumnIndex": action_col, "endColumnIndex": action_col + 1},
                                   "cell": {"userEnteredFormat": {"textFormat": {"bold": True}, "backgroundColor": {"red": 1, "green": .95, "blue": .8}}},
                                   "fields": "userEnteredFormat(textFormat,backgroundColor)"}})
    for col, values in (picks or {}).items():          # Priority / Type / Reproduced: dropdowns
        out.append({"setDataValidation": {"range": {"sheetId": gid, "startRowIndex": 1, "startColumnIndex": col, "endColumnIndex": col + 1},
                                          "rule": {"condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": v} for v in values]},
                                                   "showCustomUi": True, "strict": False}}})
    if colour:                                          # whole rows coloured by Priority; questions greyed out
        pcol, tcol = colour
        whole = {"sheetId": gid, "startRowIndex": 1, "startColumnIndex": 0, "endColumnIndex": ncols}
        for i, (formula, fmt) in enumerate((
                (f'=${_col(pcol + 1)}2="Critical"', {"backgroundColor": {"red": .96, "green": .8, "blue": .8}}),
                (f'=${_col(pcol + 1)}2="High"', {"backgroundColor": {"red": .99, "green": .9, "blue": .8}}),
                (f'=${_col(tcol + 1)}2="Question"', {"textFormat": {"foregroundColor": {"red": .55, "green": .55, "blue": .55}}}),
                (f'=${_col(tcol + 1)}2="Not a bug"', {"textFormat": {"foregroundColor": {"red": .55, "green": .55, "blue": .55}}}))):
            out.append({"addConditionalFormatRule": {"index": i, "rule": {"ranges": [whole], "booleanRule": {
                "condition": {"type": "CUSTOM_FORMULA", "values": [{"userEnteredValue": formula}]}, "format": fmt}}}})
    return out


async def _make_sheet(s, h, c: dict, title: str) -> str:
    body = {"properties": {"title": title},
            "sheets": [{"properties": {"title": SHEET_TAB}}, {"properties": {"title": CLOSED_TAB}}]}
    async with s.post(SHEETS, json=body, headers=h) as r:
        j = await _gjson(r)
    if r.status not in (200, 201):
        raise DriveError(_sheets_disabled(j) or f"Could not make the sheet ({_google_error(j, r.status)}).")
    sid = j["spreadsheetId"]
    # into the bot's folder, and anyone with the link can open and write in it
    async with s.patch(f"{API}/files/{sid}", params={"addParents": c["folder_id"], "fields": "id"}, json={}, headers=h):
        pass
    async with s.post(f"{API}/files/{sid}/permissions", json={"role": "writer", "type": "anyone"}, headers=h) as r:
        if r.status not in (200, 201):
            j = await _gjson(r)
            raise DriveError(f"The sheet was made, but sharing it failed ({_google_error(j, r.status)}).")
    c["sheet_id"] = sid
    c.pop("sheet_layout", None)
    _save_conf(c)
    return sid


async def _tabs(s, h, sid: str) -> dict:
    """{tab title: sheetId}; adds the "Closed" tab to a sheet made before it existed. None = the sheet is gone."""
    async with s.get(f"{SHEETS}/{sid}", params={"fields": "sheets.properties(sheetId,title)"}, headers=h) as r:
        j = await _gjson(r)
    if r.status in (403, 404):
        return None
    if r.status != 200:
        raise DriveError(_sheets_disabled(j) or f"Could not read the sheet ({_google_error(j, r.status)}).")
    tabs = {t["properties"]["title"]: t["properties"]["sheetId"] for t in j.get("sheets", [])}
    if SHEET_TAB not in tabs:                           # renamed by someone: use the first tab
        first = j["sheets"][0]["properties"]
        tabs = dict(tabs, **{SHEET_TAB: first["sheetId"]})
        tabs["_bugs_title"] = first["title"]
    if CLOSED_TAB not in tabs:
        async with s.post(f"{SHEETS}/{sid}:batchUpdate", json={"requests": [{"addSheet": {"properties": {"title": CLOSED_TAB}}}]},
                          headers=h) as r:
            j = await _gjson(r)
        if r.status != 200:
            raise DriveError(f"Could not add the Closed tab ({_google_error(j, r.status)}).")
        tabs[CLOSED_TAB] = j["replies"][0]["addSheet"]["properties"]["sheetId"]
    return tabs


async def read_input() -> dict:
    """What people wrote in the sheet: {"actions": {bug number: Action} (Bugs tab), "fixed": {bug number: What was fixed}
    (both tabs), "new": [rows without a bug number that have a Title – bugs the team found themselves:
    {"row", "title", "text", "action", "fixed"}], "tab": the Bugs tab's name}."""
    empty = {"actions": {}, "fixed": {}, "new": [], "tab": SHEET_TAB}
    c = load_conf()
    if c is None or not c.get("sheet_id"):
        return empty
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as s:
            h = {"Authorization": "Bearer " + await _token(s, c)}
            tabs = await _tabs(s, h, c["sheet_id"])
            if tabs is None:
                return empty
            tab = tabs.get("_bugs_title", SHEET_TAB)
            async with s.get(f"{SHEETS}/{c['sheet_id']}/values:batchGet", params=[("ranges", f"'{tab}'!A:ZZ"), ("ranges", f"'{CLOSED_TAB}'!A:ZZ")],
                             headers=h) as r:
                j = await _gjson(r)
            if r.status != 200:
                raise DriveError(_sheets_disabled(j) or f"Could not read the sheet ({_google_error(j, r.status)}).")
    except (aiohttp.ClientError, TimeoutError):
        raise DriveError("Google didn't answer – it's tried again in a few minutes.")
    got = [v.get("values", []) for v in j.get("valueRanges", [])] + [[], []]
    values = got[0]
    head, rows, _ = _read_tab(values)
    _, crows, _ = _read_tab(got[1])
    if "Action" not in head:
        return dict(empty, tab=tab)
    new = []
    for i, raw in enumerate(values[1:], start=2):
        cells = {head[k]: str(v).strip() for k, v in enumerate(raw) if k < len(head) and head[k]}
        if not _bug_no(raw[0] if raw else "") and cells.get("Title"):
            new.append({"row": i, "title": cells["Title"], "text": cells.get("What happened (player)", ""),
                        "action": cells.get("Action", ""), "fixed": cells.get(FIXED, "")})
    fixed = {no: str(cells.get(FIXED, "")).strip() for no, cells in {**crows, **rows}.items() if FIXED in cells}
    return {"actions": {no: str(cells.get("Action", "")).strip() for no, cells in rows.items()}, "fixed": fixed, "new": new, "tab": tab}


async def read_actions() -> dict:
    return (await read_input())["actions"]


async def write_numbers(tab: str, pairs: list):
    """Put the new bug numbers into column A of the rows the team added ([(sheet row, bug number)])."""
    c = load_conf()
    if not pairs or c is None:
        return
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as s:
        h = {"Authorization": "Bearer " + await _token(s, c)}
        data = [{"range": f"'{tab}'!A{row}", "values": [[str(no)]]} for row, no in pairs]
        async with s.post(f"{SHEETS}/{c['sheet_id']}/values:batchUpdate", json={"valueInputOption": "RAW", "data": data}, headers=h) as r:
            if r.status != 200:
                raise DriveError(f"Could not write the new bug numbers ({_google_error(await _gjson(r), r.status)}).")


async def sync_sheet(rows: list, closed_label, title: str = "Bugs for the developers") -> str:
    """Bring the shared sheet up to date. rows = one list per open bug in BOT_COLS order (bug number first, oldest
    first). closed_label(bug) = the text for the "Closed" column of a bug that is in the sheet but no longer open.
    Returns the sheet's link."""
    c = load_conf()
    if c is None:
        raise DriveError("Google isn't connected – Settings → Data & backups → Google Drive.")
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=120)) as s:
            h = {"Authorization": "Bearer " + await _token(s, c)}
            sid = c.get("sheet_id")
            tabs = await _tabs(s, h, sid) if sid else None
            if tabs is None:                                # none yet, or deleted in Google Drive: make a new one
                sid = await _make_sheet(s, h, c, title)
                tabs = await _tabs(s, h, sid)
            bugs_tab = tabs.get("_bugs_title", SHEET_TAB)
            async with s.get(f"{SHEETS}/{sid}/values:batchGet", params=[("ranges", f"'{bugs_tab}'!A:ZZ"), ("ranges", f"'{CLOSED_TAB}'!A:ZZ")],
                             headers=h) as r:
                j = await _gjson(r)
            if r.status != 200:
                raise DriveError(_sheets_disabled(j) or f"Could not read the sheet ({_google_error(j, r.status)}).")
            got = [v.get("values", []) for v in j.get("valueRanges", [])] + [[], []]
            ohead, orows, oloose = _read_tab(got[0])
            chead, crows, closse = _read_tab(got[1])
            known = set(BOT_COLS) | set(CLOSED_COLS) | OLD_COLS | TEAM_COLS
            extra = []                                      # columns the developers added, in the order they first appear
            for hd in ohead + chead:
                if hd and hd not in known and hd not in extra:
                    extra.append(hd)
            mine = {**crows, **orows}                       # what each bug carries: notes and own columns
            open_ids = [int(r[0]) for r in rows]
            ohd, chd = OPEN_ORDER + extra, CLOSED_ORDER + extra
            line = lambda hd, cells: [str(cells.get(x, "") if cells.get(x) is not None else "") for x in hd]
            body, previews = [ohd], {}
            merged = []
            for r in rows:
                had = mine.get(int(r[0]), {})
                bot = dict(zip(BOT_COLS, r))
                cells = {**had, **{k: v for k, v in bot.items() if not k.startswith("_")}}
                cells[NOTES] = describe(had.get(NOTES, ""), bot.get("_note"))
                if not str(had.get(PRIORITY, "")).strip() and bot.get("_priority"):
                    cells[PRIORITY] = bot["_priority"]            # from the bug's severity, until someone picks one
                merged.append(cells)
            merged.sort(key=_rank)                                # stable: same rank keeps the bot's order
            for cells in merged:
                if cells.get("Preview"):
                    previews[len(body) + 1] = cells["Preview"]     # sheet row → image link (written as a picture below)
                body.append(line(ohd, {**cells, "Preview": ""}))
            for cells in oloose:                            # lines without a bug number stay at the end, as they are
                body.append(line(ohd, cells))
            closed = []
            for no in sorted(set(orows) | set(crows), reverse=True):
                if no in open_ids:
                    continue
                had = mine[no]
                closed.append(line(chd, {**had, "Bug": str(no), "Closed": closed_label(no) or had.get("Closed") or "Closed"}))
            cbody = [chd] + closed + [line(chd, cl) for cl in closse]
            data = [{"range": f"'{bugs_tab}'!A1", "values": body}, {"range": f"'{CLOSED_TAB}'!A1", "values": cbody}]
            async with s.post(f"{SHEETS}/{sid}/values:batchUpdate", json={"valueInputOption": "RAW", "data": data}, headers=h) as r:
                j = await _gjson(r)
            if r.status != 200:
                raise DriveError(_sheets_disabled(j) or f"Could not write the sheet ({_google_error(j, r.status)}).")
            pics = []
            if previews:                                   # small pictures of the first screenshot: =IMAGE("…")
                pc = _col(ohd.index("Preview") + 1)
                pics = [{"range": f"'{bugs_tab}'!{pc}{row}", "values": [[f'=IMAGE("{url}")']]} for row, url in previews.items()
                        if url.startswith(("http://", "https://")) and '"' not in url]
            if pics:
                async with s.post(f"{SHEETS}/{sid}/values:batchUpdate", json={"valueInputOption": "USER_ENTERED", "data": pics}, headers=h):
                    pass
            # what's left of the old version below and to the right of the new one
            clear = []
            for tab, tbl, old in ((bugs_tab, body, got[0]), (CLOSED_TAB, cbody, got[1])):
                width = len(tbl[0])
                if len(old) > len(tbl):
                    clear.append(f"'{tab}'!A{len(tbl) + 1}:ZZ")
                if max([len(x) for x in old] + [0]) > width:
                    clear.append(f"'{tab}'!{_col(width + 1)}1:ZZ")
            if clear:
                async with s.post(f"{SHEETS}/{sid}/values:batchClear", json={"ranges": clear}, headers=h):
                    pass
            reqs = []
            if c.get("sheet_layout") != LAYOUT:              # looks only – first time, or a sheet from an older layout
                picks = lambda hd: {hd.index(k): v for k, v in PICKS.items()}
                reqs = (_format_requests(tabs[SHEET_TAB], len(ohd), [WIDTHS.get(x, 220) for x in ohd], 1, picks(ohd),
                                         (ohd.index(PRIORITY), ohd.index(TYPE)))
                        + _format_requests(tabs[CLOSED_TAB], len(chd), [WIDTHS.get(x, 220) for x in chd], None, picks(chd)))
            for gid, tbl in ((tabs[SHEET_TAB], body), (tabs[CLOSED_TAB], cbody)):   # every row as tall as its text
                if len(tbl) > 1:
                    reqs.append({"autoResizeDimensions": {"dimensions": {"sheetId": gid, "dimension": "ROWS", "startIndex": 1, "endIndex": len(tbl)}}})
            for row in previews:                           # a row with a picture is at least tall enough to see it
                est = max(sum(max(1, -(-len(ln) * 7 // max(WIDTHS.get(h_, 220) - 10, 40))) for ln in str(v).split("\n")) * 19 + 8
                          for h_, v in zip(ohd, body[row - 1]))
                if est < 110:
                    reqs.append({"updateDimensionProperties": {"range": {"sheetId": tabs[SHEET_TAB], "dimension": "ROWS", "startIndex": row - 1,
                                                                         "endIndex": row}, "properties": {"pixelSize": 110}, "fields": "pixelSize"}})
            if reqs:
                async with s.post(f"{SHEETS}/{sid}:batchUpdate", json={"requests": reqs}, headers=h) as r:
                    if r.status == 200 and c.get("sheet_layout") != LAYOUT:
                        c["sheet_layout"] = LAYOUT
                        _save_conf(c)
    except DriveError as exc:
        _sheet_remember(error=str(exc))
        raise
    except (aiohttp.ClientError, TimeoutError) as exc:
        _sheet_remember(error=f"Google didn't answer ({exc.__class__.__name__}).")
        raise DriveError("Google didn't answer – it's tried again with the next list.")
    _sheet_remember(rows=len(rows))
    return sheet_status()["url"]
