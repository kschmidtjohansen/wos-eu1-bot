# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ======================================================== PUBLIC (no key) ==
# Used by report.html / known-issues.html on the website. Everything here is untrusted input.
hits = defaultdict(list)       # ip -> timestamps of accepted reports
sim_hits = defaultdict(list)
sheet_hits = defaultdict(list)          # /public/sheet-file requests per address (last minute)
all_hits = []

ip_header = os.environ.get("CLIENT_IP_HEADER", "X-Real-IP").strip()

def client_ip(request):
    """The visitor's address. Behind a reverse proxy every request comes from 127.0.0.1, so we read the header
        the proxy sets (CLIENT_IP_HEADER) – but only when the request really comes from this computer."""
    if request.remote in ("127.0.0.1", "::1") and ip_header and request.headers.get(ip_header):
        return request.headers[ip_header].split(",")[0].strip()[:64]
    return request.remote or "?"

def clean(v, n):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(v or "")).strip()[:n]

def sniff_ok(name, data):
    ext = name.lower().rsplit(".", 1)[-1]
    head = data[:16]
    if ext in ("png",): return head.startswith(b"\x89PNG")
    if ext in ("jpg", "jpeg"): return head.startswith(b"\xff\xd8")
    if ext == "gif": return head[:4] == b"GIF8"
    if ext == "webp": return head[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if ext in ("mp4", "mov"): return data[4:8] == b"ftyp"
    if ext == "webm": return head.startswith(b"\x1a\x45\xdf\xa3")
    return False

@routes.get("/public/config")
async def public_config(request):
    return web.json_response({"enabled": bool(store.cfg("web_form_enabled") and store.cfg("mod_channel_id")),
                              "known_issues": bool(store.cfg("known_issues_enabled")),
                              "changelog": bool(store.cfg("changelog_enabled")),
                              "giftcodes": bool(store.cfg("giftcodes_enabled")),
                              "ideas": bool(store.cfg("changelog_enabled")),
                              "send_ideas": bool(store.cfg("web_ideas_enabled") and store.cfg("suggestions_enabled") and store.cfg("mod_channel_id")),
                              "languages": [{"code": c, "name": _texts.lang_name(c)} for c in store.languages()],
                              "player_login": bool(oauth_conf()["secret"] and oauth_conf()["redirect"]),
                              "areas": store.area_list(), "version": store.cfg("game_version") or "",
                              "game": game_public(),
                              "limits": {"files": MAX_FILES, "file_mb": MAX_FILE // 2**20,
                                         "title": [5, 100], "description": [20, 1800]}},
                             headers={"Cache-Control": "max-age=60"})

def game_public():
    g = store.game_status()
    if not store.cfg("game_enabled") or not g:
        return None
    return {"version": g.get("version") or "", "apk": g.get("apk") or "", "sha256": g.get("sha256") or "",
            "game": g.get("game"), "site": g.get("site"), "items": g.get("items") or [], "note": g.get("note") or "",
            "checked": g.get("checked"), "since": g.get("since") or {}, "status_url": g.get("status_url") or "",
            "source": g.get("source") or "", "live": g.get("live")}

@routes.get("/public/status")
async def public_status(request):
    """The game's server status and download, as the bot last read them from the game's website."""
    return web.json_response({"game": game_public(), "bot": {"online": True, "uptime_s": int(time.time() - STARTED)}},
                             headers={"Cache-Control": "no-cache"})

@routes.post("/api/game/check")
async def game_check(request):
    await hooks["check_game"](True)
    return web.json_response({"game": game_public()})

@routes.get("/public/texts")
async def public_texts(request):
    """The website's texts in one of the server's languages (see the Translations page)."""
    lang = (request.query.get("lang") or "en").lower()[:8]
    if lang not in store.languages():
        raise ApiError(404, "That language isn't switched on.")
    return web.json_response({"lang": lang, "rtl": lang.split("-")[0] in _texts.RTL, "texts": store.site_texts(lang)},
                             headers={"Cache-Control": "max-age=300"})

@routes.post("/public/report")
async def public_report(request):
    if not (store.cfg("web_form_enabled") and store.cfg("mod_channel_id")):
        raise ApiError(503, "Bug reports from the website are switched off right now.")
    if request.content_length and request.content_length > MAX_TOTAL + 65536:
        raise ApiError(413, "The upload is too large.")
    fields, files, total = {}, [], 0
    ctype = request.content_type
    if ctype == "application/json":
        data = await body_json(request)
        fields = {k: v for k, v in data.items() if isinstance(v, (str, int, float))}
    elif ctype.startswith("multipart/"):
        try:
            reader = await request.multipart()
            while True:
                part = await reader.next()
                if part is None:
                    break
                if part.filename:
                    if len(files) >= MAX_FILES:
                        raise ApiError(400, f"At most {MAX_FILES} files.")
                    buf = bytearray()
                    while True:
                        chunk = await part.read_chunk(65536)
                        if not chunk:
                            break
                        buf += chunk
                        total += len(chunk)
                        if len(buf) > MAX_FILE or total > MAX_TOTAL:
                            raise ApiError(413, f"Each file can be at most {MAX_FILE // 2**20} MB.")
                    if buf:
                        files.append((part.filename, bytes(buf)))
                else:
                    fields[part.name] = (await part.text())[:4000]
        except ApiError:
            raise
        except Exception:  # noqa: BLE001
            raise ApiError(400, "Could not read the form.")
    elif ctype == "application/x-www-form-urlencoded":
        fields = {k: str(v)[:4000] for k, v in (await request.post()).items()}
    else:
        raise ApiError(415, "Send the form as multipart/form-data or JSON.")

    # bots: a hidden field humans never fill in, and forms submitted impossibly fast
    if fields.get("website"):
        return web.json_response({"ok": True, "id": None})
    try:
        if fields.get("t") and float(fields["t"]) < 3000:      # t = milliseconds the form was open
            return web.json_response({"ok": True, "id": None})
    except ValueError:
        pass

    now = time.time()
    ip = client_ip(request)
    ip_hash = hmac.new(api_key.encode(), ip.encode(), "sha256").hexdigest()[:16]    # never store raw addresses
    uid_key = ("uid:" + re.sub(r"\D", "", fields.get("uid") or "")) if fields.get("uid") else None
    if store.web_blocked(["ip:" + ip_hash, uid_key]):
        raise ApiError(429, "Reports from this connection are paused for a few days. Please contact us on Discord.")
    hits[ip] = [t for t in hits[ip] if now - t < 3600]
    all_hits[:] = [t for t in all_hits if now - t < 3600]
    if len(hits[ip]) >= 5 or len(all_hits) >= 60:
        raise ApiError(429, "Too many reports right now. Please try again later.")

    f = {"ip_hash": ip_hash, "chief_name": clean(fields.get("chief_name"), 50), "uid": clean(fields.get("uid"), 30),
         "area": clean(fields.get("area"), 40), "version": clean(fields.get("version"), 30),
         "title": clean(fields.get("title"), 100), "description": clean(fields.get("description"), 1800),
         "steps": clean(fields.get("steps"), 800),
         "contact": clean(fields.get("contact"), 100)}
    me = appeal_user(request)                  # logged in with Discord on the website → the report gets their account
    if me:
        f["discord_id"], f["discord_name"] = me
    if f["uid"]:
        try:
            f["uid"] = store.clean_uid(f["uid"])
        except ValueError as exc:
            raise ApiError(400, str(exc))
    if f["area"] not in store.area_list():
        raise ApiError(400, "Please pick an area.")
    if len(f["title"]) < 5:
        raise ApiError(400, "Please write a short title (at least 5 characters).")
    if len(f["description"]) < 20:
        raise ApiError(400, "Please describe what happened (at least 20 characters).")
    for name, data in files:
        if not name.lower().endswith(MEDIA_ALLOWED) or not sniff_ok(name, data):
            raise ApiError(400, "Only PNG, JPG, GIF, WEBP, MP4, MOV or WEBM files can be attached.")
    files = [(re.sub(r"[^A-Za-z0-9._-]", "_", n)[-60:] or "file", d) for n, d in files]
    hits[ip].append(now)
    all_hits.append(now)
    bug_id = await hooks["submit_web_report"](f, files)
    r = store.get_bug(bug_id) if isinstance(bug_id, int) else None
    return web.json_response({"ok": True, "id": bug_id, "token": (r["web_token"] if r is not None else None) or ""})

@routes.post("/public/idea")
async def public_idea(request):
    if not (store.cfg("web_ideas_enabled") and store.cfg("suggestions_enabled") and store.cfg("mod_channel_id")):
        raise ApiError(503, "Ideas from the website are switched off right now.")
    data = await body_json(request)
    if data.get("website"):                        # honeypot
        return web.json_response({"ok": True, "id": None})
    try:
        if data.get("t") and float(data["t"]) < 3000:
            return web.json_response({"ok": True, "id": None})
    except (TypeError, ValueError):
        pass
    now, ip = time.time(), client_ip(request)
    ip_hash = hmac.new(api_key.encode(), ip.encode(), "sha256").hexdigest()[:16]
    uid_key = ("uid:" + re.sub(r"\D", "", str(data.get("uid") or ""))) if data.get("uid") else None
    if store.web_blocked(["ip:" + ip_hash, uid_key]):
        raise ApiError(429, "Messages from this connection are paused for a few days. Please contact us on Discord.")
    hits[ip] = [t for t in hits[ip] if now - t < 3600]
    all_hits[:] = [t for t in all_hits if now - t < 3600]
    if len(hits[ip]) >= 5 or len(all_hits) >= 60:
        raise ApiError(429, "Too many messages right now. Please try again later.")
    f = {"ip_hash": ip_hash, "chief_name": clean(data.get("chief_name"), 50), "uid": clean(data.get("uid"), 30),
         "text": clean(data.get("text"), store.cfg("suggestion_max_length"))}
    me = appeal_user(request)
    if me:
        f["discord_id"], f["discord_name"] = me
    if f["uid"]:
        try:
            f["uid"] = store.clean_uid(f["uid"])
        except ValueError as exc:
            raise ApiError(400, str(exc))
    if len(f["text"]) < 20:
        raise ApiError(400, "Please describe your idea (at least 20 characters).")
    hits[ip].append(now)
    all_hits.append(now)
    try:
        sid = await hooks["submit_web_idea"](f)
    except ValueError as exc:
        raise ApiError(503, str(exc))
    r = store.get_suggestion(sid)
    return web.json_response({"ok": True, "id": sid, "token": (r["web_token"] if r is not None and not r["author_id"] else "") or ""})

def follow_idea(request, data=None):
    q = data if data is not None else request.query
    try:
        sid = int(q.get("i") or 0)
    except ValueError:
        sid = 0
    r = store.idea_token_ok(sid, str(q.get("t") or ""))
    if r is None:
        raise ApiError(404, "This link isn't valid.")
    return r

@routes.get("/public/idea-chat")
async def public_idea_chat(request):
    r = follow_idea(request)
    view = hooks["idea_chat_view"](r, False)
    store.web_msgs_seen(store.idea_key(r["id"]), "staff")
    status = "added" if r["changes"] else r["status"]
    return web.json_response({"id": r["id"], "title": (r["text"] or "")[:120], "status": status, "created": r["created_at"],
                              "can_write": bool(view["open"]), "kind": "idea",
                              "messages": [dict({k: m[k] for k in ("id", "ts", "kind", "author", "text", "files")}, event=m.get("event", ""))
                                           for m in view["messages"]]},
                             headers={"Cache-Control": "no-store"})

@routes.get("/public/idea-chat/file")
async def public_idea_file(request):
    r = follow_idea(request)
    try:
        fid = int(request.query.get("f") or 0)
    except ValueError:
        fid = 0
    mine = {x for m in store.web_msgs(store.idea_key(r["id"])) for x in json.loads(m["files"] or "[]")}
    row = store.get_file(fid) if fid in mine else None
    path = store.file_path(row) if row is not None else None
    if path is None or not path.is_file():
        raise ApiError(404, "File not found.")
    return web.FileResponse(path, headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox",
                                           "Content-Type": MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream"),
                                           "Cache-Control": "private, max-age=3600"})

@routes.post("/public/idea-chat")
async def public_idea_reply(request):
    now, ip = time.time(), client_ip(request)
    web_ticket_hits[ip] = [t for t in web_ticket_hits[ip] if now - t < 600]
    if len(web_ticket_hits[ip]) >= 10:
        raise ApiError(429, "Slow down a little – try again in a few minutes.")
    fields, files = {}, []
    if request.content_type == "application/x-www-form-urlencoded":
        fields = {k: str(v)[:1800] for k, v in (await request.post()).items() if k in ("i", "t", "text")}
    elif not request.content_type.startswith("multipart/"):
        raise ApiError(400, "Send the answer as a form.")
    else:
        async for part in await request.multipart():
            if part.name in ("i", "t", "text"):
                fields[part.name] = (await part.text())[:1800]
            elif part.name == "files" and part.filename and len(files) < 4:
                data = bytes(await part.read(decode=False))
                if len(data) > 8 * 1024 * 1024:
                    raise ApiError(413, "Files can be at most 8 MB each.")
                name = re.sub(r"[^A-Za-z0-9._-]", "_", part.filename)[-60:] or "file"
                if not name.lower().endswith(MEDIA_ALLOWED) or not sniff_ok(name, data):
                    raise ApiError(400, "Only PNG, JPG, GIF, WEBP, MP4, MOV or WEBM files can be attached.")
                files.append((name, data))
    r = follow_idea(request, fields)
    web_ticket_hits[ip].append(now)
    try:
        res = await hooks["idea_reply"](r["id"], fields.get("t") or "", fields.get("text") or "", files)
    except ValueError as exc:
        raise ApiError(400, str(exc))
    return web.json_response(res)
