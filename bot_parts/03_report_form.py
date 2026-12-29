# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ------------------------------------------- player: report form (buttons on the panel)
def split_who(text: str):
    """'Ragnar 123456789' -> ('Ragnar', '123456789'). Raises ValueError for a UID that isn't a number."""
    import re as _re
    text = (text or "").strip()
    m = _re.search(r"(?<!\w)\d[\d\s]{2,24}\d(?!\w)", text)
    uid = store.clean_uid(m.group(0)) if m else ""
    name = (text[:m.start()] + text[m.end():]).strip(" ,;·-/|") if m else text
    if not m and _re.search(r"\d{4,}", text):
        raise ValueError("uid")
    return name[:50] or None, uid or None


class BugFormModal(discord.ui.Modal):
    """The whole bug report in one form: area, title, what happened, chief/UID and screenshots."""

    def __init__(self, lg: Optional[str], link=None):
        super().__init__(title=T("form.bug_title", lg)[:45], timeout=1800)
        self.lg = lg
        areas = store.area_list()[:25] or ["Other"]
        required = bool(cfg("ticket_details_required"))
        self.area = discord.ui.Select(placeholder=T("form.area_ph", lg)[:150], required=required, min_values=1 if required else 0,
                                      options=[discord.SelectOption(label=a) for a in areas])
        self.title_in = discord.ui.TextInput(placeholder=T("form.title_ph", lg)[:100], max_length=100,
                                             min_length=5 if required else None, required=required)
        self.desc = discord.ui.TextInput(style=discord.TextStyle.paragraph, min_length=10, max_length=1800,
                                         default=T("form.desc_tpl", lg))       # "What happened:" + "Steps to make it happen:"
        who = " ".join(x for x in ((link["chief_name"] if link else None), (link["player_uid"] if link else None)) if x)
        self.who = discord.ui.TextInput(placeholder=T("form.who_ph", lg)[:100], required=False, max_length=80, default=who or None)
        self.files = discord.ui.FileUpload(required=False, min_values=0, max_values=4)
        self.add_item(discord.ui.Label(text=T("form.area", lg)[:45], component=self.area))
        self.add_item(discord.ui.Label(text=T("form.title", lg)[:45], component=self.title_in))
        self.add_item(discord.ui.Label(text=T("form.desc", lg)[:45], description=T("form.desc_hint", lg)[:100], component=self.desc))
        self.add_item(discord.ui.Label(text=T("form.who", lg)[:45], component=self.who))
        self.add_item(discord.ui.Label(text=T("form.files", lg)[:45], description=T("form.files_hint", lg)[:100], component=self.files))

    async def on_submit(self, interaction: discord.Interaction):
        lg = self.lg
        try:
            chief, uid = split_who(str(self.who.value or ""))
        except ValueError:
            return await interaction.response.send_message(T("form.uid_bad", lg), ephemeral=True)
        title = str(self.title_in.value or "").strip()
        if cfg("ticket_details_required") and len(title) < 5:
            return await interaction.response.send_message(T("form.need_title", lg), ephemeral=True)
        text, steps = store.split_steps(str(self.desc.value))
        if len(text or steps or "") < 10:
            return await interaction.response.send_message(T("form.need_desc", lg), ephemeral=True)
        report = {"title": title or None, "area": (self.area.values or [None])[0], "game_version": None,
                  "chief_name": chief, "player_uid": uid, "text": text or steps, "steps": steps if text else None,
                  "files": list(self.files.values)[:4],
                  "via_guild": interaction.guild_id if interaction.guild_id and interaction.guild_id != GUILD_ID else None}
        await interaction.response.defer(ephemeral=True, thinking=True)
        matches, hashes = [], []
        for att in report["files"]:
            try:
                if (att.content_type or "").startswith("image/") and (att.size or 0) <= 8_000_000:
                    h = store.image_hash_bytes(await att.read())
                    if h is not None:
                        hashes.append(h)
            except Exception:  # noqa: BLE001 – a screenshot we can't read just isn't compared
                pass
        try:
            en, _ = await english_for_match(title, report["text"])
            matches = store.match_draft(title, report["text"], report["area"], interaction.user.id, hashes,
                                        english=en if en and en != "-" else None)
        except Exception as exc:  # noqa: BLE001 – never block a report because of the check
            print(f"[match draft] {exc!r}")
        if matches:
            return await interaction.edit_original_response(content=match_text(matches, lg), view=MatchView(lg, report, matches))
        await interaction.edit_original_response(content=T("form.sending", lg))
        await send_form_report(interaction, report, lg)


def match_text(matches, lg) -> str:
    lines = []
    for r, _ in matches:
        line = f"• **#{r['id']}** {store.bug_summary(r)[:90]} – "
        if r["status"] == "fixed":
            line += T("form.match_fixed", lg, version=T("modal.similar_fixed", lg, version=r["fixed_version"]) if r["fixed_version"] else "")
        else:
            line += f"*{T('st.' + r['status'], lg)}*"
        lines.append(line)
    return _cap(T("form.match", lg) + "\n" + "\n".join(lines) + "\n\n" + T("form.match_tail", lg))


class MatchButton(discord.ui.Button):
    def __init__(self, lg, bug_id: int, owner):
        super().__init__(style=discord.ButtonStyle.success, label=T("form.match_btn", lg, id=bug_id)[:80], row=0)
        self.lg, self.bug_id, self.owner = lg, bug_id, owner

    async def callback(self, interaction: discord.Interaction):
        r = get_bug(self.bug_id)
        if r is None or r["duplicate_of"] or r["status"] not in store.OPEN_STATUSES:
            return await interaction.response.edit_message(content=T("board.gone", self.lg), view=self.owner)
        store.add_vote(r["id"], interaction.user.id)
        n = store.vote_count(r["id"])
        await interaction.response.edit_message(content=T("board.voted", self.lg, n=n, id=r["id"]), view=None)
        log_event("bug", f"{interaction.user.display_name} also has bug #{r['id']} – no new report needed ({n} affected)",
                  interaction.user.id, interaction.user.display_name)
        self.owner.stop()
        await sync_bug_messages(r)
        await auto_known(r["id"])
        await safe_refresh_board()


class MatchView(discord.ui.View):
    """'Is it one of these?' before a report is sent: 👍 on a matching open bug instead of a new ticket."""

    def __init__(self, lg, report, matches):
        super().__init__(timeout=900)
        self.lg, self.report = lg, report
        for r, _ in matches:
            if r["status"] in store.OPEN_STATUSES:
                self.add_item(MatchButton(lg, r["id"], self))
        self.send.label, self.drop.label = T("form.different", lg)[:80], T("form.cancel", lg)[:80]

    @discord.ui.button(style=discord.ButtonStyle.primary, label="Mine is different – send", row=1)
    async def send(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content=T("form.sending", self.lg), view=None)
        await send_form_report(interaction, self.report, self.lg)
        self.stop()

    @discord.ui.button(style=discord.ButtonStyle.secondary, label="Don't send", row=1)
    async def drop(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content=T("form.cancelled", self.lg), view=None)
        self.stop()


async def send_form_report(interaction: discord.Interaction, report: dict, lg: Optional[str]):
    """Post a report from the form in the mod channel and tell the player (edits the ephemeral reply)."""
    member = interaction.user
    why = report_gate(member, "bug", lg)
    if why:
        return await interaction.edit_original_response(content=_cap(why), view=None)
    try:
        r, _ = await submit_bug(member, report["text"], report["files"], report)
    except (NotConfigured, discord.HTTPException) as exc:
        log_event("system", f"Could not deliver a bug report from {member.display_name}: {exc}", member.id, member.display_name)
        return await interaction.edit_original_response(content=T("sub.bug_fail", lg).replace("**Submit**", "**" + T("form.bug_btn", lg) + "**"), view=None)
    log_event("bug", f"Bug #{r['id']} submitted by {member.display_name} (form)", member.id, member.display_name)
    done = T("form.bug_done", lg, id=r["id"])
    if await safe_check_duplicate(r["id"]) == "auto":
        dup = get_bug(r["id"])
        done = T("form.bug_dup", lg, id=r["id"], original=dup["duplicate_of"])
    if report.get("player_uid") and store.get_link(member.id) is None:
        try:
            store.set_link(member.id, report["player_uid"], report.get("chief_name") or "")
            log_event("link", f"{member.display_name} linked to UID {report['player_uid']} (from a bug report)",
                      member.id, member.display_name)
            done += "\n" + T("link.saved", lg)
            start_redeem()
        except ValueError:
            pass
    await interaction.edit_original_response(content=done, view=None)


class IdeaFormModal(discord.ui.Modal):
    def __init__(self, lg: Optional[str]):
        super().__init__(title=T("form.idea_title", lg)[:45], timeout=1800)
        self.lg = lg
        self.idea = discord.ui.TextInput(style=discord.TextStyle.paragraph, min_length=10,
                                         max_length=min(4000, cfg("suggestion_max_length")))
        self.add_item(discord.ui.Label(text=T("form.idea", lg)[:45], description=T("form.idea_hint", lg)[:100], component=self.idea))

    async def on_submit(self, interaction: discord.Interaction):
        lg, member = self.lg, interaction.user
        why = report_gate(member, "suggestion", lg)
        if why:
            return await interaction.response.send_message(_cap(why), ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            s = await submit_suggestion(member, str(self.idea.value).strip(),
                                        via=interaction.guild_id if interaction.guild_id and interaction.guild_id != GUILD_ID else None)
        except (NotConfigured, discord.HTTPException) as exc:
            log_event("system", f"Could not deliver a suggestion from {member.display_name}: {exc}", member.id, member.display_name)
            return await interaction.followup.send(T("sub.sug_fail", lg), ephemeral=True)
        log_event("suggestion", f"Suggestion #{s['id']} submitted by {member.display_name} (form)", member.id, member.display_name)
        await interaction.followup.send(T("form.idea_done", lg, id=s["id"]), ephemeral=True)


class PanelView(discord.ui.View):
    """The two buttons under the panel message (persistent across restarts)."""

    def __init__(self, lg: Optional[str] = None):
        super().__init__(timeout=None)
        self.bug.label, self.idea.label = T("form.bug_btn", lg)[:80], T("form.idea_btn", lg)[:80]

    async def _start(self, interaction: discord.Interaction, kind: str):
        lg = ilang(interaction)
        member = interaction.user
        why = report_gate(member, kind, lg)
        if why:
            return await interaction.response.send_message(_cap(why), ephemeral=True)
        if cfg("report_style") == "ticket":            # the older step-by-step ticket, if the admins prefer it
            await interaction.response.defer(ephemeral=True, thinking=True)
            existing = await get_open_ticket_thread(member.id)
            if existing:
                return await interaction.followup.send(_cap(T("open.exists", lg, ticket=existing.mention)), ephemeral=True)
            await open_ticket(member, interaction.channel, kind)
            return await interaction.followup.send("✅", ephemeral=True)
        if kind == "bug":
            await interaction.response.send_modal(BugFormModal(lg, store.get_link(member.id)))
        else:
            await interaction.response.send_modal(IdeaFormModal(lg))

    @discord.ui.button(emoji=BUG_EMOJI, label="Report a bug", style=discord.ButtonStyle.primary, custom_id="panel:bug")
    async def bug(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._start(interaction, "bug")

    @discord.ui.button(emoji=SUGGEST_EMOJI, label="Suggest an idea", style=discord.ButtonStyle.secondary, custom_id="panel:idea")
    async def idea(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self._start(interaction, "suggestion")


async def refresh_panel_buttons():
    """Once after updating: give the existing panel its buttons (instead of reactions) and the new default text."""
    if get_raw("panel_buttons") == "1":
        return
    ch_id, msg_id = get_raw("panel_channel_id"), get_raw("panel_msg_id")
    if cfg("panel_text") == store.OLD_PANEL_TEXT:
        set_cfg("panel_text", store.DEFAULT_PANEL_TEXT)
    ch = bot.get_channel(int(ch_id)) if ch_id else None
    if ch is not None and msg_id:
        try:
            msg = await ch.fetch_message(int(msg_id))
            await msg.edit(embed=panel_embed(cfg("panel_title"), cfg("panel_text")), view=PanelView(store.default_language()))
            try:
                await msg.clear_reactions()
            except discord.HTTPException:
                pass
            log_event("panel", "Panel message now has buttons (Report a bug / Suggest an idea)", None, brand())
        except discord.HTTPException as exc:
            log_event("system", f"Could not add buttons to the panel message: {exc}", None, brand())
            return
    put_raw("panel_buttons", "1")


async def keep_files(bug_id: int, atts):
    """Save a copy of the screenshots/videos (Discord links expire). Never blocks the report."""
    for a in atts:
        try:
            store.save_file(bug_id, a.filename, await a.read())
        except Exception as exc:  # noqa: BLE001
            log_event("system", f"Could not keep attachment {getattr(a, 'filename', '?')} of bug #{bug_id}: {exc}")


async def submit_bug(member: discord.Member, text: str, atts, details=None):
    """Store the report and post it in the mod channel. Returns (row, used_links)."""
    channel = chan("mod_channel_id")
    if channel is None:
        raise NotConfigured("mod channel")
    d = {k: (details[k] if details is not None and k in details.keys() else None)
         for k in ("title", "area", "game_version", "chief_name", "player_uid", "steps")}
    via = (details or {}).get("via_guild") if isinstance(details, dict) else None
    guild = channel.guild if via else member.guild          # upload limit of OUR server (a report may come from a promoter's)
    small = [a for a in atts if a.size <= guild.filesize_limit]
    big = [a for a in atts if a.size > guild.filesize_limit]
    used_links = bool(big)
    extra = "\n".join(f"[{a.filename}]({a.url})" for a in big)[:1000] or None

    cur = db.execute(
        "INSERT INTO bug_reports (reporter_id, text, extra, created_at, reporter_name, summary, area, "
        "game_version, chief_name, player_uid, via_guild, steps) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (member.id, text or "*(no text)*", extra, int(time.time()), member.display_name,
         d["title"], d["area"], d["game_version"], d["chief_name"], d["player_uid"], via, (d["steps"] or None)),
    )
    db.commit()
    bug_id = cur.lastrowid
    r = get_bug(bug_id)

    def drop():
        db.execute("DELETE FROM bug_reports WHERE id=?", (bug_id,))
        db.commit()

    try:
        files = [await a.to_file() for a in small]
        msg = await channel.send(embed=bug_embed(r), files=files, view=DupView())
    except discord.Forbidden:
        drop()
        raise
    except discord.HTTPException:
        # upload failed -> fall back to links to the ticket's attachments
        used_links = True
        links = "\n".join(f"[{a.filename}]({a.url})" for a in atts)[:1000] or None
        set_bug(bug_id, extra=links)
        r = get_bug(bug_id)
        try:
            msg = await channel.send(embed=bug_embed(r), view=DupView())
        except discord.HTTPException:
            drop()
            raise

    set_bug(bug_id, msg_id=msg.id)
    staff_push_bug("new_bug", r)
    emojis = [PASS_EMOJI] + ([INVESTIGATE_EMOJI] if cfg("investigate_enabled") else []) + [REJECT_EMOJI]
    for emoji in emojis:
        await msg.add_reaction(emoji)
    await keep_files(bug_id, atts)
    return get_bug(bug_id), used_links
