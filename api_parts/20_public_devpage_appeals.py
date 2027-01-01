# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ------------------------------------------------ developers' page (secret link, no login – or an admin's staff login)
async def dev_auth(request) -> str:
    """The developers' secret link, or an admin logged in on the staff page (same site, so the login cookie comes
    along) – admins open the page from Settings without having to keep the link. Returns who it is, for the log."""
    ip = client_ip(request)
    now = time.time()
    failures[ip] = [t for t in failures[ip] if now - t < 300]
    if len(failures[ip]) >= 10:
        raise ApiError(429, "Too many wrong links. Wait a few minutes.")
    key = request.headers.get("X-Dev-Key", "")
    if key:
        if store.dev_link_ok(key):
            return ""
        failures[ip].append(now)
        raise ApiError(401, "This link doesn't work any more. Ask the server team for a new one.")
    sess = store.get_session(request.cookies.get(SESSION_COOKIE, ""))
    if sess is None:
        raise ApiError(401, "Log in on the staff page first, then open this page from Settings → Data & backups → Developers’ page. "
                            "(Developers: use the link from the server team.)")
    if await session_role(sess) != "admin":
        raise ApiError(403, "Only admins can open the developers’ page with their staff login. Developers: use the link from the server team.")
    if request.method != "GET" and request.headers.get("X-Requested-With") != "wos":
        raise ApiError(403, "Missing request header.")          # blocks cross-site form posts
    return sess["name"] or "an admin"

def dev_bug(it):
    r = it["r"]
    return {"id": r["id"], "reported": r["created_at"], "passed": it["passed_at"], "status": r["status"],
            "area": r["area"] or "", "version": r["game_version"] or "", "title": store.bug_summary(r),
            "text": "\n".join(x for x in (store.clean_report(ln) for ln in (r["text"] or "").splitlines()) if x),
            "steps": r["steps"] or "", "note": r["staff_note"] or "",
            "english": store.dev_english(r), "duplicates": len(it["dups"]), "affected": it["affected"], "ticket": r["ticket_log"] or "",
            "chief": r["chief_name"] or "", "uid": r["player_uid"] or "", "severity": r["severity"] or "",
            "files": [{"id": f["id"], "name": f["filename"],
                       "kind": "video" if f["filename"].lower().endswith(MEDIA_VIDEO) else "image"} for f in store.bug_files(r["id"])],
            "dev": {"state": r["dev_state"] or "", "note": r["dev_note"] or "", "version": r["dev_version"] or r["fixed_version"] or "",
                    "ts": r["dev_ts"], "asked": bool(r["dev_asked"]), "reply": r["dev_reply"] or "", "reply_ts": r["dev_reply_ts"]}}

@routes.get("/public/dev/list")
async def dev_list(request):
    admin = await dev_auth(request)
    items = store.dev_list()
    since = int(time.time()) - 14 * 86400
    done = store.db.execute("SELECT * FROM bug_reports WHERE status='fixed' AND dev_state='fixed' AND dev_ts>=? ORDER BY dev_ts DESC LIMIT 50",
                            (since,)).fetchall()
    return web.json_response({"server": get_guild().name, "version": store.cfg("game_version") or "", "now": int(time.time()), "admin": admin,
                              "open": [dev_bug(it) for it in items],
                              "done": [dev_bug({"r": r, "passed_at": r["dev_ts"], "dups": [], "affected": 1}) for r in done]},
                             headers={"Cache-Control": "no-store"})

@routes.put("/public/dev/bugs/{id}")
async def dev_answer(request):
    admin = await dev_auth(request)
    r = bug_or_404(int_param(request, "id"))
    d = await body_json(request)
    state = str(d.get("state") or "") or None
    r = await hooks["dev_update"](r, state, clean(d.get("version"), 30), clean(d.get("note"), 600))
    if admin:
        store.log_event("admin", f"Developers’ page: {admin} answered bug #{r['id']} for the developers ({state or 'cleared'})")
    return web.json_response({"ok": True, "status": r["status"], "dev": dev_bug({"r": r, "passed_at": None, "dups": [], "affected": 1})["dev"]})

@routes.get("/public/dev/files/{id}/{fid}")
async def dev_file(request):
    await dev_auth(request)
    row = store.get_file(int_param(request, "fid"))
    b = store.get_bug(int_param(request, "id"))
    if row is None or b is None or row["bug_id"] != b["id"] or b["status"] not in ("passed", "being_investigated", "fixed"):
        raise ApiError(404, "File not found.")
    try:
        path = store.file_path(row)
    except ValueError:
        raise ApiError(404, "File not found.")
    if not path.is_file():
        raise ApiError(404, "The file is no longer kept.")
    return web.FileResponse(path, headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox",
                                           "Content-Type": MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream"),
                                           "Cache-Control": "private, max-age=3600"})

@routes.get("/public/sheet-file/{id}/{fid}/{sig}")
async def sheet_file(request):
    """A screenshot or video linked from the shared bug sheet: the link carries its own secret, so it opens for anyone
    who has the sheet – only for bugs passed to the admins (or fixed)."""
    now, ip = time.time(), client_ip(request)
    sheet_hits[ip] = [t for t in sheet_hits[ip] if now - t < 60]
    if len(sheet_hits[ip]) >= 120:                      # a sheet full of pictures loads them all at once – but no more
        raise ApiError(429, "Too many files at once – wait a minute.")
    sheet_hits[ip].append(now)
    bid, fid = int_param(request, "id"), int_param(request, "fid")
    if not hmac.compare_digest(store.sheet_file_sig(bid, fid), request.match_info.get("sig", "")):
        raise ApiError(404, "File not found.")
    row, b = store.get_file(fid), store.get_bug(bid)
    if row is None or b is None or row["bug_id"] != bid or b["status"] not in ("passed", "being_investigated", "fixed"):
        raise ApiError(404, "File not found.")
    try:
        path = store.file_path(row)
    except ValueError:
        raise ApiError(404, "File not found.")
    if not path.is_file():
        raise ApiError(404, "The file is no longer kept.")
    return web.FileResponse(path, headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox",
                                           "Content-Type": MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream"),
                                           "Cache-Control": "private, max-age=3600", "X-Robots-Tag": "noindex"})

# ------------------------------------------------ appeals (players log in with Discord, one appeal per ban / timeout)
APPEAL_COOKIE = "wos_appeal"
appeal_hits = defaultdict(list)

def appeal_sign(uid: int, name: str, exp: int) -> str:
    import base64
    body = f"{uid}.{exp}.{base64.urlsafe_b64encode(name.encode()).decode()}"
    return body + "." + hmac.new(api_key.encode(), ("appeal:" + body).encode(), "sha256").hexdigest()

def appeal_user(request):
    import base64
    raw = request.cookies.get(APPEAL_COOKIE, "")
    try:
        uid, exp, name, sig = raw.split(".")
        body = f"{uid}.{exp}.{name}"
        if not hmac.compare_digest(sig, hmac.new(api_key.encode(), ("appeal:" + body).encode(), "sha256").hexdigest()):
            return None
        if int(exp) < time.time():
            return None
        return int(uid), base64.urlsafe_b64decode(name.encode()).decode()
    except Exception:  # noqa: BLE001
        return None

def appeal_page(name: str = "appeal.html") -> str:
    return (store.site_base() or "/") + name

def player_login(prefix: str):
    c = oauth_conf()
    if not (c["secret"] and c["redirect"]):
        raise ApiError(404, "Logging in with Discord isn't set up on this server.")
    import secrets
    from urllib.parse import urlencode
    state = prefix + secrets.token_urlsafe(24)
    now = time.time()
    for k in [k for k, t in pending_logins.items() if now - t > 600]:
        pending_logins.pop(k, None)
    pending_logins[state] = now
    url = "https://discord.com/oauth2/authorize?" + urlencode({"client_id": client_id(), "response_type": "code",
          "scope": "identify", "redirect_uri": c["redirect"], "state": state})
    resp = web.HTTPFound(url)
    resp.set_cookie("wos_state", state, max_age=600, httponly=True, samesite="Lax", path="/api/auth/",
                    secure=c["redirect"].startswith("https://"))
    return resp

@routes.get("/api/auth/report")
async def report_login(request):
    """A player logs in before reporting from the website, so staff can reach them on Discord."""
    raise player_login("r.")

@routes.get("/api/auth/player")
async def my_login(request):
    """A player logs in to see their own reports (never a dashboard session)."""
    raise player_login("m.")

MY_STEPS = {"passed": "passed", "being_investigated": "being_investigated", "fixed": "fixed", "rejected": "rejected",
            "admin_rejected": "rejected", "investigating": "investigating", "reopened": "reopened"}

@routes.get("/public/my")
async def my_reports(request):
    user = appeal_user(request)
    if user is None:
        return web.json_response({"logged_in": False, "login": bool(oauth_conf()["secret"] and oauth_conf()["redirect"])},
                                 headers={"Cache-Control": "no-store"})
    uid, name = user
    bugs_ = []
    for b in store.player_bugs(uid, 60):
        orig = store.get_bug(b["duplicate_of"]) if b["duplicate_of"] else None
        steps = [{"ts": b["created_at"], "step": "sent"}] + [{"ts": x["ts"], "step": MY_STEPS[x["action"]]}
                                                              for x in store.bug_actions(b["id"]) if x["action"] in MY_STEPS]
        bugs_.append({"id": b["id"], "title": store.bug_summary(b), "status": b["status"], "created": b["created_at"], "area": b["area"] or "",
                      "fixed_in": b["fixed_version"] or "", "reason": b["reject_reason"] or "",
                      "duplicate_of": b["duplicate_of"], "original_status": orig["status"] if orig else "",
                      "original_fixed_in": (orig["fixed_version"] or "") if orig else "",
                      "known": bool(b["public"]), "affected": 1 + len(store.duplicates_of(b["id"])) + store.vote_count(b["id"]),
                      "dev": b["dev_state"] if b["dev_state"] in ("working", "fixed") else "", "steps": steps})
    sugs_ = [{"id": x["id"], "text": (x["text"] or "")[:400], "status": x["status"], "created": x["created_at"],
              "reason": x["reject_reason"] or ""} for x in store.player_suggestions(uid, 60)]
    link = store.get_link(uid)
    return web.json_response({"logged_in": True, "name": name, "bugs": bugs_, "suggestions": sugs_,
                              "linked": {"chief": link["chief_name"] or "", "uid": link["player_uid"]} if link else None},
                             headers={"Cache-Control": "no-store"})

@routes.get("/api/auth/appeal")
async def appeal_login(request):
    if not store.cfg("appeals_enabled"):
        raise ApiError(404, "Appeals are not available right now.")
    raise player_login("a.")

async def appeal_me_payload(user):
    if user is None:
        return {"logged_in": False, "enabled": bool(store.cfg("appeals_enabled")), "login": bool(oauth_conf()["secret"])}
    uid, name = user
    info = await hooks["appeal_case"](uid)
    out = {"logged_in": True, "enabled": bool(store.cfg("appeals_enabled")), "name": name, "case": None, "appeal": None}
    a = None
    if info is not None:
        c = info["case"]
        out["case"] = {"kind": info["kind"], "reason": info["reason"] or "", "until": info["until"], "ts": c["ts"] if c else None}
        a = store.appeal_for(uid, info["kind"], c["id"] if c else None)
    else:                                               # nothing active any more: show how the last appeal ended
        a = store.db.execute("SELECT * FROM appeals WHERE user_id=? ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
    if a is not None:
        out["appeal"] = {"status": a["status"], "ts": a["ts"], "text": a["text"], "note": a["note"] or "", "kind": a["kind"]}
    return out

@routes.get("/public/appeal/me")
async def appeal_me(request):
    return web.json_response(await appeal_me_payload(appeal_user(request)), headers={"Cache-Control": "no-store"})

@routes.post("/public/appeal")
async def appeal_send(request):
    user = appeal_user(request)
    if user is None:
        raise ApiError(401, "Please log in with Discord first.")
    if request.headers.get("X-Requested-With") != "wos":
        raise ApiError(403, "Missing request header.")
    now = time.time()
    appeal_hits[user[0]] = [t for t in appeal_hits[user[0]] if now - t < 600]
    if len(appeal_hits[user[0]]) >= 5:
        raise ApiError(429, "Too many tries. Wait a few minutes.")
    appeal_hits[user[0]].append(now)
    d = await body_json(request)
    await hooks["submit_appeal"](user[0], user[1], clean(d.get("text"), 1500))
    return web.json_response(await appeal_me_payload(user))

@routes.post("/public/appeal/logout")
async def appeal_logout(request):
    resp = web.json_response({"ok": True})
    resp.del_cookie(APPEAL_COOKIE, path="/")
    return resp
