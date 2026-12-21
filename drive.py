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
# The bot writes only its own columns (A–L) in the rows of the bugs; the developers' columns (M onward) are never
# touched, rows are never moved or deleted (a closed bug says so in "Status"), and player text is written as plain
# text (RAW – a report starting with "=" can't become a formula).
SHEET_TAB = "Bugs"
BOT_COLS = ["Bug", "Status", "Reported", "Title", "What happened (player)", "English translation", "Area", "Game version",
            "Players affected", "Chief name", "Player UID", "Screenshots / videos"]
DEV_COLS = ["Developer status", "Developer notes"]
DEV_CHOICES = ["Working on it", "Fixed", "Need more info", "Not a bug", "Won't fix"]
_LAST = chr(ord("A") + len(BOT_COLS) - 1)                      # "L"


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


async def _make_sheet(s, h, c: dict, title: str) -> str:
    body = {"properties": {"title": title},
            "sheets": [{"properties": {"title": SHEET_TAB, "gridProperties": {"frozenRowCount": 1, "frozenColumnCount": 1}}}]}
    async with s.post(SHEETS, json=body, headers=h) as r:
        j = await _gjson(r)
    if r.status not in (200, 201):
        raise DriveError(_sheets_disabled(j) or f"Could not make the sheet ({_google_error(j, r.status)}).")
    sid, gid = j["spreadsheetId"], j["sheets"][0]["properties"]["sheetId"]
    # into the bot's folder, and anyone with the link can open and write in it
    async with s.patch(f"{API}/files/{sid}", params={"addParents": c["folder_id"], "fields": "id"}, json={}, headers=h):
        pass
    async with s.post(f"{API}/files/{sid}/permissions", json={"role": "writer", "type": "anyone"}, headers=h) as r:
        if r.status not in (200, 201):
            j = await _gjson(r)
            raise DriveError(f"The sheet was made, but sharing it failed ({_google_error(j, r.status)}).")
    head = BOT_COLS + DEV_COLS
    async with s.put(f"{SHEETS}/{sid}/values/{SHEET_TAB}!A1", params={"valueInputOption": "RAW"},
                     json={"values": [head]}, headers=h):
        pass
    widths = [60, 150, 95, 220, 420, 320, 110, 100, 80, 120, 110, 160, 140, 320]
    wrap = {"repeatCell": {"range": {"sheetId": gid, "startColumnIndex": 0, "endColumnIndex": len(head)},
                           "cell": {"userEnteredFormat": {"wrapStrategy": "WRAP", "verticalAlignment": "TOP"}},
                           "fields": "userEnteredFormat(wrapStrategy,verticalAlignment)"}}
    bold = {"repeatCell": {"range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": 1},
                           "cell": {"userEnteredFormat": {"textFormat": {"bold": True}, "backgroundColor": {"red": .9, "green": .93, "blue": .98}}},
                           "fields": "userEnteredFormat(textFormat,backgroundColor)"}}
    devbg = {"repeatCell": {"range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": 1, "startColumnIndex": len(BOT_COLS),
                                      "endColumnIndex": len(head)},
                            "cell": {"userEnteredFormat": {"textFormat": {"bold": True}, "backgroundColor": {"red": 1, "green": .95, "blue": .8}}},
                            "fields": "userEnteredFormat(textFormat,backgroundColor)"}}
    pick = {"setDataValidation": {"range": {"sheetId": gid, "startRowIndex": 1, "startColumnIndex": len(BOT_COLS), "endColumnIndex": len(BOT_COLS) + 1},
                                  "rule": {"condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": v} for v in DEV_CHOICES]},
                                           "showCustomUi": True, "strict": False}}}
    sizes = [{"updateDimensionProperties": {"range": {"sheetId": gid, "dimension": "COLUMNS", "startIndex": i, "endIndex": i + 1},
                                            "properties": {"pixelSize": w}, "fields": "pixelSize"}} for i, w in enumerate(widths)]
    async with s.post(f"{SHEETS}/{sid}:batchUpdate", json={"requests": [wrap, bold, devbg, pick] + sizes}, headers=h):
        pass                                                   # looks only – the sheet works without it
    c["sheet_id"] = sid
    _save_conf(c)
    return sid


async def sync_sheet(rows: list, closed_label, title: str = "Bugs for the developers") -> str:
    """Bring the shared sheet up to date. rows = one list per open bug (BOT_COLS order, bug number first, oldest
    first). closed_label(bug_id) gives the Status text for a bug that is in the sheet but no longer open (or None to
    leave it). Returns the sheet's link."""
    c = load_conf()
    if c is None:
        raise DriveError("Google isn't connected – Settings → Data & backups → Google Drive.")
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=120)) as s:
            h = {"Authorization": "Bearer " + await _token(s, c)}
            sid = c.get("sheet_id")
            ids = None
            if sid:
                async with s.get(f"{SHEETS}/{sid}/values/{SHEET_TAB}!A:B", headers=h) as r:
                    j = await _gjson(r)
                if r.status == 200:
                    ids = j.get("values", [])
                elif r.status in (403, 404):                   # deleted (or no longer ours): make a new one
                    sid = None
                else:
                    raise DriveError(_sheets_disabled(j) or f"Could not read the sheet ({_google_error(j, r.status)}).")
            if not sid:
                sid = await _make_sheet(s, h, c, title)
                ids = [BOT_COLS[:2]]
            where, status_now = {}, {}
            for i, row in enumerate(ids or []):
                if i and row and str(row[0]).strip().lstrip("#").isdigit():
                    where[int(str(row[0]).strip().lstrip("#"))] = i + 1      # sheet row number
                    status_now[int(str(row[0]).strip().lstrip("#"))] = row[1] if len(row) > 1 else ""
            data, nxt, open_ids = [], max([len(ids or [])] + list(where.values())) + 1, set()
            for row in rows:
                bid = int(row[0])
                open_ids.add(bid)
                n = where.get(bid)
                if n is None:
                    n, nxt = nxt, nxt + 1
                data.append({"range": f"{SHEET_TAB}!A{n}:{_LAST}{n}", "values": [[str(v) if v is not None else "" for v in row]]})
            for bid, n in where.items():
                if bid in open_ids:
                    continue
                label = closed_label(bid)
                if label and label != status_now.get(bid):
                    data.append({"range": f"{SHEET_TAB}!B{n}", "values": [[label]]})
            if data:
                async with s.post(f"{SHEETS}/{sid}/values:batchUpdate", json={"valueInputOption": "RAW", "data": data}, headers=h) as r:
                    j = await _gjson(r)
                if r.status != 200:
                    raise DriveError(_sheets_disabled(j) or f"Could not write the sheet ({_google_error(j, r.status)}).")
    except DriveError as exc:
        _sheet_remember(error=str(exc))
        raise
    except (aiohttp.ClientError, TimeoutError) as exc:
        _sheet_remember(error=f"Google didn't answer ({exc.__class__.__name__}).")
        raise DriveError("Google didn't answer – it's tried again with the next list.")
    _sheet_remember(rows=len(rows))
    return sheet_status()["url"]
