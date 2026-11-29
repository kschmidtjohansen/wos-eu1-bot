# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ---------------------------------------------------------- community tools
@routes.get("/api/roles")
async def roles_list(request):
    g = get_guild()
    top = g.me.top_role.position if g and g.me else 0
    return web.json_response({"roles": [{"id": str(r.id), "name": r.name, "color": f"#{r.color.value:06x}" if r.color.value else None,
                                         "assignable": (not r.managed) and r.position < top}
                                        for r in sorted(g.roles, key=lambda r: -r.position) if not r.is_default()]})

def menu_dict(m):
    return {"id": m["id"], "channel_id": str(m["channel_id"]) if m["channel_id"] else None, "message_id": str(m["message_id"]) if m["message_id"] else None,
            "title": m["title"], "description": m["description"] or "", "style": m["style"], "mode": m["mode"],
            "roles": json.loads(m["roles"] or "[]"), "url": f"https://discord.com/channels/{guild_id}/{m['channel_id']}/{m['message_id']}" if m["message_id"] else None}

@routes.get("/api/rolemenus")
async def rolemenus(request):
    return web.json_response({"items": [menu_dict(m) for m in store.role_menus()]})

@routes.post("/api/rolemenus")
async def rolemenu_save(request):
    d = await body_json(request)
    title = str(d.get("title") or "").strip()
    if not 2 <= len(title) <= 200:
        raise ApiError(400, "Give the menu a title (2–200 characters).")
    if not str(d.get("channel_id") or "").isdigit():
        raise ApiError(400, "Choose the channel to post it in.")
    roles = []
    for r in (d.get("roles") or [])[:25]:
        rid = str(r.get("role_id") or "")
        if not rid.isdigit():
            continue
        roles.append({"role_id": rid, "label": str(r.get("label") or "").strip()[:80] or "Role",
                      "emoji": str(r.get("emoji") or "").strip()[:60], "desc": str(r.get("desc") or "").strip()[:100]})
    if not roles:
        raise ApiError(400, "Add at least one role.")
    mid = int(d["id"]) if str(d.get("id") or "").isdigit() else None
    old = store.get_role_menu(mid) if mid else None
    f = {"channel_id": int(d["channel_id"]), "title": title, "description": str(d.get("description") or "").strip()[:2000],
         "style": "select" if d.get("style") == "select" else "buttons", "mode": "single" if d.get("mode") == "single" else "multi",
         "roles": json.dumps(roles)}
    if old and old["channel_id"] != f["channel_id"]:
        await hooks["remove_role_menu"](mid)          # moved to another channel: post it again there
        mid = None
    mid = store.save_role_menu(mid, **f)
    try:
        await hooks["publish_role_menu"](mid)
    except ValueError as exc:
        raise ApiError(400, str(exc))
    except discord.HTTPException as exc:
        raise ApiError(502, f"Discord refused: {exc.text or exc}")
    store.log_event("panel", f"Role menu “{title}” published", who_id(request), who(request))
    return web.json_response(menu_dict(store.get_role_menu(mid)))

@routes.delete("/api/rolemenus/{id}")
async def rolemenu_delete(request):
    await hooks["remove_role_menu"](int_param(request, "id"))
    return web.json_response({"ok": True})

def case_dict(r):
    return {"id": r["id"], "user_id": str(r["user_id"]), "user": person(r["user_id"], r["user_name"]) or r["user_name"], "kind": r["kind"],
            "reason": r["reason"] or "", "moderator": r["moderator_name"] or "", "ts": r["ts"], "minutes": r["minutes"],
            "active": bool(r["active"]), "auto": bool(r["auto"])}

@routes.get("/api/cases")
async def cases(request):
    q = (request.query.get("q") or "").strip()[:60]
    rows = store.recent_cases(80, q)
    users = {}
    for r in rows:
        users.setdefault(r["user_id"], store.active_warnings(r["user_id"]))
    return web.json_response({"items": [dict(case_dict(r), warnings=users[r["user_id"]]) for r in rows],
                              "rules": {k: store.cfg(k) for k in ("warn_timeout_at", "warn_timeout_minutes", "warn_ban_at", "warn_expire_days")}})

@routes.post("/api/cases/{id}/pardon")
async def case_pardon(request):
    r = store.pardon_case(int_param(request, "id"))
    if r is None:
        raise ApiError(400, "That isn't an active warning.")
    store.add_case(r["user_id"], r["user_name"], "pardon", f"Warning #{r['id']} removed", who_id(request), who(request))
    store.log_event("mod", f"Warning #{r['id']} for {r['user_name']} removed from the dashboard", who_id(request), who(request))
    return web.json_response({"ok": True})

@routes.post("/api/cases/warn")
async def case_warn(request):
    d = await body_json(request)
    g = get_guild()
    m = g.get_member(int(d["user_id"])) if str(d.get("user_id") or "").isdigit() else None
    reason = str(d.get("reason") or "").strip()
    if m is None:
        raise ApiError(400, "That member isn't on the server.")
    if len(reason) < 3:
        raise ApiError(400, "Write why (the member sees it).")
    return web.json_response(await hooks["warn_member"](m, reason[:400], who_id(request), who(request)))

def give_dict(r):
    return {"id": r["id"], "prize": r["prize"], "winners": r["winners"], "ends_at": r["ends_at"], "ended": bool(r["ended"]),
            "channel_id": str(r["channel_id"]), "role_id": str(r["role_id"]) if r["role_id"] else None, "host": r["host_name"] or "",
            "entries": r["entries"], "winner_names": [person(i) or f"User …{str(i)[-4:]}" for i in json.loads(r["winner_ids"] or "[]")],
            "url": f"https://discord.com/channels/{guild_id}/{r['channel_id']}/{r['message_id']}" if r["message_id"] else None}

@routes.get("/api/giveaways")
async def giveaways(request):
    return web.json_response({"items": [give_dict(r) for r in store.giveaways()]})

@routes.post("/api/giveaways")
async def giveaway_new(request):
    d = await body_json(request)
    try:
        gid = await hooks["start_giveaway"](int(d.get("channel_id") or 0), str(d.get("prize") or ""), int(d.get("minutes") or 0),
                                            int(d.get("winners") or 1), int(d["role_id"]) if str(d.get("role_id") or "").isdigit() else None,
                                            who_id(request), who(request))
    except ValueError as exc:
        raise ApiError(400, str(exc))
    except discord.HTTPException as exc:
        raise ApiError(502, f"Discord refused: {exc.text or exc}")
    return web.json_response(give_dict(store.get_giveaway(gid)))

@routes.post("/api/giveaways/{id}/{action}")
async def giveaway_action(request):
    gid, action = int_param(request, "id"), request.match_info["action"]
    if action not in ("end", "reroll"):
        raise ApiError(404, "Unknown action.")
    try:
        await hooks["end_giveaway"](gid, reroll=action == "reroll")
    except ValueError as exc:
        raise ApiError(400, str(exc))
    except discord.HTTPException as exc:
        raise ApiError(502, f"Discord refused: {exc.text or exc}")
    return web.json_response(give_dict(store.get_giveaway(gid)))

def timer_dict(t):
    return {"id": t["id"], "name": t["name"], "channel_id": str(t["channel_id"]), "content": t["content"], "kind": t["kind"], "at": t["at"] or "",
            "days": (t["days"] or "").split(",") if t["days"] else [], "every_minutes": t["every_minutes"], "role_id": str(t["role_id"]) if t["role_id"] else None,
            "delete_previous": bool(t["delete_previous"]), "enabled": bool(t["enabled"]), "next_run": t["next_run"], "last_run": t["last_run"]}

@routes.get("/api/timers")
async def timers(request):
    return web.json_response({"items": [timer_dict(t) for t in store.timers()], "timezone": store.cfg("timezone")})

@routes.post("/api/timers")
async def timer_save(request):
    d = await body_json(request)
    name, content = str(d.get("name") or "").strip()[:60], str(d.get("content") or "").strip()
    if not name or not 2 <= len(content) <= 1900:
        raise ApiError(400, "Give it a name and a message (up to 1,900 characters).")
    if not str(d.get("channel_id") or "").isdigit():
        raise ApiError(400, "Choose the channel.")
    kind = d.get("kind") if d.get("kind") in ("once", "daily", "interval") else "daily"
    f = {"name": name, "content": content, "channel_id": int(d["channel_id"]), "kind": kind,
         "role_id": int(d["role_id"]) if str(d.get("role_id") or "").isdigit() else None,
         "delete_previous": 1 if d.get("delete_previous") else 0, "enabled": 0 if d.get("enabled") is False else 1}
    if kind == "once":
        at = str(d.get("at") or "")[:16]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T([01]\d|2[0-3]):[0-5]\d", at):
            raise ApiError(400, "Pick the date and time to post it.")
        if store.timer_next_run({"kind": "once", "at": at}, int(time.time()) + 30) is None:
            raise ApiError(400, "That time has already passed – pick a time in the future.")
        f.update(at=at, days=None, every_minutes=None, delete_previous=0)
    elif kind == "daily":
        at = str(d.get("at") or "")
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
            raise ApiError(400, "Write the time like 18:30.")
        days = [x for x in (d.get("days") or []) if x in store.WEEKDAYS]
        f.update(at=at, days=",".join(days or store.WEEKDAYS), every_minutes=None)
    else:
        every = int(d.get("every_minutes") or 0)
        if not 15 <= every <= 10080:
            raise ApiError(400, "Repeat every 15 minutes to 7 days.")
        f.update(every_minutes=every, at=None, days=None)
    tid = store.save_timer(int(d["id"]) if str(d.get("id") or "").isdigit() else None, **f)
    store.log_event("settings", f"Timed message “{name}” saved", who_id(request), who(request))
    return web.json_response(timer_dict(store.get_timer(tid)))

@routes.delete("/api/timers/{id}")
async def timer_delete(request):
    store.db.execute("DELETE FROM timers WHERE id=?", (int_param(request, "id"),)); store.db.commit()
    return web.json_response({"ok": True})

@routes.post("/api/timers/{id}/send")
async def timer_send(request):
    t = store.get_timer(int_param(request, "id"))
    if t is None:
        raise ApiError(404, "Not found.")
    nxt = t["next_run"]
    ok = await hooks["send_timer"](t)
    store.db.execute("UPDATE timers SET next_run=? WHERE id=?", (nxt, t["id"])); store.db.commit()   # a test doesn't move the schedule
    if not ok:
        raise ApiError(502, "Discord didn't accept the message – check the channel and the bot's permissions.")
    return web.json_response({"ok": True})

@routes.get("/api/emojis")
async def emojis(request):
    return web.json_response(hooks["emoji_status"]())

@routes.get("/api/emojis/{id}.{ext:gif|png}")
async def emoji_gif(request):
    eid = request.match_info["id"]
    if not re.fullmatch(r"[a-z0-9_]{2,40}", eid):
        raise ApiError(404, "Not found.")
    base = Path(__file__).with_name("assets") / "emojis"
    path = next((p for p in (base / f"{eid}.gif", base / f"{eid}.png") if p.is_file()), None)   # animated or still
    if path is None:
        raise ApiError(404, "Not found.")
    return web.FileResponse(path, headers={"Cache-Control": "private, max-age=86400"})

@routes.get("/api/roleicons")
async def role_icons(request):
    return web.json_response(hooks["role_icon_status"]())

@routes.get("/api/roleicons/{id}.png")
async def role_icon_png(request):
    iid = request.match_info["id"]
    path = Path(__file__).with_name("assets") / "roleicons" / f"{iid}.png"
    if not re.fullmatch(r"[a-z0-9_]{2,40}", iid) or not path.is_file():
        raise ApiError(404, "Not found.")
    return web.FileResponse(path, headers={"Cache-Control": "private, max-age=86400"})

@routes.post("/api/roleicons")
async def role_icon_set(request):
    d = await body_json(request)
    try:
        name = await hooks["set_role_icon"](str(d.get("icon") or ""), int(d.get("role_id") or 0), who_id(request), who(request))
    except ValueError as exc:
        raise ApiError(400, str(exc))
    return web.json_response(dict(hooks["role_icon_status"](), set=name))

@routes.post("/api/emojis/install")
async def emojis_install(request):
    try:
        return web.json_response(await hooks["install_emojis"](None, who_id(request), who(request)))
    except ValueError as exc:
        raise ApiError(400, str(exc))

@routes.get("/api/stickers")
async def stickers(request):
    return web.json_response(hooks["sticker_status"]())

@routes.get("/api/stickers/{id}.png")
async def sticker_png(request):
    sid = request.match_info["id"]
    if not re.fullmatch(r"[a-z0-9-]{2,40}", sid):
        raise ApiError(404, "Not found.")
    path = Path(__file__).with_name("assets") / "stickers" / f"{sid}.png"
    if not path.is_file():
        raise ApiError(404, "Not found.")
    return web.FileResponse(path, headers={"Cache-Control": "private, max-age=86400"})

@routes.post("/api/stickers/install")
async def stickers_install(request):
    data = await body_json(request)
    ids = data.get("ids") if isinstance(data.get("ids"), list) else None
    try:
        return web.json_response(await hooks["install_stickers"](ids, who_id(request), who(request)))
    except ValueError as exc:
        raise ApiError(400, str(exc))

@routes.post("/api/info")
async def post_info(request):
    data = await body_json(request)
    if "rules" in data:
        store.set_cfg("info_rules", data["rules"])
    cid = str(data.get("channel_id") or "")
    if not cid.isdigit():
        raise ApiError(400, "Choose the info channel.")
    try:
        ids = await hooks["publish_info"](int(cid), who_id(request), who(request))
    except discord.HTTPException as exc:
        raise ApiError(502, f"Discord refused: {exc.text or exc}")
    return web.json_response({"ok": True, "messages": len(ids)})
