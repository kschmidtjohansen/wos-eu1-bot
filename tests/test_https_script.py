import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""deploy/https.sh: a Let's Encrypt certificate for the server's own address, a port-443 site with the same pages,
a renewal timer – and it never breaks the web server or the update, and never touches someone else's HTTPS."""
import subprocess, tempfile

S = ROOT + "/deploy/https.sh"
t = tempfile.mkdtemp()
BIN, LOG = t + "/bin", t + "/sys.log"
_os.makedirs(BIN)
def w(path, text="", mode=0o644):
    _os.makedirs(_os.path.dirname(path), exist_ok=True); open(path, "w").write(text); _os.chmod(path, mode)

# Stand-ins for the server's tools: they write what they were asked to do to the log.
w(BIN + "/systemctl", '#!/bin/bash\necho "systemctl $*" >> "$LOG"\n', 0o755)
w(BIN + "/nginx", '#!/bin/bash\necho "nginx $*" >> "$LOG"\n'
  '[[ -f "$WOS_HTTPS_ROOT/nginx-breaks-on-443" && -f "$WOS_HTTPS_ROOT/etc/nginx/conf.d/wos-https.conf" ]] && exit 1\nexit 0\n', 0o755)
w(BIN + "/curl", '#!/bin/bash\nexit 7\n', 0o755)                       # no internet in tests
CERTBOT = '''#!/bin/bash
echo "certbot $*" >> "$LOG"
[[ $1 == --version ]] && { echo "certbot 5.4.1"; exit 0; }
name=""; prev=""; for a in "$@"; do [[ $prev == --cert-name ]] && name=$a; prev=$a; done
if [[ $1 == certonly ]]; then
  [[ -f "$WOS_HTTPS_ROOT/le-says-no" ]] && { echo "Detail: Fetching http://x/.well-known/acme-challenge/abc: Timeout"; exit 1; }
  mkdir -p "$WOS_HTTPS_ROOT/etc/letsencrypt/live/$name"; echo CERT > "$WOS_HTTPS_ROOT/etc/letsencrypt/live/$name/fullchain.pem"
fi
[[ $1 == delete ]] && rm -rf "$WOS_HTTPS_ROOT/etc/letsencrypt/live/$name"
exit 0
'''

def server(name):
    r = t + "/" + name
    w(r + "/etc/nginx/snippets/wos-bot.conf", "location /api/ { proxy_pass http://127.0.0.1:8080; }\n")
    w(r + "/etc/nginx/sites-enabled/default", "server { listen 80 default_server; include /etc/nginx/snippets/wos-bot.conf; }\n")
    _os.makedirs(r + "/etc/nginx/conf.d", exist_ok=True); _os.makedirs(r + "/etc/systemd/system", exist_ok=True)
    w(r + "/opt/certbot/bin/certbot", CERTBOT, 0o755)
    return r

def run(r, ip="8.229.180.109", *args):
    open(LOG, "w").close()
    env = dict(_os.environ, WOS_HTTPS_ROOT=r, WOS_CERTBOT=r + "/opt/certbot/bin/certbot", WOS_HTTPS_IP=ip, LOG=LOG,
               PATH=BIN + ":" + _os.environ["PATH"])
    p = subprocess.run(["bash", S, *args], env=env, capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, (p.stdout, p.stderr)                       # never stops the update
    return p.stdout, open(LOG).read()

rd = lambda r, p: open(r + p).read()
ex = lambda r, p: _os.path.exists(r + p)

# 1. The normal case: the bot's server with its http site.
r = server("vm")
out, log = run(r)
snip = rd(r, "/etc/nginx/snippets/wos-bot.conf")
assert "location ^~ /.well-known/acme-challenge/ { root /var/www/letsencrypt;" in snip and "# wos-acme" in snip, snip
assert ex(r, "/var/www/letsencrypt")
cert = [l for l in log.splitlines() if l.startswith("certbot certonly")]
assert len(cert) == 1, log
for part in ("--webroot -w /var/www/letsencrypt", "--ip-address 8.229.180.109", "--preferred-profile shortlived",
             "--cert-name wos-8-229-180-109", "--non-interactive", "--agree-tos", "--register-unsafely-without-email",
             "--deploy-hook systemctl reload nginx"):
    assert part in cert[0], (part, cert[0])
site = rd(r, "/etc/nginx/conf.d/wos-https.conf")
assert "listen 443 ssl;" in site and "include /etc/nginx/snippets/wos-bot.conf;" in site, site
assert "ssl_certificate     /etc/letsencrypt/live/wos-8-229-180-109/fullchain.pem;" in site, site
assert "ssl_certificate_key /etc/letsencrypt/live/wos-8-229-180-109/privkey.pem;" in site, site
assert "ExecStart=" + r + "/opt/certbot/bin/certbot renew -q" in rd(r, "/etc/systemd/system/wos-certbot.service")
assert "OnCalendar=" in rd(r, "/etc/systemd/system/wos-certbot.timer") and "Persistent=true" in rd(r, "/etc/systemd/system/wos-certbot.timer")
assert "systemctl enable -q --now wos-certbot.timer" in log and "systemctl reload nginx" in log, log
assert "HTTPS is on: https://8.229.180.109/" in out, out

# 2. Each later update: nothing asked of Let's Encrypt again, nothing added twice, no needless reload.
out, log = run(r)
assert "certonly" not in log and "reload nginx" not in log, log
assert rd(r, "/etc/nginx/snippets/wos-bot.conf").count("wos-acme") == 1
assert rd(r, "/etc/nginx/conf.d/wos-https.conf") == site

# 3. Status.
out, _ = run(r, "8.229.180.109", "status")
assert "https://8.229.180.109/" in out and "Renewal:" in out, out

# 4. The server moves to a new address: a new certificate; the old one (ours) is removed.
out, log = run(r, "130.61.5.7")
assert "--ip-address 130.61.5.7" in log and "certbot delete --cert-name wos-8-229-180-109" in log, log
assert "/live/wos-130-61-5-7/" in rd(r, "/etc/nginx/conf.d/wos-https.conf")
assert not ex(r, "/etc/letsencrypt/live/wos-8-229-180-109") and ex(r, "/etc/letsencrypt/live/wos-130-61-5-7/fullchain.pem")

# 5. Someone else's HTTPS (a website with its own certificate): left completely alone.
o = server("other")
w(o + "/etc/nginx/sites-enabled/site", "server { listen 443 ssl; ssl_certificate /etc/letsencrypt/live/x/fullchain.pem; }\n")
before = rd(o, "/etc/nginx/snippets/wos-bot.conf")
out, log = run(o)
assert log == "" and rd(o, "/etc/nginx/snippets/wos-bot.conf") == before and not ex(o, "/etc/nginx/conf.d/wos-https.conf"), log

# 6. No website on this server yet: nothing at all.
n = t + "/bare"; _os.makedirs(n)
out, log = run(n)
assert log == "" and out == "", (out, log)

# 7. Let's Encrypt says no (e.g. port 80 closed): a clear message, no 443 site, and no new try within the hour.
f = server("closed")
w(f + "/le-says-no")
out, log = run(f)
assert "didn't give a certificate" in out and "Timeout" in out, out
assert not ex(f, "/etc/nginx/conf.d/wos-https.conf") and ex(f, "/var/lib/wos-https/last-fail")
out, log = run(f)
assert "certonly" not in log and "less than an hour ago" in out, (out, log)

# 8. The web server refuses the 443 site: it is taken away again, so the web server keeps running as before.
b = server("broken")
w(b + "/nginx-breaks-on-443")
out, log = run(b)
assert not ex(b, "/etc/nginx/conf.d/wos-https.conf") and "put back as it was" in out, out
assert "wos-certbot.timer" not in log, log

# 9. A private or unknown address (no public IP found): skipped with a note, nothing changed.
p = server("private")
out, log = run(p, "10.0.0.5")
assert "public address" in out and "certonly" not in log and "wos-acme" not in rd(p, "/etc/nginx/snippets/wos-bot.conf"), (out, log)

# 10. A domain name instead of the IP (written in /etc/wos-https-domain): a normal certificate for that name.
d = server("domain")
w(d + "/etc/wos-https-domain", "bugs.example.com\n")
out, log = run(d)
assert "-d bugs.example.com" in log and "shortlived" not in log and "--ip-address" not in log, log
assert "/live/wos-bugs-example-com/" in rd(d, "/etc/nginx/conf.d/wos-https.conf")

# 11. The update runs it, and can't be stopped by it.
inst = open(ROOT + "/deploy/install.sh").read()
assert 'bash $APP/deploy/https.sh || warn' in inst, "install.sh runs the HTTPS step"
print("ok")
