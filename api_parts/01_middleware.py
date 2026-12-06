# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ---------------------------------------------------------- middleware
@web.middleware
async def cors_mw(request, handler):
    if request.method == "OPTIONS":
        resp = web.Response(status=204)
    else:
        try:
            resp = await handler(request)
        except web.HTTPException as exc:
            resp = exc
    origin = request.headers.get("Origin")
    if origin and (allow_all or origin in origins):
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type, X-Requested-With"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
        resp.headers["Access-Control-Max-Age"] = "600"
        resp.headers["Vary"] = "Origin"
    return resp

@web.middleware
async def error_mw(request, handler):
    try:
        return await handler(request)
    except ApiError as exc:
        return web.json_response({"error": exc.message}, status=exc.status)
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except web.HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 – never leak internals to the browser
        print(f"[dashboard api] {request.method} {request.path} failed: {exc!r}")
        return web.json_response({"error": "Something went wrong in the bot. Check its console."}, status=500)

AUTH_OPEN = {"/api/auth/info", "/api/auth/login", "/api/auth/callback", "/api/auth/me", "/api/auth/logout", "/api/auth/console", "/api/auth/appeal", "/api/auth/player", "/api/auth/report", "/api/auth/dev-login"}
# Moderators get the bug dashboard only: read bugs and stats, handle bugs. Nothing that changes the bot.
MOD_READ = [r"/api/overview", r"/api/health", r"/api/channels", r"/api/settings", r"/api/bot", r"/api/status", r"/api/insights",
            r"/api/modstats", r"/api/bugs", r"/api/mybugs", r"/api/bugs/\d+", r"/api/bugs/\d+/similar", r"/api/bugs/\d+/ticket", r"/api/bugs/\d+/files/[\w.-]+", r"/api/roles",
            r"/api/queue", r"/api/reports", r"/api/appeals", r"/api/staffpush",
            r"/api/players/find", r"/api/players/\d+", r"/api/msglog", r"/api/replies", r"/api/todo"]
MOD_WRITE = [("PUT", r"/api/bugs/\d+"), ("POST", r"/api/bugs/\d+/reply"), ("POST", r"/api/bugs/\d+/ticket"), ("POST", r"/api/bugs/\d+/ticket/send"), ("POST", r"/api/bugs/\d+/ticket/close"), ("POST", r"/api/bugs/\d+/translate"),
             ("POST", r"/api/claims"), ("POST", r"/api/staffpush(/off|/test)?"), ("POST", r"/api/reports/\d+"), ("POST", r"/api/appeals/\d+"), ("POST", r"/api/raid"), ("POST", r"/api/lockdown"), ("POST", r"/api/spikes"),
             ("POST", r"/api/players/\d+/notes"), ("POST", r"/api/players/\d+/action")]
# Developer logins (username + password, no Discord): everything admins do with content – announcements, gift codes,
# posts, bugs, ideas, community – but nothing that changes the bot, the website or who has access. Checked here, not just in the page.
DEV_DENY = [(None, r"/api/settings"), (None, r"/api/bot"), (None, r"/api/access/.*"), (None, r"/api/auth/settings"), (None, r"/api/auth/sessions"),
            (None, r"/api/devaccounts.*"), (None, r"/api/backups?(/.*)?"), (None, r"/api/drive/.*"), (None, r"/api/emojis/install"),
            (None, r"/api/stickers/install"), (None, r"/api/roleicons"), (None, r"/api/translations"), (None, r"/api/translate(/fill)?"),
            (None, r"/api/staff-audit/fix"), (None, r"/api/devpage/link"), (None, r"/api/invites/base"), (None, r"/api/webblocks"),
            (None, r"/api/panel"), (None, r"/api/rolemenus(/\d+)?"), (None, r"/api/redeem"), (None, r"/api/bugs/delete"), (None, r"/api/suggestions/delete")]
DEV_READ_DENY = [r"/api/backups/.*", r"/api/auth/settings", r"/api/devaccounts"]

def dev_may(method: str, path: str) -> bool:
    if method == "GET":
        return not any(re.fullmatch(p, path) for p in DEV_READ_DENY)
    return not any(re.fullmatch(p, path) for m, p in DEV_DENY)

SECRET_SETTING = re.compile(r"(header|secret|token|key|webhook|url)", re.I)
def staff_role_names() -> dict:
    st = store.staff_roles()
    return {"admin": st["admin"], "mod": st["mod"]}

def role_matches(g) -> dict:
    """Which Discord roles give full access / the moderator dashboard – the same list the bot uses in Discord."""
    return store.staff_role_objs(g, roles.get("Admin role"), roles.get("Moderator role"))

async def staff_role(user_id: int):
    """'admin' (Admin, Boss, Developer – sees everything), 'mod' (Senior Moderator, Moderator – bug dashboard)
        or None. Checked live against the member's Discord roles on every request."""
    g = client.get_guild(guild_id)
    if g is None:
        return None
    m = g.get_member(user_id)
    if m is None:
        try:
            m = await g.fetch_member(user_id)
        except discord.HTTPException:
            return None
    ids = {r.id for r in getattr(m, "roles", [])}
    rm = role_matches(g)
    if m.id == g.owner_id or roles.get("Admin role") in ids or any(r.id in ids for r in rm["admin"]):
        return "admin"                      # Discord's “Administrator” permission alone doesn't open the dashboard
    if roles.get("Moderator role") in ids or any(r.id in ids for r in rm["mod"]):
        return "mod"
    return None

def mod_may(method: str, path: str) -> bool:
    if method == "GET":
        return any(re.fullmatch(p, path) for p in MOD_READ)
    return any((m is None or m == method) and re.fullmatch(p, path) for m, p in MOD_WRITE)

CONSOLE_HOURS = 12

async def session_role(sess):
    if sess["user_id"] == 0:          # one-time link from the server console (sudo wosbot-login)
        return "admin" if time.time() - sess["created"] < CONSOLE_HOURS * 3600 else None
    if sess["user_id"] < 0:           # developer login – valid while the account exists
        return "dev" if store.get_dev_account(-sess["user_id"]) is not None else None
    return await staff_role(sess["user_id"])

@web.middleware
async def auth_mw(request, handler):
    if request.method == "OPTIONS" or not request.path.startswith("/api/") or request.path in AUTH_OPEN:
        return await handler(request)
    ip = request.headers.get("CF-Connecting-IP") or request.remote or "?"
    now = time.time()
    failures[ip] = [t for t in failures[ip] if now - t < 300]
    if len(failures[ip]) >= 10:
        raise ApiError(429, "Too many wrong keys. Wait a few minutes.")
    header = request.headers.get("Authorization", "")
    token = header[7:] if header.startswith("Bearer ") else ""
    if token:
        if request.headers.get("X-Real-IP") or request.headers.get("X-Forwarded-For"):
            raise ApiError(401, "Please log in with Discord.")    # the key only works on the server itself, never through the website
        if not hmac.compare_digest(token.encode(), api_key.encode()):
            failures[ip].append(now)
            raise ApiError(401, "Wrong or missing API key.")
        request["actor_name"], request["actor_id"], request["role"] = "Dashboard", None, "admin"
        return await handler(request)
    sess = store.get_session(request.cookies.get(SESSION_COOKIE, ""))
    if sess is None:
        raise ApiError(401, "Please log in.")
    role = await session_role(sess)
    if role is None:
        store.end_sessions(sess["user_id"])
        raise ApiError(401, "You no longer have a staff role (Admin, Boss, Developer, Senior Moderator or Moderator).")
    if request.method != "GET" and request.headers.get("X-Requested-With") != "wos":
        raise ApiError(403, "Missing request header.")          # blocks cross-site form posts
    if role == "mod" and not mod_may(request.method, request.path):
        raise ApiError(403, "The moderator dashboard only handles bugs – ask an admin for this.")
    request["actor_name"], request["actor_id"], request["role"] = sess["name"], (sess["user_id"] if sess["user_id"] > 0 else None), role
    request["session_uid"] = sess["user_id"]           # >0 Discord, <0 developer login, 0 console link
    if role == "dev" and request.method == "GET" and not dev_may("GET", request.path):
        raise ApiError(403, "Developer logins can't open this – ask an admin.")
    if role == "dev" and request.method != "GET":
        return await dev_logged(request, handler, sess)
    return await handler(request)

async def dev_body(request) -> str:
    ctype = request.headers.get("Content-Type", "")
    if ctype.startswith("multipart/"):
        return "(form with files)"
    try:
        raw = (await request.read()).decode("utf-8", "replace")      # aiohttp keeps the body, the handler can still read it
        return json.dumps(store.redact(json.loads(raw)), ensure_ascii=False) if raw.strip() else ""
    except ValueError:
        return raw[:4000]

async def dev_logged(request, handler, sess):
    """Developer login: record every change (and every refused try) for the admins' activity view."""
    body, status = await dev_body(request), 500
    try:
        if not dev_may(request.method, request.path):
            status = 403
            raise ApiError(403, "Developer logins can't change the bot’s settings – ask an admin.")
        resp = await handler(request)
        status = resp.status
        return resp
    except ApiError as exc:
        status = exc.status
        raise
    except web.HTTPException as exc:
        status = exc.status
        raise
    finally:
        store.log_dev_activity(sess["token_hash"][:12], -sess["user_id"], request.method, request.path, status, body,
                               client_ip(request), request.headers.get("User-Agent", ""))

def who(request) -> str:
    return request.get("actor_name") or "Dashboard"

def who_id(request):
    return request.get("actor_id")

async def body_json(request) -> dict:
    try:
        data = await request.json()
    except Exception:  # noqa: BLE001
        raise ApiError(400, "Request body must be JSON.")
    if not isinstance(data, dict):
        raise ApiError(400, "Request body must be a JSON object.")
    return data
