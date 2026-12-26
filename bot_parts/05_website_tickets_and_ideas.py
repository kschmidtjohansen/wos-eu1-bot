# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# --------------------------------------------- website tickets (reports from the website without a Discord account)
def _staff_name(user_id) -> str:
    g = bot.get_guild(GUILD_ID)
    m = g.get_member(int(user_id)) if g and user_id else None
    return m.display_name if m else "Staff"


def web_follow_url(r) -> str:
    return f"{store.site_base() or '/'}follow.html?b={r['id']}&t={r['web_token']}" if r["web_token"] else ""


async def web_ticket_open(r, user_id) -> dict:
    """Ask a website reporter: the conversation lives on the website (their private follow link), not in Discord."""
    if not r["web_token"]:
        raise ValueError("This report was sent from the website before private follow links existed, so the player can't be "
                         "reached." + (f" They left this contact: {r['contact']}" if r["contact"] else ""))
    if r["web_ticket"]:
        raise ValueError(f"Bug #{r['id']} already has an open ticket.")
    who = _staff_name(user_id)
    set_bug(r["id"], web_ticket=1, status="investigating")
    record_action("bug", r["id"], "investigating", int(user_id) if user_id else None, who)
    log_event("mod", f"Bug #{r['id']}: website ticket opened by {who}", int(user_id) if user_id else None, who)
    await _sync_mod_msg(get_bug(r["id"]), f"Website ticket opened by {who} – questions are answered on the website")
    return {"ok": True, "thread": "", "web": True, "warnings": []}


async def _sync_mod_msg(r, note):
    ch = chan("mod_channel_id")
    if ch is not None and r["msg_id"]:
        try:
            await ch.get_partial_message(r["msg_id"]).edit(embed=bug_embed(r, note))
        except discord.HTTPException:
            pass


def web_ticket_view(r, for_staff: bool) -> dict:
    """The website conversation, for the dashboard (for_staff) or for the player's follow page."""
    return {"thread_url": "", "web": True, "archived": not r["web_ticket"], "messages": _web_messages(r["id"], for_staff)}


WEB_EV_LABEL = {"status:passed": "confirmed", "status:fixed": "fixed", "status:rejected": "closed", "status:duplicate": "already reported",
                "status:accepted": "shortlisted", "status:added": "added to the game"}


def _web_messages(key: int, for_staff: bool) -> list:
    out = []
    for m in store.web_msgs(key):
        files = []
        for fid in json.loads(m["files"] or "[]"):
            f = store.get_file(fid)
            if f is not None:
                kind = "image" if f["filename"].lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")) else "video"
                files.append({"id": f["id"], "name": f["filename"], "type": kind})
        if m["author"] == "system":
            what = m["name"] or "closed"                 # welcome | closed | status:<passed|fixed|rejected|duplicate>
            if for_staff:
                text = ("👋 Standard welcome message sent to the player" if what == "welcome" else "🔒 Ticket closed" if what == "closed"
                        else f"📣 The player was told: {WEB_EV_LABEL.get(what, what)}" + (f" – {m['text']}" if m["text"] else ""))
            else:
                text = m["text"] or ""
            out.append({"id": str(m["id"]), "ts": m["ts"], "author": brand(), "kind": "system", "event": what, "bot": True, "player": False,
                        "staff": False, "avatar": "", "text": text, "files": [], "web": True})
            continue
        out.append({"id": str(m["id"]), "ts": m["ts"], "author": m["name"] or ("Staff" if m["author"] == "staff" else "Player"),
                    "kind": m["author"], "bot": m["author"] == "system", "player": m["author"] == "player",
                    "staff": m["author"] == "staff", "avatar": "", "text": m["text"] or "", "files": files, "web": True})
    return out


# ------------------------------------------- website ideas: the player's private conversation (follow.html?i=…)
def idea_follow_url(r) -> str:
    return f"{store.site_base() or '/'}follow.html?i={r['id']}&t={r['web_token']}" if r["web_token"] else ""


def idea_chat_view(r, for_staff: bool) -> dict:
    return {"web": True, "open": idea_can_write(r), "messages": _web_messages(store.idea_key(r["id"]), for_staff)}


def idea_can_write(r) -> bool:
    """The player can write until the idea is rejected or has been added to the game."""
    return r["status"] != "rejected" and not r["changes"]


def idea_chat_write(r, author: str, name: str, text: str, files=None, user_id=None) -> dict:
    text = (text or "").strip()[:1800]
    if not text and not files:
        raise ValueError("Write a message first.")
    key = store.idea_key(r["id"])
    ids = [store.save_file(key, n, d, always=True) for n, d in (files or [])[:4]]
    mid = store.web_msg_add(key, author, name, text, ids)
    if author == "staff":
        record_action("suggestion", r["id"], "message", int(user_id) if user_id else None, name)
    return {"ok": True, "id": str(mid)}


def idea_staff_send(sid: int, user_id, text: str, files=None) -> dict:
    r = get_suggestion(sid)
    if r is None or r["author_id"] or not r["web_token"]:
        raise ValueError("Only ideas sent from the website have a conversation here.")
    return idea_chat_write(r, "staff", _staff_name(user_id), text, files, user_id)


async def idea_reply(sid: int, token: str, text: str, files) -> dict:
    """The player writes on their idea's follow page."""
    r = store.idea_token_ok(sid, token)
    if r is None:
        raise ValueError("This link isn't valid.")
    if not idea_can_write(r):
        raise ValueError("This idea is closed, so you can't add messages to it any more.")
    name = r["author_name"] or "The player"
    res = idea_chat_write(r, "player", name, text, files)
    log_event("suggestion", f"{name} wrote on the website about suggestion #{r['id']}", None, "Website")
    ch = chan("mod_channel_id")
    if ch is not None:
        try:
            ref = ch.get_partial_message(r["msg_id"]) if r["msg_id"] else None
            await ch.send(f"💬 **{name} wrote on the website about suggestion #{r['id']}**\n>>> {(text or '(pictures)')[:1500]}\n"
                          "-# Read and answer in the suggestion's window on the dashboard.", reference=ref, mention_author=False,
                          allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            pass
    return res


async def submit_web_idea(f: dict) -> int:
    """A suggestion sent through the website. Posted in the mod channel like a Discord suggestion; the player gets a
    private follow link where the team can ask questions and where they see what was decided."""
    channel = chan("mod_channel_id")
    if channel is None or not (cfg("web_ideas_enabled") and cfg("suggestions_enabled")):
        raise ValueError("Ideas from the website are switched off right now.")
    import secrets
    cur = db.execute("INSERT INTO suggestions (author_id, text, created_at, author_name, source, web_token, player_uid, ip_hash) "
                     "VALUES (?,?,?,?, 'web', ?,?,?)",
                     (f.get("discord_id") or 0, f["text"], int(time.time()), f.get("discord_name") or f["chief_name"] or None,
                      secrets.token_urlsafe(18), f["uid"] or None, f.get("ip_hash")))
    db.commit()
    sid = cur.lastrowid
    if not f.get("discord_id"):
        store.web_msg_add(store.idea_key(sid), "system", "welcome", "")
    try:
        msg = await channel.send(embed=suggestion_embed(store.get_suggestion(sid)), view=TranslateView())
    except discord.HTTPException as exc:
        store.delete_suggestions([sid])
        log_event("system", f"Could not deliver a website idea: {exc}", None, "Website")
        raise ValueError("Sorry, the idea could not be delivered. Please try again later.")
    set_suggestion(sid, msg_id=msg.id)
    for e in (SUGGEST_ACCEPT_EMOJI, SUGGEST_REJECT_EMOJI):
        try:
            await msg.add_reaction(e)
        except discord.HTTPException:
            pass
    log_event("suggestion", f"Suggestion #{sid} sent from the website by {f['chief_name'] or 'an anonymous player'}", None, "Website")
    return sid


def web_can_write(r) -> bool:
    """The player can write while their report is still being handled (always while the team has a question open)."""
    return bool(r["web_ticket"] or (not r["duplicate_of"] and r["status"] not in ("fixed", "rejected", "admin_rejected")))


def web_ticket_write(r, author: str, name: str, text: str, files=None, user_id=None) -> dict:
    text = (text or "").strip()[:1800]
    if not text and not files:
        raise ValueError("Write a message first.")
    ids = [store.save_file(r["id"], n, d, always=True) for n, d in (files or [])[:4]]
    mid = store.web_msg_add(r["id"], author, name, text, ids)
    if author == "staff":
        record_action("bug", r["id"], "ticket_message", int(user_id) if user_id else None, name)
    return {"ok": True, "id": str(mid)}


async def web_ticket_reply(bug_id: int, token: str, text: str, files) -> dict:
    """The player answers on their follow page."""
    r = store.web_token_ok(bug_id, token)
    if r is None:
        raise ValueError("This link isn't valid.")
    if not web_can_write(r):
        raise ValueError("This report is closed, so you can't add messages to it any more.")
    name = r["chief_name"] or "The player"
    res = web_ticket_write(r, "player", name, text, files)
    log_event("bug", f"{name} answered on the website about bug #{r['id']}", None, "Website")
    ch = chan("mod_channel_id")
    if ch is not None:
        try:
            ref = ch.get_partial_message(r["msg_id"]) if r["msg_id"] else None
            await ch.send(f"💬 **{name} answered on the website about bug #{r['id']}**\n>>> {(text or '(pictures)')[:1500]}\n"
                          "-# Read and answer in the bug's window on the dashboard.", reference=ref, mention_author=False,
                          allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            pass
    return res


async def web_ticket_close(r, user_id, note: str = "") -> dict:
    """Close a website ticket: save the conversation with the bug (pictures are already kept), back to the moderators."""
    who = _staff_name(user_id)
    msgs = [m for m in store.web_msgs(r["id"]) if m["author"] != "system"]
    lines, n_files = [], 0
    for m in msgs:
        fids = json.loads(m["files"] or "[]")
        n_files += len(fids)
        names = ", ".join(f["filename"] for f in (store.get_file(x) for x in fids) if f)
        when = time.strftime("%Y-%m-%d %H:%M", time.gmtime(m["ts"]))
        lines.append(f"[{when} UTC] {m['name'] or m['author']}: {m['text'] or ''}" + (f"  📎 {names}" if names else ""))
    stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    head = f"— Website ticket closed by {who} on {stamp} ({len(msgs)} message{'s' if len(msgs) != 1 else ''}) —"
    log = "\n".join([head] + lines + ([f"Note from {who}: {note}"] if note else []))
    store.web_msg_add(r["id"], "system", "closed", "")
    set_bug(r["id"], ticket_log=((r["ticket_log"] + "\n\n") if r["ticket_log"] else "") + log, web_ticket=0, status="new")
    record_action("bug", r["id"], "ticket_saved", int(user_id) if user_id else None, who)
    log_event("mod", f"Bug #{r['id']}: website ticket closed by {who} – {len(msgs)} messages saved, back to the moderators",
              int(user_id) if user_id else None, who)
    await _sync_mod_msg(get_bug(r["id"]), f"Website ticket closed by {who} – waiting for a moderator")
    ch = chan("mod_channel_id")
    if ch is not None:
        try:
            ref = ch.get_partial_message(r["msg_id"]) if r["msg_id"] else None
            await ch.send(f"🗂️ **Website ticket for bug #{r['id']} closed by {who}** – {len(msgs)} messages saved with the report.",
                          files=[discord.File(io.BytesIO(log.encode()), filename=f"bug-{r['id']}-ticket.txt")], reference=ref,
                          mention_author=False, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            pass
    await safe_refresh_board()
    return {"messages": len(msgs), "files": n_files}


async def _ticket_thread(bug_id: int):
    r = get_bug(bug_id)
    if r is None or not r["ticket_thread_id"]:
        raise ValueError("This bug has no open ticket.")
    try:
        th = bot.get_channel(r["ticket_thread_id"]) or await bot.fetch_channel(r["ticket_thread_id"])
    except discord.HTTPException:
        raise ValueError("I can't reach the ticket thread any more (deleted, or no access).")
    return r, th


async def ticket_messages(bug_id: int, after: int = 0) -> dict:
    """The ticket thread, for the dashboard: every message with its pictures (Discord links, fresh on each call)."""
    w = get_bug(bug_id)
    if w is not None and (w["web_ticket"] or (not w["reporter_id"] and w["web_token"])):
        return web_ticket_view(w, for_staff=True)
    r, th = await _ticket_thread(bug_id)
    g = bot.get_guild(GUILD_ID)
    out = []
    async for m in th.history(limit=200, oldest_first=True, after=discord.Object(id=after) if after else None):
        mem = g.get_member(m.author.id) if g else None
        out.append({"id": str(m.id), "ts": int(m.created_at.timestamp()), "author": m.author.display_name,
                    "author_id": str(m.author.id), "avatar": str(m.author.display_avatar.url) if m.author.display_avatar else "",
                    "bot": m.author.bot, "player": m.author.id == r["reporter_id"],
                    "staff": bool(mem is not None and is_mod(mem)) and m.author.id != r["reporter_id"],
                    "text": m.clean_content, "files": [{"url": a.url, "name": a.filename, "type": (a.content_type or "").split("/")[0],
                                                         "size": a.size} for a in m.attachments]})
    return {"thread_url": th.jump_url, "archived": bool(getattr(th, "archived", False)), "messages": out}


async def ticket_send(bug_id: int, user_id, text: str, files=None) -> dict:
    """A moderator writes in the ticket from the dashboard: the bot posts it in the thread, signed with their name."""
    w = get_bug(bug_id)
    if w is not None and (w["web_ticket"] or (not w["reporter_id"] and w["web_token"])):
        return web_ticket_write(w, "staff", _staff_name(user_id), text, files, user_id)
    r, th = await _ticket_thread(bug_id)
    g = bot.get_guild(GUILD_ID)
    mem = g.get_member(int(user_id)) if g and user_id else None
    who = mem.display_name if mem else "Staff"
    text = (text or "").strip()[:1800]
    if not text and not files:
        raise ValueError("Write a message first.")
    ups = [discord.File(io.BytesIO(d), filename=n) for n, d in (files or [])][:4]
    msg = await th.send(f"**{who}** (staff): {text}" if text else f"**{who}** (staff):", files=ups,
                        allowed_mentions=discord.AllowedMentions(users=[discord.Object(id=r["reporter_id"])] if r["reporter_id"] else []))
    record_action("bug", r["id"], "ticket_message", int(user_id) if user_id else None, who)
    return {"ok": True, "id": str(msg.id)}


async def ticket_close(bug_id: int, user_id, note: str = "") -> dict:
    """The dashboard's Close ticket button – the same as /closebug in the thread."""
    r = get_bug(bug_id)
    if r is not None and r["web_ticket"]:
        return await web_ticket_close(r, user_id, note)
    if r is None or not r["ticket_thread_id"]:
        raise ValueError("This bug has no open ticket.")
    g = bot.get_guild(GUILD_ID)
    closer = (g.get_member(int(user_id)) if g and user_id else None) or types.SimpleNamespace(id=None, display_name="Dashboard")
    return await close_info_ticket(r, closer, (note or "").strip()[:500])


async def open_info_ticket(r, member, channel, msg, say):
    """Open a private ticket thread with the player who reported the bug (🔍 on the mod message, or the dashboard).
    channel/msg: the moderator channel and the bug's message there. say(text, seconds): tell the moderator about a problem.
    Returns the thread, or None when no ticket could be opened."""
    who = member.display_name
    if r["ticket_thread_id"]:
        await say(f"🔍 Bug #{r['id']} already has an open ticket: <#{r['ticket_thread_id']}>.", 20)
        return None
    if not r["reporter_id"]:
        await say("🔍 This report came from the website, so there is no Discord account to open a "
                           "ticket with." + (f" Contact: {r['contact']}" if r["contact"] else ""), 20)
        return None
    guild = channel.guild
    reporter = guild.get_member(r["reporter_id"])
    if reporter is None:
        try:
            reporter = await guild.fetch_member(r["reporter_id"])
        except discord.HTTPException:
            reporter = None
    if reporter is None and r["via_guild"]:
        vp = store.get_partner(r["via_guild"])
        await say(f"🔍 {member.mention} This report came from the promoter server **{(vp['name'] if vp else None) or '?'}** and the "
                           "player isn't on our server, so I can't open a ticket with them. Pass it on or reject it with a reason – "
                           "they get a DM either way.", 40)
        return None
    # The thread must live in a channel the player can see – Discord won't add anyone to a private thread
    # in a channel they can't open (like the moderators' channel). Players' own tickets live in the report channel.
    home = channel
    rep_ch = chan("report_channel_id")
    if reporter and rep_ch is not None and rep_ch.permissions_for(reporter).view_channel:
        home = rep_ch
    elif reporter and not channel.permissions_for(reporter).view_channel:
        await say(f"🔍 {member.mention} I can't open a ticket with {reporter.display_name}: they can't see this channel, "
                           "and no bug report channel they can see is set (Settings → Channels).", 30)
        return None
    thread = await home.create_thread(
        name=f"ticket-bug-{r['id']}", type=discord.ChannelType.private_thread,
        invitable=False, auto_archive_duration=4320,
    )
    await thread.add_user(member)
    added = False
    if reporter:
        try:
            await thread.add_user(reporter)
            added = True
        except discord.HTTPException as exc:
            print(f"[ticket] could not add {reporter.id} to {thread.id}: {exc!r}")
    mention = reporter.mention if reporter else f"<@{r['reporter_id']}> (left the server)"
    if reporter and added and not await allow_thread_talk(home, reporter):
        await say(f"⚠️ {member.mention} {reporter.display_name} can read {thread.mention} but not write in it. Give @everyone "
                           f"“Send Messages in Threads” in #{home.name} (Edit channel → Permissions), or give me “Manage Roles” "
                           "there so I can do it myself.", 300)
    if reporter and not added:
        await say(f"⚠️ {member.mention} I opened {thread.mention} but couldn't add {reporter.display_name} to it.", 60)
    await thread.send(T("info.ticket", lang_for(r["reporter_id"]), id=r["id"], mod=member.mention, player=mention,
                        link=msg.jump_url))
    await thread.send("-# Moderators: type `/closebug` here when you're done – the conversation and pictures are saved "
                      "with the bug, it goes back to the moderators and this thread is deleted a few hours later.",
                      allowed_mentions=discord.AllowedMentions.none())
    set_bug(r["id"], status="investigating", ticket_thread_id=thread.id)
    record_action("bug", r["id"], "investigating", member.id, who)
    r = get_bug(r["id"])
    await msg.edit(embed=bug_embed(r, f"Ticket opened by {who}"))
    log_event("mod", f"Bug #{r['id']}: info ticket opened by {who}", member.id, who)
    await dm_t(r["reporter_id"], "dm.investigating", id=r["id"], link=thread.jump_url, bug=r)
    return thread


async def handle_admin(payload: discord.RawReactionActionEvent, emoji: str):
    """Admins mark a passed bug: 🔍 being investigated · ✅ fixed · ❌ rejected."""
    channel = bot.get_channel(payload.channel_id)
    partial = channel.get_partial_message(payload.message_id)
    r = get_bug_by_admin_msg(payload.message_id)
    if r is None:
        return
    try:
        await partial.remove_reaction(payload.emoji, discord.Object(id=payload.user_id))
    except discord.HTTPException:
        pass
    member = payload.member
    if member is None or not is_admin(member) or r["status"] not in ADMIN_OPEN:
        return

    new = {ADMIN_INVESTIGATING_EMOJI: "being_investigated", ADMIN_FIXED_EMOJI: "fixed",
           ADMIN_REJECT_EMOJI: "admin_rejected"}[emoji]
    if new == "admin_rejected":
        return await prompt_reason(channel, "bug", r["id"], member, "admin_rejected")
    if new == "being_investigated" and r["status"] == "being_investigated":
        return
    set_bug(r["id"], status=new)
    if new == "fixed":
        stamp_fixed_version(r["id"])
    record_action("bug", r["id"], new, member.id, member.display_name)
    r = get_bug(r["id"])
    who = member.display_name
    note = {"being_investigated": f"Investigating – {who}", "fixed": f"Fixed – marked by {who}",
            "admin_rejected": f"Rejected by {who}"}[new]
    embed = bug_embed(r, note)
    await partial.edit(embed=embed)
    try:
        if new == "being_investigated":
            await partial.clear_reaction(ADMIN_INVESTIGATING_EMOJI)   # keep ✅ and ❌ for the next step
        else:
            await partial.clear_reactions()
    except discord.HTTPException:
        pass
    mod = chan("mod_channel_id")                    # keep the moderators' copy in sync
    if mod is not None and r["msg_id"]:
        try:
            await mod.get_partial_message(r["msg_id"]).edit(embed=embed)
        except discord.HTTPException:
            pass
    label = STATUS[new][0]
    log_event("admin", f"Bug #{r['id']} marked “{label.split(' ', 1)[1]}” by {who}", member.id, who)
    await dm_t(r["reporter_id"], "dm." + new, id=r["id"], bug=r)
    if new == "fixed":
        await notify_followers(r)


def suggestion_embed(r, note: Optional[str] = None) -> discord.Embed:
    label, color = {"new": ("🆕 Open", 0x3498DB), "accepted": ("📋 Shortlisted – being considered, not promised", 0x2ECC71),
                    "rejected": ("❌ Rejected", 0xED4245)}[r["status"]]
    e = discord.Embed(title=f"Suggestion #{r['id']}", description=r["text"], color=color)
    via = ""
    if r["via_guild"]:
        vp = store.get_partner(r["via_guild"])
        via = f"\nvia promoter server **{(vp['name'] if vp else None) or r['via_guild']}**"
    who = (f"<@{r['author_id']}>" if r["author_id"]
           else f"🌐 **{r['author_name'] or 'A player'}** (website)" + (f"\nUID {r['player_uid']}" if r["player_uid"] else ""))
    e.add_field(name="From", value=who + via, inline=True)
    e.add_field(name="Status", value="🛠️ Added – see what changed" if r["changes"] else label, inline=True)
    if r["status"] == "rejected" and r["reject_reason"]:
        e.add_field(name="💬 Reason", value=r["reject_reason"][:1024], inline=False)
    if r["changes"]:
        e.add_field(name="🛠️ What we changed", value=r["changes"][:1024], inline=False)
        e.color = 0x9B59B6
    e.set_footer(text=brand() + (f" · {note}" if note else ""))
    return e


async def post_suggestion_changes(sid: int, text: str, actor_id, who: str):
    """An accepted suggestion was put into the game: save what changed, show it on the Discord posts,
    reply under the public post and tell the author. Saving again updates the same reply."""
    r = get_suggestion(sid)
    if r is None:
        raise ValueError("Suggestion not found.")
    if r["status"] != "accepted":
        raise ValueError("Only accepted suggestions can get a “what we changed” update.")
    text = (text or "").strip()
    if len(text) < 3:
        raise ValueError("Write what you changed (at least a few words).")
    if len(text) > 1000:
        raise ValueError("Keep it under 1,000 characters.")
    first = not r["changes"]
    set_suggestion(sid, changes=text, changed_at=int(time.time()), changed_by=who)
    record_action("suggestion", sid, "changed", actor_id, who)
    r = get_suggestion(sid)
    for key, mid in (("mod_channel_id", r["msg_id"]), ("suggestions_channel_id", r["public_msg_id"])):
        ch = chan(key)
        if ch is not None and mid:
            try:
                await ch.get_partial_message(mid).edit(embed=suggestion_embed(r))
            except discord.HTTPException:
                pass
    pub = chan("suggestions_channel_id")
    if pub is not None:
        e = discord.Embed(title=f"🛠️ Suggestion #{r['id']} is in the game!", description=text, color=0x9B59B6)
        e.add_field(name="The idea", value=(r["text"][:300] + ("…" if len(r["text"]) > 300 else "")), inline=False)
        e.set_footer(text=f"{brand()} · thanks for the idea!")
        content = f"<@{r['author_id']}>" if r["author_id"] else None
        try:
            if r["changes_msg_id"]:
                await pub.get_partial_message(r["changes_msg_id"]).edit(content=content, embed=e,
                                                                         allowed_mentions=discord.AllowedMentions.none())
            else:
                ref = (discord.MessageReference(message_id=r["public_msg_id"], channel_id=pub.id, fail_if_not_exists=False)
                       if r["public_msg_id"] else None)
                msg = await pub.send(content=content, embed=e, reference=ref,
                                     allowed_mentions=discord.AllowedMentions(users=True, replied_user=False))
                set_suggestion(sid, changes_msg_id=msg.id)
        except discord.HTTPException as exc:
            log_event("system", f"Could not post the update for suggestion #{sid}: {exc}", actor_id, who)
    if first:
        await dm_t(r["author_id"], "dm.sug_changed", id=r["id"], changes=text, suggestion=r)
    log_event("mod", f"Suggestion #{sid}: “what we changed” {'posted' if first else 'updated'} by {who}", actor_id, who)
    return get_suggestion(sid)


async def handle_suggestion(payload: discord.RawReactionActionEvent, emoji: str):
    """Mod channel: moderators/admins accept (✅, also posted publicly) or reject (❌) a suggestion."""
    channel = bot.get_channel(payload.channel_id)
    partial = channel.get_partial_message(payload.message_id)
    r = get_suggestion_by_msg(payload.message_id)
    if r is None:
        return
    try:
        await partial.remove_reaction(payload.emoji, discord.Object(id=payload.user_id))
    except discord.HTTPException:
        pass
    member = payload.member
    if member is None or not is_mod(member) or r["status"] != "new":
        return
    if emoji != SUGGEST_ACCEPT_EMOJI:
        return await prompt_reason(channel, "suggestion", r["id"], member, "rejected")
    await decide_suggestion(r, "accepted", member.id, member.display_name)


async def decide_suggestion(r, new: str, actor_id, who: str, reason: Optional[str] = None):
    """Accept or reject a suggestion (from a reaction or the dashboard): updates Discord, logs and tells the author."""
    set_suggestion(r["id"], status=new, reject_reason=(reason or None) if new == "rejected" else None)
    record_action("suggestion", r["id"], new, actor_id, who)
    await drop_prompt("suggestion", r["id"])
    r = get_suggestion(r["id"])
    mod = chan("mod_channel_id")
    if mod is not None and r["msg_id"]:
        partial = mod.get_partial_message(r["msg_id"])
        try:
            await partial.edit(embed=suggestion_embed(r, f"{'Shortlisted' if new == 'accepted' else new.capitalize()} by {who}"))
            for e in (SUGGEST_ACCEPT_EMOJI, SUGGEST_REJECT_EMOJI):
                try:
                    await partial.clear_reaction(e)
                except discord.HTTPException:
                    pass
        except discord.HTTPException:
            pass
    if new == "accepted":
        target = chan("suggestions_channel_id")
        if target is not None:
            try:
                pub = await target.send(embed=suggestion_embed(r))
                set_suggestion(r["id"], public_msg_id=pub.id)
            except discord.HTTPException as exc:
                log_event("system", f"Could not post accepted suggestion #{r['id']}: {exc}", actor_id, who)
    log_event("mod", f"Suggestion #{r['id']} {'shortlisted' if new == 'accepted' else new} by {who}" + (f" – “{reason[:120]}”" if reason else ""), actor_id, who)
    await dm_t(r["author_id"], "dm.sug_accepted" if new == "accepted" else "dm.sug_rejected", id=r["id"],
               reason=reason if new == "rejected" else None, suggestion=r)
    return get_suggestion(r["id"])


async def delete_suggestions(ids, discord_too: bool, by_name: str, by_id=None, reset_numbers: bool = False) -> int:
    rows = store.delete_suggestions(ids, reset_numbers)
    if discord_too:
        for r in rows:
            for key, mid in (("mod_channel_id", r["msg_id"]), ("suggestions_channel_id", r["public_msg_id"])):
                ch = chan(key)
                if ch is not None and mid:
                    try:
                        await ch.get_partial_message(mid).delete()
                    except discord.HTTPException:
                        pass
    if rows:
        nums = ", ".join(f"#{r['id']}" for r in rows[:15]) + (" …" if len(rows) > 15 else "")
        log_event("admin", f"Deleted {len(rows)} suggestion{'s' if len(rows) != 1 else ''}: {nums}", by_id, by_name)
    return len(rows)
