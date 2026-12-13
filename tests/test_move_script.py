import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""deploy/move.sh: the package carries the bot's data, the website and its nginx/HTTPS setup and the link key; the new
server gets them in the right places, without the down alert's old heartbeat or the old server's fingerprint."""
import re, sqlite3, subprocess, tempfile

S = ROOT + "/deploy/move.sh"
t = tempfile.mkdtemp()
old, new, log = t + "/old", t + "/new", t + "/sys.log"
def w(path, text=""):
    _os.makedirs(_os.path.dirname(path), exist_ok=True); open(path, "w").write(text)

w(old + "/opt/wosbot/.env", "DISCORD_TOKEN=abc\nDASHBOARD_PORT=8080\nDASHBOARD_ORIGINS=http://8.229.180.109\n")
c = sqlite3.connect(old + "/opt/wosbot/bugs.db"); c.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
c.executemany("INSERT INTO settings VALUES (?,?)", [("alive_ts", "123"), ("watch_webhook", "https://x"), ("lang", "en"),
               ("oauth_redirect", "http://8.229.180.109/api/auth/callback"), ("giftcodes_site_url", '"http://8.229.180.109/codes"'),
               ("game_site_url", '"https://europa.176.9.65.91.nip.io/"')]); c.commit(); c.close()
w(old + "/opt/wosbot/data/attachments/1/a.png", "img"); w(old + "/opt/wosbot/data/drive.json", "{}")
w(old + "/opt/wosbot/bot.py", "code – not packed, it's installed fresh")
w(old + "/var/www/wos/bugs/config.js", "window.WOS={}"); w(old + "/var/www/wos/staff/index.html", "<html>")
w(old + "/etc/nginx/snippets/wos-bot.conf", "location /public/ {}")
w(old + "/etc/nginx/sites-available/wos", "server { listen 80 default_server; server_name bugs.example.com; include snippets/wos-bot.conf; }")
w(old + "/etc/nginx/sites-available/other", "server { server_name other.example.com; }")
_os.makedirs(old + "/etc/nginx/sites-enabled")
_os.symlink("/etc/nginx/sites-available/wos", old + "/etc/nginx/sites-enabled/wos")
w(old + "/etc/letsencrypt/live/bugs.example.com/fullchain.pem", "CERT")
w(old + "/etc/wos-tunnel/host", "127.0.0.1"); w(old + "/etc/wos-tunnel/known_hosts", "127.0.0.1 ssh-ed25519 OLDHOST")
w(old + "/etc/systemd/system/wos-tunnel.service", "[Service]")
w(old + "/var/lib/wostunnel/.ssh/authorized_keys", 'restrict,port-forwarding,permitopen="127.0.0.1:8080" ssh-ed25519 AAAAC3Nza wos-website\n')
# the new server: Ubuntu's default site is on
w(new + "/etc/nginx/sites-available/default", "server { listen 80 default_server; }")
_os.makedirs(new + "/etc/nginx/sites-enabled")
_os.symlink("/etc/nginx/sites-available/default", new + "/etc/nginx/sites-enabled/default")

def run(root, *args):
    env = dict(_os.environ, WOS_MOVE_ROOT=root, WOS_MOVE_DRY="1", WOS_MOVE_LOG=log, WOS_MOVE_IP="8.229.180.109")
    r = subprocess.run(["bash", S, *args], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, (args, r.stdout, r.stderr)
    return r.stdout

pkg = t + "/bundle.tgz"
run(old, "_bundle", pkg)
names = subprocess.run(["tar", "tzf", pkg], capture_output=True, text=True).stdout.split()
assert "opt/wosbot/bot.py" not in names and "etc/nginx/sites-available/other" not in names, names
assert oct(_os.stat(pkg).st_mode & 0o777) == "0o600"

out = run(new, "_unpack", pkg, "130.61.5.7")
assert out.strip().endswith("ssh-ed25519 AAAAC3Nza wos-website"), out          # the website server's key, for add-website
N = lambda p: new + p
assert open(N("/opt/wosbot/.env")).read().startswith("DISCORD_TOKEN=abc")
rows = dict(sqlite3.connect(N("/opt/wosbot/bugs.db")).execute("SELECT key, value FROM settings").fetchall())
assert "alive_ts" not in rows and rows["watch_webhook"] == "https://x" and rows["lang"] == "en", rows
assert rows["oauth_redirect"] == "http://130.61.5.7/api/auth/callback" and rows["giftcodes_site_url"] == '"http://130.61.5.7/codes"', rows
assert rows["game_site_url"] == '"https://europa.176.9.65.91.nip.io/"', rows                    # other sites untouched
assert "DASHBOARD_ORIGINS=http://130.61.5.7" in open(N("/opt/wosbot/.env")).read()
assert "new address (130.61.5.7 instead of 8.229.180.109)" in out, out
assert open(N("/opt/wosbot/data/attachments/1/a.png")).read() == "img" and _os.path.exists(N("/opt/wosbot/data/drive.json"))
assert open(N("/var/www/wos/bugs/config.js")).read() == "window.WOS={}"
assert open(N("/etc/nginx/snippets/wos-bot.conf")).read().startswith("location")
assert _os.readlink(N("/etc/nginx/sites-enabled/wos")) == "/etc/nginx/sites-available/wos"
assert not _os.path.lexists(N("/etc/nginx/sites-enabled/default")), "Ubuntu's default site would clash"
assert open(N("/etc/letsencrypt/live/bugs.example.com/fullchain.pem")).read() == "CERT"
assert _os.path.exists(N("/etc/wos-tunnel/host")) and not _os.path.exists(N("/etc/wos-tunnel/known_hosts"))
assert _os.path.exists(N("/etc/systemd/system/wos-tunnel.service"))
cmds = open(log).read()
assert re.search(r"apt-get .* install -y nginx certbot python3-certbot-nginx", cmds) and "open 80 443" in cmds and "chown -R wosbot:wosbot /opt/wosbot" in cmds, cmds

# a bot-only server (website elsewhere, no nginx): nothing web-related happens
old2, new2 = t + "/old2", t + "/new2"
w(old2 + "/opt/wosbot/.env", "DISCORD_TOKEN=abc\n")
sqlite3.connect(old2 + "/opt/wosbot/bugs.db").execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)").connection.commit()
open(log, "w").close()
run(old2, "_bundle", t + "/b2.tgz")
assert "ssh-ed25519" not in run(new2, "_unpack", t + "/b2.tgz")     # no website key
assert "nginx" not in open(log).read() and not _os.path.exists(new2 + "/var/www/wos")

# the drop box on the new server: answers ping, accepts only an intact package
box = re.search(r"cat > /usr/local/sbin/wos-move-in <<'EOF'\n(.*?)\nEOF", open(S).read(), re.S).group(1).replace("/var/lib/wosmove", t + "/box")
_os.makedirs(t + "/box"); w(t + "/in.sh", box)
def drop(cmd, data=b""):
    return subprocess.run(["sh", t + "/in.sh"], input=data, env=dict(_os.environ, SSH_ORIGINAL_COMMAND=cmd), capture_output=True).stdout.decode()
assert "PONG" in drop("ping")
assert "only the move package" in drop("bash -i")
assert "BROKEN" in drop("put " + "0" * 64, b"data") and not _os.path.exists(t + "/box/bundle.tgz")
import hashlib
assert "OK" in drop("put " + hashlib.sha256(b"data").hexdigest(), b"data") and open(t + "/box/bundle.tgz", "rb").read() == b"data"
print("move script ok")
