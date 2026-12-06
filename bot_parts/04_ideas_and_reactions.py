# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ---------------------------------------------------- player: suggestion flow
async def submit_suggestion(member: discord.Member, text: str, via: Optional[int] = None):
    """Store the suggestion and post it in the mod channel for moderators to handle (via = promoter server it came from)."""
    channel = chan("mod_channel_id")
    if channel is None:
        raise NotConfigured("mod channel")
    cur = db.execute("INSERT INTO suggestions (author_id, text, created_at, author_name, via_guild) VALUES (?,?,?,?,?)",
                     (member.id, text, int(time.time()), member.display_name, via))
    db.commit()
    sid = cur.lastrowid
    try:
        msg = await channel.send(embed=suggestion_embed(store.get_suggestion(sid)), view=TranslateView())
    except discord.HTTPException:
        db.execute("DELETE FROM suggestions WHERE id=?", (sid,))
        db.commit()
        raise
    db.execute("UPDATE suggestions SET msg_id=? WHERE id=?", (msg.id, sid))
    db.commit()
    for e in (SUGGEST_ACCEPT_EMOJI, SUGGEST_REJECT_EMOJI):
        try:
            await msg.add_reaction(e)
        except discord.HTTPException:
            pass
    return store.get_suggestion(sid)


# --------------------------------------------------------- reaction handlers
async def handle_panel(payload: discord.RawReactionActionEvent, emoji: str):
    channel = bot.get_channel(payload.channel_id)
    member = payload.member
    # remove the player's reaction so the button can be pressed again
    try:
        await channel.get_partial_message(payload.message_id).remove_reaction(payload.emoji, member)
    except discord.HTTPException:
        pass
    if member is None:
        return

    await open_ticket(member, channel, "bug" if emoji == BUG_EMOJI else "suggestion")


async def handle_mod(payload: discord.RawReactionActionEvent, emoji: str):
    channel = bot.get_channel(payload.channel_id)
    partial = channel.get_partial_message(payload.message_id)
    r = get_bug_by_msg(payload.message_id)
    if r is None:
        return
    # always remove the mod's reaction: the bot's own reactions act as buttons
    try:
        await partial.remove_reaction(payload.emoji, discord.Object(id=payload.user_id))
    except discord.HTTPException:
        pass

    member = payload.member
    if member is None or not is_mod(member) or r["status"] not in MOD_OPEN:
        return
    msg = await partial.fetch()
    who = member.display_name

    if emoji == PASS_EMOJI:
        admin = chan("admin_channel_id")
        if admin is None:
            await channel.send("⚠️ The admin channel isn't selected yet – set it on the dashboard "
                               "before passing bugs on.", delete_after=15)
            return
        set_bug(r["id"], status="passed")
        record_action("bug", r["id"], "passed", member.id, who)
        r = get_bug(r["id"])
        staff_push_bug("admin_queue", r)
        note = f"Passed by {who}"
        try:
            files = [await a.to_file() for a in msg.attachments]
            admin_msg = await admin.send(embed=bug_embed(r, note), files=files, view=DupView())
        except discord.HTTPException:
            admin_msg = await admin.send(embed=bug_embed(r, note), view=DupView())
        set_bug(r["id"], admin_msg_id=admin_msg.id)
        for e in (ADMIN_INVESTIGATING_EMOJI, ADMIN_FIXED_EMOJI, ADMIN_REJECT_EMOJI):
            await admin_msg.add_reaction(e)
        await msg.edit(embed=bug_embed(r, note))
        await msg.clear_reactions()
        log_event("mod", f"Bug #{r['id']} passed to admins by {who}", member.id, who)
        if r["severity"] == "critical":
            await ping_critical(r, who)
        await dm_t(r["reporter_id"], "dm.passed", id=r["id"], bug=r)

    elif emoji == REJECT_EMOJI:
        await prompt_reason(channel, "bug", r["id"], member, "rejected")

    elif emoji == INVESTIGATE_EMOJI:
        if not cfg("investigate_enabled"):
            return
        async def say(text, secs):
            await channel.send(text, delete_after=secs)
        await open_info_ticket(r, member, channel, msg, say)


async def ticket_from_dashboard(bug_id: int, user_id) -> dict:
    """The dashboard's "Ask the player (ticket)" button: the same as 🔍 on the mod message, opened by the logged-in moderator."""
    r = get_bug(bug_id)
    if r is None:
        raise ValueError("That bug doesn't exist.")
    if r["status"] not in MOD_OPEN:
        raise ValueError("Tickets can only be opened while the bug is waiting for a moderator.")
    if not r["reporter_id"]:
        return await web_ticket_open(r, user_id)
    g = bot.get_guild(GUILD_ID)
    member = None
    if user_id and g is not None:
        member = g.get_member(int(user_id))
        if member is None:
            try:
                member = await g.fetch_member(int(user_id))
            except discord.HTTPException:
                member = None
    if member is None:
        raise ValueError("Log in to the dashboard with Discord to open a ticket – it adds you to the thread.")
    channel = chan("mod_channel_id")
    if channel is None or not r["msg_id"]:
        raise ValueError("The moderator channel isn't set, or this bug has no message there.")
    problems = []

    async def say(text, secs):
        problems.append(text)
        try:
            await channel.send(text, delete_after=secs)
        except discord.HTTPException:
            pass
    thread = await open_info_ticket(r, member, channel, channel.get_partial_message(r["msg_id"]), say)
    if thread is None:
        raise ValueError(re.sub(r"<@!?\d+>\s*", "", problems[-1] if problems else "The ticket couldn't be opened.").lstrip("🔍 "))
    return {"ok": True, "thread": thread.jump_url, "warnings": [re.sub(r"<@!?\d+>\s*", "", x) for x in problems]}
