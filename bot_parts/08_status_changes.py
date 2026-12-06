# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ============================================================ status changes
PLAYER_STATUS = {
    "new": "⏳ Waiting for a moderator", "investigating": "🔍 A moderator needs more info – check your ticket",
    "passed": "📨 With the admins", "being_investigated": "🔍 Being investigated",
    "fixed": "✔️ Fixed", "rejected": "❌ Closed", "admin_rejected": "❌ Closed",
}


async def sync_bug_messages(r, note: Optional[str] = None):
    """Make the mod-channel and admin-channel copies match the bug's status (embed + reaction buttons)."""
    embed = bug_embed(r, note)
    mod_buttons = ([PASS_EMOJI] + ([INVESTIGATE_EMOJI] if cfg("investigate_enabled") else [])
                   + [REJECT_EMOJI]) if r["status"] in MOD_OPEN else []
    admin_buttons = {"passed": [ADMIN_INVESTIGATING_EMOJI, ADMIN_FIXED_EMOJI, ADMIN_REJECT_EMOJI],
                     "being_investigated": [ADMIN_FIXED_EMOJI, ADMIN_REJECT_EMOJI]}.get(r["status"], [])
    for key, mid, buttons in (("mod_channel_id", r["msg_id"], mod_buttons),
                              ("admin_channel_id", r["admin_msg_id"], admin_buttons)):
        ch = chan(key)
        if ch is None or not mid:
            continue
        p = ch.get_partial_message(mid)
        try:
            await p.edit(embed=embed)
            await p.clear_reactions()
            for e in buttons:
                await p.add_reaction(e)
        except discord.HTTPException:
            pass


async def apply_bug_status(r, new: str, actor_name: str, actor_id: Optional[int] = None,
                           duplicate_of: Optional[int] = None, log_kind: str = "admin", reason: Optional[str] = None):
    """Change a bug's status from the dashboard or a command and keep Discord in sync.
    new: passed | being_investigated | fixed | rejected | admin_rejected.  Returns the updated row."""
    if new not in ("passed", "being_investigated", "fixed", "rejected", "admin_rejected"):
        raise ValueError("That status can't be set here.")
    dup = None
    if duplicate_of is not None:
        dup = get_bug(int(duplicate_of))
        if dup is None or dup["id"] == r["id"]:
            raise ValueError("Pick another, existing bug as the original.")
        new = "rejected"
    elif r["status"] == new:
        raise ValueError(f"Bug #{r['id']} already has that status.")
    if new != "rejected" and not r["admin_msg_id"] and chan("admin_channel_id") is None:
        raise ValueError("Choose the admin channel first (Channels tab).")

    closing = new in ("rejected", "admin_rejected")
    set_bug(r["id"], status=new, duplicate_of=dup["id"] if dup else None,
            reject_reason=((reason or "").strip()[:900] or None) if closing else None, dup_suggest=None)
    if new == "fixed":
        stamp_fixed_version(r["id"])
    record_action("bug", r["id"], new, actor_id, actor_name)
    if new == "passed":
        staff_push_bug("admin_queue", get_bug(r["id"]))
    if closing or new in ("passed", "fixed"):
        await drop_prompt("bug", r["id"])
    r = get_bug(r["id"])
    note = {"passed": f"Passed by {actor_name}", "being_investigated": f"Investigating – {actor_name}",
            "fixed": f"Fixed – marked by {actor_name}", "rejected": f"Rejected by {actor_name}",
            "admin_rejected": f"Rejected by {actor_name}"}[new]
    if new != "rejected" and not r["admin_msg_id"]:     # never passed through the admin channel yet
        admin = chan("admin_channel_id")
        files = []
        mod = chan("mod_channel_id")
        if mod is not None and r["msg_id"]:
            try:
                files = [await a.to_file() for a in (await mod.fetch_message(r["msg_id"])).attachments]
            except discord.HTTPException:
                files = []
        try:
            admin_msg = await admin.send(embed=bug_embed(r, note), files=files, view=DupView())
        except discord.HTTPException:
            admin_msg = await admin.send(embed=bug_embed(r, note), view=DupView())
        set_bug(r["id"], admin_msg_id=admin_msg.id)
        r = get_bug(r["id"])
    await sync_bug_messages(r, note)
    if new == "passed" and r["severity"] == "critical":
        await ping_critical(r, actor_name)

    label = STATUS[new][0].split(" ", 1)[1]
    suffix = f" (duplicate of #{dup['id']})" if dup else ""
    why = f" – “{reason.strip()[:120]}”" if reason and closing else ""
    log_event(log_kind, f"Bug #{r['id']} marked “{label}”{suffix} by {actor_name}{why}", actor_id, actor_name)
    if dup:
        lg = lang_for(r["reporter_id"])
        await dm_t(r["reporter_id"], "dm.duplicate", id=r["id"], original=dup["id"],
                   status=T("st." + dup["status"], lg).split(" ", 1)[-1], reason=reason if closing else None, bug=r)
    else:
        await dm_t(r["reporter_id"], "dm." + new, id=r["id"], reason=reason if closing else None, bug=r)
    if dup:
        await sync_bug_messages(dup)             # the original now shows how many others hit the same bug
    if new == "fixed":
        await notify_followers(r)
    try:                                         # enough players now? -> known issue by itself
        await auto_known(dup["id"] if dup else r["id"] if new in ("passed", "being_investigated") else -1)
    except Exception as exc:  # noqa: BLE001
        print(f"[auto known] {exc!r}")
    await safe_refresh_board()
    return r


async def notify_followers(r):
    """A bug was fixed: tell the players whose reports were closed as duplicates of it."""
    told = {r["reporter_id"]}
    for d in store.duplicates_of(r["id"]):
        if d["reporter_id"] and d["reporter_id"] not in told:
            told.add(d["reporter_id"])
            await dm_t(d["reporter_id"], "dm.follow_fixed", id=d["id"], original=r["id"], bug=d)
    if len(told) > 1:
        log_event("system", f"Told {len(told) - 1} player(s) who reported duplicates that bug #{r['id']} is fixed",
                  None, brand())
    n = 0
    for uid in store.voters(r["id"]):
        if uid not in told:
            told.add(uid)
            n += 1
            await dm_t(uid, "dm.vote_fixed", id=r["id"], title=store.bug_summary(r)[:100], bug=r)
    if n:
        log_event("system", f"Told {n} player(s) who also had bug #{r['id']} that it is fixed", None, brand())


async def send_bug_reply(bug_id: int, text: str, actor_name: str, actor_id: Optional[int] = None) -> bool:
    """DM the reporter a message from the moderators (always sent, even if status DMs are off)."""
    r = get_bug(bug_id)
    if r is None:
        raise ValueError("Bug not found.")
    if not r["reporter_id"]:
        raise ValueError("This report came from the website – there is no Discord account to message."
                         + (f" Contact: {r['contact']}" if r["contact"] else ""))
    text = (text or "").strip()
    if not text:
        raise ValueError("The message is empty.")
    text = text.replace("{bug}", f"#{r['id']}").replace("{summary}", store.bug_summary(r))[:1800]
    try:
        user = await bot.fetch_user(r["reporter_id"])
        await user.send(T("dm.reply_head", lang_for(r["reporter_id"]), id=r["id"]) + f"\n\n{text}")
    except discord.HTTPException:
        log_event("system", f"Could not DM the reporter of bug #{r['id']} (DMs closed?)", actor_id, actor_name)
        return False
    record_action("bug", r["id"], "replied", actor_id, actor_name)
    log_event("mod", f"Reply sent to the reporter of bug #{r['id']} by {actor_name}", actor_id, actor_name)
    return True
