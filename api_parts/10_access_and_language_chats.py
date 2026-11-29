# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ------------------------------------------------------------ access & language chats (admins)
async def access_call(request, fn, *args):
    try:
        await fn(*args, who_id(request), who(request))
    except ValueError as exc:
        raise ApiError(400, str(exc))
    except discord.Forbidden:
        raise ApiError(400, "Discord refused: give the bot Manage Roles and Manage Channels, and move its role above the roles it hands out.")
    except discord.HTTPException as exc:
        raise ApiError(502, f"Discord said no: {exc.text or exc.status}")
    return web.json_response(hooks["access_status"]())

@routes.get("/api/access")
async def access_get(request):
    return web.json_response(hooks["access_status"]())

@routes.post("/api/access/languages")
async def access_langs(request):
    d = await body_json(request)
    rows = [{"channel_id": int(r["channel_id"]), "label": str(r.get("label") or "")[:80], "role": str(r.get("role") or "")[:80],
             "emoji": str(r.get("emoji") or "")[:40]} for r in (d.get("channels") or []) if str(r.get("channel_id", "")).isdigit()]
    if not str(d.get("menu_channel_id") or "").isdigit():
        raise ApiError(400, "Pick the channel for the language menu.")
    if len(rows) > 24:
        raise ApiError(400, "At most 24 language chats (Discord allows 25 buttons, one is “All languages”).")
    return await access_call(request, hooks["setup_languages"], rows, int(d["menu_channel_id"]))

@routes.post("/api/access/roles")
async def access_roles(request):
    d = await body_json(request)
    ids = [int(d[k]) if str(d.get(k) or "").isdigit() else None for k in ("member_role_id", "ios_role_id", "android_role_id")]
    return await access_call(request, hooks["setup_access_roles"], *ids)

@routes.post("/api/access/gate")
async def access_gate(request):
    d = await body_json(request)
    if not str(d.get("channel_id") or "").isdigit():
        raise ApiError(400, "Pick the channel for the device question.")
    return await access_call(request, hooks["post_gate"], int(d["channel_id"]), d.get("text"))

@routes.post("/api/access/backfill")
async def access_backfill(request):
    try:
        hooks["start_backfill"](who_id(request), who(request))
    except ValueError as exc:
        raise ApiError(400, str(exc))
    return web.json_response(hooks["access_status"]())

@routes.post("/api/access/lock")
async def access_lock(request):
    return await access_call(request, hooks["lock_server"])

@routes.post("/api/access/unlock")
async def access_unlock(request):
    return await access_call(request, hooks["unlock_server"])

@routes.delete("/api/invites/base")
async def clear_invite_base(request):
    n = store.clear_invite_base()
    store.log_event("invite", f"Invite counts carried over from Invite Tracker removed ({n} player(s))", who_id(request), who(request))
    return web.json_response({"removed": n})

@routes.get("/api/push")
async def push_info(request):
    return web.json_response({"enabled": bool(store.cfg("push_enabled")), "ready": bool(hooks.get("push_key") and hooks["push_key"]()),
                              **store.push_count()})

@routes.post("/api/push/send")
async def push_now(request):
    data = await body_json(request)
    title, body = str(data.get("title") or "").strip(), str(data.get("body") or "").strip()
    topic = data.get("topic") if data.get("topic") in store.PUSH_TOPICS else "news"
    if not 3 <= len(title) <= 80 or len(body) > 200:
        raise ApiError(400, "Write a title (3–80 characters) and at most 200 characters of text.")
    res = await hooks["push_send"](topic, title, body, "index.html")
    store.log_event("admin", f"Phone notification sent from the dashboard: “{title}”", who_id(request), who(request))
    return web.json_response(res)

@routes.post("/api/weekly")
async def weekly_now(request):
    try:
        ch = await hooks["post_weekly"](True)
    except ValueError as exc:
        raise ApiError(400, str(exc))
    except discord.HTTPException as exc:
        raise ApiError(502, f"Discord refused: {exc.text or exc}")
    return web.json_response({"ok": True, "channel": ch.name})
