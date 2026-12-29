# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ------------------------------------------------------------ AI duplicate check (admins)
@routes.get("/api/bugs/languages")
async def bug_languages(request):
    """Which languages bug reports are written in, and how many are ready to be compared in English."""
    return web.json_response(await asyncio.to_thread(store.language_stats, store.language_rows()))   # off the main thread

@routes.get("/api/bugs/{id}/similar")
async def similar(request):
    """Reports that look like this one – for one-tap 'Duplicate of #…' on the staff page."""
    r = bug_or_404(int_param(request, "id"))
    return web.json_response({"items": [{**bug_dict(c), "score": pct, "snippet": store.clean_report(c["text"])[:220]}
                                        for c, pct in store.similar_reports(r)]})

@routes.get("/api/mybugs")
async def my_bugs(request):
    """The logged-in staff member's own work: bugs they handled and where those bugs are now."""
    uid = request.get("actor_id")
    if uid is None:
        return web.json_response({"total": 0, "week": 0, "status_now": {}, "actions": {}, "recent": []})
    d = store.my_bugs(uid)
    d["recent"] = [{**bug_dict(r), "my_action": r["my_action"], "my_ts": r["my_ts"]} for r in d["recent"]]
    return web.json_response(d)

@routes.get("/api/bugs/{id}")
async def get_bug(request):
    return web.json_response(bug_dict(bug_or_404(int_param(request, "id")), full=True))

@routes.put("/api/bugs/{id}")
async def put_bug(request):
    r = bug_or_404(int_param(request, "id"))
    data = await body_json(request)
    if "summary" in data:
        s = str(data["summary"] or "").strip()
        if len(s) > 100:
            raise ApiError(400, "The summary can be at most 100 characters.")
        store.set_bug(r["id"], summary=s or None)
        r = store.get_bug(r["id"])
    if "area" in data:
        area = str(data["area"] or "").strip()
        if area and area not in store.area_list():
            raise ApiError(400, "Pick one of the areas from the Features tab.")
        store.set_bug(r["id"], area=area or None)
    if "public" in data:
        if data["public"] and not r["public"] and not store.can_be_known(r):
            raise ApiError(400, store.NOT_KNOWN_YET)
        store.set_bug(r["id"], public=1 if data["public"] else 0, known_off=0 if data["public"] else 1)
    if "staff_note" in data:                 # the note for the developers (sheet: Detailed description)
        note = str(data["staff_note"] or "").strip()
        if len(note) > 600:
            raise ApiError(400, "The note can be at most 600 characters.")
        if note != (r["staff_note"] or ""):
            if "set_dev_note" in hooks:
                hooks["set_dev_note"](r["id"], note or None, who(request), who_id(request))
            else:
                store.set_bug(r["id"], staff_note=note or None)
    if "fixed_version" in data:
        store.set_bug(r["id"], fixed_version=str(data["fixed_version"] or "").strip()[:30] or None)
    if "game_version" in data:
        store.set_bug(r["id"], game_version=str(data["game_version"] or "").strip()[:30] or None)
    r = store.get_bug(r["id"])
    if "severity" in data:
        sev = data["severity"] or None
        try:
            r = await hooks["set_severity"](r, sev, who(request), who_id(request))
        except discord.HTTPException as exc:
            raise ApiError(502, f"Discord refused: {exc.text or exc}")
    if data.get("reopen"):               # "Not a duplicate" on a closed duplicate (also undoes an automatic close)
        if not r["duplicate_of"]:
            raise ApiError(400, "This bug isn't closed as a duplicate.")
        await hooks["reopen_bug"](r, who(request), who_id(request))
        return web.json_response(bug_dict(store.get_bug(r["id"]), full=True))
    if data.get("dup_dismiss"):          # "Not a duplicate" – the bot stops suggesting one for this bug
        store.set_bug(r["id"], dup_suggest=None, dup_score=None, dup_dismissed=1)
        store.log_event("bug", f"Bug #{r['id']}: {who(request)} said it is not a duplicate", who_id(request), who(request))
        if "dup_dismissed" in hooks:
            await hooks["dup_dismissed"](store.get_bug(r["id"]))
        r = store.get_bug(r["id"])
    status, dup = data.get("status"), data.get("duplicate_of")
    if request.get("role") == "mod" and status in ("being_investigated", "fixed", "admin_rejected"):
        raise ApiError(403, "Only admins can mark bugs as investigated, fixed or rejected by admins.")
    if dup not in (None, ""):
        if not str(dup).lstrip("#").isdigit():
            raise ApiError(400, "The original bug must be a number.")
        dup = int(str(dup).lstrip("#"))
    else:
        dup = None
    if status or dup:
        try:
            reason = str(data.get("reason") or "").strip()[:900] or None
            r = await hooks["set_bug_status"](r, status or "rejected", who(request), who_id(request),
                                              duplicate_of=dup, log_kind="admin", reason=reason)
        except discord.HTTPException as exc:
            raise ApiError(502, f"Discord refused: {exc.text or exc}")
    if "public" in data and "refresh_board" in hooks:
        await hooks["refresh_board"]()
    return web.json_response(bug_dict(r, full=True))

@routes.delete("/api/bugs/{id}")
async def delete_bug(request):
    r = bug_or_404(int_param(request, "id"))
    n = await hooks["delete_bugs"]([r["id"]], request.query.get("discord", "1") != "0", who(request), who_id(request))
    return web.json_response({"deleted": n})

@routes.post("/api/bugs/delete")
async def delete_many(request):
    data = await body_json(request)
    if data.get("all"):
        if str(data.get("confirm") or "").strip().upper() != "DELETE":
            raise ApiError(400, "Type DELETE to confirm.")
        ids = store.all_bug_ids()
    else:
        raw = data.get("ids") or []
        if not isinstance(raw, list) or not raw or len(raw) > 500:
            raise ApiError(400, "Choose 1–500 bugs.")
        try:
            ids = [int(i) for i in raw]
        except (TypeError, ValueError):
            raise ApiError(400, "Bug numbers must be numbers.")
    n = await hooks["delete_bugs"](ids, bool(data.get("discord", True)), who(request), who_id(request),
                                   reset_numbers=bool(data.get("all") and data.get("reset_numbers")))
    return web.json_response({"deleted": n})
