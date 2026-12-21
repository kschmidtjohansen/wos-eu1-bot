# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ------------------------------------------------ player card, staff notes, deleted messages
def msg_dict(m):
    return {"id": str(m["message_id"]), "channel": m["channel_name"] or "", "author_id": str(m["author_id"]),
            "author": person(m["author_id"], m["author_name"]) or m["author_name"] or "?", "content": m["content"] or "",
            "attachments": len(json.loads(m["attachments"])), "ts": m["ts"], "deleted_ts": m["deleted_ts"], "deleted_by": m["deleted_by"] or "",
            "edits": json.loads(m["edits"]),
            "url": f"https://discord.com/channels/{guild_id}/{m['channel_id']}/{m['message_id']}"}

def player_id(request) -> int:
    raw = request.match_info["id"]
    if not raw.isdigit() or not 15 <= len(raw) <= 20:
        raise ApiError(400, "That isn't a Discord user ID.")
    return int(raw)

async def player_card(uid: int) -> dict:
    g = get_guild()
    m = g.get_member(uid)
    cases_ = store.cases_for(uid, 30)
    bugs_, sugs_ = store.player_bugs(uid), store.player_suggestions(uid)
    link, inv, rep = store.get_link(uid), store.invited_by(uid), store.player_reports(uid)
    name = (m.display_name if m else None) or next((x for x in ([c["user_name"] for c in cases_] + [b["reporter_name"] for b in bugs_]
                                                                + [inv["member_name"] if inv else None]) if x), None)
    banned = None
    if m is None:
        try:
            ban = await g.fetch_ban(discord.Object(id=uid))
            tb = store.temp_ban(uid)
            banned = {"reason": ban.reason or "", "until": tb["until"] if tb else None}
            if not name or name.startswith("User …") or name.isdigit():
                name = getattr(ban.user, "name", None) or name
        except discord.HTTPException:
            banned = None
    until = getattr(m, "timed_out_until", None) if m else None
    block = store.get_block(uid)
    ic = store.invite_counts(uid)
    st = {}
    for b in bugs_:
        st[b["status"]] = st.get(b["status"], 0) + 1
    return {
        "id": str(uid), "name": name or f"User …{str(uid)[-4:]}", "on_server": m is not None,
        "avatar": str(m.display_avatar.replace(size=128).url) if m else "",
        "joined": int(m.joined_at.timestamp()) if m and m.joined_at else None,
        "created": int(m.created_at.timestamp()) if m else None,
        "roles": [r.name for r in sorted(m.roles, key=lambda r: -r.position) if not r.is_default()][:12] if m else [],
        "staff": bool(m and (await staff_role(uid))),
        "timeout_until": int(until.timestamp()) if until and until.timestamp() > time.time() else None,
        "banned": banned, "blocked": {"reason": block["reason"] or "", "until": block["until"]} if block else None,
        "link": {"uid": link["player_uid"], "chief": link["chief_name"] or "", "ts": link["ts"]} if link else None,
        "warnings": store.active_warnings(uid), "cases": [case_dict(c) for c in cases_],
        "bugs": [{"id": b["id"], "summary": store.bug_summary(b), "status": b["status"], "created_at": b["created_at"],
                  "duplicate_of": b["duplicate_of"]} for b in bugs_],
        "bug_counts": st, "record": store.reporter_record(uid),
        "suggestions": [{"id": x["id"], "text": (x["text"] or "")[:160], "status": x["status"], "created_at": x["created_at"]} for x in sugs_],
        "appeals": [{"id": a["id"], "kind": a["kind"], "status": a["status"], "ts": a["ts"], "text": a["text"][:300], "note": a["note"] or ""}
                    for a in store.player_appeals(uid)],
        "reported": [{"id": r["id"], "ts": r["ts"], "content": (r["content"] or "")[:300], "channel": r["channel_name"] or "",
                      "status": r["status"], "action": r["action"] or ""} for r in rep["about"]],
        "reports_made": rep["made"],
        "invites": {"regular": ic.get("regular", 0), "total": ic.get("total", 0), "left": ic.get("left", 0), "fake": ic.get("fake", 0),
                    "bonus": ic.get("bonus", 0)},
        "invited_by": ({"id": str(inv["inviter_id"]) if inv["inviter_id"] else None,
                        "name": (person(inv["inviter_id"]) if inv["inviter_id"] else None) or ("Unknown" if not inv["inviter_id"] else f"User …{str(inv['inviter_id'])[-4:]}"),
                        "ts": inv["ts"], "new_account": bool(inv["fake"])} if inv else None),
        "notes": [{"id": n["id"], "text": n["text"], "author": n["author_name"] or "", "ts": n["ts"]} for n in store.player_notes(uid)],
        "deleted": [msg_dict(x) for x in store.changed_messages("deleted", user_id=uid, limit=10)],
    }

@routes.get("/api/players/find")
async def players_find(request):
    q = (request.query.get("q") or "").strip()[:60]
    if len(q) < 2:
        return web.json_response({"items": []})
    g = get_guild()
    out, seen = [], set()
    if q.isdigit() and 15 <= len(q) <= 20:
        out.append({"id": q, "name": person(int(q)) or f"User …{q[-4:]}", "on_server": g.get_member(int(q)) is not None}); seen.add(int(q))
    ql = q.lower()
    for m in g.members:
        if len(out) >= 12:
            break
        if not m.bot and m.id not in seen and (ql in m.display_name.lower() or ql in m.name.lower()):
            seen.add(m.id); out.append({"id": str(m.id), "name": m.display_name, "on_server": True})
    for uid, name in store.find_players(q):
        if len(out) >= 12:
            break
        if uid not in seen:
            seen.add(uid); out.append({"id": str(uid), "name": person(uid, name) or name or f"User …{str(uid)[-4:]}", "on_server": g.get_member(uid) is not None})
    return web.json_response({"items": out})

@routes.get("/api/players/{id}")
async def player_get(request):
    return web.json_response(await player_card(player_id(request)))

@routes.post("/api/players/{id}/notes")
async def player_note_add(request):
    uid = player_id(request)
    text = str((await body_json(request)).get("text") or "").strip()
    if len(text) < 2:
        raise ApiError(400, "Write the note first.")
    store.add_player_note(uid, text, who_id(request), who(request))
    return web.json_response(await player_card(uid))

@routes.delete("/api/players/{id}/notes/{nid}")
async def player_note_del(request):
    uid = player_id(request)
    store.delete_player_note(int_param(request, "nid"))
    return web.json_response(await player_card(uid))

@routes.post("/api/players/{id}/action")
async def player_action(request):
    """warn | timeout | untimeout | kick | ban (admins; days = temporary) | unban (admins)."""
    uid = player_id(request)
    d = await body_json(request)
    action, reason = str(d.get("action") or ""), str(d.get("reason") or "").strip()[:400]
    g = get_guild()
    m = g.get_member(uid)
    admin = request.get("role") in ("admin", "dev")
    if action in ("ban", "unban") and not admin:
        raise ApiError(403, "Only admins can ban or unban.")
    if m is not None and await staff_role(uid):
        raise ApiError(400, "That's a staff member.")
    if action in ("warn", "timeout", "kick", "ban") and len(reason) < 3:
        raise ApiError(400, "Write why (the member sees it).")
    try:
        if action == "warn":
            if m is None:
                raise ApiError(400, "That member isn't on the server.")
            await hooks["warn_member"](m, reason, who_id(request), who(request))
        elif action == "timeout":
            if m is None:
                raise ApiError(400, "That member isn't on the server.")
            await hooks["timeout_member"](m, max(1, min(40320, int(d.get("minutes") or 60))), reason, who_id(request), who(request))
        elif action == "untimeout":
            if m is None:
                raise ApiError(400, "That member isn't on the server.")
            await m.timeout(None, reason=f"Removed by {who(request)}"[:500])
            store.add_case(uid, m.display_name, "pardon", "Timeout removed", who_id(request), who(request))
            store.log_event("mod", f"Timeout of {m.display_name} removed by {who(request)}", who_id(request), who(request))
        elif action == "kick":
            if m is None:
                raise ApiError(400, "That member isn't on the server.")
            await hooks["kick_member"](m, reason, who_id(request), who(request))
        elif action == "ban":
            days = max(0, min(365, int(d.get("days") or 0)))
            await hooks["ban_user"](m or discord.Object(id=uid), reason, who_id(request), who(request), days)
        elif action == "unban":
            await g.unban(discord.Object(id=uid), reason=f"Unbanned by {who(request)}"[:500])
            store.clear_temp_ban(uid)
            store.add_case(uid, person(uid) or str(uid), "unban", reason or "Unbanned from the dashboard", who_id(request), who(request))
            store.log_event("mod", f"User …{str(uid)[-4:]} unbanned by {who(request)}", who_id(request), who(request))
        else:
            raise ApiError(400, "Unknown action.")
    except (TypeError, ValueError):
        raise ApiError(400, "Minutes and days must be numbers.")
    except discord.HTTPException as exc:
        raise ApiError(502, f"Discord refused: {getattr(exc, 'text', '') or exc}. The bot needs the right permission and a role above theirs.")
    return web.json_response(await player_card(uid))

@routes.get("/api/msglog")
async def msglog(request):
    kind = "edited" if request.query.get("kind") == "edited" else "deleted"
    q = (request.query.get("q") or "").strip()[:60]
    return web.json_response({"kind": kind, "enabled": bool(store.cfg("msglog_enabled")), "days": store.cfg("msglog_days"),
                              "items": [msg_dict(m) for m in store.changed_messages(kind, q)]})

# --------------------------------------------- automatic website pauses
@routes.get("/api/webblocks")
async def web_blocks(request):
    return web.json_response({"items": [{"key": x["key"], "until": x["until"], "reason": x["reason"], "ts": x["ts"]}
                                        for x in store.list_web_blocks()]})

@routes.delete("/api/webblocks")
async def web_unblock(request):
    key = (request.query.get("key") or "")[:60]
    if not store.remove_web_block(key):
        raise ApiError(404, "That pause no longer exists.")
    store.log_event("block", f"Website pause {key[:12]}… lifted from the dashboard", who_id(request), who(request))
    return web.json_response({"ok": True})

# ------------------------------------------------------------ data & backups
@routes.get("/api/data")
async def data_info(request):
    import drive
    size = (Path('bugs.db').stat().st_size if Path('bugs.db').exists() else 0)
    return web.json_response({"db_bytes": size, "storage": store.storage_info(), "backups": store.list_backups(),
                              "drive": drive.status(), "sheet": drive.sheet_status()})

@routes.post("/api/drive/connect")
async def drive_connect(request):
    """Connect Google from the staff page: returns the code to type at google.com/device. The secret is never sent back."""
    import drive
    d = await body_json(request)
    try:
        out = await drive.connect_start(str(d.get("client_id") or ""), str(d.get("client_secret") or ""))
    except drive.DriveError as exc:
        raise ApiError(400, str(exc))
    store.log_event("admin", "Started connecting Google Drive", who_id(request), who(request))
    return web.json_response(out)

@routes.post("/api/drive/connect/poll")
async def drive_connect_poll(request):
    import drive
    try:
        out = await drive.connect_poll()
    except drive.DriveError as exc:
        raise ApiError(400, str(exc))
    if out["state"] == "done":
        store.log_event("admin", "Google Drive connected" + (f" ({out['account']})" if out.get("account") else ""), who_id(request), who(request))
    return web.json_response(out)

@routes.post("/api/drive/disconnect")
async def drive_disconnect(request):
    import drive
    drive.disconnect()
    store.log_event("admin", "Google Drive disconnected", who_id(request), who(request))
    return web.json_response({"ok": True, "drive": drive.status()})

@routes.post("/api/drive/sheet")
async def drive_sheet_now(request):
    import drive
    if not drive.status()["configured"]:
        raise ApiError(400, "Connect Google first (Google Drive, just above).")
    try:
        url = await hooks["sync_dev_sheet"]()
    except drive.DriveError as exc:
        raise ApiError(502, str(exc))
    return web.json_response({"ok": True, "url": url, "sheet": drive.sheet_status()})

@routes.post("/api/drive/upload")
async def drive_upload(request):
    import drive
    if not drive.status()["configured"]:
        raise ApiError(400, "Google Drive is not connected yet – connect it just above.")
    try:
        name = await hooks["drive_backup"]()
    except drive.DriveError as exc:
        raise ApiError(502, str(exc))
    return web.json_response({"ok": True, "name": name, "drive": drive.status()})

@routes.post("/api/backup")
async def make_backup(request):
    dest = await hooks["run_backup"](True)
    return web.json_response({"ok": True, "name": dest.name if dest else None})

@routes.get("/api/backups/{name}")
async def get_backup(request):
    name = request.match_info["name"]
    if not store.BACKUP_RE.match(name) or not (store.BACKUP_DIR / name).is_file():
        raise ApiError(404, "Backup not found.")
    return web.FileResponse(store.BACKUP_DIR / name, headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Content-Type": "application/octet-stream"})
