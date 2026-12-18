import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
"""deploy/oracle-retry.py: retries "Out of capacity", posts the address once the server exists and stays done (also
after restarts), warns once on repeated other errors but never gives up, posts a daily status, never loops after
Oracle says created, stays off when stopped; the service and installer hook; the Cloud Shell line is valid shell;
fingerprint matches openssl's."""
import json, sqlite3, subprocess, tempfile, threading
from http.server import BaseHTTPRequestHandler, HTTPServer

posts = []
class H(BaseHTTPRequestHandler):
    def do_POST(self):
        posts.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
    def log_message(self, *a): pass
srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()

FAKE = r'''
import json, os
from types import SimpleNamespace as N
S = os.environ["FAKE_STATE"]
def st():
    return json.load(open(S))
def put(d):
    json.dump(d, open(S, "w"))
class exceptions:
    class ServiceError(Exception):
        def __init__(self, status, code, message): self.status, self.code, self.message = status, code, message
class config:
    @staticmethod
    def from_file(p):
        d = {}
        for ln in open(p):
            if "=" in ln: k, v = ln.strip().split("=", 1); d[k] = v
        return d
class _RM:
    def __init__(self, cfg): pass
    def create_job(self, det):
        d = st(); d["jobs"] += 1; put(d)
        assert det.stack_id == "ocid1.ormstack.oc1.eu-stockholm-1.x" and det.job_operation_details.execution_plan_strategy == "AUTO_APPROVED"
        return N(data=N(id="j%d" % d["jobs"], lifecycle_state="ACCEPTED"))
    def get_job(self, jid):
        d = st(); res = d["plan"][int(jid[1:]) - 1]
        if res == "ok": d["exists"] = d.get("make", True); put(d)
        return N(data=N(id=jid, lifecycle_state="SUCCEEDED" if res == "ok" else "FAILED", failure_details=N(message="Terraform failed")))
    def get_job_logs_content(self, jid):
        res = st()["plan"][int(jid[1:]) - 1]
        return N(data="Error: 500-InternalError, Out of host capacity." if res == "cap" else "Error: 400-LimitExceeded, too many")
    def get_stack(self, s): return N(data=None)
class resource_manager:
    ResourceManagerClient = _RM
    class models:
        CreateJobDetails = staticmethod(lambda **k: N(**k))
        CreateApplyJobOperationDetails = staticmethod(lambda **k: N(**k))
class _C:
    def __init__(self, cfg): pass
    def list_instances(self, comp, display_name):
        return N(data=[N(id="i1", lifecycle_state="RUNNING")] if st().get("exists") else [])
    def list_vnic_attachments(self, comp, instance_id): return N(data=[N(lifecycle_state="ATTACHED", vnic_id="v1")])
class _V:
    def __init__(self, cfg): pass
    def get_vnic(self, v): return N(data=N(public_ip="203.0.113.7"))
class core:
    ComputeClient = _C; VirtualNetworkClient = _V
class identity:
    class IdentityClient:
        def __init__(self, cfg): pass
        def get_user(self, u): return N(data=None)
'''
d = tempfile.mkdtemp(); fake = _os.path.join(d, "fake"); _os.makedirs(fake)
open(_os.path.join(fake, "oci.py"), "w").write(FAKE)
home = _os.path.join(d, "retry"); _os.makedirs(home)
db = _os.path.join(d, "bugs.db")
con = sqlite3.connect(db); con.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
open(_os.path.join(d, ".env"), "w").write("DISCORD_TOKEN=x\nADMIN_ROLE_ID=777\n")
con.execute("INSERT INTO settings VALUES ('watch_webhook', ?)", (f"http://127.0.0.1:{srv.server_port}/api/webhooks/1/x",)); con.commit()
subprocess.run(["openssl", "genrsa", "-out", home + "/oci_api_key.pem", "2048"], check=True, capture_output=True)
open(home + "/config", "w").write("[DEFAULT]\nuser=ocid1.user.oc1..u\ntenancy=ocid1.tenancy.oc1..t\nregion=eu-stockholm-1\n"
                                   f"key_file={home}/oci_api_key.pem\nstack=ocid1.ormstack.oc1.eu-stockholm-1.x\n")
SCRIPT = ROOT + "/deploy/oracle-retry.py"

def loop(plan, make=True, exists=False, keep=False, extra=None):
    state = _os.path.join(d, "state.json"); json.dump({"jobs": 0, "plan": plan, "make": make, "exists": exists}, open(state, "w"))
    if not keep:
        try: _os.remove(_os.path.join(home, "status.json"))
        except OSError: pass
    posts.clear()
    env = dict(_os.environ, PYTHONPATH=fake, FAKE_STATE=state, WOS_RETRY_DIR=home, WOS_DB=db, WOS_RETRY_WAIT="0",
               WOS_RETRY_SLOW="0", WOS_RETRY_POLL="0", **(extra or {}))
    r = subprocess.run([_sys.executable, SCRIPT, "loop"], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    sp = _os.path.join(home, "status.json")
    st = json.load(open(sp)) if _os.path.exists(sp) else {}
    return r.stdout, st, json.load(open(state))

def texts():
    return [p["content"] for p in posts]

# capacity twice, then it works: first a "still running" status, then the address; marked done
out, st, fs = loop(["cap", "cap", "ok"])
assert fs["jobs"] == 3, fs
assert st["ip"] == "203.0.113.7" and st["tries"] == 3 and st["done"] is True, st
t = texts()
assert len(t) == 2 and t[0].startswith("🔄") and "203.0.113.7" in t[1], t
# only "it's created" tags the Admin role; the daily status tags nobody
assert t[1].startswith("<@&777> ✅") and posts[1]["allowed_mentions"] == {"parse": [], "roles": ["777"]}, posts[1]
assert not t[0].startswith("<@&") and posts[0]["allowed_mentions"] == {"parse": [], "roles": []}, posts[0]
# done: a restart (reboot, update) does nothing and posts nothing
out, st, fs = loop(["ok"], keep=True)
assert fs["jobs"] == 0 and posts == [] and "Nothing to do" in out, (fs, posts, out)

# other errors: warns once after 5 in a row, keeps trying (slower), says when it's back to normal – never gives up
out, st, fs = loop(["err"] * 5 + ["cap", "err", "err"], extra={"WOS_RETRY_MAX": "8"})
assert fs["jobs"] == 8, fs
t = texts()
assert not any(x.startswith("<@&") for x in t), t
assert len(t) == 3 and "keeps failing" in t[1] and "LimitExceeded" in t[1] and "once an hour" in t[1] and "normally again" in t[2], t
assert not st.get("done"), st

# Oracle says created but no wos-bot to be found: says so once, done (no endless Apply)
out, st, fs = loop(["ok", "ok", "ok"], make=False)
assert fs["jobs"] == 1 and st["done"] is True, (fs, st)
assert "Compute → Instances" in texts()[-1], texts()
assert texts()[-1].startswith("<@&777> ✅"), texts()

# a server already there: no Apply at all
out, st, fs = loop([], exists=True)
assert fs["jobs"] == 0 and "203.0.113.7" in texts()[-1] and st["done"] is True, (fs, texts())

# daily status: not again within a day, again after a day
out, st, fs = loop(["cap"], extra={"WOS_RETRY_MAX": "1"})
assert len(posts) == 1 and posts[0]["content"].startswith("🔄"), texts()
out, st, fs = loop(["cap"], keep=True, extra={"WOS_RETRY_MAX": "1"})
assert posts == [], texts()
out, st, fs = loop(["cap"], keep=True, extra={"WOS_RETRY_MAX": "1", "WOS_RETRY_NOW": "90000"})
assert len(posts) == 1 and "2 tries so far" in posts[0]["content"] and "Out of capacity" in posts[0]["content"], texts()

# stopped by hand: stays off
json.dump({"tries": 3, "stopped": True}, open(_os.path.join(home, "status.json"), "w"))
out, st, fs = loop(["cap"], keep=True)
assert fs["jobs"] == 0 and posts == [], fs

# test: posts through the alerts webhook, says how many tries so far
json.dump({"tries": 7, "last": "Out of capacity"}, open(_os.path.join(home, "status.json"), "w"))
posts.clear()
r = subprocess.run([_sys.executable, SCRIPT, "test"], env=dict(_os.environ, WOS_RETRY_DIR=home, WOS_DB=db), capture_output=True, text=True, timeout=30)
assert r.returncode == 0 and "Test message sent" in r.stdout, r.stdout + r.stderr
assert len(posts) == 1 and "7 tries" in posts[0]["content"] and "Out of capacity" in posts[0]["content"], posts
con.execute("UPDATE settings SET value='' WHERE key='watch_webhook'"); con.commit()
r = subprocess.run([_sys.executable, SCRIPT, "test"], env=dict(_os.environ, WOS_RETRY_DIR=home, WOS_DB=db), capture_output=True, text=True, timeout=30)
assert r.returncode == 1 and "No staff alerts webhook" in r.stdout and "✗ ✗" not in r.stdout, r.stdout

# fingerprint = openssl's MD5 of the public key
_sys.path.insert(0, ROOT + "/deploy")
import importlib.util
spec = importlib.util.spec_from_file_location("oretry", SCRIPT); m = importlib.util.module_from_spec(spec)
_os.environ["WOS_RETRY_DIR"] = home; spec.loader.exec_module(m)
der = subprocess.run(["openssl", "rsa", "-in", home + "/oci_api_key.pem", "-pubout", "-outform", "DER"], capture_output=True, check=True).stdout
ref = subprocess.run(["openssl", "md5", "-c"], input=der, capture_output=True, check=True).stdout.decode().split("= ")[-1].strip()
assert m.fingerprint() == ref, (m.fingerprint(), ref)

# the service: restarts on failure, starts after a reboot; the installer refreshes it on every update
assert "Restart=on-failure" in m.UNIT_TEXT and "WantedBy=multi-user.target" in m.UNIT_TEXT and " loop" in m.UNIT_TEXT
inst = open(ROOT + "/deploy/install.sh").read()
assert "/opt/wos-retry/oracle-retry.py service" in inst and "install -m 700 $APP/deploy/oracle-retry.py" in inst

# the Cloud Shell line (printed by setup) is valid bash
src = open(SCRIPT).read()
start = src.index('line = (') ; end = src.index('say("\\n✓ Ready')
ns = {"b64": "QUJD"}; exec(src[start:end].strip(), ns)
assert subprocess.run(["bash", "-n", "-c", ns["line"]]).returncode == 0, ns["line"]
assert "start $U $T $S" in ns["line"] and "compartment-id" in ns["line"]
print("ok")
