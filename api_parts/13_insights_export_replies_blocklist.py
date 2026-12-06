# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ------------------------------------------------------------- insights
@routes.get("/api/insights")
async def insights(request):
    d = await asyncio.to_thread(store.insights)          # big totals over all history: a helper thread, the bot keeps answering
    for rep in d["reporters"]:
        if rep["id"].startswith("uid:"):             # website reports have no Discord account
            rep["name"] = (rep["name"] or "Website player") + (f" (UID {rep['id'][4:]})" if rep["id"] != "uid:?" else "")
            rep["web"] = True
            continue
        rep["name"] = person(rep["id"], rep["name"]) or f"User …{rep['id'][-4:]}"
    for st in d["staff"]:
        st["name"] = (person(st["id"], st["name"]) if st["id"] else st["name"]) or st["name"]
    d["members"] = await asyncio.to_thread(store.member_growth, 90)
    return web.json_response(d)

# --------------------------------------------------------------- export
def safe_cell(v):
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s   # no spreadsheet formulas

@routes.get("/api/export/{what}")
async def export(request):
    what = request.match_info["what"]
    out = io.StringIO()
    w = csv.writer(out)
    iso = lambda ts: time.strftime("%Y-%m-%d %H:%M", time.gmtime(ts)) if ts else ""
    if what == "bugs.csv":
        w.writerow(["id", "created (UTC)", "reporter_id", "reporter", "status", "summary", "text",
                    "duplicate_of", "announced_in_patch_notes", "area", "game_version", "severity", "fixed_in",
                    "chief_name", "player_uid", "source"])
        for r in store.db.execute("SELECT * FROM bug_reports ORDER BY id"):
            w.writerow([r["id"], iso(r["created_at"]), r["reporter_id"],
                        safe_cell(person(r["reporter_id"], r["reporter_name"])), r["status"],
                        safe_cell(store.bug_summary(r)), safe_cell(r["text"]), r["duplicate_of"] or "",
                        "yes" if r["patched_at"] else "", r["area"] or "", r["game_version"] or "",
                        r["severity"] or "", r["fixed_version"] or "", safe_cell(r["chief_name"]),
                        r["player_uid"] or "", r["source"] or "discord"])
    elif what == "suggestions.csv":
        w.writerow(["id", "created (UTC)", "author_id", "author", "status", "text"])
        for r in store.db.execute("SELECT * FROM suggestions ORDER BY id"):
            w.writerow([r["id"], iso(r["created_at"]), r["author_id"],
                        safe_cell(person(r["author_id"], r["author_name"])), r["status"], safe_cell(r["text"])])
    else:
        raise ApiError(404, "Unknown export.")
    return web.Response(body=("﻿" + out.getvalue()).encode("utf-8"), content_type="text/csv",
                        charset="utf-8", headers={"Content-Disposition": f'attachment; filename="{what}"'})

# -------------------------------------------------------- canned replies
@routes.get("/api/replies")
async def get_replies(request):
    return web.json_response({"items": [{"id": r["id"], "title": r["title"], "text": r["text"]}
                                        for r in store.list_replies()]})

@routes.post("/api/replies")
async def new_reply(request):
    data = await body_json(request)
    rid = store.add_reply(data.get("title"), data.get("text"))
    return web.json_response({"id": rid})

@routes.put("/api/replies/{id}")
async def edit_reply(request):
    data = await body_json(request)
    try:
        store.update_reply(int_param(request, "id"), data.get("title"), data.get("text"))
    except LookupError as exc:
        raise ApiError(404, str(exc))
    return web.json_response({"ok": True})

@routes.delete("/api/replies/{id}")
async def remove_reply(request):
    store.delete_reply(int_param(request, "id"))
    return web.json_response({"ok": True})

# ------------------------------------------------------------- blocklist
@routes.get("/api/blocklist")
async def get_blocklist(request):
    return web.json_response({"items": [
        {"user_id": str(r["user_id"]), "name": person(r["user_id"]), "reason": r["reason"],
         "until": r["until"], "by": r["by_name"], "created_at": r["created_at"]}
        for r in store.list_blocks()]})

@routes.post("/api/blocklist")
async def add_block(request):
    data = await body_json(request)
    uid = str(data.get("user_id") or "").strip()
    if not uid.isdigit() or not 15 <= len(uid) <= 21:
        raise ApiError(400, "Enter the player's Discord user ID (a long number).")
    days = data.get("days")
    if days not in (None, ""):
        try:
            days = int(days)
        except (TypeError, ValueError):
            raise ApiError(400, "Days must be a number.")
        if not 1 <= days <= 365:
            raise ApiError(400, "Days must be between 1 and 365.")
    else:
        days = None
    member = get_guild().get_member(int(uid))
    if member and (member.bot or any(x.id in roles.values() for x in member.roles)):
        raise ApiError(400, "You can't block staff or bots.")
    reason = str(data.get("reason") or "")[:200]
    store.block_user(int(uid), reason, days, who(request))
    store.log_event("block", f"{person(uid) or 'User ' + uid} blocked from the dashboard"
                    + (f" for {days} day(s)" if days else "") + (f": {reason}" if reason else ""),
                    who_id(request), who(request))
    return web.json_response({"ok": True})

@routes.delete("/api/blocklist/{user_id}")
async def remove_block(request):
    uid = request.match_info["user_id"]
    if not uid.isdigit():
        raise ApiError(400, "Invalid user ID.")
    if store.unblock_user(int(uid)):
        store.log_event("block", f"{person(uid) or 'User ' + uid} unblocked from the dashboard", who_id(request), who(request))
    return web.json_response({"ok": True})
