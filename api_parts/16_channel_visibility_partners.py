# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ------------------------------------------------ who can see bugs and suggestions in Discord
STAFF_CHANNELS = {"mod_channel_id": "Mod channel", "admin_channel_id": "Admin channel", "suggestions_channel_id": "Suggestions channel",
                  "alerts_channel_id": "Staff alerts channel", "devlist_channel_id": "Developers' list channel",
                  "digest_channel_id": "Weekly digest channel", "backup_channel_id": "Backup channel", "log_channel_id": "Bot log channel"}

def staff_role_ids(g) -> set:
    rm = role_matches(g)
    return {r.id for r in rm["admin"] + rm["mod"]} | {x for x in (roles.get("Admin role"), roles.get("Moderator role")) if x}

def access_audit() -> dict:
    """Every channel with bugs or suggestions in it, and who outside the staff roles can still read it."""
    g = get_guild()
    staff = staff_role_ids(g)
    out = []
    checks = [(k, v, "view") for k, v in STAFF_CHANNELS.items()] + [("report_channel_id", "Bug report channel – private tickets", "threads")]
    for key, label, what in checks:
        cid = store.cfg(key)
        ch = g.get_channel(int(cid)) if cid else None
        if ch is None:
            continue
        leaks, admins = [], []
        for r in g.roles:
            if r.id in staff or r.managed:
                continue
            pr = ch.permissions_for(r)
            sees = pr.view_channel if what == "view" else (pr.view_channel and pr.manage_threads)
            if not sees:
                continue
            n = sum(1 for m in r.members if not m.bot and not staff.intersection(x.id for x in m.roles)) if not r.is_default() else None
            (admins if r.permissions.administrator else leaks).append({"id": str(r.id), "name": r.name, "everyone": r.is_default(), "people": n})
        people = [{"id": str(t.id), "name": t.display_name} for t, ow in ch.overwrites.items()
                  if isinstance(t, discord.Member) and not t.bot and ow.view_channel and not staff.intersection(x.id for x in t.roles)]
        out.append({"key": key, "label": label, "channel": ch.name, "kind": what, "roles": leaks, "admins": admins, "people": people,
                    "ok": not leaks and not people})
    return {"channels": out, "staff_roles": [r.name for r in g.roles if r.id in staff],
            "can_fix": bool(g.me.guild_permissions.manage_roles and g.me.guild_permissions.manage_channels),
            "partner_note": "Promoter servers only ever get announcements and gift codes."}

@routes.get("/api/staff-audit")
async def access_audit_get(request):
    return web.json_response(access_audit())

@routes.post("/api/staff-audit/fix")
async def access_audit_fix(request):
    """Close the channels to everyone except the staff roles (and the bot). Roles with “Administrator” can't be kept out by Discord."""
    g = get_guild()
    staff = staff_role_ids(g)
    done, failed = [], []
    for c in access_audit()["channels"]:
        if c["ok"]:
            continue
        ch = g.get_channel(int(store.cfg(c["key"])))
        if ch is None:                                  # deleted since the check
            failed.append(f"{c['label']}: the channel no longer exists – pick it again under Channels")
            continue
        try:
            if c["kind"] == "view":
                await ch.set_permissions(g.default_role, view_channel=False, reason="Bug data is for staff only")
                for rid in staff:
                    r = g.get_role(rid)
                    if r is not None:
                        await ch.set_permissions(r, view_channel=True, send_messages=True, read_message_history=True, reason="Staff channel")
                await ch.set_permissions(g.me, view_channel=True, send_messages=True, embed_links=True, attach_files=True,
                                         read_message_history=True, manage_messages=True, reason="The bot posts here")
                for x in c["roles"]:
                    r = g.get_role(int(x["id"]))
                    if r is not None and not r.is_default():
                        await ch.set_permissions(r, view_channel=False, reason="Bug data is for staff only")
                for x in c["people"]:
                    mm = g.get_member(int(x["id"]))
                    if mm is not None:
                        await ch.set_permissions(mm, overwrite=None, reason="Bug data is for staff only")
            else:                                           # bug tickets: only staff may open other people's private threads
                for x in c["roles"]:
                    r = g.get_role(int(x["id"]))
                    if r is not None:
                        ow = ch.overwrites_for(r)
                        ow.manage_threads = False
                        await ch.set_permissions(r, overwrite=ow, reason="Bug tickets are for staff only")
            done.append(c["label"])
        except discord.HTTPException as exc:
            failed.append(f"{c['label']}: {getattr(exc, 'text', '') or exc}")
    store.log_event("settings", f"{who(request)} closed the staff channels to everyone but staff ({', '.join(done) or 'nothing to change'})",
                    who_id(request), who(request))
    return web.json_response(dict(access_audit(), done=done, failed=failed))

# ------------------------------------------------ promoter servers (admins)
PARTNER_PERMS = 379904

def partner_link(token: str) -> str:
    from urllib.parse import urlencode
    return "https://discord.com/oauth2/authorize?" + urlencode({
        "client_id": client_id(), "scope": "bot identify", "permissions": str(PARTNER_PERMS), "response_type": "code",
        "redirect_uri": oauth_conf()["redirect"], "state": "p." + token, "disable_guild_select": "false"})

def partners_payload():
    items = [hooks["partner_info"](p) for p in store.partners() if not p["left_ts"]]
    live = [x for x in items if x["status"] not in ("left", "paused")]
    return {"ready": bool(oauth_conf()["secret"] and oauth_conf()["redirect"]),
            "summary": {"servers": len(live), "members": sum(x["members"] or 0 for x in live),
                        "posts_30d": sum(x.get("posts_30d", 0) for x in items),
                        "attention": sum(1 for x in items if x.get("issues") or x["status"] in ("problem", "setup"))},
            "items": items,
            "left": [{"id": str(p["guild_id"]), "name": p["name"] or "?", "promoter": p["promoter"] or "", "left_ts": p["left_ts"]}
                     for p in store.partners() if p["left_ts"]][:20],
            "invites": [{"id": i["id"], "promoter": i["promoter"], "created_ts": i["created_ts"], "created_by": i["created_by"] or "",
                         "expires_ts": i["expires_ts"]} for i in store.partner_invites_open()]}

def partner_or_404(request):
    gid = request.match_info["id"]
    if not gid.isdigit() or store.get_partner(int(gid)) is None:
        raise ApiError(404, "Unknown promoter server.")
    return int(gid)

@routes.get("/api/partners")
async def partners_list(request):
    return web.json_response(partners_payload())

ANNOUNCE_MAX = 100 * 2**20             # Discord's largest upload (a server at boost level 3); the bot checks the server's own


async def announce_form(request):
    """The announcement sent as a form with a video or picture: the fields + (file name, bytes), read in pieces."""
    d, media = {}, None
    reader = await request.multipart()
    async for part in reader:
        if part.name == "file" and part.filename:
            buf = bytearray()
            while chunk := await part.read_chunk(1 << 16):
                buf.extend(chunk)
                if len(buf) > ANNOUNCE_MAX:
                    raise ApiError(413, "The file is over 100 MB – Discord can't take it. Make it shorter or smaller.")
            if buf:
                media = (store.safe_name(part.filename), bytes(buf))
        elif part.name:
            d[part.name] = (await part.text())[:4000]
    d["partners"] = str(d.get("partners", "")).lower() in ("1", "true", "on", "yes")
    return d, media


@routes.post("/api/announce")
async def announce(request):
    media = None
    if request.content_type.startswith("multipart/"):
        d, media = await announce_form(request)
    else:
        d = await body_json(request)
    num = lambda v: int(v) if str(v or "").isdigit() else None  # noqa: E731
    try:
        r = await hooks["post_announcement"](clean(d.get("title"), 200), str(d.get("text") or ""), num(d.get("channel_id")),
                                             (str(d.get("role_id")) if str(d.get("role_id") or "") in ("everyone", "here") else num(d.get("role_id"))), bool(d.get("partners", True)), who(request), who_id(request),
                                             clean(d.get("image"), 500) or None, **({"media": media} if media else {}))
    except ValueError as exc:
        raise ApiError(400, str(exc))
    except discord.HTTPException as exc:
        raise ApiError(502, f"Discord refused: {getattr(exc, 'text', '') or exc}")
    return web.json_response(r)

@routes.post("/api/partners/invite")
async def partners_invite(request):
    c = oauth_conf()
    if not (c["secret"] and c["redirect"]):
        raise ApiError(400, "Set up “Log in with Discord” first (Settings → Bot profile) – the link uses the same redirect address.")
    promoter = clean((await body_json(request)).get("promoter"), 60)
    if len(promoter) < 2:
        raise ApiError(400, "Write the promoter's name.")
    token = store.partner_invite_new(promoter, who(request))
    store.log_event("admin", f"{who(request)} made a bot link for promoter {promoter}", who_id(request), who(request))
    return web.json_response(dict(partners_payload(), url=partner_link(token), days=store.PARTNER_INVITE_DAYS))

@routes.delete("/api/partners/invites/{iid}")
async def partners_invite_del(request):
    store.partner_invite_revoke(int_param(request, "iid"))
    return web.json_response(partners_payload())

@routes.put("/api/partners/{id}")
async def partner_put(request):
    gid = partner_or_404(request)
    d = await body_json(request)
    num = lambda v: None if v is None else int(v or 0)  # noqa: E731
    try:
        await hooks["partner_set"](gid, num(d.get("ann")), num(d.get("gift")), d.get("paused"), who(request), bug=num(d.get("bug")), ping=d.get("ping"), ann_ping=d.get("ann_ping"))
    except (TypeError, ValueError) as exc:
        raise ApiError(400, str(exc) or "Bad channel.")
    return web.json_response(partners_payload())

@routes.post("/api/partners/{id}/test")
async def partner_post_test(request):
    done = await hooks["partner_test"](partner_or_404(request))
    return web.json_response({"ok": True, "where": done})

@routes.post("/api/partners/{id}/dm")
async def partner_dm(request):
    if not await hooks["send_partner_setup"](partner_or_404(request)):
        raise ApiError(400, "The DM didn't arrive – the promoter has direct messages from server members turned off. Pick the channels here instead.")
    return web.json_response({"ok": True})

@routes.delete("/api/partners/{id}")
async def partner_del(request):
    await hooks["partner_remove"](partner_or_404(request), who(request))
    return web.json_response(partners_payload())
