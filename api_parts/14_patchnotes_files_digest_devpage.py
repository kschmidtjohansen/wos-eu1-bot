# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ------------------------------------------------------------ patch notes
@routes.get("/api/patchnotes")
async def get_patchnotes(request):
    un = store.unreleased_fixed()
    title = hooks["default_patch_title"]()
    return web.json_response({
        "unreleased": [dict(bug_dict(r), line=store.patch_line(r), line_custom=bool(r["patch_line"]), fixed_ts=r["fixed_ts"]) for r in un],
        "window_hours": store.cfg("patch_window_hours"),
        "history": [{"id": r["id"], "ts": r["ts"], "title": r["title"], "by": r["by_name"],
                     "count": len([x for x in r["bug_ids"].split(",") if x]),
                     "text": store.patchnotes_text(store.patchnote_bugs(r), r["title"])}
                    for r in store.patchnote_history()],
        "default_title": title,
        "text": store.patchnotes_text(un, title) if un else "",
        "auto": {"on": bool(store.cfg("patch_auto")), "hour": store.cfg("patch_hour_utc"), "minute": store.cfg("patch_minute_utc")},
    })

@routes.put("/api/patchnotes/line/{id}")
async def patch_line_set(request):
    """The wording of one fixed bug in the next patch notes (empty = the report's title)."""
    r = bug_or_404(int_param(request, "id"))
    if r["status"] != "fixed" or r["patched_at"]:
        raise ApiError(409, "Only bugs that are fixed and not announced yet can be reworded.")
    line = " ".join(str((await body_json(request)).get("line") or "").split())[:200]
    store.set_bug(r["id"], patch_line=line or None)
    return web.json_response({"ok": True, "line": store.patch_line(store.get_bug(r["id"]))})

@routes.post("/api/patchnotes/publish")
async def publish_patch(request):
    data = await body_json(request)
    try:
        bugs, msg = await hooks["publish_patchnotes"](str(data.get("title") or ""), who(request), who_id(request))
    except discord.HTTPException as exc:
        raise ApiError(502, f"Discord refused: {exc.text or exc}")
    return web.json_response({"ok": True, "count": len(bugs), "jump_url": msg.jump_url})

@routes.post("/api/patchnotes/{id}/repost")
async def repost_patch(request):
    """Post earlier patch notes again – for when the message in Discord was deleted."""
    try:
        bugs, msg = await hooks["repost_patchnotes"](int_param(request, "id"), who(request), who_id(request))
    except discord.HTTPException as exc:
        raise ApiError(502, f"Discord refused: {exc.text or exc}")
    return web.json_response({"ok": True, "count": len(bugs), "jump_url": msg.jump_url})

# ------------------------------------------------- kept screenshots / videos
@routes.get("/api/suggestions/{id}/files/{fid}")
async def sug_file(request):
    row = store.get_file(int_param(request, "fid"))
    if row is None or row["bug_id"] != store.idea_key(int_param(request, "id")):
        raise ApiError(404, "File not found.")
    path = store.file_path(row)
    if not path.is_file():
        raise ApiError(404, "The file has been removed from the bot's computer.")
    return web.FileResponse(path, headers={"X-Content-Type-Options": "nosniff", "Content-Type": MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream"),
                                           "Content-Security-Policy": "sandbox", "Cache-Control": "private, max-age=3600"})

@routes.get("/api/bugs/{id}/files/{fid}")
async def bug_file(request):
    row = store.get_file(int_param(request, "fid"))
    if row is None or row["bug_id"] != int_param(request, "id"):
        raise ApiError(404, "File not found.")
    try:
        path = store.file_path(row)
    except ValueError:
        raise ApiError(404, "File not found.")
    if not path.is_file():
        raise ApiError(404, "The file has been removed from the bot's computer.")
    ctype = MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream")
    return web.FileResponse(path, headers={"X-Content-Type-Options": "nosniff", "Content-Type": ctype,
                                           "Content-Security-Policy": "sandbox", "Cache-Control": "private, max-age=3600"})

# ------------------------------------------------ weekly digest
@routes.post("/api/digest")
async def send_digest(request):
    try:
        ch = await hooks["post_digest"](True)
    except discord.HTTPException as exc:
        raise ApiError(502, f"Discord refused: {exc.text or exc}")
    return web.json_response({"ok": True, "channel": ch.name})

@routes.post("/api/devlist")
async def send_dev_list(request):
    try:
        ch = await hooks["post_dev_list"](True)
    except ValueError as exc:
        raise ApiError(400, str(exc))
    except discord.HTTPException as exc:
        raise ApiError(502, f"Discord refused: {exc.text or exc}")
    return web.json_response({"ok": True, "channel": ch.name})

# ------------------------------------------------ developer page (admin side)
@routes.get("/api/devpage")
async def devpage_info(request):
    created = store.get_raw("devpage_created")
    return web.json_response({"active": bool(store.get_raw("devpage_hash")), "created": int(created) if created else None})

@routes.post("/api/devpage/link")
async def devpage_link(request):
    """Makes a new link. The secret part is shown this once and never stored readable; an older link stops working."""
    token = store.dev_link_new()
    store.log_event("settings", f"{who(request)} made a new link to the developers' page (older links stop working)", who_id(request), who(request))
    return web.json_response({"token": token, "active": True, "created": int(store.get_raw("devpage_created"))})

@routes.delete("/api/devpage/link")
async def devpage_off(request):
    store.dev_link_off()
    store.log_event("settings", f"{who(request)} switched off the developers' page", who_id(request), who(request))
    return web.json_response({"active": False, "created": None})
