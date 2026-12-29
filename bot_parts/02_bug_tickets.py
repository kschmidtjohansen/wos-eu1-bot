# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ------------------------------------------- player: bug ticket (private thread)
def questions_embed(edit: bool = False, kind: str = "bug", lang: Optional[str] = None) -> discord.Embed:
    if kind == "suggestion":
        return discord.Embed(title=T("sug.title_edit" if edit else "sug.title", lang),
                             description=T("sug.body", lang, max=cfg("suggestion_max_length")), color=0xFEE75C)
    e = discord.Embed(title=T("bug.title_edit" if edit else "bug.title", lang),
                      description=T("bug.body", lang, again=T("bug.again", lang) if edit else ""), color=0x5865F2)
    e.add_field(name=T("bug.template_name", lang), value=f"```\n{T('bug.template', lang)}\n```", inline=False)
    return e


def preview_embed(text: str, atts, t=None, lang: Optional[str] = None) -> discord.Embed:
    e = discord.Embed(title=T("pv.title", lang), description=text or T("pv.no_text", lang), color=0xFEE75C)
    if t is not None and t["kind"] == "bug":
        e.add_field(name=T("pv.f_title", lang), value=t["title"] or T("pv.f_title_missing", lang), inline=False)
        e.add_field(name=T("pv.f_area", lang), value=t["area"] or T("pv.f_area_missing", lang), inline=True)
        if t["game_version"]:                          # older tickets only – the game keeps one version
            e.add_field(name=T("pv.f_version", lang), value=t["game_version"], inline=True)
        e.add_field(name=T("pv.f_chief", lang), value=f"{t['chief_name'] or '–'} · {t['player_uid'] or '–'}", inline=True)
        if "steps" in t.keys() and t["steps"]:
            e.add_field(name=T("pv.f_steps", lang), value=t["steps"][:1000], inline=False)
    if atts:
        e.add_field(name=T("pv.f_files", lang), value="\n".join(f"📎 {a.filename}" for a in atts)[:1000], inline=False)
    e.set_footer(text=T("pv.footer", lang))
    return e


async def refresh_preview(thread, thread_id: int):
    """Re-draw the preview after the player changed the area or details."""
    t = get_ticket(thread_id)
    if t is None or t["state"] != "preview" or not t["preview_msg_id"] or not t["draft_msg_id"]:
        return
    try:
        draft = await thread.fetch_message(t["draft_msg_id"])
        await thread.get_partial_message(t["preview_msg_id"]).edit(
            embed=preview_embed(draft.content.strip(), draft.attachments, t, lang_for(t["user_id"])))
    except discord.HTTPException:
        pass


async def close_ticket(thread: discord.Thread, keep: bool = False):
    """Mark ticket closed and remove the thread (or archive+lock it if keep=True)."""
    set_ticket(thread.id, closed=1)
    if not keep:
        try:
            await thread.delete()
            return
        except discord.HTTPException:
            pass
    try:
        await thread.edit(archived=True, locked=True)
    except discord.HTTPException:
        pass


async def get_open_ticket_thread(user_id: int) -> Optional[discord.Thread]:
    """The player's open ticket thread, or None (stale tickets are cleaned up)."""
    row = db.execute("SELECT * FROM tickets WHERE user_id=? AND closed=0", (user_id,)).fetchone()
    if row is None:
        return None
    try:
        thread = await bot.fetch_channel(row["thread_id"])
    except discord.HTTPException:          # deleted by someone
        set_ticket(row["thread_id"], closed=1)
        return None
    if getattr(thread, "archived", False):  # went idle and was archived
        await close_ticket(thread)
        return None
    return thread


def report_gate(member, kind: str, lg: Optional[str]) -> Optional[str]:
    """Why this player can't report right now (blocked, switched off, cooldown…), or None."""
    blk = store.get_block(member.id)
    if blk:
        when = T("open.until", lg, time=f"<t:{blk['until']}:f>") if blk["until"] else ""
        return T("open.blocked", lg, until=when)
    if not cfg("bugs_enabled" if kind == "bug" else "suggestions_enabled"):
        return T("open.bugs_off" if kind == "bug" else "open.sugs_off", lg)
    if chan("mod_channel_id") is None:
        return T("open.not_setup", lg)
    cooldown = cfg("report_cooldown_minutes") if kind == "bug" else 0
    if cooldown:
        last = db.execute("SELECT MAX(created_at) AS m FROM bug_reports WHERE reporter_id=?",
                          (member.id,)).fetchone()["m"]
        if last and time.time() - last < cooldown * 60:
            wait = math.ceil((cooldown * 60 - (time.time() - last)) / 60)
            return T("open.cooldown", lg, minutes=wait)
    return None


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


async def allow_thread_talk(channel, member) -> bool:
    """Threads take their permissions from the channel they're in. In a read-only report channel players can't write in
    their own ticket unless the channel allows "Send Messages in Threads". Turn that on for everyone (they still can't
    write in the channel itself, can't start threads, and only see private threads they were added to)."""
    try:
        if channel.permissions_for(member).send_messages_in_threads:
            return True
        everyone = channel.guild.default_role
        ow = channel.overwrites_for(everyone)
        ow.send_messages_in_threads = True
        await channel.set_permissions(everyone, overwrite=ow, reason="Players must be able to write in their bug tickets")
        log_event("system", f"Allowed “Send Messages in Threads” in #{channel.name} so players can write in their tickets", None, brand())
        return channel.permissions_for(member).send_messages_in_threads
    except (discord.HTTPException, AttributeError, TypeError) as exc:
        print(f"[ticket perms] {exc!r}")
        return False


async def open_ticket(member: discord.Member, channel: discord.TextChannel, kind: str = "bug"):
    lg = lang_for(member.id)

    async def tell(msg: str):
        await channel.send(f"{member.mention} {msg}", delete_after=15)

    why = report_gate(member, kind, lg)
    if why:
        return await tell(why)
    existing = await get_open_ticket_thread(member.id)
    if existing:
        return await tell(T("open.exists", lg, ticket=existing.mention))

    thread = await channel.create_thread(
        name=f"{'bug' if kind == 'bug' else 'idea'}-{member.display_name}"[:90],
        type=discord.ChannelType.private_thread,
        invitable=False, auto_archive_duration=1440,
    )
    await thread.add_user(member)
    await allow_thread_talk(channel, member)
    db.execute("INSERT INTO tickets (thread_id, user_id, kind) VALUES (?,?,?)", (thread.id, member.id, kind))
    db.commit()
    log_event("ticket", f"{member.display_name} opened a {kind} ticket", member.id, member.display_name)
    if kind == "bug":
        link = store.get_link(member.id)
        set_ticket(thread.id, game_version=None,
                   chief_name=link["chief_name"] if link else None, player_uid=link["player_uid"] if link else None)
    view = DetailsView(lg) if kind == "bug" else (LangView(lg) if len(store.languages()) > 1 else None)
    await thread.send(content=member.mention, embed=questions_embed(kind=kind, lang=lg), view=view)
    await channel.send(f"{member.mention} {T('open.ready', lg, ticket=thread.mention)}", delete_after=15)


async def handle_ticket_message(message: discord.Message):
    """The player sent their answers (or a new version) in the ticket -> show a preview."""
    t = get_ticket(message.channel.id)
    if t is None or t["closed"] or message.author.id != t["user_id"]:
        return
    if t["state"] not in ("waiting", "preview"):
        return
    text = message.content.strip()
    if not text and not message.attachments:
        return
    # a newer message replaces the previous preview
    if t["preview_msg_id"]:
        try:
            await message.channel.get_partial_message(t["preview_msg_id"]).edit(view=None)
        except discord.HTTPException:
            pass
    lg = lang_for(message.author.id)
    preview = await message.reply(embed=preview_embed(text, message.attachments, t, lg),
                                  view=PreviewView(lg), mention_author=False)
    set_ticket(message.channel.id, state="preview", draft_msg_id=message.id,
               preview_msg_id=preview.id)


async def _owner_guard(interaction: discord.Interaction) -> bool:
    t = get_ticket(interaction.channel_id)
    lg = ilang(interaction)
    if t is None or t["closed"]:
        msg = T("guard.closed", lg)
    elif interaction.user.id != t["user_id"]:
        msg = T("guard.owner", lg)
    else:
        return True
    await interaction.response.send_message(msg, ephemeral=True)
    return False


class DetailsModal(discord.ui.Modal, title="Bug details"):
    """Title, chief name, UID and version – built per player so it is in their language."""

    def __init__(self, t, lang: Optional[str] = None):
        super().__init__(title=T("modal.title", lang)[:45])
        self.lang = lang
        required = bool(cfg("ticket_details_required"))
        self.title_in = discord.ui.TextInput(placeholder=T("modal.short_ph", lang)[:100], max_length=100,
                                             min_length=5 if required else None, required=required, default=t["title"])
        self.chief = discord.ui.TextInput(required=False, max_length=50, default=t["chief_name"])
        self.uid = discord.ui.TextInput(required=False, max_length=20, default=t["player_uid"])
        self.steps = discord.ui.TextInput(style=discord.TextStyle.paragraph, required=False, max_length=800,
                                          placeholder=T("modal.steps_ph", lang)[:100], default=t["steps"] if "steps" in t.keys() else None)
        for key, item in (("modal.short", self.title_in), ("modal.chief", self.chief), ("modal.uid", self.uid), ("modal.steps", self.steps)):
            self.add_item(discord.ui.Label(text=T(key, lang)[:45], component=item))

    async def on_submit(self, interaction: discord.Interaction):
        try:
            uid = store.clean_uid(str(self.uid))
        except ValueError:
            return await interaction.response.send_message(T("modal.uid_bad", self.lang), ephemeral=True)
        set_ticket(interaction.channel_id, title=str(self.title_in).strip() or None,
                   chief_name=str(self.chief).strip() or None, player_uid=uid or None, steps=str(self.steps).strip() or None)
        lg = self.lang
        text = T("modal.saved", lg)
        similar = store.similar_bugs(str(self.title_in), area=None)
        if similar:
            text += ("\n\n" + T("modal.similar", lg) + "\n"
                     + "\n".join(f"• {s['title']} – *{T('st.' + s['status'], lg)}*"
                                  + (T("modal.similar_fixed", lg, version=s["fixed_in"]) if s["fixed_in"] else "") for s in similar)
                     + "\n" + T("modal.similar_tail", lg))
        await interaction.response.send_message(text, ephemeral=True)
        await refresh_preview(interaction.channel, interaction.channel_id)


class DetailsView(discord.ui.View):
    """Area menu + 'Add details' button under the questions (persistent across restarts)."""

    def __init__(self, lang: Optional[str] = None):
        super().__init__(timeout=None)
        areas = store.area_list()[:25] or ["Other"]
        self.area.options = [discord.SelectOption(label=a) for a in areas]
        self.area.placeholder = T("bug.area_ph", lang)[:150]
        self.details.label = T("bug.details_btn", lang)[:80]
        if len(store.languages()) > 1 or lang is None:      # lang None = the copy registered for restarts
            self.add_item(LangSelect(lang))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await _owner_guard(interaction)

    @discord.ui.select(placeholder="Where is the problem? (area)", custom_id="ticket:area",
                       options=[discord.SelectOption(label="Other")])
    async def area(self, interaction: discord.Interaction, select: discord.ui.Select):
        value, lg = select.values[0], ilang(interaction)
        if value not in store.area_list():
            return await interaction.response.send_message(T("bug.area_gone", lg), ephemeral=True)
        set_ticket(interaction.channel_id, area=value)
        await interaction.response.send_message(T("bug.area_set", lg, area=value), ephemeral=True)
        await refresh_preview(interaction.channel, interaction.channel_id)

    @discord.ui.button(label="Add details", style=discord.ButtonStyle.secondary, custom_id="ticket:details")
    async def details(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(DetailsModal(get_ticket(interaction.channel_id), ilang(interaction)))


class LangSelect(discord.ui.Select):
    """🌍 Language menu under the ticket questions: re-writes the ticket in the chosen language."""

    def __init__(self, lang: Optional[str] = None):
        langs = store.languages()
        cur = lang or store.default_language()
        super().__init__(custom_id="ticket:lang", placeholder=T("open.language", lang)[:150], row=2,
                         options=[discord.SelectOption(label=texts.lang_name(x), value=x, default=(x == cur)) for x in langs[:25]])

    async def callback(self, interaction: discord.Interaction):
        t = get_ticket(interaction.channel_id)
        lg0 = ilang(interaction)
        if t is None or t["closed"] or interaction.user.id != t["user_id"]:
            return await interaction.response.send_message(T("guard.owner" if t else "guard.closed", lg0), ephemeral=True)
        lg = self.values[0] if self.values[0] in store.languages() else store.default_language()
        store.set_user_language(interaction.user.id, lg)
        view = DetailsView(lg) if t["kind"] == "bug" else LangView(lg)
        await interaction.response.edit_message(embed=questions_embed(kind=t["kind"], lang=lg), view=view)
        await interaction.followup.send(T("open.language_set", lg), ephemeral=True)
        await refresh_preview(interaction.channel, interaction.channel_id)


class LangView(discord.ui.View):
    """Only the language menu (suggestion tickets)."""

    def __init__(self, lang: Optional[str] = None):
        super().__init__(timeout=None)
        self.add_item(LangSelect(lang))


class PreviewView(discord.ui.View):
    """Submit / Edit / Delete buttons under the preview (persistent across restarts)."""

    def __init__(self, lang: Optional[str] = None):
        super().__init__(timeout=None)
        self.submit.label, self.edit.label, self.delete.label = (T("pv.submit", lang)[:80], T("pv.edit", lang)[:80],
                                                                 T("pv.delete", lang)[:80])

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        t = get_ticket(interaction.channel_id)
        lg = ilang(interaction)
        if t is None or t["closed"]:
            msg = T("guard.closed", lg)
        elif interaction.user.id != t["user_id"]:
            msg = T("guard.owner", lg)
        elif t["state"] != "preview" or t["preview_msg_id"] != interaction.message.id:
            msg = T("guard.outdated", lg)
        else:
            return True
        await interaction.response.send_message(msg, ephemeral=True)
        return False

    @discord.ui.button(label="Submit", style=discord.ButtonStyle.success, custom_id="ticket:submit")
    async def submit(self, interaction: discord.Interaction, button: discord.ui.Button):
        t = get_ticket(interaction.channel_id)
        lg = ilang(interaction)
        if t["kind"] == "bug" and cfg("ticket_details_required"):
            missing = [T(x, lg) for x, v in (("sub.need_area", t["area"]), ("sub.need_title", t["title"])) if not v]
            if missing:
                return await interaction.response.send_message(T("sub.need", lg, missing=T("sub.and", lg).join(missing)),
                                                               ephemeral=True)
        set_ticket(t["thread_id"], state="submitting")   # blocks double clicks
        await interaction.response.defer()
        thread = interaction.channel
        if store.get_block(interaction.user.id):
            set_ticket(t["thread_id"], state="preview")
            await thread.send(T("sub.blocked", lg))
            return
        try:
            draft = await thread.fetch_message(t["draft_msg_id"])
        except discord.NotFound:
            set_ticket(t["thread_id"], state="waiting")
            await interaction.message.edit(view=None)
            await thread.send(T("sub.lost", lg))
            return

        name = interaction.user.display_name
        if t["kind"] == "suggestion":
            text = draft.content.strip()
            if not text:
                set_ticket(t["thread_id"], state="preview")
                await thread.send(T("sub.sug_text", lg))
                return
            if len(text) > cfg("suggestion_max_length"):
                set_ticket(t["thread_id"], state="waiting")
                await interaction.message.edit(view=None)
                await thread.send(T("sub.sug_long", lg, length=len(text), max=cfg("suggestion_max_length")))
                return
            try:
                s = await submit_suggestion(interaction.user, text)
            except (NotConfigured, discord.HTTPException) as exc:
                set_ticket(t["thread_id"], state="preview")
                await thread.send(T("sub.sug_fail", lg))
                log_event("system", f"Could not deliver a suggestion from {name}: {exc}",
                          interaction.user.id, name)
                return
            log_event("suggestion", f"Suggestion #{s['id']} submitted by {name}", interaction.user.id, name)
            done = interaction.message.embeds[0]
            done.title = T("sub.sug_done_title", lg, id=s["id"])
            done.colour = discord.Colour(0x57F287)
            await interaction.message.edit(embed=done, view=None)
            await thread.send(T("sub.sug_done", lg, id=s["id"]))
            await asyncio.sleep(5)
            await close_ticket(thread, keep=not cfg("delete_ticket_on_close"))
            return
        try:
            r, used_links = await submit_bug(interaction.user, draft.content.strip(), draft.attachments[:4], t)
        except (NotConfigured, discord.HTTPException) as exc:
            set_ticket(t["thread_id"], state="preview")  # let them press Submit again
            await thread.send(T("sub.bug_fail", lg))
            log_event("system", f"Could not deliver a bug report from {name}: {exc}",
                      interaction.user.id, name)
            return
        log_event("bug", f"Bug #{r['id']} submitted by {name}", interaction.user.id, name)
        await safe_check_duplicate(r["id"])

        done = interaction.message.embeds[0]
        done.title = T("sub.bug_done_title", lg, id=r["id"])
        done.colour = discord.Colour(0x57F287)
        await interaction.message.edit(embed=done, view=None)
        await thread.send(T("sub.bug_done", lg, id=r["id"]))
        await asyncio.sleep(5)
        await close_ticket(thread, keep=used_links or not cfg("delete_ticket_on_close"))

    @discord.ui.button(label="Edit", style=discord.ButtonStyle.primary, custom_id="ticket:edit")
    async def edit(self, interaction: discord.Interaction, button: discord.ui.Button):
        t = get_ticket(interaction.channel_id)
        set_ticket(t["thread_id"], state="waiting")
        previous = ""
        if interaction.message.embeds:
            previous = interaction.message.embeds[0].description or ""
        lg = ilang(interaction)
        if previous in ("*(no text)*", T("pv.no_text", lg)):
            previous = ""
        await interaction.response.edit_message(view=None)
        embeds = [questions_embed(edit=True, kind=t['kind'], lang=lg)]
        if previous:
            safe = previous.replace("```", "`​``")[:4000]
            embeds.append(discord.Embed(
                title=T("pv.previous", lg),
                description=f"```\n{safe}\n```", color=0x99AAB5))
        await interaction.channel.send(embeds=embeds)

    @discord.ui.button(label="Delete", style=discord.ButtonStyle.danger, custom_id="ticket:delete")
    async def delete(self, interaction: discord.Interaction, button: discord.ui.Button):
        t = get_ticket(interaction.channel_id)
        set_ticket(t["thread_id"], state="closing")
        await interaction.response.send_message(T("sub.discarded", ilang(interaction)))
        log_event("ticket", f"{interaction.user.display_name} discarded their {t['kind']} draft",
                  interaction.user.id, interaction.user.display_name)
        await asyncio.sleep(3)
        await close_ticket(interaction.channel)
