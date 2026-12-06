import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""deploy/watch.py: says the bot is down after two stale checks (not after an update's short restart), repeats once an
hour, says when it's back, and does nothing before the bot has ever sent a heartbeat."""
import json, sqlite3, subprocess, tempfile, threading
from http.server import BaseHTTPRequestHandler, HTTPServer

posts = []
class H(BaseHTTPRequestHandler):
    def do_POST(self):
        posts.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b"{}")
    def log_message(self, *a): pass
srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
HOOK = f"http://127.0.0.1:{srv.server_port}/api/webhooks/1/abc"

d = tempfile.mkdtemp()
db = _os.path.join(d, "bugs.db")
con = sqlite3.connect(db); con.execute("PRAGMA journal_mode=WAL")
con.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
con.execute("CREATE TABLE staff_push (endpoint TEXT PRIMARY KEY, p256dh TEXT, auth TEXT, uid TEXT, name TEXT, role TEXT, topics TEXT, ts INTEGER)")
con.commit()
with open(_os.path.join(d, ".env"), "w") as f:
    f.write("DISCORD_TOKEN=x\nADMIN_ROLE_ID=777\n")
def setraw(k, v): con.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (k, v)); con.commit()

def run(now, service="inactive"):
    env = dict(_os.environ, WOS_DB=db, WOS_WATCH_STATE=_os.path.join(d, "state", "state.json"), WOS_WATCH_NOW=str(now), WOS_WATCH_SERVICE=service)
    r = subprocess.run([_sys.executable, ROOT + "/deploy/watch.py"], cwd=d, env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr

T = 1_800_000_000
run(T)                                   # no heartbeat ever (older bot version): stays quiet
assert posts == []
setraw("watch_webhook", HOOK)
setraw("alive_ts", str(T))
run(T + 60); run(T + 120)                # fresh
assert posts == []
run(T + 200)                             # stale once – e.g. a restart during an update
assert posts == []
setraw("alive_ts", str(T + 230)); run(T + 260)       # came back before a second failed check: no alert, nothing to say
assert posts == []
run(T + 500)                             # stale (1)
run(T + 560, service="active")           # stale (2): alert, with the admin role pinged
assert len(posts) == 1, posts
path, body = posts[0]
assert "wait=true" in path and "The bot is down" in body["content"] and f"<t:{T + 230}:t>" in body["content"], body
assert body["content"].startswith("<@&777>") and body["allowed_mentions"] == {"roles": ["777"]}, body
assert "running but isn't connected" in body["content"], body          # the program runs: lost Discord / stuck
run(T + 620); run(T + 3000)              # within the hour: quiet
assert len(posts) == 1
run(T + 560 + 3600)                      # an hour later: still down
assert len(posts) == 2 and "still down" in posts[1][1]["content"] and "<@&" not in posts[1][1]["content"], posts[1]
setraw("alive_ts", str(T + 5000)); run(T + 5010)
assert len(posts) == 3 and "The bot is back" in posts[2][1]["content"] and "1 h 20 min" in posts[2][1]["content"], posts[2]
run(T + 5070)
assert len(posts) == 3
# stopped program: the other explanation
run(T + 9000); run(T + 9060)
assert len(posts) == 4 and "has stopped" in posts[3][1]["content"], posts[3]
# no webhook (the bot lacked permission): no crash, still remembers it's down and says nothing twice
setraw("watch_webhook", ""); setraw("alive_ts", str(T + 9500)); run(T + 9510)
run(T + 12000); run(T + 12060); run(T + 12120)
assert len(posts) == 4
srv.shutdown()
print("down alert watcher ok")
