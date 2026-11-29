# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ------------------------------------------------------------ Discord login for the dashboard
pending_logins = {}       # state -> time; the state is also kept in a cookie for the same browser
login_next: dict = {}        # login state -> /staff/... page to return to (v2 dashboard)

def oauth_conf():
    return {"secret": store.get_raw("oauth_secret") or "", "redirect": store.get_raw("oauth_redirect") or "",
            "return_to": store.get_raw("oauth_return") or "/staff/"}

def client_id():
    return str(client.application_id or (client.user.id if client.user else ""))

@routes.get("/api/auth/info")
async def auth_info(request):
    c = oauth_conf()
    return web.json_response({"discord": bool(c["secret"] and c["redirect"])})

@routes.get("/api/auth/login")
async def auth_login(request):
    c = oauth_conf()
    if not (c["secret"] and c["redirect"]):
        raise ApiError(404, "Discord login is not set up.")
    import secrets
    state = secrets.token_urlsafe(24)
    now = time.time()
    for k in [k for k, t in pending_logins.items() if now - t > 600]:
        pending_logins.pop(k, None)
    pending_logins[state] = now
    nxt = request.query.get("next", "")
    if re.fullmatch(r"/staff/[A-Za-z0-9/_-]*", nxt or ""):        # only back into the staff pages (no open redirect)
        login_next[state] = nxt
    from urllib.parse import urlencode
    url = "https://discord.com/oauth2/authorize?" + urlencode({"client_id": client_id(), "response_type": "code",
          "scope": "identify", "redirect_uri": c["redirect"], "state": state, "prompt": "none"})
    resp = web.HTTPFound(url)
    resp.set_cookie("wos_state", state, max_age=600, httponly=True, samesite="Lax", path="/api/auth/",
                    secure=c["redirect"].startswith("https://"))
    raise resp

def page(msg: str, status: int = 403, back: bool = True):
    body = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>WOS EU1</title>"
            "<body style='font:16px system-ui;background:#0b1220;color:#eef3fb;display:grid;place-items:center;min-height:90vh'>"
            f"<div style='max-width:440px;text-align:center;line-height:1.5'><p>{msg}</p>"
            + (f"<p><a style='color:#8cb8f2' href='{oauth_conf()['return_to']}'>Back to the dashboard</a></p>" if back else "") + "</div>")
    return web.Response(text=body, content_type="text/html", status=status)

async def partner_callback(request, state: str, code: str):
    """A promoter added the bot with their personal link: Discord sends them here with the server it was added to."""
    import aiohttp
    import html as _html
    c = oauth_conf()
    inv = store.partner_invite(state[2:])
    if inv is None:
        return page("This link has expired or was already used. Ask the team for a new one.", 400, back=False)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as s:
        async with s.post(f"{DISCORD_API}/oauth2/token", data={
                "client_id": client_id(), "client_secret": c["secret"], "grant_type": "authorization_code",
                "code": code, "redirect_uri": c["redirect"]}) as r:
            tok = await r.json(content_type=None)
        if r.status != 200 or "access_token" not in tok:
            return page("Discord didn't confirm the link. Please try again.", 400, back=False)
        async with s.get(f"{DISCORD_API}/users/@me", headers={"Authorization": "Bearer " + tok["access_token"]}) as r:
            user = await r.json(content_type=None)
    gid = request.query.get("guild_id") or (tok.get("guild") or {}).get("id")
    if not gid or not str(gid).isdigit():
        return page("Pick a server when Discord asks – the bot wasn't added anywhere.", 400, back=False)
    gid = int(gid)
    if gid == guild_id:
        return page("That's our own server – pick your server instead.", 400, back=False)
    store.partner_invite_use(state[2:], gid)
    name = (user.get("global_name") or user.get("username") or str(user.get("id")))[:60]
    await hooks["partner_claim"](gid, inv["promoter"], int(user["id"]), name)
    server = _html.escape((tok.get("guild") or {}).get("name") or "your server")
    return page(f"✅ The bot was added to <b>{server}</b>.<br>It has sent you a direct message on Discord – pick the channels for "
                "announcements and gift codes there.<br><br><small style='color:#8a96ad'>No message? Allow direct messages from "
                "server members (Privacy settings) and ask the team to send it again.</small>", 200, back=False)

@routes.get("/api/auth/callback")
async def auth_callback(request):
    import aiohttp
    c = oauth_conf()
    state, code = request.query.get("state", ""), request.query.get("code", "")
    if request.query.get("error"):
        return page("Login was cancelled.", 400)
    if state.startswith("p.") and code:
        return await partner_callback(request, state, code)
    if not state or state != request.cookies.get("wos_state") or pending_logins.pop(state, None) is None:
        return page("This login link expired. Please try again.", 400)
    back_to = login_next.pop(state, None) or c["return_to"]
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as s:
        async with s.post(f"{DISCORD_API}/oauth2/token", data={
                "client_id": client_id(), "client_secret": c["secret"], "grant_type": "authorization_code",
                "code": code, "redirect_uri": c["redirect"]}) as r:
            tok = await r.json(content_type=None)
        if r.status != 200 or "access_token" not in tok:
            return page("Discord didn't accept the login (check the Client Secret and the redirect address).", 400)
        async with s.get(f"{DISCORD_API}/users/@me", headers={"Authorization": "Bearer " + tok["access_token"]}) as r:
            user = await r.json(content_type=None)
    uid = int(user["id"])
    if state.startswith(("a.", "m.", "r.")):            # a player logging in (appeal / my reports / report) – never a dashboard session
        name = (user.get("global_name") or user.get("username") or str(uid))[:60]
        resp = web.HTTPFound(appeal_page({"a": "appeal.html", "m": "my.html", "r": "report.html"}[state[0]]))
        resp.set_cookie(APPEAL_COOKIE, appeal_sign(uid, name, int(time.time()) + 3600), max_age=3600, httponly=True,
                        samesite="Lax", path="/", secure=c["redirect"].startswith("https://"))
        resp.del_cookie("wos_state", path="/api/auth/")
        raise resp
    role = await staff_role(uid)
    if role is None:
        store.log_event("system", f"Dashboard login refused for {user.get('global_name') or user.get('username')} (not staff)", uid,
                        user.get("username"))
        n = staff_role_names()
        return page("You need one of these roles in the server to use the dashboard: " + ", ".join(n["admin"] + n["mod"]) + ".")
    g = client.get_guild(guild_id)
    m = g.get_member(uid) if g else None
    name = (m.display_name if m else None) or user.get("global_name") or user.get("username") or str(uid)
    avatar = str(m.display_avatar.replace(size=64).url) if m else ""
    token = store.create_session(uid, name, avatar)
    store.log_event("settings", f"{name} logged in to the dashboard ({'full access' if role == 'admin' else 'moderator view'})", uid, name)
    resp = web.HTTPFound(back_to)
    resp.set_cookie(SESSION_COOKIE, token, max_age=store.SESSION_DAYS * 86400, httponly=True, samesite="Lax", path="/",
                    secure=c["redirect"].startswith("https://"))
    resp.del_cookie("wos_state", path="/api/auth/")
    raise resp

@routes.get("/api/auth/me")
async def auth_me(request):
    sess = store.get_session(request.cookies.get(SESSION_COOKIE, ""))
    if sess is None:
        raise ApiError(401, "Not logged in.")
    role = await session_role(sess)
    if role is None:
        store.end_sessions(sess["user_id"])
        raise ApiError(401, "You no longer have a staff role.")
    return web.json_response({"name": sess["name"], "id": str(sess["user_id"]), "avatar": sess["avatar"], "role": role,
                              **({"username": store.get_dev_account(-sess["user_id"])["username"]} if role == "dev" else {})})

@routes.post("/api/auth/dev-login")
async def dev_login(request):
    """Username + password for developers who don't use Discord. Same lock-out as wrong API keys."""
    ip = "dev:" + client_ip(request)          # own counter, separate from the API key
    now = time.time()
    failures[ip] = [t for t in failures[ip] if now - t < 300]
    if len(failures[ip]) >= 10:
        raise ApiError(429, "Too many wrong tries. Wait five minutes.")
    if request.headers.get("X-Requested-With") != "wos":
        raise ApiError(403, "Missing request header.")
    d = await body_json(request)
    user = str(d.get("username") or "")[:40]
    acc = store.dev_account_by_username(user)
    agent = request.headers.get("User-Agent", "")
    ok = await asyncio.to_thread(store.password_ok, str(d.get("password") or "")[:200],
                                 acc["pw_hash"] if acc else store.DUMMY_HASH)     # same work either way: timing doesn't reveal usernames
    if not (acc and ok):
        failures[ip].append(now)
        store.log_dev_activity("failed", acc["id"] if acc else None, "LOGIN_FAILED", "", 401, json.dumps({"username": user[:32]}), ip[4:], agent)
        store.log_event("system", f"Developer login refused for “{user[:32]}”", None, "Dashboard")
        raise ApiError(401, "Wrong username or password.")
    store.mark_dev_login(acc["id"])
    token = store.create_session(-acc["id"], dev_actor(acc), "")
    store.log_dev_activity(store._th(token)[:12], acc["id"], "LOGIN", "", 200, "", ip[4:], agent)
    store.log_event("settings", f"{dev_actor(acc)} was used to log in to the dashboard", None, dev_actor(acc))
    resp = web.json_response({"ok": True})
    resp.set_cookie(SESSION_COOKIE, token, max_age=store.SESSION_DAYS * 86400, httponly=True, samesite="Lax", path="/",
                    secure=request.scheme == "https" or request.headers.get("X-Forwarded-Proto") == "https")
    return resp

def dev_actor(acc) -> str:
    return acc["name"] if acc["name"].lower().startswith("developer") else acc["name"] + " (developer)"

# ---- admins manage the developer logins (Settings → Staff roles)
def devacc_list():
    return {"items": [{"id": a["id"], "username": a["username"], "name": a["name"], "created": a["created"],
                       "created_by": a["created_by"], "last_login": a["last_login"]} for a in store.list_dev_accounts()]}

def admin_only(request):
    if request.get("role") != "admin":
        raise ApiError(403, "Only admins can do this.")

@routes.get("/api/devaccounts")
async def dev_accounts(request):
    admin_only(request)
    return web.json_response(devacc_list())

@routes.post("/api/devaccounts")
async def dev_account_add(request):
    admin_only(request)
    d = await body_json(request)
    pw = store.new_dev_password()
    acc_id, _ = store.add_dev_account(str(d.get("username") or ""), str(d.get("name") or "Developer login"), who(request), pw,
                                      await asyncio.to_thread(store.hash_password, pw))
    store.log_event("settings", f"Developer login added: {store.get_dev_account(acc_id)['name']}", who_id(request), who(request))
    return web.json_response(dict(devacc_list(), password=pw, id=acc_id))

@routes.get("/api/devaccounts/activity")
async def dev_activity(request):
    admin_only(request)
    return web.json_response({"sessions": store.dev_activity(), "keep_days": store.DEV_ACTIVITY_DAYS})

@routes.post("/api/devaccounts/{id}/reset")
async def dev_account_reset(request):
    admin_only(request)
    a = store.get_dev_account(int_param(request, "id"))
    if a is None:
        raise ApiError(404, "That developer login doesn't exist.")
    pw = store.new_dev_password()
    store.reset_dev_password(a["id"], pw, await asyncio.to_thread(store.hash_password, pw))
    store.log_event("settings", f"Developer password reset: {a['name']}", who_id(request), who(request))
    return web.json_response(dict(devacc_list(), password=pw, id=a["id"]))

@routes.delete("/api/devaccounts/{id}")
async def dev_account_remove(request):
    admin_only(request)
    a = store.get_dev_account(int_param(request, "id"))
    if a is None:
        raise ApiError(404, "That developer login doesn't exist.")
    store.remove_dev_account(a["id"])
    store.log_event("settings", f"Developer login removed: {a['name']}", who_id(request), who(request))
    return web.json_response(devacc_list())

@routes.get("/api/auth/console")
async def auth_console(request):
    """One-time admin link made on the server with: sudo wosbot-login (for when Discord login isn't set up yet)."""
    import hashlib
    code = request.query.get("code", "")
    try:
        want = json.loads(store.get_raw("console_login") or "{}")
    except ValueError:
        want = {}
    if not code or not want or want.get("exp", 0) < time.time() or \
            not hmac.compare_digest(hashlib.sha256(code.encode()).hexdigest(), str(want.get("hash", ""))):
        return page("This link expired or was already used. On the server run: sudo wosbot-login", 400)
    store.put_raw("console_login", "")
    token = store.create_session(0, "Server console", "")
    store.log_event("settings", "Logged in to the dashboard with a one-time link from the server console", None, "Server console")
    c = oauth_conf()
    resp = web.HTTPFound(c["return_to"])
    resp.set_cookie(SESSION_COOKIE, token, max_age=CONSOLE_HOURS * 3600, httponly=True, samesite="Lax", path="/",
                    secure=request.scheme == "https")
    raise resp

@routes.post("/api/auth/logout")
async def auth_logout(request):
    sess = store.get_session(request.cookies.get(SESSION_COOKIE, ""))
    if sess is not None and sess["user_id"] < 0:
        store.log_dev_activity(sess["token_hash"][:12], -sess["user_id"], "LOGOUT", "", 200, "", client_ip(request), request.headers.get("User-Agent", ""))
    store.end_session(request.cookies.get(SESSION_COOKIE, ""))
    resp = web.json_response({"ok": True})
    resp.del_cookie(SESSION_COOKIE, path="/")
    return resp

@routes.get("/api/auth/settings")
async def auth_settings(request):
    if request.get("role") != "admin":
        raise ApiError(403, "Only admins can do this.")
    c = oauth_conf()
    g = client.get_guild(guild_id)
    rm = role_matches(g)
    return web.json_response({"enabled": bool(c["secret"] and c["redirect"]), "secret_set": bool(c["secret"]),
                              "redirect": c["redirect"], "return_to": c["return_to"], "client_id": client_id(),
                              "role_names": staff_role_names(),
                              "roles": [{"id": str(r.id), "name": r.name, "members": len(getattr(r, "members", []) or []),
                                         "color": getattr(getattr(r, "color", None), "value", 0) or 0,
                                         "fixed": r.id in (roles.get("Admin role"), roles.get("Moderator role"))}
                                        for r in sorted(getattr(g, "roles", None) or [], key=lambda x: -(getattr(x, "position", 0) or 0))
                                        if not (getattr(r, "is_default", lambda: False)() or getattr(r, "managed", False))] if g else [],
                              "matched": {k: [{"id": str(r.id), "name": r.name, "members": len(r.members)} for r in v] for k, v in rm.items()},
                              "sessions": [{"name": s["name"], "id": str(s["user_id"]), "last_seen": s["last_seen"]}
                                           for s in store.list_sessions()]})

@routes.put("/api/auth/settings")
async def put_auth_settings(request):
    if request.get("role") != "admin":
        raise ApiError(403, "Only admins can do this.")
    data = await body_json(request)
    if "secret" in data:
        sec = str(data["secret"] or "").strip()
        if sec and not re.fullmatch(r"[A-Za-z0-9_\-]{20,80}", sec):
            raise ApiError(400, "That doesn't look like a Client Secret.")
        store.put_raw("oauth_secret", sec)
    for k, raw_key in (("redirect", "oauth_redirect"), ("return_to", "oauth_return")):
        if k in data:
            v = str(data[k] or "").strip()
            if v and not re.fullmatch(r"https?://[^\s]+" if k == "redirect" else r"(https?://[^\s]+|/[^\s]*)", v):
                raise ApiError(400, f"The {k.replace('_', ' ')} address is not valid.")
            store.put_raw(raw_key, v)
    if "role_ids" in data:                    # picked in Settings → Staff roles
        g = client.get_guild(guild_id)
        have = {r.id: r for r in (g.roles if g else [])}
        pick = {k: [int(x) for x in ((data["role_ids"] or {}).get(k) or []) if str(x).isdigit() and int(x) in have][:15] for k in ("admin", "mod")}
        pick["mod"] = [x for x in pick["mod"] if x not in pick["admin"]]
        if not pick["admin"] and not roles.get("Admin role"):
            raise ApiError(400, "Pick at least one role with full access.")
        store.set_staff_roles(pick["admin"], pick["mod"], {k: [have[x].name for x in pick[k]] for k in ("admin", "mod")})
    if "role_names" in data:
        rn = data["role_names"] or {}
        clean = {k: [x.strip()[:60] for x in (rn.get(k) or []) if str(x).strip()][:10] for k in ("admin", "mod")}
        if not clean["admin"]:
            raise ApiError(400, "Name at least one role with full access.")
        store.put_raw("staff_roles", json.dumps(clean))
    store.log_event("settings", "Dashboard: login settings changed", who_id(request), who(request))
    return await auth_settings(request)

@routes.delete("/api/auth/sessions")
async def end_all_sessions(request):
    if request.get("role") != "admin":
        raise ApiError(403, "Only admins can do this.")
    store.end_sessions()
    store.log_event("settings", "Dashboard: everyone was logged out", who_id(request), who(request))
    return web.json_response({"ok": True})
