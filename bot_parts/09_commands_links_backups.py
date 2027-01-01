# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ============================================================ slash commands
_GUILD = discord.Object(id=GUILD_ID)


def stamp_fixed_version(bug_id: int):
    """No longer used: the game keeps one version, so a fix is dated instead – by the maintenance (patch notes) it
    goes out in (store.mark_patched sets fixed_version to that date)."""
    return None


async def ping_critical(r, who: str):
    admin = chan("admin_channel_id")
    if admin is None:
        return
    mod = cfg("mod_channel_id")
    link = (f"\nhttps://discord.com/channels/{GUILD_ID}/{mod}/{r['msg_id']}" if mod and r["msg_id"] else "")
    try:
        ping, allow = staff_ping("admin")
        await admin.send(f"{ping} 🚨 **Critical bug #{r['id']}** – {store.bug_summary(r)} "
                         f"(marked by {who}){link}",
                         allowed_mentions=allow)
    except discord.HTTPException as exc:
        log_event("system", f"Could not send the critical-bug ping: {exc}", None, brand())


async def set_severity(r, level: Optional[str], actor_name: str, actor_id: Optional[int] = None):
    """Set (or clear) a bug's severity, update the Discord messages, ping admins for critical bugs."""
    if level not in (None, *store.SEVERITIES):
        raise ValueError("Severity must be critical, major or minor.")
    if r["severity"] == level:
        return r
    set_bug(r["id"], severity=level)
    r = get_bug(r["id"])
    await sync_bug_messages(r)
    log_event("mod", f"Bug #{r['id']} severity → {level or 'none'} by {actor_name}", actor_id, actor_name)
    if level == "critical":
        await ping_critical(r, actor_name)
    return r


@bot.tree.command(name="severity", description="Set how serious a bug is (moderators)", guild=_GUILD)
@app_commands.describe(bug="The bug number", level="How serious is it?")
@app_commands.choices(level=[app_commands.Choice(name="🚨 Critical (pings the admins)", value="critical"),
                             app_commands.Choice(name="🟠 Major", value="major"),
                             app_commands.Choice(name="🟡 Minor", value="minor"),
                             app_commands.Choice(name="No severity", value="none")])
@app_commands.guild_only()
async def severity_cmd(interaction: discord.Interaction, bug: int, level: app_commands.Choice[str]):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    r = get_bug(bug)
    if r is None:
        return await interaction.response.send_message(f"Bug #{bug} doesn't exist.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    await set_severity(r, None if level.value == "none" else level.value, interaction.user.display_name,
                       interaction.user.id)
    await interaction.followup.send(f"Bug #{bug}: severity is now **{level.name}**.", ephemeral=True)


# ------------------------------------------------- close an info ticket: save the conversation with the bug
async def close_info_ticket(r, closer, note: str = "") -> dict:
    """Save everything said and shown in the bug's ticket thread with the report (text + pictures/videos), post a copy
    under the bug in the moderator channel, close the thread and put the bug back to "waiting for a moderator"."""
    thread = bot.get_channel(r["ticket_thread_id"]) or await bot.fetch_channel(r["ticket_thread_id"])
    who = getattr(closer, "display_name", "A moderator")
    lines, files, n_msgs = [], [], 0
    async for m in thread.history(limit=1000, oldest_first=True):
        if m.author.bot and not m.attachments:
            continue                                        # the bot's own questions/reminders
        n_msgs += 1
        when = time.strftime("%Y-%m-%d %H:%M", time.gmtime(m.created_at.timestamp()))
        text = (m.clean_content or "").strip()
        names = ", ".join(a.filename for a in m.attachments)
        lines.append(f"[{when} UTC] {m.author.display_name}: {text}" + (f"  📎 {names}" if names else ""))
        files.extend(m.attachments)
    stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    head = f"— Ticket closed by {who} on {stamp} ({n_msgs} message{'s' if n_msgs != 1 else ''}) —"
    log = "\n".join([head] + lines + ([f"Note from {who}: {note}"] if note else []))
    set_bug(r["id"], ticket_log=((r["ticket_log"] + "\n\n") if r["ticket_log"] else "") + log)
    await keep_files(r["id"], files)                       # pictures/videos stay with the bug (dashboard, developers, Excel)

    # a copy under the bug in the moderator channel
    ch = chan("mod_channel_id")
    if ch is not None:
        try:
            limit = getattr(ch.guild, "filesize_limit", 25 * 1024 * 1024)
            ups = [discord.File(io.BytesIO(log.encode("utf-8")), filename=f"bug-{r['id']}-ticket.txt")]
            for a in files:
                if len(ups) >= 10:
                    break
                if a.size <= limit:
                    ups.append(await a.to_file())
            ref = ch.get_partial_message(r["msg_id"]) if r["msg_id"] else None
            await ch.send(f"🗂️ **Ticket for bug #{r['id']} closed by {who}** – {n_msgs} message{'s' if n_msgs != 1 else ''}, "
                          f"{len(files)} file{'s' if len(files) != 1 else ''} saved with the report. Back to the moderators.",
                          files=ups, reference=ref, mention_author=False, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException as exc:
            print(f"[close ticket] copy to mod channel: {exc!r}")

    # back to unhandled
    set_bug(r["id"], status="new", ticket_thread_id=None)
    record_action("bug", r["id"], "ticket_saved", getattr(closer, "id", None), who)
    log_event("mod", f"Bug #{r['id']}: ticket closed by {who} – {n_msgs} messages and {len(files)} files saved, back to the moderators",
              getattr(closer, "id", None), who)
    r = get_bug(r["id"])
    if ch is not None and r["msg_id"]:
        try:
            await ch.get_partial_message(r["msg_id"]).edit(embed=bug_embed(r, f"Ticket closed by {who} – waiting for a moderator"))
        except discord.HTTPException:
            pass
    hours = int(cfg("ticket_delete_hours") or 0)
    lg = lang_for(r["reporter_id"])
    when = int(time.time()) + hours * 3600
    try:
        await thread.send(T("info.closed_by", lg, mod=who, id=r["id"]) + (("\n-# " + T("info.deleting", lg, relative=f"<t:{when}:R>")) if hours else ""))
        await thread.edit(archived=True, locked=True)
    except discord.HTTPException:
        pass
    if hours:                                      # everything is saved with the bug – the thread itself can go
        due = _ticket_deletes()
        due[str(thread.id)] = when
        put_raw("ticket_deletes", json.dumps(due))
    await safe_refresh_board()
    return {"messages": n_msgs, "files": len(files)}


def _ticket_deletes() -> dict:
    try:
        return json.loads(get_raw("ticket_deletes") or "{}")
    except ValueError:
        return {}


async def delete_closed_tickets(now=None) -> int:
    """Delete ticket threads closed with /closebug once their time is up (Settings: 'Delete closed tickets after')."""
    due, now, n = _ticket_deletes(), now or time.time(), 0
    if not due:
        return 0
    for tid, ts in list(due.items()):
        if ts > now:
            continue
        try:
            th = bot.get_channel(int(tid)) or await bot.fetch_channel(int(tid))
            await th.delete()
            n += 1
        except discord.NotFound:
            pass                                    # already gone
        except discord.HTTPException as exc:
            if ts > now - 7 * 86400:                # keep trying for a week (e.g. missing permission), then give up
                print(f"[ticket delete] {tid}: {exc!r}")
                continue
        due.pop(tid, None)
    put_raw("ticket_deletes", json.dumps(due))
    if n:
        log_event("system", f"Deleted {n} closed ticket thread{'s' if n != 1 else ''} (saved with their bugs)", None, brand())
    return n


@bot.tree.command(name="closebug", description="Close a bug's ticket: save the conversation and pictures with the report (moderators)",
                  guild=_GUILD)
@app_commands.describe(bug="The bug number (not needed inside the ticket)", note="A short note to add (optional)")
@app_commands.guild_only()
async def closebug_cmd(interaction: discord.Interaction, bug: Optional[int] = None, note: Optional[str] = None):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    r = get_bug(bug) if bug else db.execute("SELECT * FROM bug_reports WHERE ticket_thread_id=?",
                                            (getattr(interaction.channel, "id", 0),)).fetchone()
    if r is None:
        return await interaction.response.send_message(
            f"Bug #{bug} doesn't exist." if bug else "Use this inside a bug's ticket, or give the bug number.", ephemeral=True)
    if not r["ticket_thread_id"]:
        return await interaction.response.send_message(f"Bug #{r['id']} has no open ticket.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    try:
        res = await close_info_ticket(r, interaction.user, (note or "").strip()[:500])
    except discord.HTTPException as exc:
        return await interaction.followup.send(f"I couldn't read the ticket ({exc.status}).", ephemeral=True)
    await interaction.followup.send(f"✅ Bug #{r['id']}: saved {res['messages']} messages and {res['files']} files. "
                                    "It's waiting for a moderator again.", ephemeral=True)


# ------------------------------------------------- link Discord <-> game account
@bot.tree.command(name="link", description="Link your Discord account to your in-game account", guild=_GUILD)
@app_commands.describe(uid="Your player UID (numbers only)", chief_name="Your chief name in the game")
@app_commands.guild_only()
async def link_cmd(interaction: discord.Interaction, uid: str, chief_name: str):
    await interaction.response.send_message(await do_link(interaction.user, uid, chief_name, ilang(interaction)), ephemeral=True)


@bot.tree.command(name="unlink", description="Remove the link to your in-game account", guild=_GUILD)
@app_commands.guild_only()
async def unlink_cmd(interaction: discord.Interaction):
    ok = store.delete_link(interaction.user.id)
    await interaction.response.send_message("Link removed." if ok else "You had no link.", ephemeral=True)


@bot.tree.command(name="whois", description="Look up a linked in-game account (moderators)", guild=_GUILD)
@app_commands.describe(user="A Discord user", uid="…or a player UID")
@app_commands.guild_only()
async def whois_cmd(interaction: discord.Interaction, user: Optional[discord.Member] = None, uid: Optional[str] = None):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    if bool(user) == bool(uid):
        return await interaction.response.send_message("Give either a user or a UID.", ephemeral=True)
    if user:
        lk = store.get_link(user.id)
        text = (f"{user.mention} is linked to **{lk['chief_name'] or '?'}** · UID `{lk['player_uid']}`" if lk
                else f"{user.mention} hasn't linked an in-game account.")
        n = db.execute("SELECT COUNT(*) FROM bug_reports WHERE reporter_id=?", (user.id,)).fetchone()[0]
        text += f"\nBug reports: {n}"
    else:
        rows = store.links_for_uid(store.clean_uid(uid))
        text = ("\n".join(f"<@{x['discord_id']}> · {x['chief_name'] or '?'}" for x in rows) if rows
                else "Nobody has linked that UID.")
    await interaction.response.send_message(text + "\n*Links are typed in by the players – they are not verified.*",
                                            ephemeral=True)


# ---------------------------------------------------------- reports from the website
async def submit_web_report(f: dict, files: list) -> int:
    """A report sent through the public website form. f = validated fields, files = [(name, bytes)].
    Posts it in the mod channel exactly like a Discord report. Returns the new bug number."""
    channel = chan("mod_channel_id")
    if channel is None or not cfg("web_form_enabled"):
        raise ValueError("Bug reports from the website are switched off right now.")
    cur = db.execute(
        "INSERT INTO bug_reports (reporter_id, reporter_name, text, created_at, summary, area, game_version, chief_name, "
        "player_uid, source, contact, ip_hash, steps) VALUES (?,?,?,?,?,?,?,?,?, 'web', ?, ?, ?)",
        (f.get("discord_id") or 0, f.get("discord_name"), f["description"], int(time.time()), f["title"], f["area"], f["version"],
         f["chief_name"] or None, f["uid"] or None, f["contact"] or None, f.get("ip_hash"), f.get("steps") or None))
    db.commit()
    bug_id = cur.lastrowid
    import secrets
    set_bug(bug_id, web_token=secrets.token_urlsafe(18))     # the player's private follow link (questions, status)
    store.web_msg_add(bug_id, "system", "welcome", "")         # the standard first message (shown in the player's language)
    r = get_bug(bug_id)
    try:
        try:
            msg = await channel.send(embed=bug_embed(r), files=[discord.File(io.BytesIO(d), filename=n) for n, d in files], view=DupView())
        except discord.HTTPException:
            msg = await channel.send(embed=bug_embed(r), view=DupView())      # file upload refused: still deliver the report
        set_bug(bug_id, msg_id=msg.id)
        staff_push_bug("new_bug", r)
        for emoji in [PASS_EMOJI] + ([INVESTIGATE_EMOJI] if cfg("investigate_enabled") else []) + [REJECT_EMOJI]:
            await msg.add_reaction(emoji)
    except discord.HTTPException as exc:
        db.execute("DELETE FROM bug_reports WHERE id=?", (bug_id,))
        db.commit()
        log_event("system", f"Could not deliver a website report: {exc}", None, "Website")
        raise ValueError("Sorry, the report could not be delivered. Please try again later.")
    for n, d in files:
        store.save_file(bug_id, n, d)
    who = f["chief_name"] or "an anonymous player"
    log_event("bug", f"Bug #{bug_id} submitted from the website by {who}", None, "Website")
    await safe_check_duplicate(bug_id)
    return bug_id


# ---------------------------------------------------------------- backups
async def run_backup(force: bool = False, force_drive: bool = False):
    """Copy the database to data/backups (and to the backup channel, if one is set). Returns the path or None."""
    latest = store.list_backups()
    if not force and latest and time.time() - latest[0]["ts"] < 20 * 3600:
        if drive.due():                                   # today's backup exists – just copy it to Drive
            try:
                await drive_backup(BACKUP_PATH(latest[0]["name"]))
            except drive.DriveError:
                pass
        return None
    dest = await asyncio.to_thread(store.make_backup, cfg("backup_keep_days"))   # a helper thread: the bot keeps answering
    log_event("backup", f"Backup {dest.name} created ({dest.stat().st_size // 1024} KB)", None, brand())
    ch = chan("backup_channel_id")
    if ch is not None:
        data = await asyncio.to_thread(lambda: gzip.compress(dest.read_bytes()))   # a helper thread: no pause
        if len(data) <= ch.guild.filesize_limit:
            try:
                await ch.send("💾 Daily database backup (contains player data – keep this channel private)",
                              file=discord.File(io.BytesIO(data), filename=dest.name + ".gz"))
            except discord.HTTPException as exc:
                log_event("system", f"Could not post the backup: {exc}", None, brand())
        else:
            log_event("system", "The backup is too large to post in Discord; it is kept on the server only.", None, brand())
    if force_drive or drive.due():
        try:
            await drive_backup(dest)
        except drive.DriveError:
            pass                                          # logged; the local backup is fine
    return dest


async def drive_backup(dest=None) -> str:
    """Copy a backup to Google Drive (weekly by default). Returns the file name; raises drive.DriveError."""
    dest = dest or await asyncio.to_thread(store.make_backup, cfg("backup_keep_days"))
    try:
        name = await drive.upload(dest)
    except Exception as exc:  # noqa: BLE001
        msg = str(exc) if isinstance(exc, drive.DriveError) else f"Upload failed: {exc!r}"
        drive.remember(error=msg)
        log_event("system", f"Could not copy the backup to Google Drive: {msg}", None, brand())
        raise drive.DriveError(msg)
    drive.remember(name=name)
    log_event("backup", f"Backup {name} copied to Google Drive", None, brand())
    return name


async def prune_backup_posts(days: int) -> int:
    """Deletes the bot's own backup posts in the backup channel that are older than `days`."""
    ch = chan("backup_channel_id")
    if ch is None or bot.user is None:
        return 0
    gone = 0
    before = discord.utils.utcnow() - timedelta(days=days)
    async for m in ch.history(limit=200, before=before):
        if m.author.id == bot.user.id and any(store.BACKUP_RE.match(a.filename.removesuffix(".gz")) for a in m.attachments):
            try:
                await m.delete(); gone += 1
            except discord.HTTPException:
                pass
    return gone


async def daily_cleanup():
    """Runs after the backup, so the day's backup still holds everything that is removed here."""
    days = cfg("data_keep_days")
    files = store.cleanup_files(cfg("attachment_keep_days"))
    archived = store.archive_rejected(cfg("reject_archive_days"))
    old = store.cleanup_old_data(days)
    posts = await prune_backup_posts(cfg("backup_keep_days"))
    bits = [f"{n} {what}" for n, what in ((files, "old screenshot/video file(s)"), (archived, "rejected bug(s) compacted"),
                                         (old["log"], "activity-log line(s)"), (old["web_chat"], "website chat message(s)"),
                                         (old["msg_reports"], "handled message report(s)"), (posts, "old backup post(s)")) if n]
    if bits:
        log_event("backup", "Daily clean-up: " + ", ".join(bits), None, brand())


@tasks.loop(hours=24)
async def backup_loop():
    if cfg("backups_enabled"):
        await run_step("daily backup", run_backup)
    await run_step("daily clean-up", daily_cleanup)


@backup_loop.before_loop
async def _before_backup():
    await bot.wait_until_ready()


@bot.tree.command(name="backup", description="Make a backup of the bug database now (admins)", guild=_GUILD)
@app_commands.default_permissions(administrator=True)
@app_commands.guild_only()
async def backup_cmd(interaction: discord.Interaction):
    if not is_admin(interaction.user):
        return await interaction.response.send_message("Admins only.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    dest = await run_backup(force=True)
    await interaction.followup.send(f"✅ Backup saved as `{dest.name}` on the bot's computer.", ephemeral=True)


@bot.tree.command(name="members", description="Show how many members the server has", guild=_GUILD)
@app_commands.guild_only()
async def members_cmd(interaction: discord.Interaction):
    g = interaction.guild
    e = discord.Embed(title=f"👥 {g.name}", color=0x5865F2)
    e.add_field(name="Members", value=f"**{g.member_count:,}**", inline=True)
    cached = [m for m in g.members]
    if g.chunked and len(cached) >= g.member_count - 2:        # only exact when the full member list is loaded
        now = discord.utils.utcnow()
        bots = sum(1 for m in cached if m.bot)
        e.add_field(name="Players", value=f"{len(cached) - bots:,}", inline=True)
        e.add_field(name="Bots", value=f"{bots:,}", inline=True)
        for days in (7, 30):
            n = sum(1 for m in cached if m.joined_at and (now - m.joined_at).days < days and not m.bot)
            e.add_field(name=f"Joined, last {days} days", value=f"{n:,}", inline=True)
    g30 = store.member_growth(30)
    if len(g30["items"]) >= 2 and not g30["estimated"]:
        net = g30["current"] - g30["items"][0]["members"]
        e.add_field(name="Change, last 30 days", value=f"{net:+,}  (+{g30['joined']} / −{g30['left']})", inline=True)
    await interaction.response.send_message(embed=e)
