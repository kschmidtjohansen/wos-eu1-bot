# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ------------------------------------------------------ bug list & details
def person(uid, stored=None):
    g = client.get_guild(guild_id)
    m = g.get_member(int(uid)) if (g and uid) else None
    return m.display_name if m else (stored or None)

def jump(channel_key, msg_id):
    cid = store.cfg(channel_key)
    return f"https://discord.com/channels/{guild_id}/{cid}/{msg_id}" if (cid and msg_id) else None

_unread = {"t": 0.0, "v": {}}

def web_unread_now() -> dict:                    # cached for a second – the bug list asks once per row
    if time.time() - _unread["t"] > 1:
        _unread["v"], _unread["t"] = store.web_unread(), time.time()
    return _unread["v"]

def bug_dict(r, full=False):
    d = {"id": r["id"], "summary": store.bug_summary(r), "status": r["status"],
         "reporter_id": str(r["reporter_id"]), "reporter": person(r["reporter_id"], r["reporter_name"]),
         "created_at": r["created_at"], "duplicate_of": r["duplicate_of"],
         "announced": bool(r["patched_at"]), "has_custom_summary": bool(r["summary"]),
         "area": r["area"] or "", "version": r["game_version"] or "", "severity": r["severity"] or "",
         "source": r["source"] or "discord", "public": bool(r["public"]), "unread": web_unread_now().get(r["id"], 0),
         "fixed_version": r["fixed_version"] or "",
         "duplicates": [d["id"] for d in store.duplicates_of(r["id"])], "votes": store.vote_count(r["id"]),
         "reason": r["reject_reason"] or "", "dup_suggest": r["dup_suggest"], "dup_score": r["dup_score"],
         "auto_closed": bool(r["auto_closed"]),
         "dev": {"state": r["dev_state"] or "", "note": r["dev_note"] or "", "version": r["dev_version"] or "", "ts": r["dev_ts"]}}
    if r["dup_suggest"]:
        o = store.get_bug(r["dup_suggest"])
        d["dup_title"] = store.bug_summary(o) if o else ""
        d["dup_status"] = o["status"] if o else ""
    if full:
        linked = [] if not r["player_uid"] else [
            {"id": str(x["discord_id"]), "name": person(x["discord_id"]) or f"User …{str(x['discord_id'])[-4:]}"}
            for x in store.links_for_uid(r["player_uid"])]
        d.update({"text": r["text"], "extra": r["extra"], "steps": r["steps"] or "", "staff_note": r["staff_note"] or "", "chief_name": r["chief_name"] or "", "ticket_log": r["ticket_log"] or "",
                  "ticket_url": f"https://discord.com/channels/{guild_id}/{r['ticket_thread_id']}" if r["ticket_thread_id"] else "",
                  "web_ticket": bool(r["web_ticket"]), "web_chat": bool(not r["reporter_id"] and r["web_token"]),
                  "can_ticket": bool(store.cfg("investigate_enabled") and (r["reporter_id"] or r["web_token"])),
                  "uid": r["player_uid"] or "", "contact": r["contact"] or "", "linked": linked,
                  "files": [{"id": f["id"], "name": f["filename"], "size": f["size"],
                             "kind": "video" if f["filename"].lower().endswith(MEDIA_VIDEO) else "image"}
                            for f in store.bug_files(r["id"])],
                  "mod_url": jump("mod_channel_id", r["msg_id"]),
                  "admin_url": jump("admin_channel_id", r["admin_msg_id"]),
                  "history": [{"ts": x["ts"], "action": x["action"],
                               "actor": person(x["actor_id"], x["actor_name"]) or x["actor_name"] or "Unknown"}
                              for x in store.bug_actions(r["id"])]})
    return d

def bug_or_404(bug_id):
    r = store.get_bug(bug_id)
    if r is None:
        raise ApiError(404, "Bug not found.")
    return r

def int_param(request, name):
    try:
        return int(request.match_info[name])
    except ValueError:
        raise ApiError(400, "Invalid number.")

@routes.get("/api/bugs")
async def list_bugs(request):
    q = request.query
    status = q.get("status") or None
    if status and status not in store.BUG_STATUSES and status != "closed":
        raise ApiError(400, "Unknown status.")
    try:
        limit = max(1, min(int(q.get("limit", 25)), 100))
        offset = max(0, int(q.get("offset", 0)))
    except ValueError:
        raise ApiError(400, "limit and offset must be numbers.")
    severity = q.get("severity") or None
    if severity and severity not in store.SEVERITIES:
        raise ApiError(400, "Unknown severity.")
    mine = q.get("mine") == "1" and request.get("actor_id") is not None
    dups = q.get("dups") == "1"
    rows, total, counts = store.query_bugs(status, (q.get("q") or "").strip()[:100] or None, limit, offset,
                                           (q.get("area") or "")[:40] or None, (q.get("version") or "")[:30] or None,
                                           severity, request.get("actor_id") if mine else None, dups)
    return web.json_response({"items": [bug_dict(r) for r in rows], "total": total, "counts": counts})
