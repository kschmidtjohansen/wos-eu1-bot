#!/usr/bin/env python3
"""WOS EU1 – down alert. Runs beside the bot once a minute (wos-watch.timer), as the bot's own user.

The bot writes "alive_ts" in its database every minute while it is connected to Discord. When that stops for more
than 3 minutes on two checks in a row, this posts in the staff alerts channel through the webhook the bot set up
(it works while the bot is down) and sends a phone notification to staff who turned on "The bot goes down or comes
back". Once an hour while it lasts it says so again, and it says when the bot is back.

It only reads the database. Its own memory (down since when, alert sent) is in $STATE_DIRECTORY/state.json.
Test settings: WOS_DB, WOS_WATCH_STATE, WOS_WATCH_NOW, WOS_WATCH_SERVICE (active/inactive instead of asking systemd).
"""
import json
import os
import sqlite3
import subprocess
import sys
import time
import urllib.request

STALE = 180          # seconds without a heartbeat before a check counts as failed
CHECKS = 2           # failed checks in a row before the alert goes out (an update's restart never gets there)
REMIND = 3600        # repeat while it lasts
DB = os.environ.get("WOS_DB", "bugs.db")
STATE = os.environ.get("WOS_WATCH_STATE") or os.path.join(os.environ.get("STATE_DIRECTORY", "/var/lib/wos-watch"), "state.json")
NOW = int(os.environ.get("WOS_WATCH_NOW") or time.time())


def read_db():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=10)
    con.row_factory = sqlite3.Row
    raw = {r["key"]: r["value"] for r in con.execute(
        "SELECT key, value FROM settings WHERE key IN ('alive_ts','watch_webhook','push_vapid_private')")}
    try:
        devices = [dict(r) for r in con.execute("SELECT * FROM staff_push WHERE ',' || topics || ',' LIKE '%,bot_down,%'")]
    except sqlite3.Error:
        devices = []
    con.close()
    return raw, devices


def service_running() -> bool:
    forced = os.environ.get("WOS_WATCH_SERVICE")
    if forced:
        return forced == "active"
    r = subprocess.run(["systemctl", "is-active", "--quiet", "wosbot"], check=False)
    return r.returncode == 0


def admin_role() -> str:
    try:
        for line in open(".env", encoding="utf-8"):
            if line.startswith("ADMIN_ROLE_ID="):
                v = line.split("=", 1)[1].strip()
                return v if v.isdigit() else ""
    except OSError:
        pass
    return ""


def span(sec: int) -> str:
    m = max(1, round(sec / 60))
    if m < 60:
        return f"{m} minute{'s' if m != 1 else ''}"
    h, m = divmod(m, 60)
    return f"{h} h {m} min" if m else f"{h} hour{'s' if h != 1 else ''}"


def post(url: str, text: str, ping: str = "") -> bool:
    if not url:
        return False
    body = {"content": (f"<@&{ping}> " if ping else "") + text, "username": "WOS EU1 watch",
            "allowed_mentions": {"roles": [ping] if ping else []}}
    req = urllib.request.Request(url + ("&" if "?" in url else "?") + "wait=true", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "wos-eu1-watch"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return 200 <= r.status < 300
    except Exception as exc:  # noqa: BLE001
        print(f"webhook: {exc!r}", file=sys.stderr)
        return False


def push(devices, pem, title: str, body: str):
    if not devices or not pem:
        return
    try:
        from pywebpush import webpush
        from py_vapid import Vapid01
    except ImportError:
        return
    vapid = Vapid01.from_pem(pem.encode())
    data = json.dumps({"title": title, "body": body, "url": "./#inbox", "tag": "bot-down", "staff": True})
    for d in devices:
        try:
            webpush({"endpoint": d["endpoint"], "keys": {"p256dh": d["p256dh"], "auth": d["auth"]}}, data,
                    vapid_private_key=vapid, vapid_claims={"sub": "mailto:noreply@wos-eu1.invalid"}, ttl=3600, timeout=10)
        except Exception as exc:  # noqa: BLE001
            print(f"push: {exc!r}", file=sys.stderr)


def load_state() -> dict:
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(st: dict):
    os.makedirs(os.path.dirname(STATE) or ".", exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f)
    os.replace(tmp, STATE)


def main():
    st = load_state()
    try:
        raw, devices = read_db()
    except sqlite3.Error as exc:
        print(f"database: {exc!r}", file=sys.stderr)       # nothing to go on – try again next minute
        return
    alive = int(raw.get("alive_ts") or 0)
    hook, pem = raw.get("watch_webhook") or "", raw.get("push_vapid_private") or ""
    if not alive:
        return                                               # this bot version doesn't send heartbeats yet

    if NOW - alive <= STALE:                                 # all good
        if st.get("alerted"):
            down = int(st.get("since") or alive)
            post(hook, f"🟢 **The bot is back** after {span(NOW - down)}.")
            push(devices, pem, "The bot is back", f"It was down for {span(NOW - down)}.")
        if st:
            save_state({})
        return

    st["fails"] = int(st.get("fails") or 0) + 1
    st.setdefault("since", alive)
    if st["fails"] >= CHECKS and not st.get("alerted"):
        running = service_running()
        why = ("The bot program is running but isn't connected to Discord, or it's stuck. If Discord itself has "
               "problems (discordstatus.com) it comes back by itself; otherwise restart it on the server: "
               "`sudo systemctl restart wosbot`" if running else
               "The bot program has stopped and isn't starting again. On the server, "
               "`sudo journalctl -u wosbot -n 50` shows why.")
        ok = post(hook, f"🔴 **The bot is down.** Its last sign of life was <t:{alive}:t> (<t:{alive}:R>).\n{why}\n"
                        "Bug reports, the website form and the staff page don't work until it's back – "
                        "this channel gets a message when it is.", admin_role())
        push(devices, pem, "The bot is down", f"No answer for {span(NOW - alive)}. Bug reports and the staff "
                                              "page don't work until it's back.")
        st["alerted"], st["reminded"], st["posted"] = NOW, NOW, ok
    elif st.get("alerted") and NOW - int(st.get("reminded") or 0) >= REMIND:
        post(hook, f"🔴 The bot is still down (since <t:{alive}:t>, {span(NOW - alive)}).")
        st["reminded"] = NOW
    save_state(st)


if __name__ == "__main__":
    main()
