#!/usr/bin/env python3
"""WOS EU1 – keep trying to create the Oracle server until Oracle has room ("Out of capacity").

Runs on the old (Google) server, which is always on, so it keeps going when you log out. It presses "Apply" on the
Resource Manager stack you saved from the Create instance form, waits for the result, and tries again a few minutes
later until it works. Then it posts the new server's address in the staff alerts channel (the down alert's webhook)
and stops.

  1. On the Google server:   curl -fsSL https://raw.githubusercontent.com/kschmidtjohansen/wos-eu1-bot/main/deploy/oracle-retry.py -o /tmp/oracle-retry.py && sudo python3 /tmp/oracle-retry.py setup
     It makes a login key for Oracle and prints one line to paste in Oracle's Cloud Shell.
  2. In Cloud Shell: paste that line. It adds the key to your Oracle user and prints one "start" line.
  3. On the Google server: paste the "start" line.
  Then:  sudo python3 /opt/wos-retry/oracle-retry.py status   (or: test – posts a test message; stop)

The private key never leaves the Google server; only its public half goes to Oracle.
It runs as the service wos-retry: it starts again by itself after a restart, and every bot update ("Update bugbot")
installs the newest version of this file (install.sh calls "service"). It never gives up: after 5 errors in a row
that aren't "Out of capacity" it warns once in the alerts channel and slows to one try an hour until it works again.
Once a day (and right after it starts for the first time) it posts a short "still trying" status. When the server
exists it posts the address, marks itself done and stays off.

Test settings: WOS_RETRY_DIR, WOS_DB, WOS_RETRY_WAIT / WOS_RETRY_SLOW (seconds between tries), WOS_RETRY_POLL,
WOS_RETRY_MAX (stop after that many tries), WOS_RETRY_NOW (clock offset in seconds).
"""
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

HOME = os.environ.get("WOS_RETRY_DIR", "/opt/wos-retry")
KEY = os.path.join(HOME, "oci_api_key.pem")
CONF = os.path.join(HOME, "config")
STATUS = os.path.join(HOME, "status.json")
VENV_PY = os.path.join(HOME, "venv", "bin", "python")
DB = os.environ.get("WOS_DB", "/opt/wosbot/bugs.db")
ENV = os.environ.get("WOS_ENV", os.path.join(os.path.dirname(DB), ".env"))   # the bot's settings: ADMIN_ROLE_ID
WAIT = int(os.environ.get("WOS_RETRY_WAIT", "240"))     # pause after an "Out of capacity" try
SLOW = int(os.environ.get("WOS_RETRY_SLOW", "3600"))    # pause while some other error keeps coming back
MAX = int(os.environ.get("WOS_RETRY_MAX", "0"))         # tests only: stop after this many tries
SKEW = int(os.environ.get("WOS_RETRY_NOW", "0"))        # tests only: pretend the clock is this far ahead
DAY = 86400
POLL = int(os.environ.get("WOS_RETRY_POLL", "15"))
NAME = "wos-bot"                                         # the instance name in the saved stack
UNIT = "wos-retry"
OLD_UNIT = "wos-oracle-retry"                            # the first version ran as a one-off unit by this name
UNIT_FILE = f"/etc/systemd/system/{UNIT}.service"
LIVE = ("PROVISIONING", "STARTING", "RUNNING")


def now() -> int:
    return int(time.time()) + SKEW


def when(ts: int) -> str:
    try:
        from zoneinfo import ZoneInfo  # noqa: PLC0415
        import datetime  # noqa: PLC0415
        return datetime.datetime.fromtimestamp(ts, ZoneInfo("Europe/Copenhagen")).strftime("%d %b %H:%M")
    except Exception:  # noqa: BLE001
        return time.strftime("%d %b %H:%M UTC", time.gmtime(ts))


def load() -> dict:
    try:
        return json.load(open(STATUS))
    except (OSError, ValueError):
        return {}


def say(msg):
    print(msg, flush=True)


def die(msg):
    say("✗ " + msg)
    sys.exit(1)


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, **kw)


def fingerprint() -> str:
    der = run(["openssl", "rsa", "-in", KEY, "-pubout", "-outform", "DER"]).stdout
    h = hashlib.md5(der).hexdigest()  # noqa: S324 – this is Oracle's key fingerprint format, not a security hash
    return ":".join(h[i:i + 2] for i in range(0, 32, 2))


# ---------------------------------------------------------------- setup / start / status / stop (run with sudo)

def cmd_setup():
    if os.geteuid() != 0:
        die("Run it with sudo.")
    os.makedirs(HOME, mode=0o700, exist_ok=True)
    me = os.path.abspath(__file__)
    if me != os.path.join(HOME, "oracle-retry.py"):
        shutil.copy(me, os.path.join(HOME, "oracle-retry.py"))
    if not os.path.exists(VENV_PY):
        say("Installing Oracle's Python tools (about a minute)…")
        try:
            run([sys.executable, "-m", "venv", os.path.join(HOME, "venv")])
            run([VENV_PY, "-m", "pip", "install", "-q", "--disable-pip-version-check", "oci"])
        except subprocess.CalledProcessError as e:
            shutil.rmtree(os.path.join(HOME, "venv"), ignore_errors=True)
            die("Couldn't install Oracle's Python tools:\n" + (e.stderr or b"").decode(errors="replace")[-800:])
    if not os.path.exists(KEY):
        run(["openssl", "genrsa", "-out", KEY, "2048"])
        os.chmod(KEY, 0o600)
    pub = run(["openssl", "rsa", "-in", KEY, "-pubout"]).stdout
    b64 = base64.b64encode(pub).decode()
    line = (f"echo {b64} | base64 -d > /tmp/wos-retry.pub && "
            "U=${OCI_CS_USER_OCID:?not Cloud Shell} && "
            "T=$(oci iam user get --user-id $U --query 'data.\"compartment-id\"' --raw-output) && "
            "{ oci iam user api-key upload --user-id $U --key-file /tmp/wos-retry.pub >/dev/null 2>&1 || echo '(key was already added)'; } && "
            "S=$(oci resource-manager stack list -c $T --lifecycle-state ACTIVE --sort-by TIMECREATED --sort-order DESC "
            "--query 'data[0].id' --raw-output) && echo && echo 'Paste this on the Google server:' && "
            "echo \"sudo python3 /opt/wos-retry/oracle-retry.py start $U $T $S\"")
    say("\n✓ Ready. Now open Cloud Shell in Oracle (the >_ icon at the top) and paste this whole line:\n")
    say(line)
    say("\nIt prints a \"sudo python3 … start …\" line. Paste that here.")


def cmd_start(user, tenancy, stack):
    if os.geteuid() != 0:
        die("Run it with sudo.")
    if not os.path.exists(KEY) or not os.path.exists(VENV_PY):
        die("Run setup first.")
    if not (user.startswith("ocid1.user.") and tenancy.startswith("ocid1.tenancy.") and stack.startswith("ocid1.ormstack.")):
        die("That line looks wrong. Paste the whole line Cloud Shell printed (it needs your saved stack – "
            "if the last part is empty or 'null', save the Create instance form as a stack first).")
    region = stack.split(".")[3]
    with open(CONF, "w") as f:
        f.write(f"[DEFAULT]\nuser={user}\nfingerprint={fingerprint()}\ntenancy={tenancy}\nregion={region}\nkey_file={KEY}\n"
                f"stack={stack}\n")
    os.chmod(CONF, 0o600)
    say("Checking the login with Oracle…")
    r = subprocess.run([VENV_PY, os.path.join(HOME, "oracle-retry.py"), "check"], capture_output=True, text=True)
    if r.returncode != 0:
        die((r.stdout + r.stderr).strip()[-600:] or "Oracle didn't accept the login.")
    st = load()
    for k in ("done", "stopped", "ip"):
        st.pop(k, None)
    save(st)
    cmd_service()
    say(f"✓ Started. It tries about every {max(1, WAIT // 60) + 2} minutes, keeps going if you log out and starts "
        "again by itself after a restart.\n"
        "  When it works, the new server's address is posted in your staff alerts channel.\n"
        "  Check:  sudo python3 /opt/wos-retry/oracle-retry.py status\n"
        "  Stop:   sudo python3 /opt/wos-retry/oracle-retry.py stop")


UNIT_TEXT = f"""# Written by oracle-retry.py (installed and kept up to date by the bot's updates).
[Unit]
Description=WOS EU1 – keep trying to create the Oracle server
After=network-online.target
Wants=network-online.target

[Service]
ExecStart={VENV_PY} {HOME}/oracle-retry.py loop
Restart=on-failure
RestartSec=60
MemoryMax=300M
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
"""


def cmd_service():
    """Install/refresh the wos-retry service and (re)start it, unless it's done or was stopped. Run as root."""
    if os.geteuid() != 0:
        die("Run it with sudo.")
    if not os.path.exists(CONF) or not os.path.exists(VENV_PY):
        say("Oracle retry isn't set up – nothing to do.")
        return
    subprocess.run(["systemctl", "stop", OLD_UNIT], capture_output=True)
    subprocess.run(["systemctl", "reset-failed", OLD_UNIT], capture_output=True)
    old = open(UNIT_FILE).read() if os.path.exists(UNIT_FILE) else ""
    if old != UNIT_TEXT:
        with open(UNIT_FILE, "w") as f:
            f.write(UNIT_TEXT)
        run(["systemctl", "daemon-reload"])
    st = load()
    if st.get("done") or st.get("stopped"):
        subprocess.run(["systemctl", "disable", "--now", UNIT], capture_output=True)
        say("Oracle retry: " + ("finished – the server exists." if st.get("done") else "stopped (start it again with start)."))
        return
    run(["systemctl", "enable", "-q", UNIT])
    run(["systemctl", "restart", UNIT])
    say("Oracle retry is running.")


def cmd_status():
    active = subprocess.run(["systemctl", "is-active", "--quiet", UNIT]).returncode == 0
    st = load()
    state = "Finished" if st.get("done") else "Running" if active else "Stopped" if st.get("stopped") else "Not running"
    say(state + f" – {st.get('tries', 0)} tries so far.")
    if st.get("last"):
        say(f"Last try ({when(st.get('last_ts', 0))}): {st['last']}")
    if st.get("ip"):
        say(f"✓ The Oracle server is up: {st['ip']}")


def cmd_test():
    """Post a test message the same way the real "server created" message goes out."""
    st = load()
    if not webhook():
        die("No staff alerts webhook found. Check that the bot has an alerts (or admin) channel and the "
            "“Manage Webhooks” permission there.")
    running = subprocess.run(["systemctl", "is-active", "--quiet", UNIT]).returncode == 0
    ok = post(f"🧪 Test from the Oracle retry on the Google server: {'running' if running else 'NOT running'}, "
              f"{st.get('tries', 0)} tries so far (last: {st.get('last') or '–'}). "
              "When the Oracle server is created, its address is posted here like this.")
    if not ok:
        die("Discord didn't accept the message. Check the alerts channel and the bot's “Manage Webhooks” permission.")
    say("✓ Test message sent – look in the staff alerts channel.")


def cmd_stop():
    st = load()
    st["stopped"] = True
    save(st)
    subprocess.run(["systemctl", "disable", "--now", UNIT], capture_output=True)
    subprocess.run(["systemctl", "stop", OLD_UNIT], capture_output=True)
    say("Stopped. It stays off (also after updates) until you run start again.")


# ---------------------------------------------------------------- the Oracle part (runs in the venv)

def oracle():
    import oci  # noqa: PLC0415 – only installed in the venv
    cfg = oci.config.from_file(CONF)
    return oci, cfg


def save(st):
    tmp = STATUS + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f)
    os.replace(tmp, STATUS)


def webhook():
    import sqlite3  # noqa: PLC0415
    try:
        con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=10)
        row = con.execute("SELECT value FROM settings WHERE key='watch_webhook'").fetchone()
        con.close()
        return row[0] if row and row[0] else ""
    except sqlite3.Error:
        return ""


def admin_role() -> str:
    try:
        for line in open(ENV, encoding="utf-8"):
            if line.startswith("ADMIN_ROLE_ID="):
                v = line.split("=", 1)[1].strip()
                return v if v.isdigit() else ""
    except OSError:
        pass
    return ""


def post(text, ping=False):
    """Post in the staff alerts channel. ping=True tags the Admin role (only for "the server is created")."""
    url = webhook()
    if not url:
        return False
    role = admin_role() if ping else ""
    body = {"content": (f"<@&{role}> " if role else "") + text, "username": "WOS EU1 watch",
            "allowed_mentions": {"parse": [], "roles": [role] if role else []}}
    req = urllib.request.Request(url + ("&" if "?" in url else "?") + "wait=true", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "wos-eu1-oracle-retry"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return 200 <= r.status < 300
    except Exception as exc:  # noqa: BLE001
        say(f"webhook: {exc!r}")
        return False


def find_server(oci, cfg):
    """(state, public ip) of an existing wos-bot instance, or None."""
    comp = oci.core.ComputeClient(cfg)
    net = oci.core.VirtualNetworkClient(cfg)
    for inst in comp.list_instances(cfg["tenancy"], display_name=NAME).data:
        if inst.lifecycle_state not in LIVE:
            continue
        ip = ""
        for att in comp.list_vnic_attachments(cfg["tenancy"], instance_id=inst.id).data:
            if att.lifecycle_state == "ATTACHED":
                ip = net.get_vnic(att.vnic_id).data.public_ip or ""
        return inst.lifecycle_state, ip
    return None


def cmd_check():
    oci, cfg = oracle()
    try:
        oci.identity.IdentityClient(cfg).get_user(cfg["user"])
        oci.resource_manager.ResourceManagerClient(cfg).get_stack(cfg["stack"])
    except oci.exceptions.ServiceError as e:
        if e.status in (401, 404):
            die("Oracle doesn't accept the key yet. Wait a minute and paste the start line again. "
                "(If it keeps failing, paste the Cloud Shell line again.)")
        die(f"Oracle said: {e.message}")
    say("✓ Login works.")


def one_try(oci, cfg):
    """Press Apply on the stack once. Returns ("ok"|"capacity"|"error", text)."""
    rm = oci.resource_manager.ResourceManagerClient(cfg)
    m = oci.resource_manager.models
    job = rm.create_job(m.CreateJobDetails(
        stack_id=cfg["stack"], display_name="wos-retry",
        job_operation_details=m.CreateApplyJobOperationDetails(operation="APPLY", execution_plan_strategy="AUTO_APPROVED"),
    )).data
    deadline = time.time() + 1800
    while job.lifecycle_state in ("ACCEPTED", "IN_PROGRESS", "CANCELING") and time.time() < deadline:
        time.sleep(POLL)
        job = rm.get_job(job.id).data
    if job.lifecycle_state == "SUCCEEDED":
        return "ok", "created"
    try:
        log = rm.get_job_logs_content(job.id).data or ""
    except oci.exceptions.ServiceError:
        log = ""
    detail = getattr(getattr(job, "failure_details", None), "message", "") or ""
    text = f"{log}\n{detail}"
    if "capacity" in text.lower():
        return "capacity", "Out of capacity"
    lines = [ln for ln in text.splitlines() if "error" in ln.lower()]
    return "error", (lines[-1] if lines else detail or job.lifecycle_state).strip()[:300]


def heartbeat(st):
    """Once a day: say it's still trying, so silence never leaves anyone guessing."""
    if now() - st.get("heartbeat_ts", 0) < DAY:
        return
    tries = st.get("tries", 0)
    last = f" Last try {when(st['last_ts'])}: {st['last']}." if st.get("last") else ""
    post(f"🔄 The Oracle retry is still running – {tries} tr{'y' if tries == 1 else 'ies'} so far.{last} "
         "Oracle has no free room yet; nothing to do. The address is posted here when it works.")
    st["heartbeat_ts"] = now()
    save(st)


def cmd_loop():
    st = load()
    if st.get("done") or st.get("stopped"):
        say("Nothing to do (" + ("done" if st.get("done") else "stopped") + ").")
        return
    oci, cfg = oracle()
    st.setdefault("tries", 0)
    errors, warned, created, run_tries = 0, False, False, 0
    while True:
        heartbeat(st)
        try:
            found = find_server(oci, cfg)
            if not found and created:                       # Oracle says created, but no "wos-bot" to be seen
                st.update(last="Created – find it under Compute → Instances", last_ts=now())
                save(st)
                st["done"] = True
                save(st)
                post("✅ The Oracle server is created. Find its address under Compute → Instances in Oracle.\n"
                     "Kasper: tell Claude the address to continue the move.", ping=True)
                say("Created, but not found by name – stopped.")
                return
            if found:
                state, ip = found
                for _ in range(40):                         # wait up to ~10 min for the address to show up
                    if ip or state == "RUNNING":
                        break
                    time.sleep(POLL)
                    state, ip = find_server(oci, cfg) or (state, "")
                st.update(ip=ip or "(no public address – check the instance page)", last="The server exists",
                          last_ts=now(), done=True)
                save(st)
                post(f"✅ The Oracle server **{NAME}** is created (after {st['tries']} tries). Address: **{ip or 'see Oracle'}**.\n"
                     "Kasper: tell Claude the address to continue the move.", ping=True)
                say(f"Server exists: {ip}")
                return
            result, text = one_try(oci, cfg)
        except oci.exceptions.ServiceError as e:
            result, text = "error", f"{e.status} {e.code}: {e.message}"[:300]
        except Exception as e:  # noqa: BLE001 – network blips etc. – count and carry on
            result, text = "error", repr(e)[:300]
        st["tries"] += 1
        run_tries += 1
        st.update(last=text, last_ts=now())
        save(st)
        say(f"try {st['tries']}: {result} – {text}")
        if result == "ok":
            created = True
            continue                                        # loop once more to read the address and post it
        if result == "capacity":
            if warned:
                post("👍 The Oracle retry works normally again (Oracle answers \"Out of capacity\" – it keeps trying).")
            errors, warned = 0, False
        else:
            errors += 1
            if errors >= 5 and not warned:
                warned = True
                post(f"⚠️ Creating the Oracle server keeps failing with an error other than \"Out of capacity\":\n> {text}\n"
                     "It keeps trying once an hour. Kasper: show this to Claude.")
        if MAX and run_tries >= MAX:
            return
        time.sleep(SLOW if warned else WAIT)


def main():
    a = sys.argv[1:]
    cmds = {"setup": (cmd_setup, 0), "start": (cmd_start, 3), "status": (cmd_status, 0), "stop": (cmd_stop, 0), "test": (cmd_test, 0),
            "check": (cmd_check, 0), "loop": (cmd_loop, 0), "service": (cmd_service, 0)}
    if not a or a[0] not in cmds or len(a) - 1 != cmds[a[0]][1]:
        die("Use: setup | start USER TENANCY STACK | status | test | stop")
    cmds[a[0]][0](*a[1:])


if __name__ == "__main__":
    main()
