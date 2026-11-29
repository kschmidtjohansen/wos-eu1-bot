# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ------------------------------------------------------------- routes
routes = web.RouteTableDef()

@routes.get("/api/overview")
async def overview(request):
    g = get_guild()
    lat = client.latency
    items, _ = store.query_logs(limit=6)
    return web.json_response({
        "bot": {"id": str(client.user.id), "name": client.user.name,
                "avatar_url": str(client.user.display_avatar.replace(size=128).url),
                "latency_ms": int(lat * 1000) if lat == lat and lat != float("inf") else None,
                "uptime_s": int(time.time() - getattr(client, "started_at", time.time()))},
        "guild": {"name": g.name, "members": g.member_count,
                  "icon_url": str(g.icon.url) if g.icon else None},
        "stats": store.stats(),
        "recent": items,
    })

@routes.get("/api/channels")
async def channels(request):
    g = get_guild()
    out = []
    for ch in sorted(g.text_channels, key=lambda c: ((c.category.position if c.category else -1), c.position)):
        out.append({"id": str(ch.id), "name": ch.name, "category": ch.category.name if ch.category else None})
    return web.json_response({"channels": out})

@routes.get("/api/health")
async def health(request):
    return web.json_response(health_payload())

@routes.get("/api/settings")
async def get_settings(request):
    d = settings_payload()
    if request.get("role") in ("mod", "dev"):       # moderators and developers never see addresses, keys or headers
        d["settings"] = {k: v for k, v in d["settings"].items() if not SECRET_SETTING.search(k)}
    return web.json_response(d)

@routes.put("/api/settings")
async def put_settings(request):
    data = await body_json(request)
    g = get_guild()
    clean = {}
    for key, value in data.items():
        v = store.coerce(key, value)           # raises ValueError if invalid
        if store.SCHEMA[key]["type"] == "channel" and v is not None:
            if not isinstance(g.get_channel(v), discord.TextChannel):
                raise ApiError(400, f"{key.replace('_', ' ')}: that text channel does not exist.")
        clean[key] = v
    changes = []
    for key, v in clean.items():
        old = store.cfg(key)
        if old == v:
            continue
        store.set_cfg(key, v)
        name = key.replace("_id", "").replace("_", " ")
        if store.SCHEMA[key]["type"] == "channel":
            changes.append(f"{name} → {channel_name(v)}")
        elif store.SCHEMA[key]["type"] == "bool":
            changes.append(f"{name} {'on' if v else 'off'}")
        else:
            changes.append(f"{name} → {str(v)[:40]}")
    if changes:
        store.log_event("settings", "Dashboard: " + "; ".join(changes), who_id(request), who(request))
    if {"bot_status", "activity_type", "activity_text"} & set(clean):
        await hooks["apply_presence"]()
    if any(k.startswith("honeypot_") for k in clean) and "honeypot_notice_refresh" in hooks:
        try:
            await hooks["honeypot_notice_refresh"]()
        except discord.HTTPException as exc:
            raise ApiError(502, f"Saved, but the warning could not be posted in the honeypot channel: {exc.text or exc}")
    return web.json_response(settings_payload())

@routes.post("/api/panel")
async def publish_panel(request):
    data = await body_json(request)
    title = store.coerce("panel_title", data.get("title"))
    text = store.coerce("panel_text", data.get("text"))
    cid = store.coerce("report_channel_id", data.get("channel_id"))
    if cid is None:
        raise ApiError(400, "Choose the bug report channel first.")
    try:
        msg = await hooks["publish_panel"](title, text, cid, who_id(request), who(request))
    except discord.HTTPException as exc:
        raise ApiError(502, f"Discord refused: {exc.text or exc}")
    return web.json_response({"ok": True, "message_id": str(msg.id), "channel_id": str(cid),
                              "channel_name": channel_name(cid), "jump_url": msg.jump_url})

@routes.get("/api/bot")
async def get_bot(request):
    return web.json_response({"profile": hooks["profile_info"]()})

@routes.put("/api/bot")
async def put_bot(request):
    data = await body_json(request)
    warnings = await hooks["update_profile"](data)
    return web.json_response({"profile": hooks["profile_info"](), "warnings": warnings})

@routes.get("/api/logs")
async def logs(request):
    q = request.query
    try:
        limit = max(1, min(int(q.get("limit", 50)), 200))
        offset = max(0, int(q.get("offset", 0)))
    except ValueError:
        raise ApiError(400, "limit and offset must be numbers.")
    kind = q.get("kind") or None
    if kind and kind not in store.LOG_KINDS:
        raise ApiError(400, "Unknown log type.")
    items, total = store.query_logs(limit, offset, kind, (q.get("q") or "").strip()[:100] or None)
    return web.json_response({"items": items, "total": total})
