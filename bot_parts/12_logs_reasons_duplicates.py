# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ------------------------------------------------------------ moderator stats
def fmt_hours(h) -> str:
    if h is None:
        return "–"
    return f"{h / 24:.1f} days" if h >= 48 else (f"{h:g} h" if h >= 1 else f"{round(h * 60)} min")


def modstats_embed(days: int = 30) -> discord.Embed:
    s = store.mod_stats(days)
    e = discord.Embed(title=f"🛡️ Moderator stats – last {days} days", color=0x5865F2)
    e.add_field(name="First answer (mods)", value=f"{fmt_hours(s['mod_hours'])} median · {s['mod_count']} bugs", inline=True)
    e.add_field(name="Admin answer", value=f"{fmt_hours(s['admin_hours'])} median · {s['admin_count']} bugs", inline=True)
    e.add_field(name="Answered within 24 h", value=f"{s['within_day']}%" if s["within_day"] is not None else "–", inline=True)
    if s["staff"]:
        e.add_field(name="Who did the work", value="\n".join(
            f"**{p['name']}** – {p['handled']} handled" + (f" · first answer {fmt_hours(p['first_hours'])}" if p["first_count"] else "")
            for p in s["staff"][:10])[:1024], inline=False)
    if s["waiting"]:
        e.add_field(name=f"⏰ Waiting over {s['wait_hours']} h ({s['waiting_total']})", value="\n".join(
            f"{'🐛' if w['kind'] == 'bug' else '💡'} #{w['id']} {w['title'][:50]} – {w['who']}, <t:{w['since']}:R>"
            for w in s["waiting"][:10])[:1024], inline=False)
    else:
        e.add_field(name="⏰ Waiting", value="Nothing has waited over 24 h. 🎉", inline=False)
    e.set_footer(text=brand())
    return e


@bot.tree.command(name="modstats", description="How fast reports are answered and who handles them (admins)", guild=_GUILD)
@app_commands.describe(days="How many days back (default 30)")
@app_commands.guild_only()
async def modstats_cmd(interaction: discord.Interaction, days: Optional[app_commands.Range[int, 1, 365]] = 30):
    if not is_admin(interaction.user):
        return await interaction.response.send_message("Admins only.", ephemeral=True)
    await interaction.response.send_message(embed=modstats_embed(days or 30), ephemeral=True)


@bot.tree.command(name="changed", description="Tell players what you changed for an accepted suggestion (moderators)", guild=_GUILD)
@app_commands.describe(suggestion="The suggestion number", text="What you actually changed in the game")
@app_commands.guild_only()
async def changed_cmd(interaction: discord.Interaction, suggestion: int, text: app_commands.Range[str, 3, 1000]):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    try:
        await post_suggestion_changes(suggestion, text, interaction.user.id, interaction.user.display_name)
    except ValueError as exc:
        return await interaction.followup.send(f"⚠️ {exc}", ephemeral=True)
    await interaction.followup.send(f"✅ Suggestion #{suggestion}: update posted in the suggestions channel and sent to the author.",
                                    ephemeral=True)


# ------------------------------------------------------------ Discord log channel
# Every entry of the activity log is also posted to a staff channel (if one is chosen): who did what, and when.
# Entries are collected for a few seconds and sent together, so a busy minute doesn't hit Discord's limits.
LOG_STYLE = {"bug": ("🐛", 0x4F46E5), "ticket": ("🎫", 0x0284C7), "mod": ("🛡️", 0xD97706), "admin": ("👑", 0xEA580C),
             "suggestion": ("💡", 0x0D9488), "welcome": ("👋", 0x0891B2), "panel": ("📌", 0x7C3AED), "settings": ("⚙️", 0x64748B),
             "patch": ("🩹", 0x16A34A), "block": ("⛔", 0xBE123C), "profile": ("🤖", 0xDB2777), "system": ("🖥️", 0xDC2626),
             "backup": ("💾", 0x475569), "link": ("🔗", 0x0F766E), "invite": ("📨", 0x7DE3F4), "guard": ("🛡️", 0xFF6B81)}
_log_queue: list = []


def queue_log(entry: dict):
    if not cfg("log_channel_id"):
        return
    kinds = [k.strip().lower() for k in (cfg("log_channel_kinds") or "all").splitlines() if k.strip()]
    if "all" not in kinds and entry["kind"] not in kinds:
        return
    if len(_log_queue) < 500:
        _log_queue.append(entry)


store.log_listeners.append(queue_log)


def log_line(e: dict) -> str:
    emoji = LOG_STYLE.get(e["kind"], ("•", 0))[0]
    who = (f"<@{e['actor_id']}>" if e["actor_id"] else (e["actor_name"] or "")) or "—"
    return f"<t:{e['ts']}:T> {emoji} {e['text'][:300]}\n-# {who}"


async def flush_logs():
    """Send what is waiting: one embed per kind of change, up to 10 embeds per message."""
    ch = chan("log_channel_id")
    if ch is None:
        _log_queue.clear()
        return 0
    if not _log_queue:
        return 0
    batch = _log_queue[:40]
    del _log_queue[:40]
    embeds, cur, cur_kind = [], [], None
    for e in batch + [None]:
        if e is None or (cur and (e["kind"] != cur_kind or sum(len(x) for x in cur) > 3500)):
            if cur:
                label = cur_kind.capitalize()
                em = discord.Embed(description="\n".join(cur)[:4000], color=LOG_STYLE.get(cur_kind, ("", 0x5865F2))[1])
                em.set_author(name=f"{label} · {len(cur)}" if len(cur) > 1 else label)
                embeds.append(em)
            cur = []
        if e is not None:
            cur_kind = e["kind"]
            cur.append(log_line(e))
    for i in range(0, len(embeds), 10):
        try:
            await ch.send(embeds=embeds[i:i + 10], allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException as exc:
            print(f"[log channel] {exc!r}")              # never log this (it would loop)
            break
    return len(batch)


@tasks.loop(seconds=6)
async def log_loop():
    try:
        await flush_logs()
        job_ok("log channel")
    except Exception as exc:  # noqa: BLE001 – printed only: logging this failure would feed the same queue
        _jobs.setdefault("log channel", {}).update(err=int(time.time()), error=repr(exc)[:300], fails=_jobs.get("log channel", {}).get("fails", 0) + 1)
        print(f"[log channel] {exc!r}")


@log_loop.before_loop
async def _before_log_loop():
    await bot.wait_until_ready()


# ------------------------------------------------------------ sticker pack ("Frostbit")
STICKER_DIR = Path(__file__).with_name("assets") / "stickers"


def sticker_pack() -> list:
    try:
        return json.loads((STICKER_DIR / "pack.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def sticker_name(s) -> str:
    return " ".join(w.capitalize() if w.isalpha() else w for w in s["name"].replace("!", "").replace("?", "").replace(".", "").split())[:30] or s["id"]


def sticker_status() -> dict:
    g = bot.get_guild(GUILD_ID)
    have = {x.name.lower() for x in (g.stickers if g else [])}
    return {"items": [{**s, "title": sticker_name(s), "installed": sticker_name(s).lower() in have} for s in sticker_pack()],
            "used": len(g.stickers) if g else 0, "limit": g.sticker_limit if g else 0}


async def install_stickers(ids=None, actor_id=None, actor_name: str = "Dashboard") -> dict:
    """Upload the pack's stickers that the server doesn't have yet (needs "Manage Expressions")."""
    g = bot.get_guild(GUILD_ID)
    if g is None:
        raise ValueError("The bot can't see the server right now.")
    if not g.me.guild_permissions.manage_expressions:
        raise ValueError("Give the bot the “Manage Expressions” permission (Server Settings → Roles) and try again.")
    have = {x.name.lower() for x in g.stickers}
    free = g.sticker_limit - len(g.stickers)
    added, skipped, failed = [], [], []
    for s in sticker_pack():
        if ids and s["id"] not in ids:
            continue
        name = sticker_name(s)
        if name.lower() in have:
            skipped.append(name)
            continue
        if free <= 0:
            failed.append(f"{name}: no free sticker slots")
            continue
        try:
            await g.create_sticker(name=name, description=s.get("desc") or name, emoji=s.get("emoji") or "🙂",
                                   file=discord.File(STICKER_DIR / f"{s['id']}.png"), reason=f"Frostbit pack – {actor_name}")
            added.append(name)
            free -= 1
        except discord.HTTPException as exc:
            failed.append(f"{name}: {exc.text or exc}")
    if added:
        log_event("profile", f"Added {len(added)} sticker{'s' if len(added) != 1 else ''} to the server: {', '.join(added[:8])}"
                  + (" …" if len(added) > 8 else ""), actor_id, actor_name)
    return {"added": added, "skipped": skipped, "failed": failed}


# ------------------------------------------------------------ reasons when closing bugs / suggestions
REASON_LABELS = {"duplicate": "Already reported (duplicate)", "intended": "Works as intended", "cant_repro": "Can't reproduce",
                 "not_bug": "Not a bug – game design", "missing_info": "Missing information", "game_side": "Comes from the game itself",
                 "planned": "Already planned", "not_now": "Not right now", "other": "Other – I'll write it"}
BUG_REASONS = ("duplicate", "intended", "cant_repro", "not_bug", "missing_info", "game_side", "other")
SUG_REASONS = ("duplicate", "planned", "not_now", "game_side", "other")


async def close_with_reason(kind: str, item_id: int, new: str, preset: Optional[str], message: str,
                            duplicate_of: Optional[int], actor_id, who: str):
    """Close a bug/suggestion and tell the player why. Returns a short confirmation for the moderator."""
    try:
        return await _close_with_reason(kind, item_id, new, preset, message, duplicate_of, actor_id, who)
    finally:
        if not item_still_open(kind, item_id, new):
            await drop_prompt(kind, item_id)


async def _close_with_reason(kind: str, item_id: int, new: str, preset: Optional[str], message: str,
                             duplicate_of: Optional[int], actor_id, who: str):
    text = " ".join(x for x in (store.REJECT_PRESETS.get(preset or "", ""), (message or "").strip()) if x).strip()
    if kind == "suggestion":
        r = get_suggestion(item_id)
        if r is None or r["status"] != "new":
            raise ValueError("That suggestion has already been decided.")
        await decide_suggestion(r, "rejected", actor_id, who, reason=text or None)
        return f"Suggestion #{item_id} closed" + (" – the reason was sent to the player." if text else ".")
    r = get_bug(item_id)
    if r is None:
        raise ValueError("That bug no longer exists.")
    if duplicate_of:
        await apply_bug_status(r, "rejected", who, actor_id, duplicate_of=duplicate_of, log_kind="mod", reason=text or None)
        return f"Bug #{item_id} closed as a duplicate of #{duplicate_of}."
    if (new == "rejected" and r["status"] not in MOD_OPEN) or (new == "admin_rejected" and r["status"] not in ADMIN_OPEN):
        raise ValueError("That bug has already moved on.")
    await apply_bug_status(r, new, who, actor_id, log_kind="mod" if new == "rejected" else "admin", reason=text or None)
    return f"Bug #{item_id} closed" + (" – the reason was sent to the player." if text else ".")


class ReasonModal(discord.ui.Modal):
    def __init__(self, kind: str, item_id: int, new: str, prompt_msg=None, dup_first: bool = False):
        super().__init__(title=(f"Close bug #{item_id}" if kind == "bug" else f"Close suggestion #{item_id}")[:45], timeout=900)
        self.kind, self.item_id, self.new, self.prompt_msg = kind, item_id, new, prompt_msg
        keys = BUG_REASONS if kind == "bug" else SUG_REASONS
        self.preset = discord.ui.Select(options=[discord.SelectOption(label=REASON_LABELS[k], value=k, default=(dup_first and k == "duplicate"))
                                                 for k in keys], min_values=1, max_values=1)
        self.msg = discord.ui.TextInput(style=discord.TextStyle.paragraph, required=False, max_length=600,
                                        placeholder="Optional: a few words for the player, e.g. what to try instead")
        self.add_item(discord.ui.Label(text="Why are you closing it?", component=self.preset))
        self.add_item(discord.ui.Label(text="Message to the player", component=self.msg))
        self.dup = None
        if kind == "bug":
            r = get_bug(item_id)
            self.dup = discord.ui.TextInput(required=False, max_length=8, placeholder="e.g. 41",
                                            default=str(r["dup_suggest"]) if r and r["dup_suggest"] else None)
            self.add_item(discord.ui.Label(text="Duplicate of bug number", description="Only when it's already reported",
                                           component=self.dup))

    async def on_submit(self, interaction: discord.Interaction):
        preset = (self.preset.values or ["other"])[0]
        dup_raw = str(self.dup.value or "").strip().lstrip("#") if self.dup else ""
        if dup_raw and not dup_raw.isdigit():
            return await interaction.response.send_message("The duplicate must be a bug number, e.g. 41.", ephemeral=True)
        if preset == "other" and not str(self.msg.value or "").strip():
            return await interaction.response.send_message("Write a short message for the player when you pick “Other”.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        try:
            done = await close_with_reason(self.kind, self.item_id, self.new, preset, str(self.msg.value or ""),
                                           int(dup_raw) if dup_raw and self.kind == "bug" else None,
                                           interaction.user.id, interaction.user.display_name)
        except ValueError as exc:
            return await interaction.followup.send(f"⚠️ {exc}", ephemeral=True)
        await interaction.followup.send(f"✅ {done}", ephemeral=True)
        await drop_prompt(self.kind, self.item_id)


class ReasonPromptView(discord.ui.View):
    """Shown after ❌ on a bug or suggestion: the player should learn why it was closed."""

    def __init__(self, kind: str, item_id: int, new: str):
        super().__init__(timeout=900)
        self.kind, self.item_id, self.new = kind, item_id, new
        if kind != "bug":
            self.remove_item(self.dup)
        self.message = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        ok = is_admin(interaction.user) if self.new == "admin_rejected" else is_mod(interaction.user)
        if not ok:
            await interaction.response.send_message("Only staff can close reports.", ephemeral=True)
        return ok

    @discord.ui.button(label="Give a reason", emoji="💬", style=discord.ButtonStyle.primary)
    async def reason(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(ReasonModal(self.kind, self.item_id, self.new, interaction.message))

    @discord.ui.button(label="Duplicate of…", emoji="🔁", style=discord.ButtonStyle.secondary)
    async def dup(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(ReasonModal(self.kind, self.item_id, self.new, interaction.message, dup_first=True))

    @discord.ui.button(label="Close without a reason", style=discord.ButtonStyle.secondary)
    async def plain(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True)
        try:
            done = await close_with_reason(self.kind, self.item_id, self.new, None, "", None, interaction.user.id, interaction.user.display_name)
        except ValueError as exc:
            return await interaction.followup.send(f"⚠️ {exc}", ephemeral=True)
        await interaction.followup.send(f"✅ {done}", ephemeral=True)
        await drop_prompt(self.kind, self.item_id)


_prompts: dict = {}   # (kind, id) -> {"msg", "member_id", "channel_id", "new", "ts"} – one open question per report


def item_still_open(kind: str, item_id: int, new: str) -> bool:
    if kind == "suggestion":
        r = get_suggestion(item_id)
        return r is not None and r["status"] == "new"
    r = get_bug(item_id)
    return r is not None and r["status"] in (ADMIN_OPEN if new == "admin_rejected" else MOD_OPEN)


async def drop_prompt(kind: str, item_id: int):
    """The report was closed (with or without a reason, from Discord or the staff page): remove the question."""
    p = _prompts.pop((kind, item_id), None)
    if p is not None:
        try:
            await p["msg"].delete()
        except Exception:  # noqa: BLE001 – already gone; closing must never fail over this
            pass


async def sweep_prompts():
    """Every minute: questions about reports that were closed some other way, or that expired, disappear."""
    for (kind, item_id), p in list(_prompts.items()):
        if time.time() - p["ts"] > 900 or not item_still_open(kind, item_id, p["new"]):
            await drop_prompt(kind, item_id)


async def prompt_reason(channel, kind: str, item_id: int, member, new: str):
    """Ask once why a report is being rejected. Never asks twice for the same report."""
    label = f"bug #{item_id}" if kind == "bug" else f"suggestion #{item_id}"
    if not item_still_open(kind, item_id, new):
        return
    if (kind, item_id) in _prompts:
        if time.time() - _prompts[(kind, item_id)]["ts"] < 900:
            return                                        # already asked – don't ask again
        await drop_prompt(kind, item_id)
    try:
        msg = await channel.send(f"{member.mention} why are you rejecting **{label}**? Pick a reason below – or just reply to this "
                                 "message with your reason. The player gets it in their DM.",
                                 view=ReasonPromptView(kind, item_id, new), delete_after=900,
                                 allowed_mentions=discord.AllowedMentions(users=[member]))
        _prompts[(kind, item_id)] = {"msg": msg, "member_id": member.id, "channel_id": channel.id, "new": new, "ts": time.time()}
    except discord.HTTPException as exc:
        log_event("system", f"Could not ask for a reason for {label}: {exc}", None, brand())


async def typed_reason(message: discord.Message) -> bool:
    """A moderator answers the question by writing the reason in chat: a reply to the question,
    or their next message in that channel within 5 minutes. Closes the report with that text."""
    if not _prompts or not message.guild or not is_mod(message.author):
        return False
    text = (message.content or "").strip()
    if len(text) < 3 or text.startswith(("/", "!")):
        return False
    ref = message.reference.message_id if message.reference else None
    hit = None
    for key, p in _prompts.items():
        if p["channel_id"] != message.channel.id:
            continue
        if ref and ref == p["msg"].id:
            hit = key; break
        if not ref and p["member_id"] == message.author.id and time.time() - p["ts"] < 300:
            hit = key
    if hit is None:
        return False
    p = _prompts[hit]
    try:
        done = await close_with_reason(hit[0], hit[1], p["new"], None, text[:600], None, message.author.id, message.author.display_name)
    except ValueError as exc:
        await drop_prompt(*hit)
        await message.channel.send(f"⚠️ {exc}", delete_after=20)
        return True
    await drop_prompt(*hit)
    try:
        await message.add_reaction("✅")
    except discord.HTTPException:
        pass
    await message.channel.send(f"✅ {done}", delete_after=20)
    return True


# ------------------------------------------------------------ automatic duplicate detection
def known_button() -> discord.ui.Button:
    """📌 Known issue under bug posts in the staff channels – handled in on_interaction (custom_id bug:known)."""
    return discord.ui.Button(label="Known issue", emoji="📌", style=discord.ButtonStyle.secondary, custom_id="bug:known", row=1)


async def handle_known_button(interaction: discord.Interaction):
    """Staff tap 📌 on a bug post: show it on the Known issues list (or take it off). One tap, no forms."""
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Only moderators and admins can do this.", ephemeral=True)
    kind, r = item_for_message(interaction.message.id) if interaction.message else (None, None)
    if kind != "bug" or r is None:
        return await interaction.response.send_message("I can't find this bug any more.", ephemeral=True)
    if r["duplicate_of"] or r["status"] in ("rejected", "admin_rejected"):
        return await interaction.response.send_message(f"Bug #{r['id']} is closed – open the original bug instead.", ephemeral=True)
    on = not r["public"]
    if on and not store.can_be_known(r):
        return await interaction.response.send_message(f"Bug #{r['id']}: {store.NOT_KNOWN_YET}", ephemeral=True)
    set_bug(r["id"], public=1 if on else 0, known_off=0 if on else 1)
    who = interaction.user.display_name
    log_event("bug", f"Bug #{r['id']} {'marked as a known issue' if on else 'removed from the known issues'} by {who}", interaction.user.id, who)
    await interaction.response.send_message(
        f"📌 Bug #{r['id']} is now a **known issue** – players see it on the website and the Known issues board."
        if on else f"Bug #{r['id']} is no longer listed as a known issue.", ephemeral=True)
    try:
        await refresh_board()
    except Exception as exc:  # noqa: BLE001
        print(f"[known issues board] {exc!r}")


def note_button() -> discord.ui.Button:
    """📝 Note for the developers under bug posts – handled in on_interaction (custom_id bug:note)."""
    return discord.ui.Button(label="Note for developers", emoji="📝", style=discord.ButtonStyle.secondary, custom_id="bug:note", row=1)


class DevNoteModal(discord.ui.Modal):
    """One or two sentences for the developers – it opens the bug's Detailed description in the shared sheet."""

    def __init__(self, r):
        super().__init__(title=f"Note for the developers – bug #{r['id']}"[:45])
        self.bug_id = r["id"]
        self.note = discord.ui.TextInput(style=discord.TextStyle.paragraph, max_length=600, required=False,
                                         default=r["staff_note"] or None,
                                         placeholder="e.g. Reproduced on 2 accounts – only in Alliance Championship, after the 2nd round.")
        self.add_item(discord.ui.Label(text="What should the developers know?", description="Empty = remove the note.", component=self.note))

    async def on_submit(self, interaction: discord.Interaction):
        note = str(self.note.value or "").strip() or None
        r = set_dev_note(self.bug_id, note, interaction.user.display_name, interaction.user.id)
        await interaction.response.send_message(f"📝 Note {'saved' if note else 'removed'} for bug #{self.bug_id} – it's in the "
                                                "developers' sheet with the next update.", ephemeral=True)
        try:
            await sync_bug_messages(r)
        except Exception as exc:  # noqa: BLE001 – the note is saved either way
            print(f"[dev note] {exc!r}")


def set_dev_note(bug_id: int, note, who: str, who_id=None):
    set_bug(bug_id, staff_note=(note or "").strip()[:600] or None)
    log_event("bug", f"Bug #{bug_id}: note for the developers {'added' if note else 'removed'} by {who}", who_id, who)
    return get_bug(bug_id)


async def handle_note_button(interaction: discord.Interaction):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Only moderators and admins can do this.", ephemeral=True)
    kind, r = item_for_message(interaction.message.id) if interaction.message else (None, None)
    if kind != "bug" or r is None:
        return await interaction.response.send_message("I can't find this bug any more.", ephemeral=True)
    await interaction.response.send_modal(DevNoteModal(r))


def translate_button() -> discord.ui.Button:
    """🌐 Translate under bug and suggestion posts – handled in on_interaction (custom_id tr:item)."""
    return discord.ui.Button(label="Translate", emoji="🌐", style=discord.ButtonStyle.secondary, custom_id="tr:item", row=1)


class TranslateView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(translate_button())


def item_for_message(msg_id: int):
    """('bug' | 'suggestion', row) for a bot post in the mod/admin channel, or (None, None)."""
    r = get_bug_by_msg(msg_id) or store.get_bug_by_admin_msg(msg_id)
    if r is not None:
        return "bug", r
    r = store.get_suggestion_by_msg(msg_id)
    return ("suggestion", r) if r is not None else (None, None)


async def translate_item(kind: str, r, target: str):
    """Translate a report's own text (not the embed around it). Only runs when someone presses Translate."""
    text = r["text"] or ""
    if not worth_translating(text):
        return None, ""
    out, src = await translate.text(text, target)
    if target.lower().startswith("en") and out and not str(src).lower().startswith("en"):
        (set_bug if kind == "bug" else set_suggestion)(r["id"], text_en=out[:4000])   # also helps the duplicate check
    return out, src


async def handle_translate_button(interaction: discord.Interaction):
    lg = ilang(interaction)
    kind, r = item_for_message(interaction.message.id) if interaction.message else (None, None)
    if r is None:
        return await interaction.response.send_message("I can't find this report any more.", ephemeral=True)
    if not translate.key():
        return await interaction.response.send_message(
            "Translation isn't set up yet – an admin adds the Google key on the dashboard's Translations page.", ephemeral=True)
    target = str(interaction.locale or "en").lower()
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        out, src = await translate_item(kind, r, target)
    except translate.TranslateError as exc:
        return await interaction.followup.send(T("tr.limit", lg) if "limit" in str(exc) else f"⚠️ {exc}", ephemeral=True)
    if out is None:
        return await interaction.followup.send(T("tr.empty", lg), ephemeral=True)
    if translate.same_language(src, target):
        return await interaction.followup.send(T("tr.same", lg, language=lang_label(src)), ephemeral=True)
    name = f"Bug #{r['id']}" if kind == "bug" else f"Suggestion #{r['id']}"
    e = discord.Embed(title=f"🌐 {name}", description=out[:4000], color=0x5865F2, url=interaction.message.jump_url)
    e.set_footer(text=f"{lang_label(src)} → {lang_label(target)} · only you can see this")
    await interaction.followup.send(embed=e, ephemeral=True)
