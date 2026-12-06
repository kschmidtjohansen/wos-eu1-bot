# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ------------------------------------------------ staff queue: reported messages, appeals, raid mode, spikes
def report_dict(r):
    cases_ = store.cases_for(r["target_id"], 8)
    return {"id": r["id"], "ts": r["ts"], "status": r["status"], "content": r["content"] or "", "channel": r["channel_name"] or "",
            "url": f"https://discord.com/channels/{guild_id}/{r['channel_id']}/{r['message_id']}",
            "target_id": str(r["target_id"]), "target": person(r["target_id"], r["target_name"]) or r["target_name"] or "?",
            "on_server": get_guild().get_member(r["target_id"]) is not None,
            "reporters": [{"name": person(int(x["id"]), x["name"]) or x["name"], "reason": x["reason"], "ts": x["ts"]} for x in json.loads(r["reporters"])],
            "attachments": json.loads(r["attachments"]), "context": json.loads(r["context"]),
            "warnings": store.active_warnings(r["target_id"]), "cases": [case_dict(c) for c in cases_],
            "action": r["action"] or "", "handled_by": r["handled_name"] or "", "handled_ts": r["handled_ts"]}

def appeal_dict(a):
    return {"id": a["id"], "ts": a["ts"], "status": a["status"], "kind": a["kind"], "text": a["text"],
            "user_id": str(a["user_id"]), "user": person(a["user_id"], a["user_name"]) or a["user_name"] or "?",
            "case_reason": a["case_reason"] or "", "case_ts": a["case_ts"], "note": a["note"] or "",
            "handled_by": a["handled_name"] or "", "handled_ts": a["handled_ts"],
            "warnings": store.active_warnings(a["user_id"]), "cases": [case_dict(c) for c in store.cases_for(a["user_id"], 8)]}

def raid_dict():
    st = store.raid_state()
    return {"active": st["active"], "since": st["since"], "by": st["by"] or "", "ended": st["ended"], "joined": len(st["joins"]),
            "gate": '"member_role"' in (store.get_raw("access") or ""),
            "lockdown": hooks["lockdown_dict"]() if "lockdown_dict" in hooks else {"active": False, "channels": []}}

@routes.post("/api/lockdown")
async def lockdown_set(request):
    d = await body_json(request)
    res = await hooks["lockdown"](bool(d.get("active")), None, who_id(request), who(request), str(d.get("reason") or "")[:200])
    if res["failed"] and not res["changed"]:
        raise ApiError(403, "I couldn't change the channels – give the bot the “Manage Channels” permission.")
    return web.json_response(dict(raid_dict(), changed=res["changed"], failed=res["failed"]))

@routes.get("/api/todo")
async def todo(request):
    """Everything waiting for a person, for the v2 start screen – one request. Moderators get only their part."""
    return web.json_response(todo_payload(request.get("role", "admin"), claim_uid(request)), headers={"Cache-Control": "no-store"})


def claim_uid(request) -> str:
    """Who is asking, for "I'm on it": the Discord id, or the name for the developer login and the API key."""
    return str(request["actor_id"]) if request.get("actor_id") else "name:" + who(request)


def claim_target(item: dict):
    """(key, stage) an Inbox item can be claimed under, or None (spikes, raid mode, setup problems …)."""
    k, ref = item["kind"], item["ref"]
    if k in ("bug_new", "bug_dup", "bug_info"):
        return "bug:%s" % item["id"], "mod"
    if k in ("bug_admin", "dev_reply"):
        return "bug:%s" % item["id"], "admin"
    if k == "chat":
        return ("bug:%s" % ref["bug"], "mod") if ref.get("bug") else ("idea:%s" % ref["idea"], "admin")
    if k == "idea_new":
        return "idea:%s" % item["id"], "admin"
    if k in ("report", "appeal"):
        return "%s:%s" % (k, item["id"]), "mod"
    return None


@routes.post("/api/claims")
async def claim_item(request):
    """Body {key: "bug:12", stage: "mod"|"admin", on: true|false}. Taking over someone else's claim is allowed – it shows who."""
    d = await body_json(request)
    key, stage = str(d.get("key") or ""), str(d.get("stage") or "mod")
    if not store.CLAIM_KEY.fullmatch(key) or stage not in ("mod", "admin"):
        raise ApiError(400, "Unknown item.")
    if d.get("on", True):
        store.set_claim(key, stage, claim_uid(request), who(request))
    else:
        c = store.claims().get(key)
        if c is not None and c["uid"] == claim_uid(request) or request.get("role") in ("admin", "dev"):
            store.drop_claim(key)
    return web.json_response(todo_payload(request.get("role", "admin"), claim_uid(request)))


def todo_payload(role: str, uid: str = "") -> dict:
    admin, now, items = role in ("admin", "dev"), int(time.time()), []      # the developer login sees what admins see
    def add(_kind, _id, _ts, _title, _text="", _who="", _urgent=False, **ref):
        items.append({"kind": _kind, "id": _id, "ts": int(_ts or now), "title": _title, "text": (_text or "")[:300], "who": _who or "",
                      "urgent": bool(_urgent), "ref": ref})
    answer_h = int(store.cfg("reminder_mod_hours") or 24)      # new bugs must get a first answer within this time
    open_bugs = store.db.execute("SELECT * FROM bug_reports WHERE duplicate_of IS NULL AND status IN "
                                 "('new','investigating','passed','being_investigated') ORDER BY created_at").fetchall()
    for r in open_bugs:
        title = r["summary"] or r["ai_title"] or (r["text"] or "")[:80]
        preview = store.clean_report(r["text"] or "")          # the player's words without the form's questions
        ref = {"status": r["status"], "severity": r["severity"] or "", "area": r["area"] or "", "source": r["source"] or "discord"}
        crit = (r["severity"] or "") == "critical"
        if r["dup_suggest"] and r["status"] in ("new", "investigating"):
            d = store.get_bug(r["dup_suggest"])
            add("bug_dup", r["id"], r["created_at"], title, preview, r["reporter_name"], r["status"] == "new", dup_suggest=r["dup_suggest"],
                dup_title=(d["summary"] if d is not None else "") or "", dup_score=r["dup_score"] or 0,
                due=(r["created_at"] + answer_h * 3600) if r["status"] == "new" else None, **ref)
        elif r["status"] == "new":              # waiting for a first answer – always priority, with its deadline
            add("bug_new", r["id"], r["created_at"], title, preview, r["reporter_name"], True, due=r["created_at"] + answer_h * 3600, **ref)
        elif r["status"] == "investigating":
            add("bug_info", r["id"], r["created_at"], title, preview, r["reporter_name"], False, **ref)
        elif admin:
            add("bug_admin", r["id"], r["created_at"], title, preview, r["reporter_name"], crit, **ref)
        if admin and r["dev_reply_ts"] and (r["dev_reply_ts"] or 0) > (r["dev_ts"] or 0):
            add("dev_reply", r["id"], r["dev_reply_ts"], title, r["dev_reply"], r["reporter_name"], False, **ref)
    unread = store.web_unread()
    for key, n in unread.items():
        if key > 0:
            b = store.get_bug(key)
            if b is not None:
                last = store.db.execute("SELECT ts, text, name FROM web_msgs WHERE bug_id=? AND author='player' ORDER BY id DESC LIMIT 1", (key,)).fetchone()
                add("chat", key, last["ts"] if last else now, b["summary"] or "Bug #%d" % key, last["text"] if last else "",
                    last["name"] if last else "", False, bug=key, unread=n)
        elif admin:
            sg = store.get_suggestion(-key)
            if sg is not None:
                last = store.db.execute("SELECT ts, text, name FROM web_msgs WHERE bug_id=? AND author='player' ORDER BY id DESC LIMIT 1", (key,)).fetchone()
                add("chat", -key, last["ts"] if last else now, (sg["text"] or "")[:80], last["text"] if last else "",
                    last["name"] if last else "", False, idea=-key, unread=n)
    if admin:
        for r in store.db.execute("SELECT * FROM suggestions WHERE status='new' ORDER BY created_at").fetchall():
            add("idea_new", r["id"], r["created_at"], (r["text"] or "")[:80], r["text"], r["author_name"] or "", False,
                source=r["source"] or "discord")
    for r in store.msg_reports("open"):
        add("report", r["id"], r["ts"], f"Reported message by {r['target_name'] or 'a member'}", r["content"], "", False,
            user_id=str(r["target_id"]), channel=r["channel_name"] or "")
    for a in store.appeals("open"):
        if a["kind"] == "ban" and not admin:
            continue
        add("appeal", a["id"], a["ts"], f"{a['user_name'] or 'A member'} appeals a {a['kind']}", a["text"], a["user_name"] or "", False,
            kind=a["kind"], user_id=str(a["user_id"]))
    for sp in (hooks["active_spikes"]() if "active_spikes" in hooks else []):
        if not sp.get("known"):
            add("spike", sp["key"], sp["ts"], f"{sp['count']} reports about “{sp['area'] or 'one thing'}” in a short time", "", "", True,
                bug=sp.get("bug"), area=sp.get("area") or "", known_ok=bool(sp.get("bug")) and store.can_be_known(store.get_bug(int(sp["bug"]))))
    rd = raid_dict()
    if rd["active"]:
        add("raid", "raid", rd["since"], "Raid mode is on", f"{rd['joined']} joined while it was on", rd["by"], True, lockdown=rd["lockdown"]["active"])
    if admin:
        soon = now + int(store.cfg("giftcodes_remind_hours") or 0) * 3600
        for gc in store.active_gift_codes(now):
            if gc["expires_at"] and gc["expires_at"] <= soon:
                add("code_ending", gc["id"], gc["expires_at"], f"Gift code {gc['code']} ends soon", gc["reward"] or "", "", False, expires=gc["expires_at"])
        try:
            for ch in health_payload()["channels"]:
                if ch["configured"] and (not ch["found"] or ch["missing"]):
                    add("setup", ch["key"], now, f"{ch['label']}: " + ("channel not found" if not ch["found"] else "missing " + ", ".join(ch["missing"])),
                        "", "", False, key=ch["key"])
        except Exception:  # noqa: BLE001 – the guild may still be loading
            pass
        for j in (hooks["job_health"]() if "job_health" in hooks else []):
            if j["fails"]:
                add("job", j["name"], j["err"] or now, f"Background job “{j['name']}” is failing", j["error"], "", True, fails=j["fails"])
    items.sort(key=lambda i: (not i["urgent"], i["ref"].get("due") or i["ts"]))   # nearest answer deadline first
    held = store.claims()
    for i in items:
        t = claim_target(i)
        if t:
            i["claim_key"], i["claim_stage"] = t
            c = held.get(t[0])
            if c is not None and c["stage"] == t[1]:
                i["ref"]["claim"] = {"name": c["name"], "mine": c["uid"] == uid, "ts": c["ts"]}
    counts: dict = {}
    for i in items:
        counts[i["kind"]] = counts.get(i["kind"], 0) + 1
    waiting = [i for i in items if i["ref"].get("due")]
    return {"generated": now, "counts": counts, "items": items, "answer_hours": answer_h,
            "bugs_waiting": len(waiting), "bugs_overdue": sum(1 for i in waiting if i["ref"]["due"] < now)}

@routes.get("/api/queue")
async def queue(request):
    """Everything waiting for staff besides bugs: counts, raid mode and report spikes (for the overview and the menu)."""
    return web.json_response(dict(store.open_counts(), raid=raid_dict(), spikes=hooks["active_spikes"]()))

@routes.get("/api/reports")
async def reports(request):
    status = "open" if request.query.get("status", "open") == "open" else "done"
    return web.json_response({"items": [report_dict(r) for r in store.msg_reports(status)], "open": store.open_counts()["reports"]})

@routes.post("/api/reports/{id}")
async def report_act(request):
    r = store.get_msg_report(int_param(request, "id"))
    if r is None:
        raise ApiError(404, "Report not found.")
    d = await body_json(request)
    try:
        minutes = max(1, min(40320, int(d.get("minutes") or 60)))
    except (TypeError, ValueError):
        raise ApiError(400, "Minutes must be a number.")
    r = await hooks["act_on_report"](r, str(d.get("action") or ""), who_id(request), who(request), str(d.get("reason") or ""), minutes)
    return web.json_response(report_dict(r))

@routes.get("/api/appeals")
async def appeals(request):
    status = "open" if request.query.get("status", "open") == "open" else "done"
    return web.json_response({"items": [appeal_dict(a) for a in store.appeals(status)], "open": store.open_counts()["appeals"]})

@routes.post("/api/appeals/{id}")
async def appeal_decide(request):
    a = store.get_appeal(int_param(request, "id"))
    if a is None:
        raise ApiError(404, "Appeal not found.")
    d = await body_json(request)
    a = await hooks["decide_appeal"](a, bool(d.get("accept")), str(d.get("note") or ""), who_id(request), who(request),
                                     request.get("role") in ("admin", "dev"))
    return web.json_response(appeal_dict(a))

@routes.post("/api/raid")
async def raid_set(request):
    d = await body_json(request)
    if d.get("active"):
        await hooks["start_raid"](who(request), who_id(request))
    else:
        await hooks["lift_raid"](who(request), who_id(request))
    return web.json_response(raid_dict())

@routes.post("/api/spikes")
async def spike_act(request):
    d = await body_json(request)
    if d.get("known"):
        r = bug_or_404(int(d["known"]))
        if r["duplicate_of"] or r["status"] in ("rejected", "admin_rejected"):
            raise ApiError(400, "That bug is closed.")
        if not store.can_be_known(r):
            raise ApiError(400, store.NOT_KNOWN_YET)
        await hooks["make_known"](r, who(request), who_id(request))
    if d.get("dismiss"):
        hooks["spike_dismiss"](str(d["dismiss"]))
    return web.json_response({"spikes": hooks["active_spikes"]()})


# ------------------------------------------------------------- staff notifications (per device, in the staff app)
STAFF_PUSH_LABELS = {"new_bug": "New bugs", "due_soon": "Bugs close to the answer deadline", "admin_queue": "Bugs passed to the admins",
                     "reports": "Reported messages and appeals", "bot_down": "The bot goes down or comes back"}


def staff_push_who(request):
    """(uid, name, role) of a real person – the API key and the console link can't get notifications."""
    sid, role = request.get("session_uid"), request.get("role")
    if not sid or role not in ("mod", "admin", "dev"):
        raise ApiError(400, "Log in with Discord (or the developer login) to get notifications on this device.")
    return (str(sid) if sid > 0 else "dev:%d" % -sid), who(request), role


@routes.get("/api/staffpush")
async def staff_push_status(request):
    info = hooks["staff_push_info"]() if "staff_push_info" in hooks else {"ready": False, "key": None}
    role = request.get("role", "admin")
    dev = store.staff_push_get(request.query.get("endpoint", "")) if request.query.get("endpoint") else None
    mine = dev is not None and request.get("session_uid") and dev["uid"] == staff_push_who(request)[0]
    return web.json_response({"ready": info["ready"], "key": info["key"],
                              "topics": [{"id": t, "label": STAFF_PUSH_LABELS[t]} for t in store.staff_push_topics_for(role)],
                              "device": {"topics": [t for t in dev["topics"].split(",") if t]} if mine else None})


@routes.post("/api/staffpush")
async def staff_push_on(request):
    uid, name, role = staff_push_who(request)
    d = await body_json(request)
    topics = [t for t in (d.get("topics") or []) if isinstance(t, str)]
    try:
        saved = store.staff_push_save(d.get("subscription") or {}, topics, uid, name, role)
    except ValueError as exc:
        raise ApiError(400, str(exc))
    return web.json_response({"ok": True, "topics": saved})


@routes.post("/api/staffpush/off")
async def staff_push_off(request):
    uid = staff_push_who(request)[0]
    d = await body_json(request)
    row = store.staff_push_get(str(d.get("endpoint") or ""))
    if row is not None and row["uid"] == uid:
        store.staff_push_drop(row["endpoint"])
    return web.json_response({"ok": True})


@routes.post("/api/staffpush/test")
async def staff_push_try(request):
    uid = staff_push_who(request)[0]
    d = await body_json(request)
    row = store.staff_push_get(str(d.get("endpoint") or ""))
    if row is None or row["uid"] != uid:
        raise ApiError(400, "Notifications aren't on for this device.")
    try:
        c = await hooks["staff_push_test"](row["endpoint"])
    except ValueError as exc:
        raise ApiError(400, str(exc))
    if not c.get("sent"):
        raise ApiError(502, "The phone's notification service didn't accept it – turn notifications off and on again.")
    return web.json_response({"ok": True})

