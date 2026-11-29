# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ---------------------------------------------------------- suggestions
def sug_dict(r):
    return {"id": r["id"], "text": r["text"], "status": r["status"], "created_at": r["created_at"],
            "author_id": str(r["author_id"]), "author": person(r["author_id"], r["author_name"]) or "Unknown player",
            "mod_url": jump("mod_channel_id", r["msg_id"]), "public_url": jump("suggestions_channel_id", r["public_msg_id"]),
            "reason": r["reject_reason"] or "", "changes": r["changes"] or "", "changed_at": r["changed_at"], "changed_by": r["changed_by"] or "",
            "changes_url": jump("suggestions_channel_id", r["changes_msg_id"]),
            "source": r["source"] or "discord", "uid": r["player_uid"] or "",
            "web_chat": bool(not r["author_id"] and r["web_token"]), "unread": web_unread_now().get(store.idea_key(r["id"]), 0)}

@routes.get("/api/suggestions/{id}/chat")
async def sug_chat_read(request):
    """The conversation with a player who sent the idea from the website."""
    r = sug_or_404(int(request.match_info["id"]))
    if r["author_id"] or not r["web_token"]:
        raise ApiError(404, "Only ideas sent from the website have a conversation here.")
    store.web_msgs_seen(store.idea_key(r["id"]), "player")
    _unread["t"] = 0
    return web.json_response(hooks["idea_chat_view"](r, True), headers={"Cache-Control": "no-store"})

@routes.post("/api/suggestions/{id}/chat")
async def sug_chat_send(request):
    sid = int(request.match_info["id"])
    sug_or_404(sid)
    text, files = "", []
    if request.content_type.startswith("multipart/"):
        async for part in await request.multipart():
            if part.name == "text":
                text = (await part.text())[:1800]
            elif part.name == "files" and part.filename and len(files) < 4:
                data = bytes(await part.read(decode=False))
                if len(data) > 8 * 1024 * 1024:
                    raise ApiError(413, "Files can be at most 8 MB each.")
                name = re.sub(r"[^A-Za-z0-9._-]", "_", part.filename)[-60:] or "file"
                if not name.lower().endswith(MEDIA_ALLOWED) or not sniff_ok(name, data):
                    raise ApiError(400, "Only PNG, JPG, GIF, WEBP, MP4, MOV or WEBM files can be attached.")
                files.append((name, data))
    else:
        text = str((await body_json(request)).get("text") or "")
    try:
        return web.json_response(hooks["idea_staff_send"](sid, who_id(request), text, files))
    except ValueError as exc:
        raise ApiError(400, str(exc))

@routes.get("/api/suggestions")
async def list_suggestions(request):
    q = request.query
    status = q.get("status") or None
    if status and status not in ("new", "accepted", "rejected"):
        raise ApiError(400, "Unknown status.")
    try:
        limit = max(1, min(int(q.get("limit", 25)), 100)); offset = max(0, int(q.get("offset", 0)))
    except ValueError:
        raise ApiError(400, "limit and offset must be numbers.")
    rows, total, counts = store.query_suggestions(status, (q.get("q") or "").strip()[:100] or None, limit, offset)
    return web.json_response({"items": [sug_dict(r) for r in rows], "total": total, "counts": counts})

def sug_or_404(sid):
    r = store.get_suggestion(sid)
    if r is None:
        raise ApiError(404, "Suggestion not found.")
    return r

@routes.get("/api/bugs/{id}/ticket")
async def bug_ticket_read(request):
    """The ticket's conversation, for the chat in the dashboard's bug window."""
    try:
        res = await hooks["ticket_messages"](int(request.match_info["id"]), int(request.query.get("after") or 0))
        if res.get("web"):
            store.web_msgs_seen(int(request.match_info["id"]), "player")      # staff have now seen the player's messages
            _unread["t"] = 0
        return web.json_response(res, headers={"Cache-Control": "no-store"})
    except ValueError as exc:
        raise ApiError(404, str(exc))

@routes.post("/api/bugs/{id}/ticket/send")
async def bug_ticket_send(request):
    """Write in the ticket from the dashboard (text, and up to 4 pictures as multipart)."""
    files, text = [], ""
    if request.content_type.startswith("multipart/"):
        reader = await request.multipart()
        async for part in reader:
            if part.name == "text":
                text = (await part.text())[:1800]
            elif part.name == "files" and part.filename and len(files) < 4:
                data = await part.read(decode=False)
                if len(data) > 8 * 1024 * 1024:
                    raise ApiError(413, "Files can be at most 8 MB each.")
                files.append((part.filename[:100], bytes(data)))
    else:
        text = str((await body_json(request)).get("text") or "")
    try:
        return web.json_response(await hooks["ticket_send"](int(request.match_info["id"]), who_id(request), text, files))
    except ValueError as exc:
        raise ApiError(400, str(exc))

@routes.post("/api/bugs/{id}/ticket/close")
async def bug_ticket_close(request):
    d = await body_json(request)
    try:
        return web.json_response(await hooks["ticket_close"](int(request.match_info["id"]), who_id(request), str(d.get("note") or "")))
    except ValueError as exc:
        raise ApiError(400, str(exc))

@routes.post("/api/bugs/{id}/ticket")
async def bug_ticket(request):
    """Open an info ticket with the player – the dashboard version of 🔍 on the mod message (moderators)."""
    try:
        res = await hooks["ticket_from_dashboard"](int(request.match_info["id"]), who_id(request))
    except ValueError as exc:
        raise ApiError(400, str(exc))
    return web.json_response(res)

@routes.post("/api/bugs/{id}/translate")
async def translate_bug(request):
    return await translate_report(request, "bugs")

@routes.post("/api/suggestions/{id}/translate")
async def translate_suggestion(request):
    return await translate_report(request, "suggestions")

async def translate_report(request, kind):
    """Translate one bug report or suggestion – only when a staff member presses Translate."""
    import translate
    import texts
    r = (bug_or_404 if kind == "bugs" else sug_or_404)(int_param(request, "id"))
    if not translate.key():
        raise ApiError(400, "Translation isn't set up yet – an admin adds the Google key on the Translations page.")
    data = await body_json(request)
    target = str(data.get("target") or "en").strip().lower()
    if not re.fullmatch(r"[a-z]{2,3}(-[a-z0-9]{2,4})?", target):
        raise ApiError(400, "Unknown language.")
    if len(re.sub(r"[\W\d_]+", "", r["text"] or "")) < 2:
        return web.json_response({"text": "", "source": "", "same": True})
    try:
        out, src = await translate.text(r["text"], target)
    except translate.TranslateError as exc:
        raise ApiError(400, str(exc))
    return web.json_response({"text": out, "source": src, "source_name": texts.lang_name(src.split("-")[0]) if src else "",
                              "same": translate.same_language(src, target)})

@routes.put("/api/suggestions/{id}")
async def put_suggestion(request):
    r = sug_or_404(int_param(request, "id"))
    data = await body_json(request)
    if "changes" in data:
        try:
            r = await hooks["suggestion_changes"](r["id"], str(data.get("changes") or ""), who_id(request), who(request))
        except discord.HTTPException as exc:
            raise ApiError(502, f"Discord refused: {exc.text or exc}")
        return web.json_response(sug_dict(r))
    status = data.get("status")
    if status not in ("accepted", "rejected"):
        raise ApiError(400, "Status must be accepted or rejected.")
    if r["status"] != "new":
        raise ApiError(409, "This suggestion has already been decided.")
    r = await hooks["decide_suggestion"](r, status, who_id(request), who(request),
                                         reason=str(data.get("reason") or "").strip()[:900] or None)
    return web.json_response(sug_dict(r))

@routes.delete("/api/suggestions/{id}")
async def delete_suggestion(request):
    r = sug_or_404(int_param(request, "id"))
    n = await hooks["delete_suggestions"]([r["id"]], request.query.get("discord", "1") != "0", who(request), who_id(request))
    return web.json_response({"deleted": n})

@routes.post("/api/suggestions/delete")
async def delete_many_suggestions(request):
    data = await body_json(request)
    if data.get("all"):
        if str(data.get("confirm") or "").strip().upper() != "DELETE":
            raise ApiError(400, "Type DELETE to confirm.")
        ids = store.all_suggestion_ids()
    else:
        raw = data.get("ids") or []
        if not isinstance(raw, list) or not raw or len(raw) > 500:
            raise ApiError(400, "Choose 1–500 suggestions.")
        try:
            ids = [int(i) for i in raw]
        except (TypeError, ValueError):
            raise ApiError(400, "Suggestion numbers must be numbers.")
    n = await hooks["delete_suggestions"](ids, bool(data.get("discord", True)), who(request), who_id(request),
                                          reset_numbers=bool(data.get("all") and data.get("reset_numbers")))
    return web.json_response({"deleted": n})

@routes.post("/api/bugs/{id}/reply")
async def reply_bug(request):
    r = bug_or_404(int_param(request, "id"))
    data = await body_json(request)
    text = str(data.get("text") or "").strip()
    if not 1 <= len(text) <= 1500:
        raise ApiError(400, "The message must be 1–1500 characters.")
    ok = await hooks["send_reply"](r["id"], text, who(request), who_id(request))
    return web.json_response({"ok": ok, "error": None if ok else "I couldn't DM them – their DMs are closed."})
