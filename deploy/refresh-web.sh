#!/usr/bin/env bash
# =============================================================================
#  WOS EU1 – copies the player website and the staff dashboard into $WWW.
#  Called by update.sh after a new version is checked out (so this file is always
#  the new version's), with SRC and WWW set.
# =============================================================================
set -uo pipefail
: "${SRC:?}" "${WWW:?}"
keep="$(cat $WWW/bugs/config.js 2>/dev/null || true)"
cp -r $SRC/site/. $WWW/bugs/
[[ -n "$keep" ]] && printf '%s\n' "$keep" > $WWW/bugs/config.js
[[ -d $SRC/staff ]] && cp -r $SRC/staff/. $WWW/staff/      # staff app icons + manifest
sed 's|apiBase: "",|apiBase: "same-origin",|' $SRC/dashboard-v2.html > $WWW/staff/index.html      # the staff dashboard
mkdir -p $WWW/staff/classic $WWW/staff/v2      # old addresses of the dashboard: send them to /staff/ (the classic dashboard is switched off)
for d in classic v2; do printf '%s\n' '<!DOCTYPE html><meta charset="utf-8"><title>WOS EU1 staff</title><script>location.replace("../" + location.hash)</script><a href="../">The dashboard is at /staff/</a>' > $WWW/staff/$d/index.html; done
chmod -R a+rX $WWW
