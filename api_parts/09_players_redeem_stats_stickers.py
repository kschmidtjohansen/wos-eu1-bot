# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ---------------------------------------------------------- linked players
@routes.get("/api/links")
async def get_links(request):
    rows = store.all_links((request.query.get("q") or "")[:50])
    return web.json_response({"total": store.link_count(), "items": [
        {"discord_id": str(r["discord_id"]), "name": person(r["discord_id"]) or None, "uid": r["player_uid"],
         "chief": r["chief_name"] or "", "ts": r["ts"], "bugs": r["bugs"], "redeemed": r["redeemed"]} for r in rows]})

@routes.delete("/api/links/{id}")
async def delete_link(request):
    did = int_param(request, "id")
    lk = store.get_link(did)
    if lk is None or not store.delete_link(did):
        raise ApiError(404, "That link doesn't exist.")
    store.log_event("link", f"Link to UID {lk['player_uid']} removed from the dashboard", who_id(request), who(request))
    return web.json_response({"ok": True})

# ---------------------------------------------------------- automatic gift-code redeem
REDEEM_KEYS = ("redeem_enabled", "redeem_url", "redeem_method", "redeem_body", "redeem_ok_text",
               "redeem_already_text", "redeem_expired_text", "redeem_delay", "redeem_dm")

def redeem_payload():
    summary = store.redemption_summary()
    codes = [{"code": r["code"], **summary.get(r["code"], {"ok": 0, "already": 0, "failed": 0})}
             for r in store.active_gift_codes()]
    return {"settings": {k: store.cfg(k) for k in REDEEM_KEYS}, "header_set": bool(store.get_raw("redeem_header")),
            "linked": store.link_count(), "codes": codes,
            "failures": [{"code": f["code"], "uid": f["uid"], "chief": f["chief_name"] or "", "message": f["message"] or "",
                          "ts": f["ts"]} for f in store.redemption_failures()]}

@routes.get("/api/redeem")
async def get_redeem(request):
    return web.json_response(redeem_payload())

@routes.put("/api/redeem")
async def put_redeem(request):
    data = await body_json(request)
    url = str(data.get("redeem_url", store.cfg("redeem_url")) or "").strip()
    if url and not re.match(r"https?://", url, re.I):
        raise ApiError(400, "The redeem address must start with https:// (or http://).")
    if data.get("redeem_enabled") and not url:
        raise ApiError(400, "Type the redeem address before turning automatic redeem on.")
    for k in REDEEM_KEYS:
        if k in data:
            store.set_cfg(k, data[k])
    if "header" in data:
        h = str(data["header"] or "").strip()
        if len(h) > 1000:
            raise ApiError(400, "The secret header is too long.")
        store.put_raw("redeem_header", h)
    store.log_event("settings", "Dashboard: automatic gift-code redeem settings saved"
                    + (" (on)" if store.cfg("redeem_enabled") else " (off)"), who_id(request), who(request))
    if hooks.get("start_redeem"):
        hooks["start_redeem"]()
    return web.json_response(redeem_payload())

@routes.post("/api/redeem/test")
async def test_redeem(request):
    data = await body_json(request)
    uid, code = str(data.get("uid") or "").strip(), str(data.get("code") or "").strip()
    if not uid or not code:
        raise ApiError(400, "Type a player UID and a code to test with.")
    if not (store.cfg("redeem_url") or "").strip():
        raise ApiError(400, "Save the redeem address first.")
    status, message = await hooks["redeem_one"](code, uid)
    return web.json_response({"status": status, "message": message})

@routes.post("/api/redeem/retry")
async def retry_redeem(request):
    n = store.db.execute("DELETE FROM redemptions WHERE status='failed'").rowcount
    store.db.commit()
    if hooks.get("start_redeem"):
        hooks["start_redeem"]()
    return web.json_response({"retrying": n})

# ---------------------------------------------------------- moderator stats
@routes.get("/api/modstats")
async def modstats(request):
    try:
        days = int(request.query.get("days", 30))
    except ValueError:
        raise ApiError(400, "days must be a number.")
    s = await asyncio.to_thread(store.mod_stats, max(0, min(days, 3650)), int(store.cfg("reminder_mod_hours") or 24))   # helper thread; the team’s answer target
    for p in s["staff"]:
        p["name"] = (person(int(p["id"]), p["name"]) if p["id"] and p["id"].isdigit() else None) or p["name"]
    return web.json_response(s)

# ---------------------------------------------------------- sticker pack
@routes.get("/api/invites")
async def invites(request):
    now = int(time.time())
    name = lambda uid, stored=None: (person(uid, stored) if uid else None) or (stored or (f"User …{str(uid)[-4:]}" if uid else None))
    top = [{**r, "inviter_id": str(r["inviter_id"]), "name": name(r["inviter_id"])} for r in store.invite_top(25)]
    recent = [{"member_id": str(r["member_id"]), "member": name(r["member_id"], r["member_name"]),
               "inviter_id": str(r["inviter_id"]) if r["inviter_id"] else None, "inviter": name(r["inviter_id"]) if r["inviter_id"] else None,
               "code": r["code"], "ts": r["ts"], "left": r["left_ts"], "fake": bool(r["fake"])} for r in store.recent_joins(60)]
    one = lambda sql, *a: store.db.execute(sql, a).fetchone()[0] or 0
    return web.json_response({
        "enabled": bool(store.cfg("invites_enabled")), "can_read": bool(hooks.get("invite_perm", lambda: True)()),
        "joins30": one("SELECT COUNT(*) FROM invite_joins WHERE ts>=?", now - 30 * 86400),
        "known30": one("SELECT COUNT(*) FROM invite_joins WHERE ts>=? AND inviter_id IS NOT NULL", now - 30 * 86400),
        "inviters": one("SELECT COUNT(DISTINCT inviter_id) FROM invite_joins WHERE inviter_id IS NOT NULL"),
        "top": top, "recent": recent, "carried": store.invite_base_info()})
