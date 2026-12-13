#!/usr/bin/env bash
# =============================================================================
#  WOS EU1 – move the bot to a new server (and its website, if it's on the same server).
#
#  On BOTH servers first:   git clone -q https://github.com/kschmidtjohansen/wos-eu1-bot.git ~/wosmove
#
#   1. OLD server:  sudo bash ~/wosmove/deploy/move.sh start
#                   → prints one line to paste on the new server (the bot keeps running)
#   2. NEW server:  sudo bash ~/wosmove/deploy/move.sh receive 'ssh-ed25519 …'
#                   → prepares the new server, then prints one line for the old server
#   3. OLD server:  sudo bash ~/wosmove/deploy/move.sh send <new server address>
#                   → stops the bot there and sends everything; the new server takes over
#
#  Moves: settings (.env), database, uploaded files, Google Drive backup login, the website files and its
#  nginx setup with HTTPS certificates (when on this server), and the website server's link key.
#  The old server keeps everything; to switch back to it:  sudo bash ~/wosmove/deploy/move.sh back
# =============================================================================
set -euo pipefail

R="${WOS_MOVE_ROOT:-}"          # tests: a fake server tree instead of /
DRY="${WOS_MOVE_DRY:-0}"        # tests: log system commands instead of running them
APP=$R/opt/wosbot
WWW=$R/var/www/wos
WORK=$R/root/wos-move
SVC=wosbot
CLONE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ -t 1 ]]; then B=$'\e[1m'; G=$'\e[32m'; Y=$'\e[33m'; R_=$'\e[31m'; C=$'\e[36m'; N=$'\e[0m'; else B='' G='' Y='' R_='' C='' N=''; fi
ok()   { printf '  %s✔%s %s\n' "$G" "$N" "$1"; }
info() { printf '  %s\n' "$1"; }
warn() { printf '  %s!%s %s\n' "$Y" "$N" "$1"; }
die()  { printf '\n  %s✘ %s%s\n\n' "$R_" "$1" "$N"; exit 1; }
head_() { printf '\n%s%s%s\n\n' "$B" "$1" "$N"; }
sys()  { if [[ $DRY == 1 ]]; then echo "$*" >> "${WOS_MOVE_LOG:-/dev/null}"; else "$@"; fi; }

if [[ $EUID -ne 0 && $DRY != 1 ]]; then exec sudo bash "$0" "$@"; fi

# ----------------------------------------------------------------- the package (old server)
make_bundle() {   # make_bundle <file.tgz>: everything the new server needs, as paths relative to /
  local out="$1" p; local -a paths=()
  for p in opt/wosbot/.env opt/wosbot/bugs.db opt/wosbot/bugs.db-wal opt/wosbot/data \
           var/www/wos etc/nginx/snippets/wos-bot.conf etc/letsencrypt etc/wos-tunnel \
           etc/systemd/system/wos-tunnel.service var/lib/wostunnel/.ssh/authorized_keys \
           etc/apache2/conf-available/wos-bot.conf; do
    [[ -e "$R/$p" ]] && paths+=("$p")
  done
  if [[ -d $R/etc/nginx/sites-available ]]; then      # the site(s) that include the bot's nginx part
    while IFS= read -r p; do paths+=("${p#"$R"/}"); done < <(grep -l 'wos-bot.conf' "$R"/etc/nginx/sites-available/* 2>/dev/null || true)
  fi
  install -d -m 700 "$WORK/meta"
  : > "$WORK/meta/enabled"
  for p in "$R"/etc/nginx/sites-enabled/*; do [[ -L "$p" || -e "$p" ]] && basename "$(readlink "$p" || echo "$p")" >> "$WORK/meta/enabled"; done
  git -C "$R/opt/wos-src" rev-parse --short HEAD > "$WORK/meta/version" 2>/dev/null || echo "?" > "$WORK/meta/version"
  public_ip > "$WORK/meta/old_ip"
  tar -C "${R:-/}" -czf "$out" "${paths[@]}" -C "$WORK" meta
  chmod 600 "$out"
}

# ----------------------------------------------------------------- unpacking (new server)
unpack_bundle() {   # unpack_bundle <file.tgz>: files into place (the bot itself is installed afterwards)
  local in="$1" s="$WORK/in" f
  rm -rf "$s"; install -d -m 700 "$s"
  tar -C "$s" -xzf "$in"
  [[ -f $s/opt/wosbot/.env ]] || die "The package has no bot settings (.env) – was it made on the bot server?"

  install -d "$APP"
  cp -a "$s/opt/wosbot/.env" "$APP/.env"
  for f in bugs.db bugs.db-wal; do [[ -f $s/opt/wosbot/$f ]] && cp -a "$s/opt/wosbot/$f" "$APP/$f"; done
  rm -f "$APP/bugs.db-shm"
  [[ -d $s/opt/wosbot/data ]] && { rm -rf "$APP/data"; cp -a "$s/opt/wosbot/data" "$APP/data"; }
  # the down alert starts counting from the new server's first sign of life, not from the move
  [[ -f $APP/bugs.db ]] && python3 - "$APP/bugs.db" <<'PY'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1]); c.execute("DELETE FROM settings WHERE key='alive_ts'"); c.commit(); c.close()
PY
  sys id $SVC >/dev/null 2>&1 || sys useradd --system --create-home --home-dir /opt/wosbot --shell /usr/sbin/nologin $SVC
  sys chown -R $SVC:$SVC /opt/wosbot
  sys chmod 600 /opt/wosbot/.env
  ok "Settings, database and files are in place"

  [[ -d $s/var/www/wos ]] && { install -d "$(dirname "$WWW")"; rm -rf "$WWW"; cp -a "$s/var/www/wos" "$WWW"; ok "Website files are in place"; }

  if [[ -f $s/etc/nginx/snippets/wos-bot.conf ]]; then
    local pk=(nginx); [[ -d $s/etc/letsencrypt ]] && pk+=(certbot python3-certbot-nginx)
    info "Installing the web server (nginx)…"
    sys apt-get -o DPkg::Lock::Timeout=600 -qq install -y "${pk[@]}"
    install -d "$R/etc/nginx/snippets" "$R/etc/nginx/sites-available" "$R/etc/nginx/sites-enabled"
    cp -a "$s/etc/nginx/snippets/wos-bot.conf" "$R/etc/nginx/snippets/"
    [[ -d $s/etc/letsencrypt ]] && { install -d "$R/etc/letsencrypt"; cp -a "$s/etc/letsencrypt/." "$R/etc/letsencrypt/"; }
    for f in "$s"/etc/nginx/sites-available/*; do
      [[ -f $f ]] || continue
      cp -a "$f" "$R/etc/nginx/sites-available/"
      if grep -qx "$(basename "$f")" "$s/meta/enabled"; then ln -sf "/etc/nginx/sites-available/$(basename "$f")" "$R/etc/nginx/sites-enabled/$(basename "$f")"; fi
    done
    if grep -qs 'default_server' "$s"/etc/nginx/sites-available/* && [[ -L $R/etc/nginx/sites-enabled/default ]] \
       && ! grep -qx default "$s/meta/enabled"; then
      rm -f "$R/etc/nginx/sites-enabled/default"      # Ubuntu's welcome page would clash with ours
    fi
    open_web_ports
    if [[ $DRY == 1 ]] || nginx -t >/dev/null 2>&1; then sys systemctl reload-or-restart nginx; ok "Web server set up like on the old server"
    else warn "The web server's setup has a problem:"; nginx -t 2>&1 | tail -3 | sed 's/^/    /'; fi
  elif [[ -f $s/etc/apache2/conf-available/wos-bot.conf ]]; then
    warn "The old server's website ran on Apache – that part isn't moved automatically. Ask Claude for help with it."
  fi

  if [[ -d $s/etc/wos-tunnel ]]; then                 # this server also ran the website's link to the bot
    install -d -m 700 "$R/etc/wos-tunnel"; cp -a "$s/etc/wos-tunnel/." "$R/etc/wos-tunnel/"
    rm -f "$R/etc/wos-tunnel/known_hosts"             # it remembered the OLD server's fingerprint
    if [[ -f $s/etc/systemd/system/wos-tunnel.service ]]; then
      install -d "$R/etc/systemd/system"; cp -a "$s/etc/systemd/system/wos-tunnel.service" "$R/etc/systemd/system/"
    fi
  fi
  return 0
}

public_ip() {   # this server's public address (Google's own lookup first, then ipify)
  [[ -n "${WOS_MOVE_IP:-}" ]] && { echo "$WOS_MOVE_IP"; return; }
  local ip
  ip="$(curl -fs --max-time 3 -H 'Metadata-Flavor: Google' http://metadata.google.internal/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/external-ip 2>/dev/null || true)"
  [[ "$ip" =~ ^[0-9.]+$ ]] || ip="$(curl -fs --max-time 6 https://api.ipify.org 2>/dev/null || true)"
  [[ "$ip" =~ ^[0-9.]+$ ]] && echo "$ip" || true
}

readdress() {   # the website was opened by the old server's address: point the bot's own links at the new one
  local old new="$1" s="$WORK/in"
  old="$(cat "$s/meta/old_ip" 2>/dev/null || true)"
  [[ "$old" =~ ^[0-9.]+$ && "$new" =~ ^[0-9.]+$ && "$old" != "$new" ]] || return 0
  python3 - "$APP/bugs.db" "$old" "$new" <<'PY'
import sqlite3, sys
db, old, new = sys.argv[1:]
c = sqlite3.connect(db)
n = 0
for pre in ("//", "@"):
    n += c.execute("UPDATE settings SET value=replace(value, ?, ?) WHERE instr(value, ?) > 0", (pre + old, pre + new, pre + old)).rowcount
c.commit(); print(n)
PY
  sed -i "s#//$old#//$new#g" "$APP/.env"
  echo "$old" > "$WORK/readdressed"
  ok "The bot's links now use the new address ($new instead of $old)"
}

website_key() {   # the website server's key from the old server's link file ("" when there was none)
  local f="$WORK/in/var/lib/wostunnel/.ssh/authorized_keys"
  [[ -f $f ]] && grep -oE 'ssh-ed25519 [A-Za-z0-9+/=]+( [^ ]+)?' "$f" | head -1 || true
}

open_web_ports() {   # Oracle's Ubuntu blocks everything but SSH inside the server too
  [[ $DRY == 1 ]] && { echo "open 80 443" >> "${WOS_MOVE_LOG:-/dev/null}"; return; }
  command -v iptables >/dev/null || return 0
  iptables -C INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT 2>/dev/null && return 0
  iptables -I INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT
  if command -v netfilter-persistent >/dev/null; then netfilter-persistent save >/dev/null 2>&1 || true
  elif [[ -d /etc/iptables ]]; then iptables-save > /etc/iptables/rules.v4; fi
  ok "Web ports 80 and 443 opened in this server's own firewall"
}

# ----------------------------------------------------------------- commands
cmd_start() {
  [[ -f $APP/.env ]] || die "There's no bot on this server (/opt/wosbot). Run 'start' on the OLD server."
  head_ "Moving the bot – step 1 of 3 (old server)"
  install -d -m 700 "$WORK"
  [[ -f $WORK/key ]] || ssh-keygen -q -t ed25519 -N '' -C wos-move -f "$WORK/key"
  local size web="no"
  size="$(du -sh "$APP/bugs.db" "$APP/data" 2>/dev/null | awk '{print $1}' | paste -sd+ -)"
  [[ -d $WWW/bugs ]] && web="yes (it moves too)"
  ok "Database and files: ${size:-?}"
  ok "Website on this server: $web"
  [[ -f $R/var/lib/wostunnel/.ssh/authorized_keys ]] && ok "A website server is linked to this bot (its link moves too)"
  info "The bot keeps running here until step 3."
  echo
  info "${B}Step 2:${N} open the ${B}NEW${N} server's SSH window and paste these two lines there:"
  printf '\n%s%s%s\n' "$C" "git clone -q https://github.com/kschmidtjohansen/wos-eu1-bot.git ~/wosmove" "$N"
  printf '%s%s%s\n\n' "$C" "sudo bash ~/wosmove/deploy/move.sh receive '$(cat "$WORK/key.pub")'" "$N"
}

cmd_receive() {
  local key="${1:-}"
  [[ "$key" =~ ^ssh-ed25519\ [A-Za-z0-9+/=]+ ]] || die "Paste the whole line from the old server – the part in quotes starts with ssh-ed25519."
  [[ -f $APP/.env && -z "${WOS_MOVE_FORCE:-}" ]] && die "This server already has the bot. Run 'receive' on the NEW server."
  head_ "Moving the bot – step 2 of 3 (new server)"
  . /etc/os-release 2>/dev/null || true
  [[ "${ID:-}" =~ ^(ubuntu|debian)$ || "${ID_LIKE:-}" =~ (ubuntu|debian) ]] || die "The new server needs Ubuntu (found: ${PRETTY_NAME:-unknown})."
  ok "${PRETTY_NAME:-Linux} ($(uname -m)), $(( $(awk '/MemTotal/{print $2}' /proc/meminfo) / 1024 )) MB memory"

  info "Installing Python and the bot's libraries ahead of time (2–4 minutes)…"
  export DEBIAN_FRONTEND=noninteractive
  apt-get -o DPkg::Lock::Timeout=600 -qq update >/dev/null || true
  apt-get -o DPkg::Lock::Timeout=600 -qq install -y python3 python3-venv python3-pip git ca-certificates curl >/dev/null \
    || die "Couldn't install Python – Ubuntu's own updater may be busy. Wait a few minutes and run the same line again."
  id $SVC &>/dev/null || useradd --system --create-home --home-dir /opt/wosbot --shell /usr/sbin/nologin $SVC
  [[ -x /opt/wosbot/venv/bin/python ]] || sudo -u $SVC python3 -m venv /opt/wosbot/venv
  sudo -u $SVC /opt/wosbot/venv/bin/pip install -q --disable-pip-version-check -r "$CLONE/requirements.txt" >/dev/null 2>&1 \
    && ok "Python and libraries ready" || warn "Libraries will be installed in the last step instead"

  # a one-time drop box: the old server's key may only hand in the package – no shell, nothing else
  id wosmove &>/dev/null || useradd --system --create-home --home-dir /var/lib/wosmove --shell /bin/sh wosmove
  usermod -p '*' wosmove            # no password at all (a "locked" account is refused by some SSH setups)
  cat > /usr/local/sbin/wos-move-in <<'EOF'
#!/bin/sh
case "$SSH_ORIGINAL_COMMAND" in
  ping) echo PONG; exit 0 ;;
  "put "*) want="${SSH_ORIGINAL_COMMAND#put }" ;;
  *) echo "only the move package is accepted here"; exit 1 ;;
esac
cat > /var/lib/wosmove/bundle.part
got="$(sha256sum /var/lib/wosmove/bundle.part | cut -d' ' -f1)"
[ "$got" = "$want" ] || { echo "BROKEN"; exit 1; }
mv /var/lib/wosmove/bundle.part /var/lib/wosmove/bundle.tgz && echo OK
EOF
  chmod 755 /usr/local/sbin/wos-move-in
  install -d -m 700 -o wosmove -g wosmove /var/lib/wosmove/.ssh
  printf 'command="/usr/local/sbin/wos-move-in",restrict %s\n' "$key" > /var/lib/wosmove/.ssh/authorized_keys
  chown wosmove:wosmove /var/lib/wosmove/.ssh/authorized_keys; chmod 600 /var/lib/wosmove/.ssh/authorized_keys
  rm -f /var/lib/wosmove/bundle.tgz /var/lib/wosmove/bundle.part

  local ip; ip="$(curl -fs --max-time 6 https://api.ipify.org 2>/dev/null || true)"
  [[ "$ip" =~ ^[0-9.]+$ ]] || ip="<this server's public IP>"
  echo
  info "${B}Step 3:${N} go back to the ${B}OLD${N} server's SSH window and paste:"
  printf '\n%s%s%s\n\n' "$C" "sudo bash ~/wosmove/deploy/move.sh send $ip" "$N"
  info "Leave this window open to watch. If it closes, the move carries on anyway – log in again and run:"
  info "  sudo bash ~/wosmove/deploy/move.sh watch"
  : > "$LOG"
  systemctl reset-failed wos-move 2>/dev/null || true
  systemd-run --quiet --unit=wos-move --collect bash "$CLONE/deploy/move.sh" _finish   # survives a closed window
  cmd_watch
}

LOG=/var/log/wos-move.log
cmd_watch() {    # follow the new server's side of the move until it's done
  [[ -f $LOG ]] || die "No move is running on this server."
  tail -n +1 -f "$LOG" & local tp=$!
  sleep 2
  while systemctl is-active --quiet wos-move; do sleep 2; done
  sleep 1; kill $tp 2>/dev/null || true
}

cmd_finish() {   # runs in the background (systemd-run): wait for the package, then install
  exec >> "$LOG" 2>&1
  info "Waiting for the package from the old server…"
  while [[ ! -f /var/lib/wosmove/bundle.tgz ]]; do sleep 3; done
  ok "Package received"
  finish_new
}

finish_new() {
  local key s ip redirect
  ip="$(public_ip)"
  unpack_bundle /var/lib/wosmove/bundle.tgz
  readdress "$ip"
  install -m 600 /var/lib/wosmove/bundle.tgz "$WORK/bundle-$(date +%Y%m%d-%H%M).tgz"
  key="$(website_key)"
  if [[ -n "$key" ]]; then bash "$CLONE/deploy/install.sh" add-website "$key" >/dev/null && ok "The website server's link key works here too"; fi

  info "Installing the released version of the bot and starting it (2–5 minutes)…"
  bash "$CLONE/deploy/setup-updates.sh" </dev/null | grep -E '✔|✘|!' | sed 's/^ *//; s/^/  /' || true
  [[ -f /etc/systemd/system/wos-tunnel.service ]] && { systemctl daemon-reload; systemctl enable -q --now wos-tunnel || true; }

  userdel -r wosmove 2>/dev/null || true; rm -f /usr/local/sbin/wos-move-in
  echo
  if systemctl is-active --quiet $SVC; then ok "${B}The bot runs on this server now.${N}"
  else warn "The bot isn't running yet. Send Claude the output of:  sudo journalctl -u wosbot -n 40"; fi
  for _ in $(seq 1 20); do
    curl -fs --max-time 3 "http://127.0.0.1:$(grep -E '^DASHBOARD_PORT=' $APP/.env | cut -d= -f2 || echo 8080)/public/config" | grep -q enabled && { ok "Its website connection answers"; break; }
    sleep 3
  done

  [[ -n "$ip" ]] || ip='<new IP>'
  redirect="$(python3 -c "import sqlite3,sys; r=sqlite3.connect(sys.argv[1]).execute(\"SELECT value FROM settings WHERE key='oauth_redirect'\").fetchone(); print(r[0] if r else '')" $APP/bugs.db 2>/dev/null || true)"
  s="$(grep -hoE '^[[:space:]]*server_name[^;]+' /etc/nginx/sites-enabled/* 2>/dev/null | awk '{for(i=2;i<=NF;i++) print $i}' | grep -vE '^(_|localhost|[0-9.]+)$' | sort -u | paste -sd' ' - || true)"
  echo
  info "${B}What's left:${N}"
  if [[ -d $WWW/bugs ]]; then
    if [[ -n "$s" ]]; then info " • Point your domain ($s) at the new address ${B}$ip${N} where the domain is managed (its A record)."
    else
      info " • The website and staff page are now at ${B}http://$ip/${N} and ${B}http://$ip/staff/${N} – tell staff and players."
      [[ -n "$redirect" ]] && info " • Discord login: in the Discord Developer Portal → your bot → OAuth2 → Redirects, add ${B}$redirect${N} and save."
    fi
    info " • In Oracle's console, allow ports 80 and 443 for this server (see the guide)."
  fi
  [[ -n "$key" ]] && info " • On the WEBSITE server run  sudo bash bugbot/deploy/connect-website.sh  and give it the new address ${B}$ip${N}."
  info " • Keep the old server switched off (not deleted) for a few days. Back to it if needed: on the old server"
  info "   sudo bash ~/wosmove/deploy/move.sh back"
  echo
}

cmd_send() {
  local ip="${1:-}" sha reply
  [[ -n "$ip" ]] || die "Give the new server's address:  sudo bash ~/wosmove/deploy/move.sh send 1.2.3.4"
  [[ -f $WORK/key ]] || die "Run step 1 first:  sudo bash ~/wosmove/deploy/move.sh start"
  head_ "Moving the bot – step 3 of 3 (old server)"
  local -a SSH=(ssh -i "$WORK/key" -o BatchMode=yes -o ConnectTimeout=15 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile="$WORK/known_hosts" "wosmove@$ip")
  reply="$("${SSH[@]}" ping 2>&1 || true)"
  [[ "$reply" == *PONG* ]] || die "The new server didn't answer ($reply). Is step 2 still waiting there, and is the address right?"
  ok "The new server is ready"

  systemctl disable -q --now wos-update.timer 2>/dev/null || true     # no update or down alert in between
  systemctl disable -q --now wos-watch.timer 2>/dev/null || true
  systemctl disable -q --now $SVC
  ok "Bot stopped on this server (it won't start again here by itself)"
  make_bundle "$WORK/bundle.tgz"
  ok "Package made: $(du -h "$WORK/bundle.tgz" | cut -f1)"
  sha="$(sha256sum "$WORK/bundle.tgz" | cut -d' ' -f1)"
  info "Sending…"
  reply="$("${SSH[@]}" "put $sha" < "$WORK/bundle.tgz" 2>&1 || true)"
  if [[ "$reply" != *OK* ]]; then
    warn "Sending failed ($reply). Starting the bot here again."
    cmd_back; exit 1
  fi
  ok "Sent. ${B}Watch the new server's window${N} – it installs and starts the bot now."
  info "This server keeps all its data. If anything goes wrong:  sudo bash ~/wosmove/deploy/move.sh back"
  echo
}

cmd_back() {
  systemctl enable -q --now $SVC
  systemctl enable -q --now wos-update.timer 2>/dev/null || true
  systemctl enable -q --now wos-watch.timer 2>/dev/null || true
  ok "The bot runs on THIS server again. Stop it on the new one:  sudo systemctl disable --now wosbot"
}

case "${1:-}" in
  start)    cmd_start ;;
  receive)  cmd_receive "${2:-}" ;;
  send)     cmd_send "${2:-}" ;;
  back)     cmd_back ;;
  watch)    cmd_watch ;;
  _finish)  cmd_finish ;;
  _bundle)  make_bundle "$2" ;;                       # tests
  _unpack)  unpack_bundle "$2"; readdress "${3:-}"; website_key ;;   # tests
  *) die "Use: start (old server) · receive '<line>' (new server) · send <address> (old server) · back (old server)" ;;
esac
