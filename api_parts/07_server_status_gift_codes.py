# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ---------------------------------------------------------- server status
def meminfo():
    try:
        d = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            d[k] = int(v.split()[0]) * 1024
        return {"total": d["MemTotal"], "available": d.get("MemAvailable", d.get("MemFree", 0)),
                "swap_total": d.get("SwapTotal", 0), "swap_free": d.get("SwapFree", 0)}
    except (OSError, KeyError, ValueError):
        return None

async def service_state(name):
    if not shutil.which("systemctl"):
        return None
    try:
        p = await asyncio.create_subprocess_exec("systemctl", "is-active", name, stdout=asyncio.subprocess.PIPE,
                                                 stderr=asyncio.subprocess.DEVNULL)
        out, _ = await asyncio.wait_for(p.communicate(), 3)
        return out.decode().strip() or "unknown"
    except (OSError, asyncio.TimeoutError):
        return None

async def website_check():
    import aiohttp
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4)) as s:
            async with s.get("http://127.0.0.1/public/config") as r:
                return r.status == 200 and "enabled" in await r.text()
    except Exception:  # noqa: BLE001 - no local web server, or the link is down
        return None

@routes.get("/api/status")
async def server_status(request):
    g = client.get_guild(guild_id)
    now = time.time()
    try:
        up = float(Path("/proc/uptime").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        up = None
    try:
        load = os.getloadavg()
    except OSError:
        load = None
    disk = shutil.disk_usage(store.DATA_DIR if store.DATA_DIR.exists() else ".")
    names = ["wosbot", "nginx", "apache2", "wos-tunnel", "wos-update.timer"]
    states = dict(zip(names, await asyncio.gather(*(service_state(n) for n in names))))
    services = [{"name": n, "label": lbl, "state": states[n]} for n, lbl in
                (("wosbot", "Discord bot"), ("nginx", "Web server (nginx)"), ("apache2", "Web server (Apache)"),
                 ("wos-tunnel", "Website ↔ bot link"), ("wos-update.timer", "Update checker"))
                if states[n] not in (None, "inactive") or n in ("wosbot",)]
    site_ok = await website_check() if any(states.get(n) == "active" for n in ("nginx", "apache2")) else None
    backups = store.list_backups()
    ver = hooks["version_info"]() if "version_info" in hooks else {"version": "", "changes": ""}
    try:
        upd = [x for x in Path("/var/log/wos-update.log").read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()][-6:]
    except OSError:
        upd = []
    since = int(now - 86400)
    jobs = hooks["job_health"]() if "job_health" in hooks else []
    errs = store.db.execute("SELECT ts, text FROM logs WHERE kind='system' AND ts>=? AND (text LIKE 'Could not%' OR text LIKE '%failed%') "
                            "ORDER BY id DESC LIMIT 5", (since,)).fetchall()
    lat = client.latency
    return web.json_response({
        "checked_at": int(now),
        "bot": {"online": g is not None and not client.is_closed(), "latency_ms": None if lat is None or lat != lat else round(lat * 1000),
                "uptime_s": int(now - STARTED), "version": ver["version"], "changes": ver["changes"],
                "members": g.member_count if g else None, "python": platform.python_version()},
        "system": {"uptime_s": int(up) if up else None, "load": [round(x, 2) for x in load] if load else None,
                   "cpus": os.cpu_count(), "memory": meminfo(),
                   "disk": {"total": disk.total, "free": disk.free}},
        "services": services, "website_ok": site_ok, "game": game_public(), "jobs": jobs,
        "data": {"db_bytes": Path("bugs.db").stat().st_size if Path("bugs.db").exists() else 0,
                 "last_backup": backups[0]["ts"] if backups else None, "backups": len(backups)},
        "updates": upd,
        "errors": [{"ts": r["ts"], "text": r["text"]} for r in errs],
    })

# ---------------------------------------------------------- gift codes
def code_dict(r, now=None):
    return {"id": r["id"], "code": r["code"], "reward": r["reward"] or "", "created_at": r["created_at"],
            "expires_at": r["expires_at"], "state": store.gift_code_state(r, now), "by": r["created_by"] or "",
            "url": jump("giftcodes_channel_id", r["msg_id"]) or (jump("giftcodes_channel_id", store.get_raw("gift_list_msg_id"))
                                                                if store.gift_code_state(r, now) != "expired" else None),
            "where": "announcement" if r["msg_id"] and store.gift_code_state(r, now) == "new" else "list"}

def scheduled_dict(r):
    return {"id": r["id"], "code": r["code"], "reward": r["reward"] or "", "hours": r["hours"], "publish_at": r["publish_at"],
            "announce": bool(r["announce"]), "by": r["created_by"] or "", "state": r["state"], "note": r["note"] or ""}

@routes.get("/api/giftcodes")
async def list_codes(request):
    now = int(time.time())
    return web.json_response({"items": [code_dict(r, now) for r in store.gift_codes()],
                              "scheduled": [scheduled_dict(r) for r in store.scheduled_gift_codes()],
                              "durations": [{"hours": h, "label": store.gift_duration_label(h)} for h in store.GIFT_DURATIONS]})

@routes.post("/api/giftcodes")
async def post_code(request):
    data = await body_json(request)
    hours = data.get("hours")
    if hours not in (None, "", 0) and not (isinstance(hours, int) or str(hours).isdigit()):
        raise ApiError(400, "Choose how long the code works.")
    at = data.get("publish_at")
    if at not in (None, "", 0):                       # publish later: saved now, kept secret until then
        if not (isinstance(at, int) or str(at).isdigit()):
            raise ApiError(400, "Pick a date and time.")
        try:
            r = store.schedule_gift_code(str(data.get("code") or ""), str(data.get("reward") or ""),
                                         int(hours) if hours not in (None, "", 0) else None, int(at),
                                         bool(data.get("announce", True)), who(request), who_id(request))
        except ValueError as exc:
            raise ApiError(400, str(exc))
        store.log_event("admin", f"Gift code {r['code']} scheduled", who_id(request), who(request))
        return web.json_response({"scheduled": scheduled_dict(r)})
    try:
        r, warn = await hooks["add_gift_code"](str(data.get("code") or ""), str(data.get("reward") or ""),
                                               int(hours) if hours not in (None, "", 0) else None, who(request), who_id(request),
                                               announce=bool(data.get("announce", True)))
    except ValueError as exc:
        raise ApiError(400, str(exc))
    return web.json_response({"item": code_dict(r), "warning": warn})

def code_or_404(cid):
    r = store.get_gift_code(cid)
    if r is None:
        raise ApiError(404, "Gift code not found.")
    return r

@routes.put("/api/giftcodes/{id}")
async def put_code(request):
    r = code_or_404(int_param(request, "id"))
    if (await body_json(request)).get("action") != "end":
        raise ApiError(400, "Unknown action.")
    await hooks["end_gift_code"](r["id"], who(request), who_id(request))
    return web.json_response({"item": code_dict(store.get_gift_code(r["id"]))})

@routes.delete("/api/giftcodes/{id}")
async def delete_code(request):
    r = code_or_404(int_param(request, "id"))
    await hooks["remove_gift_code"](r["id"], request.query.get("discord", "1") != "0", who(request), who_id(request))
    return web.json_response({"ok": True})

def scheduled_or_404(sid):
    r = store.get_scheduled_code(sid)
    if r is None:
        raise ApiError(404, "Scheduled gift code not found.")
    return r

@routes.delete("/api/giftcodes/scheduled/{id}")
async def cancel_scheduled(request):
    r = scheduled_or_404(int_param(request, "id"))
    if r["state"] == "publishing":
        raise ApiError(409, "It is being posted right now.")
    store.delete_scheduled_code(r["id"])
    store.log_event("admin", f"Scheduled gift code {r['code']} " + ("removed" if r["state"] == "failed" else "cancelled"), who_id(request), who(request))
    return web.json_response({"ok": True})

@routes.post("/api/giftcodes/scheduled/{id}/now")
async def scheduled_now(request):
    r = scheduled_or_404(int_param(request, "id"))
    try:
        left = await hooks["publish_scheduled_now"](r["id"], who(request), who_id(request))
    except ValueError as exc:
        raise ApiError(409, str(exc))
    if left is not None and left["state"] == "failed":
        raise ApiError(400, "Not posted: " + (left["note"] or "unknown reason"))
    return web.json_response({"ok": True})
