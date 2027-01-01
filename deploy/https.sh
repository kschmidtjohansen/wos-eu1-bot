#!/usr/bin/env bash
# HTTPS for the bot's own address – a free Let's Encrypt certificate for the server's IP address (or for a name
# written in /etc/wos-https-domain), renewed by itself. install.sh runs this on each update; running it again is safe.
#
#   sudo bash deploy/https.sh            set up, or check that it is still set up
#   sudo bash deploy/https.sh status     address, certificate end date, renewal timer
#
# It never stops the update: if something goes wrong it says so, puts the web server back as it was and gives up
# until the next update (at most one try an hour, so Let's Encrypt's limits are never hit).
# It does nothing when the web server already has its own HTTPS setup (e.g. a website with a domain name).
set -uo pipefail

R="${WOS_HTTPS_ROOT:-}"                          # tests: a pretend filesystem; real server: empty
CB="${WOS_CERTBOT:-/opt/certbot/bin/certbot}"
NGX=$R/etc/nginx/snippets/wos-bot.conf
SITE=$R/etc/nginx/conf.d/wos-https.conf
WEBROOT=/var/www/letsencrypt                     # as nginx sees it
STATE=$R/var/lib/wos-https
UNIT=$R/etc/systemd/system

if [[ -t 1 ]]; then G=$'\e[32m'; Y=$'\e[33m'; N=$'\e[0m'; else G=; Y=; N=; fi
ok()   { printf '  %s✔%s %s\n' "$G" "$N" "$1"; }
warn() { printf '  %s!%s %s\n' "$Y" "$N" "$1"; }
nginx_ok() { nginx -t >/dev/null 2>&1; }

[[ -f $NGX ]] || exit 0                          # no website on this server yet (connect-website.sh makes the snippet)

# ----------------------------------------------------------------- the address
addr="" mode=ip
if [[ -s $R/etc/wos-https-domain ]]; then
  addr="$(tr -d '[:space:]' < "$R/etc/wos-https-domain")"; mode=domain
  [[ $addr =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,}$ ]] || { warn "/etc/wos-https-domain doesn't hold a web address – HTTPS skipped"; exit 0; }
else
  addr="${WOS_HTTPS_IP:-}"
  [[ -n $addr ]] || addr="$(curl -fs -m 3 -H 'Metadata-Flavor: Google' \
      http://169.254.169.254/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/external-ip 2>/dev/null)"
  [[ -n $addr ]] || addr="$(curl -4fs -m 5 https://api.ipify.org 2>/dev/null)"
  public_ip() {
    [[ $1 =~ ^([0-9]{1,3})\.([0-9]{1,3})\.[0-9]{1,3}\.[0-9]{1,3}$ ]] || return 1
    local a=${BASH_REMATCH[1]} b=${BASH_REMATCH[2]}
    ! (( a == 10 || a == 127 || a == 0 || (a == 172 && b >= 16 && b <= 31) || (a == 192 && b == 168) || (a == 100 && b >= 64 && b <= 127) ))
  }
  public_ip "$addr" || { warn "Couldn't find this server's public address – HTTPS skipped"; exit 0; }
fi
name="wos-${addr//./-}"                          # one certificate per address, so a new address never touches the old one
LIVE=/etc/letsencrypt/live/$name

if [[ ${1:-} == status ]]; then
  echo "  Address:     https://$addr/"
  if [[ -f $R$LIVE/fullchain.pem ]]; then
    echo "  Certificate: valid until $(openssl x509 -enddate -noout -in "$R$LIVE/fullchain.pem" | cut -d= -f2)"
  else echo "  Certificate: none yet"; fi
  echo "  Renewal:     $(systemctl is-active wos-certbot.timer 2>/dev/null || echo off)"
  exit 0
fi

# Someone else's HTTPS (the website's own certificate) → leave it alone.
shopt -s nullglob
for f in "$R"/etc/nginx/sites-enabled/* "$R"/etc/nginx/conf.d/*.conf; do
  [[ $f == */wos-https.conf ]] && continue
  grep -qE '^[^#]*(listen[[:space:]][^;#]*443|ssl_certificate[[:space:]])' "$f" 2>/dev/null && exit 0
done
shopt -u nullglob

# ----------------------------------------------------------------- 1. the check address Let's Encrypt visits
if ! grep -q 'wos-acme' "$NGX"; then
  cp -p "$NGX" "$NGX.https-bak"
  echo "location ^~ /.well-known/acme-challenge/ { root $WEBROOT; default_type text/plain; }  # wos-acme: Let's Encrypt checks here that the address is ours" >> "$NGX"
  if nginx_ok; then systemctl reload nginx
  else cp -p "$NGX.https-bak" "$NGX"; warn "Couldn't prepare the web server for HTTPS – skipped"; exit 0; fi
fi
mkdir -p "$R$WEBROOT" "$STATE"

# ----------------------------------------------------------------- 2. the certificate
if [[ ! -f $R$LIVE/fullchain.pem ]]; then
  if [[ -f $STATE/last-fail ]] && (( $(date +%s) - $(stat -c %Y "$STATE/last-fail") < 3600 )); then
    warn "HTTPS: last try failed less than an hour ago – trying again at a later update"; exit 0
  fi
  have="$("$CB" --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+' | head -1)"
  if [[ -z $have ]] || ! printf '5.4\n%s\n' "$have" | sort -CV; then       # 5.4 is the first that does IP addresses
    { [[ -x ${CB%/bin/certbot}/bin/pip ]] || python3 -m venv "${CB%/bin/certbot}"; } >/dev/null 2>&1 \
      && "${CB%/bin/certbot}/bin/pip" install -q --disable-pip-version-check -U 'certbot>=5.4,<6' >/dev/null 2>&1 \
      || { warn "Couldn't install the certificate tool (certbot) – HTTPS skipped"; touch "$STATE/last-fail"; exit 0; }
  fi
  who=(--ip-address "$addr" --preferred-profile shortlived)    # IP certificates only come as 6-day certificates
  [[ $mode == domain ]] && who=(-d "$addr")
  if out="$("$CB" certonly --webroot -w "$WEBROOT" "${who[@]}" --cert-name "$name" --non-interactive --agree-tos \
             --register-unsafely-without-email --deploy-hook 'systemctl reload nginx' 2>&1)"; then
    rm -f "$STATE/last-fail"; ok "HTTPS certificate received for $addr"
  else
    touch "$STATE/last-fail"
    warn "Let's Encrypt didn't give a certificate for $addr (it must reach http://$addr/ from the internet):"
    printf '%s\n' "$out" | grep -iE 'detail|error|problem' | tail -3 | sed 's/^/      /'
    exit 0
  fi
fi

# ----------------------------------------------------------------- 3. the web server on port 443
want="# Written by deploy/https.sh – HTTPS for $addr. The same pages as on port 80 (snippets/wos-bot.conf).
server {
    listen 443 ssl;
    server_name _;
    ssl_certificate     $LIVE/fullchain.pem;
    ssl_certificate_key $LIVE/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_cache shared:wosssl:1m;
    ssl_session_timeout 1d;
    include /etc/nginx/snippets/wos-bot.conf;
}"
if [[ ! -f $SITE ]] || [[ "$(cat "$SITE")" != "$want" ]]; then
  [[ -f $SITE ]] && cp -p "$SITE" "$STATE/wos-https.conf.bak"
  printf '%s\n' "$want" > "$SITE"
  if nginx_ok; then
    systemctl reload nginx; ok "HTTPS is on: https://$addr/"
  else
    if [[ -f $STATE/wos-https.conf.bak ]]; then cp -p "$STATE/wos-https.conf.bak" "$SITE"; else rm -f "$SITE"; fi
    warn "The web server didn't accept the HTTPS setup – put back as it was"; exit 0
  fi
fi

# ----------------------------------------------------------------- 4. renewal by itself
cat > "$UNIT/wos-certbot.service" <<EOF
[Unit]
Description=Renew the HTTPS certificate (Let's Encrypt)
After=network-online.target
[Service]
Type=oneshot
ExecStart=$CB renew -q
EOF
cat > "$UNIT/wos-certbot.timer" <<'EOF'
[Unit]
Description=Check the HTTPS certificate twice a day (it lasts 6 days and is renewed with a few days to spare)
[Timer]
OnCalendar=*-*-* 04,16:23
RandomizedDelaySec=1h
Persistent=true
[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload && systemctl enable -q --now wos-certbot.timer || warn "Couldn't switch on the certificate renewal timer"

# Certificates for an address this server no longer has (after a move) – ours only, never anyone else's.
for old in "$R"/etc/letsencrypt/live/wos-*; do
  [[ -d $old && $(basename "$old") != "$name" ]] || continue
  "$CB" delete --cert-name "$(basename "$old")" --non-interactive >/dev/null 2>&1 || true
done
exit 0
