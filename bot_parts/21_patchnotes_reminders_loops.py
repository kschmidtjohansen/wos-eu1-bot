# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ------------------------------------------------------------- patch notes
def patchnotes_embeds(bugs, title: str) -> list:
    """🛠️ Bug Fixes & Patch Notes, one "• **Topic:** what was fixed" per bug; the maintenance date in the footer."""
    def entry(x):
        topic, rest = store.patch_split(store.patch_line(x))
        return f"• **{topic}:** {rest}" if topic else f"• {rest}"
    lines = [entry(x) for x in bugs]
    chunks, cur = [], ""
    for line in lines:
        if len(cur) + len(line) + 1 > 3900:
            chunks.append(cur)
            cur = ""
        cur += line + "\n"
    chunks.append(cur)
    embeds = []
    for i, c in enumerate(chunks[:10]):
        e = discord.Embed(title=store.PATCH_HEADING if i == 0 else None, description=c.strip(), color=0x2ECC71)
        embeds.append(e)
    embeds[-1].set_footer(text=f"{title} · Thanks to everyone who reported these! · " + brand())
    return embeds


patchnotes_text = store.patchnotes_text


def default_patch_title() -> str:
    """Named after the maintenance (its date in UTC) – the game keeps one version, fixes go out in maintenances."""
    return "Maintenance fixes – " + time.strftime("%d %b %Y", time.gmtime())


async def post_launcher_text(bugs, title: str):
    """In the admin channel: the patch notes as one plain message, ready to copy into the game launcher."""
    ch = chan("admin_channel_id")
    if ch is None:
        return
    text = patchnotes_text(bugs, title)
    parts, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > 1900:
            parts.append(cur.rstrip("\n")); cur = ""
        cur += line + "\n"
    parts.append(cur.rstrip("\n"))
    await ch.send(f"📋 **{title}** – for the game launcher: long-press the message below → *Copy Text*"
                  + (f" ({len(parts)} parts)" if len(parts) > 1 else "") + ".", allowed_mentions=discord.AllowedMentions.none())
    for p in parts:
        await ch.send(p, allowed_mentions=discord.AllowedMentions.none())


async def publish_patchnotes(title: Optional[str], actor_name: str, actor_id: Optional[int] = None, now=None):
    """Post all fixed-but-unannounced bugs (from the last patch_window_hours) as patch notes. Returns (bugs, message)."""
    bugs = store.unreleased_fixed(now)
    if not bugs:
        h = cfg("patch_window_hours")
        raise ValueError("There are no fixed bugs waiting to be announced"
                         + (f" (only fixes from the last {h} hours count)." if h else "."))
    ch = chan("patchnotes_channel_id")
    if ch is None:
        raise ValueError("Choose a patch notes channel first (Channels tab).")
    title = (title or "").strip()[:100] or default_patch_title()
    msg = await ch.send(embeds=patchnotes_embeds(bugs, title))
    store.mark_patched([x["id"] for x in bugs], title, actor_name)
    await close_ready_note(actor_name, msg.jump_url)
    try:
        await partner_send("ann", lambda g: {"embeds": patchnotes_embeds(bugs, title)})
    except Exception as exc:  # noqa: BLE001
        print(f"[promoter patch notes] {exc!r}")
    try:
        await post_launcher_text(bugs, title)
    except discord.HTTPException as exc:
        print(f"[launcher text] {exc!r}")
    log_event("patch", f"Patch notes “{title}” published with {len(bugs)} fixed bug(s) by {actor_name}",
              actor_id, actor_name)
    push_soon("news", f"🩹 {title}"[:80], f"{len(bugs)} bug{'s' if len(bugs) != 1 else ''} fixed – see what changed.", "changelog.html")
    return bugs, msg


async def repost_patchnotes(pid: int, actor_name: str, actor_id: Optional[int] = None):
    """Post earlier patch notes again (e.g. the message was deleted) – the same bugs and date line; nothing is marked
    again, no launcher text, partner post or app notification."""
    row = store.get_patchnote(pid)
    if row is None:
        raise ValueError("Those patch notes don't exist any more.")
    bugs = store.patchnote_bugs(row)
    if not bugs:
        raise ValueError("The bugs in those patch notes have been deleted.")
    ch = chan("patchnotes_channel_id")
    if ch is None:
        raise ValueError("Choose a patch notes channel first (Channels tab).")
    msg = await ch.send(embeds=patchnotes_embeds(bugs, row["title"]))
    log_event("patch", f"Patch notes “{row['title']}” posted again ({len(bugs)} bug(s)) by {actor_name}", actor_id, actor_name)
    return bugs, msg


patchnotes = app_commands.Group(name="patchnotes", description="Announce fixed bugs (admins only)",
                                guild_ids=[GUILD_ID], guild_only=True,
                                default_permissions=discord.Permissions(administrator=True))


@patchnotes.command(name="preview", description="Show the patch notes that would be posted (only you see it)")
async def patchnotes_preview(interaction: discord.Interaction):
    if not is_admin(interaction.user):
        return await interaction.response.send_message("Admins only.", ephemeral=True)
    bugs = store.unreleased_fixed()
    if not bugs:
        return await interaction.response.send_message("No fixed bugs are waiting to be announced.", ephemeral=True)
    ch = chan("patchnotes_channel_id")
    await interaction.response.send_message(
        f"Would be posted in {ch.mention if ch else '**(no patch notes channel set yet)**'}:",
        embeds=patchnotes_embeds(bugs, default_patch_title()), ephemeral=True)


@patchnotes.command(name="publish", description="Post the patch notes for all bugs fixed since the last post")
@app_commands.describe(title="Title, e.g. “Update 1.4” (default: today's date)")
async def patchnotes_publish(interaction: discord.Interaction, title: Optional[str] = None):
    if not is_admin(interaction.user):
        return await interaction.response.send_message("Admins only.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    try:
        bugs, msg = await publish_patchnotes(title, interaction.user.display_name, interaction.user.id)
    except (ValueError, discord.HTTPException) as exc:
        return await interaction.followup.send(f"⚠️ {exc}", ephemeral=True)
    await interaction.followup.send(f"✅ Posted {len(bugs)} fixed bug(s): {msg.jump_url}", ephemeral=True)


bot.tree.add_command(patchnotes)


class PatchReadyView(discord.ui.View):
    """The button under "fixes ready" in the admin channel (automatic posting off): posts the patch notes now."""
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Post patch notes", emoji="🛠️", style=discord.ButtonStyle.success, custom_id="patch:post")
    async def post(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not is_admin(interaction.user):
            return await interaction.response.send_message("Admins only.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        try:
            bugs, msg = await publish_patchnotes(None, interaction.user.display_name, interaction.user.id)
        except (ValueError, discord.HTTPException) as exc:
            return await interaction.followup.send(f"⚠️ {exc}", ephemeral=True)
        try:
            await interaction.message.edit(content=interaction.message.content.split("\n")[0]
                                           + f"\n✅ Posted by {interaction.user.display_name} – {msg.jump_url}", view=None)
        except discord.HTTPException:
            pass
        await interaction.followup.send(f"✅ Posted {len(bugs)} fixed bug(s): {msg.jump_url}", ephemeral=True)


async def close_ready_note(actor_name: str, url: str):
    """Patch notes posted (any way): the "fixes ready" message in the admin channel no longer lists them or has a button."""
    ref = get_raw("patch_ready_msg")
    if not ref:
        return
    put_raw("patch_ready_msg", "")
    try:
        cid, mid = (int(x) for x in ref.split(":"))
        ch = bot.get_channel(cid)
        if ch is not None:
            await ch.get_partial_message(mid).edit(content=f"🛠️ Patch notes posted by {actor_name} – {url}", view=None)
    except (ValueError, discord.HTTPException) as exc:
        print(f"[patch ready note] {exc!r}")


async def patch_ready_note(now=None):
    """Automatic posting off: tell the admins which fixes are waiting, with a button that posts them."""
    bugs = store.unreleased_fixed(now)
    ch = chan("admin_channel_id")
    if not bugs or ch is None:
        return
    lines = [f"• {store.patch_line(x)} (#{x['id']})" for x in bugs[:15]]
    if len(bugs) > 15:
        lines.append(f"…and {len(bugs) - 15} more")
    head = (f"🛠️ **{len(bugs)} fixed bug{'s' if len(bugs) != 1 else ''} ready for patch notes** – automatic posting is off. "
            "Press the button to post them now (you can reword lines first on the staff page: Posts → Patch notes).")
    try:
        note = await ch.send((head + "\n" + "\n".join(lines))[:1990], view=PatchReadyView(), allowed_mentions=discord.AllowedMentions.none())
        put_raw("patch_ready_msg", f"{ch.id}:{note.id}")
    except discord.HTTPException as exc:
        print(f"[patch ready] {exc!r}")
        return
    log_event("patch", f"{len(bugs)} fixed bug(s) ready – admins asked to post the patch notes", None, brand())


async def patch_auto_check(now=None):
    """Every minute: at the maintenance time (UTC) post the patch notes of everything fixed since the last ones –
    once a day, only when there are fixes. If the bot was offline then, it posts when it's back (same day, within 6 h).
    With automatic posting off, the admins get a message with a "Post patch notes" button instead."""
    now = now or time.time()
    t = time.gmtime(now)
    day = time.strftime("%Y-%m-%d", t)
    start = cfg("patch_hour_utc") * 60 + cfg("patch_minute_utc")
    mins = t.tm_hour * 60 + t.tm_min
    key = "patch_auto_day" if cfg("patch_auto") else "patch_remind_day"
    if not (start <= mins < start + 360) or get_raw(key) == day:
        return
    put_raw(key, day)
    if not cfg("patch_auto"):
        await patch_ready_note(now)
        return
    if not store.unreleased_fixed(now):
        log_event("patch", f"No fixed bugs since the last patch notes – nothing posted at {cfg('patch_hour_utc'):02d}:{cfg('patch_minute_utc'):02d} UTC", None, brand())
        return
    try:
        bugs, _ = await publish_patchnotes(None, f"Automatic ({cfg('patch_hour_utc'):02d}:{cfg('patch_minute_utc'):02d} UTC)", now=now)
    except (ValueError, discord.HTTPException) as exc:
        log_event("patch", f"Automatic patch notes not posted: {exc}", None, brand())
        ch = chan("alerts_channel_id") or chan("admin_channel_id")
        if ch is not None:
            try:
                await ch.send(f"⚠️ The automatic patch notes couldn't be posted: {exc}", allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                pass


@bot.tree.command(name="codes", description="Show the active gift codes", guild=_GUILD)
@app_commands.guild_only()
async def codes_cmd(interaction: discord.Interaction):
    lg = ilang(interaction)
    if not cfg("giftcodes_enabled"):
        return await interaction.response.send_message(T("gift.off", lg), ephemeral=True)
    lk = store.get_link(interaction.user.id) if redeem_ready() else None
    await interaction.response.send_message(embed=codes_embed(lg, lk["player_uid"] if lk else None), ephemeral=True)


giftcode = app_commands.Group(name="giftcode", description="Gift codes (admins only)", guild_ids=[GUILD_ID], guild_only=True,
                              default_permissions=discord.Permissions(administrator=True))
_DUR_CHOICES = [app_commands.Choice(name=store.gift_duration_label(h), value=h or 0) for h in store.GIFT_DURATIONS]


@giftcode.command(name="add", description="Add and announce a gift code")
@app_commands.describe(code="The code players type in the game", duration="How long it works",
                       reward="What players get (optional)")
@app_commands.choices(duration=_DUR_CHOICES)
async def giftcode_add(interaction: discord.Interaction, code: str, duration: app_commands.Choice[int],
                       reward: Optional[str] = None):
    if not is_admin(interaction.user):
        return await interaction.response.send_message("Admins only.", ephemeral=True)
    try:
        r, warn = await add_gift_code(code, reward or "", duration.value or None, interaction.user.display_name, interaction.user.id)
    except ValueError as exc:
        return await interaction.response.send_message(str(exc), ephemeral=True)
    await interaction.response.send_message(f"✅ Gift code **{r['code']}** added ({duration.name})." + (f"\n⚠️ {warn}" if warn else ""),
                                            ephemeral=True)


@giftcode.command(name="remove", description="Remove a gift code (deletes its announcement)")
@app_commands.describe(code="The code to remove")
async def giftcode_remove(interaction: discord.Interaction, code: str):
    if not is_admin(interaction.user):
        return await interaction.response.send_message("Admins only.", ephemeral=True)
    r = next((x for x in store.gift_codes() if x["code"].lower() == code.strip().lower()), None)
    if r is None:
        return await interaction.response.send_message("I don't know that code.", ephemeral=True)
    await remove_gift_code(r["id"], True, interaction.user.display_name, interaction.user.id)
    await interaction.response.send_message(f"🗑️ Gift code **{r['code']}** removed.", ephemeral=True)


bot.tree.add_command(giftcode)


@bot.tree.command(name="language", description="Choose the language the bot uses with you", guild=_GUILD)
@app_commands.describe(language="Your language – or “Automatic” to follow your Discord language")
async def language_cmd(interaction: discord.Interaction, language: str):
    if language == "auto":
        store.set_user_language(interaction.user.id, None)
        lg = ilang(interaction)
        return await interaction.response.send_message(T("lang.auto", lg, name=texts.lang_name(lg)), ephemeral=True)
    if language not in store.languages():
        language = store.default_language()
    store.set_user_language(interaction.user.id, language)
    await interaction.response.send_message(T("lang.set", language, name=texts.lang_name(language)), ephemeral=True)


@language_cmd.autocomplete("language")
async def _language_ac(interaction: discord.Interaction, current: str):
    opts = [("🌍 Automatic (Discord language)", "auto")] + [(texts.lang_name(x), x) for x in store.languages()]
    return [app_commands.Choice(name=n, value=v) for n, v in opts if current.lower() in n.lower() or current.lower() == v][:25]


# --------------------------------------------------------------- reminders
def _age(seconds: float) -> str:
    h = int(seconds // 3600)
    return f"{h} h" if h < 48 else f"{h // 24} d"


async def run_reminders(now: Optional[float] = None) -> list:
    """Post one digest per channel about bugs/suggestions that have waited too long (critical bugs sooner).
    Returns the digest texts that were sent."""
    if not cfg("reminders_enabled"):
        return []
    now = now or time.time()
    crit_h = cfg("reminder_critical_hours")
    sent = []
    jobs = (("mod", "mod_channel_id", cfg("reminder_mod_hours"), "mod", MOD_OPEN, "msg_id"),
            ("admin", "admin_channel_id", cfg("reminder_admin_hours"), "admin", ADMIN_OPEN, "admin_msg_id"))
    for name, key, hours, role_id, statuses, col in jobs:
        ch = chan(key)
        if ch is None:
            continue
        marks = ",".join("?" * len(statuses))
        items = []                                   # (critical?, since, text)
        for r in db.execute(f"SELECT * FROM bug_reports WHERE status IN ({marks}) AND {col} IS NOT NULL", statuses):
            crit = r["severity"] == "critical"
            ts = store.last_change_ts(r)
            if ts and ts <= now - (crit_h if crit else hours) * 3600:
                items.append((crit, ts, f"• {'🚨 ' if crit else ''}[#{r['id']}](https://discord.com/channels/"
                                        f"{GUILD_ID}/{ch.id}/{r[col]}) {store.bug_summary(r)[:60]} – {_age(now - ts)}"))
        if name == "mod":
            for s in db.execute("SELECT * FROM suggestions WHERE status='new' AND msg_id IS NOT NULL "
                                "AND created_at IS NOT NULL AND created_at<=?", (now - hours * 3600,)):
                items.append((False, s["created_at"], f"• 💡 [Suggestion #{s['id']}](https://discord.com/channels/"
                              f"{GUILD_ID}/{ch.id}/{s['msg_id']}) – {_age(now - s['created_at'])}"))
        if not items:
            continue
        gap = (crit_h if any(i[0] for i in items) else hours) * 3600     # critical bugs are reminded sooner
        if now - float(get_raw(f"reminder_{name}_ts") or 0) < gap:
            continue
        items.sort(key=lambda i: (not i[0], i[1]))
        lines = [t for _, _, t in items[:10]] + ([f"…and {len(items) - 10} more"] if len(items) > 10 else [])
        ping, allow = staff_ping(role_id)
        text = (f"{ping} ⏰ **{len(items)} item(s) are waiting for you**\n" + "\n".join(lines))[:1990]
        try:
            await ch.send(text, allowed_mentions=allow)
        except discord.HTTPException as exc:
            log_event("system", f"Could not send a reminder: {exc}", None, brand())
            continue
        put_raw(f"reminder_{name}_ts", str(now))
        log_event("system", f"Reminder sent in the {name} channel ({len(items)} item(s))", None, brand())
        sent.append(text)
    return sent


@tasks.loop(minutes=30)
async def reminder_loop():
    await run_step("reminders", run_reminders)
    await run_step("staff notifications: deadlines", staff_push_due_check)
    await run_step("known issues (auto)", auto_known)
    await run_step("promoter servers check", partner_check)
    await run_step("honeypot warning", honeypot_notice_refresh)          # someone deleted the warning? put it back
    await run_step("delete closed tickets", delete_closed_tickets)


@reminder_loop.before_loop
async def _before_reminders():
    await bot.wait_until_ready()



@bot.tree.error
async def _on_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.CommandOnCooldown):
        return await _reply_error(interaction, f"⏳ Slow down – try again in {int(error.retry_after) + 1} s.")
    if isinstance(error, (app_commands.CheckFailure, app_commands.MissingPermissions)):
        return await _reply_error(interaction, "You can't use this command.")
    name = interaction.command.qualified_name if interaction.command else "?"
    await _ui_error(f"/{name}", interaction, error)


for _loop in (reminder_loop, backup_loop, schedule_loop, gift_loop, log_loop):
    # a loop must never stop for good: anything that slips through is recorded and the loop carries on
    _loop.add_exception_type(Exception)
