# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ---- website tickets: the player's private follow link (b = bug id, t = token)
web_ticket_hits = collections.defaultdict(list)

def follow_bug(request, data=None):
    q = data if data is not None else request.query
    try:
        bid = int(q.get("b") or 0)
    except ValueError:
        bid = 0
    r = store.web_token_ok(bid, str(q.get("t") or ""))
    if r is None:
        raise ApiError(404, "This link isn't valid.")
    return r

@routes.get("/public/ticket")
async def public_ticket(request):
    r = follow_bug(request)
    view = hooks["web_ticket_view"](r, False)
    store.web_msgs_seen(r["id"], "staff")
    steps = {"new": "new", "investigating": "investigating", "passed": "passed", "being_investigated": "passed",
             "fixed": "fixed", "rejected": "rejected", "admin_rejected": "rejected"}
    return web.json_response({"id": r["id"], "title": store.bug_summary(r), "status": steps.get(r["status"], "new"),
                              "duplicate": bool(r["duplicate_of"]), "open": bool(r["web_ticket"]), "created": r["created_at"],
                              "can_write": bool(hooks["web_can_write"](r)),
                              "messages": [dict({k: m[k] for k in ("id", "ts", "kind", "author", "text", "files")}, event=m.get("event", ""))
                                           for m in view["messages"]]},
                             headers={"Cache-Control": "no-store"})

@routes.get("/public/ticket/file")
async def public_ticket_file(request):
    r = follow_bug(request)
    try:
        fid = int(request.query.get("f") or 0)
    except ValueError:
        fid = 0
    mine = {x for m in store.web_msgs(r["id"]) for x in json.loads(m["files"] or "[]")}
    row = store.get_file(fid) if fid in mine else None
    if row is None:
        raise ApiError(404, "File not found.")
    path = store.file_path(row)
    if not path.is_file():
        raise ApiError(404, "File not found.")
    return web.FileResponse(path, headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox",
                                           "Content-Type": MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream"),
                                           "Cache-Control": "private, max-age=3600"})

@routes.post("/public/ticket")
async def public_ticket_reply(request):
    now, ip = time.time(), client_ip(request)
    web_ticket_hits[ip] = [t for t in web_ticket_hits[ip] if now - t < 600]
    if len(web_ticket_hits[ip]) >= 10:
        raise ApiError(429, "Slow down a little – try again in a few minutes.")
    fields, files = {}, []
    if not request.content_type.startswith("multipart/"):
        raise ApiError(400, "Send the answer as a form.")
    reader = await request.multipart()
    async for part in reader:
        if part.name in ("b", "t", "text"):
            fields[part.name] = (await part.text())[:1800]
        elif part.name == "files" and part.filename and len(files) < 4:
            data = bytes(await part.read(decode=False))
            if len(data) > 8 * 1024 * 1024:
                raise ApiError(413, "Files can be at most 8 MB each.")
            name = re.sub(r"[^A-Za-z0-9._-]", "_", part.filename)[-60:] or "file"
            if not name.lower().endswith(MEDIA_ALLOWED) or not sniff_ok(name, data):
                raise ApiError(400, "Only PNG, JPG, GIF, WEBP, MP4, MOV or WEBM files can be attached.")
            files.append((name, data))
    r = follow_bug(request, fields)
    web_ticket_hits[ip].append(now)
    try:
        res = await hooks["web_ticket_reply"](r["id"], fields.get("t") or "", fields.get("text") or "", files)
    except ValueError as exc:
        raise ApiError(400, str(exc))
    return web.json_response(res)

@routes.get("/public/similar")
async def public_similar(request):
    now = time.time()
    ip = client_ip(request)
    sim_hits[ip] = [t for t in sim_hits[ip] if now - t < 60]
    if len(sim_hits[ip]) >= 30:
        raise ApiError(429, "Slow down a little.")
    sim_hits[ip].append(now)
    return web.json_response({"items": store.similar_bugs(clean(request.query.get("q"), 200),
                                                          area=clean(request.query.get("area"), 40) or None)})

@routes.get("/public/changelog")
async def public_changelog(request):
    if not store.cfg("changelog_enabled"):
        raise ApiError(404, "The changelog is switched off.")
    return web.json_response({"items": store.changelog(20)}, headers={"Cache-Control": "max-age=60"})

push_hits = collections.defaultdict(list)

@routes.get("/public/push/key")
async def push_key(request):
    key = hooks["push_key"]() if "push_key" in hooks else None
    return web.json_response({"enabled": bool(key), "key": key}, headers={"Cache-Control": "max-age=300"})

@routes.post("/public/push/subscribe")
async def push_subscribe(request):
    ip = request.headers.get("X-Real-IP") or request.headers.get("CF-Connecting-IP") or request.remote or "?"
    now = time.time()
    push_hits[ip] = [t for t in push_hits[ip] if now - t < 600]
    if len(push_hits[ip]) >= 20:
        raise ApiError(429, "Too many tries. Please wait a few minutes.")
    push_hits[ip].append(now)
    if "push_key" not in hooks or not hooks["push_key"]():
        raise ApiError(404, "Notifications are switched off.")
    data = await body_json(request)
    topics = [t for t in (data.get("topics") or []) if isinstance(t, str)]
    try:
        store.push_subscribe(data.get("subscription") or {}, topics, str(data.get("lang") or "en"))
    except ValueError as exc:
        raise ApiError(400, str(exc))
    return web.json_response({"ok": True})

@routes.post("/public/push/unsubscribe")
async def push_unsubscribe(request):
    data = await body_json(request)
    return web.json_response({"ok": store.push_unsubscribe(str(data.get("endpoint") or ""))})

@routes.get("/public/ideas")
async def public_ideas(request):
    if not store.cfg("changelog_enabled"):
        raise ApiError(404, "The changelog is switched off.")
    return web.json_response({"items": store.ideas_added()}, headers={"Cache-Control": "max-age=60"})

@routes.get("/public/known-issues")
async def public_known(request):
    if not store.cfg("known_issues_enabled"):
        raise ApiError(404, "The known-issues list is switched off.")
    return web.json_response({"items": store.known_issues(), "version": store.cfg("game_version") or ""},
                             headers={"Cache-Control": "max-age=60"})

@routes.get("/public/giftcodes")
async def public_codes(request):
    if not store.cfg("giftcodes_enabled"):
        raise ApiError(404, "Gift codes are switched off.")
    now = int(time.time())
    return web.json_response({"new_hours": store.cfg("giftcodes_new_hours"), "now": now,
                              "items": [{"id": r["id"], "code": r["code"], "reward": r["reward"] or "",
                                         "added": r["created_at"], "expires": r["expires_at"],
                                         "new": store.gift_code_state(r, now) == "new"}
                                        for r in store.active_gift_codes(now)]},
                             headers={"Cache-Control": "max-age=30"})
