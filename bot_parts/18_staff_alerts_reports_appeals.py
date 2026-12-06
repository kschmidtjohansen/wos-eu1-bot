# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# =============================================================== staff alerts, developer page, spike alert,
# message reports, appeals, raid mode
def alert_chan(fallback: str = "mod_channel_id"):
    """Where staff alerts go: the alerts channel if one is chosen, otherwise the mod / admin channel."""
    return chan("alerts_channel_id") or chan(fallback)


_ROLE_PING = discord.AllowedMentions(roles=True, users=False, everyone=False)


# --------------------------------------------------------------- developer page
async def dev_update(r, state: Optional[str], version: Optional[str] = None, note: Optional[str] = None):
    """The developers answered on their page: working on it / fixed in version X / need more info (or cleared).
    The bug's status follows, the player hears about it as usual, and questions go to the staff."""
    who = "Developers"
    version, note = (version or "").strip()[:30] or None, (note or "").strip()[:600] or None
    if state not in (None, *store.DEV_STATES):
        raise ValueError("Unknown answer.")
    if r["duplicate_of"] or r["status"] not in ("passed", "being_investigated", "fixed"):
        raise ValueError(f"Bug #{r['id']} is not with the admins any more.")
    if state == "need_info" and not note:
        raise ValueError("Write what you need to know.")
    set_bug(r["id"], dev_state=state, dev_note=note, dev_version=version if state == "fixed" else None, dev_ts=int(time.time()))
    new_question = state == "need_info" and (note != r["dev_note"] or r["dev_state"] != "need_info")
    if new_question:
        set_bug(r["id"], dev_reply=None, dev_reply_ts=None, dev_asked=None)     # a new question waits for a new answer
    if state == "working" and r["status"] == "passed":
        await apply_bug_status(r, "being_investigated", who, log_kind="bug")
    elif state == "fixed":
        if r["status"] != "fixed":
            await apply_bug_status(r, "fixed", who, log_kind="bug")
        if version:
            set_bug(r["id"], fixed_version=version)
    r = get_bug(r["id"])
    if state == "need_info":
        if not new_question:
            return get_bug(r["id"])                     # same question again: the player already has it
        log_event("bug", f"Developers need more info on bug #{r['id']}: “{note[:160]}”", None, who)
        asked = await ask_reporter(r, note)
        if asked:
            set_bug(r["id"], dev_asked=int(time.time()))
        how = ("I asked the player by DM – their answer shows up here and on the developers’ page." if asked else
               "I couldn’t DM the player (report from the website, or DMs closed) – please ask them.")
        ch = chan("admin_channel_id")
        if ch is not None:
            try:
                ref = ch.get_partial_message(r["admin_msg_id"]) if r["admin_msg_id"] else None
                await ch.send(f"💬 **The developers need more info on bug #{r['id']}** – {store.bug_summary(r)[:80]}\n>>> {note}\n-# {how}",
                              reference=ref, mention_author=False, allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                pass
        r = get_bug(r["id"])
    elif state is None:
        log_event("bug", f"Developers cleared their answer on bug #{r['id']}", None, who)
    try:
        await sync_bug_messages(r)
    except discord.HTTPException:
        pass
    return r


# --------------------------------------------------------------- developers ask the player
async def ask_reporter(r, question: str) -> bool:
    """DM the player who reported the bug the developers' question, with an Answer button. False if that's not possible."""
    uid = r["reporter_id"]
    if not uid:
        return False
    lg = store.lang_for(uid)
    e = discord.Embed(title=T("devq.title", lg, id=r["id"]), description=f">>> {question[:1500]}", color=0x5865F2)
    e.add_field(name=T("devq.report", lg), value=store.bug_summary(r)[:200] or f"#{r['id']}", inline=False)
    e.set_footer(text=T("devq.how", lg).replace("**", "")[:200])
    v = discord.ui.View(timeout=None)
    v.add_item(discord.ui.Button(label=T("devq.button", lg)[:80], emoji="✍️", style=discord.ButtonStyle.primary, custom_id=f"dq:{r['id']}"))
    try:
        user = bot.get_user(uid) or await bot.fetch_user(uid)
        await user.send(embed=e, view=v)
        return True
    except (discord.HTTPException, AttributeError):
        return False


class DevAnswerModal(discord.ui.Modal):
    def __init__(self, bug_id: int, lg: str):
        super().__init__(title=T("devq.modal", lg, id=bug_id)[:45], timeout=1800)
        self.bug_id, self.lg = bug_id, lg
        self.answer = discord.ui.TextInput(label=T("devq.label", lg)[:45], style=discord.TextStyle.paragraph, min_length=3, max_length=1000)
        self.add_item(self.answer)

    async def on_submit(self, interaction: discord.Interaction):
        await save_dev_answer(interaction, self.bug_id, str(self.answer.value), self.lg)


async def save_dev_answer(interaction, bug_id: int, text: str, lg: str):
    r = get_bug(bug_id)
    if r is None or r["dev_state"] != "need_info":
        return await interaction.response.send_message(T("devq.closed", lg))
    text = text.strip()[:1000]
    set_bug(bug_id, dev_reply=text, dev_reply_ts=int(time.time()))
    await interaction.response.send_message(T("devq.thanks", lg))
    name = getattr(interaction.user, "display_name", "The player")
    log_event("bug", f"{name} answered the developers on bug #{bug_id}: “{text[:160]}”", interaction.user.id, name)
    ch = chan("admin_channel_id")
    if ch is not None:
        try:
            ref = ch.get_partial_message(r["admin_msg_id"]) if r["admin_msg_id"] else None
            await ch.send(f"✍️ **{name} answered the developers on bug #{bug_id}**\n>>> {text}", reference=ref, mention_author=False,
                          allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            pass


async def handle_dev_question_button(interaction: discord.Interaction):
    bug_id = int(interaction.data["custom_id"].split(":")[1])
    lg = store.lang_for(interaction.user.id)
    r = get_bug(bug_id)
    if r is None or r["dev_state"] != "need_info":
        return await interaction.response.send_message(T("devq.closed", lg))
    if r["reporter_id"] != interaction.user.id:
        return await interaction.response.send_message(T("devq.notyours", lg))
    await interaction.response.send_modal(DevAnswerModal(bug_id, lg))


# --------------------------------------------------------------- spike alert
SPIKE_QUIET = 3 * 3600          # one alert per area in this many seconds


def spike_root(rows):
    """The bug a burst of reports is about: the one most of them were closed as duplicates of, else the oldest open one."""
    counts = {}
    for x in rows:
        if x["duplicate_of"]:
            counts[x["duplicate_of"]] = counts.get(x["duplicate_of"], 0) + 1
    if counts:
        best = get_bug(max(counts, key=lambda k: (counts[k], -k)))
        if best is not None and not best["duplicate_of"] and best["status"] not in ("rejected", "admin_rejected"):
            return best
    return next((x for x in rows if not x["duplicate_of"] and x["status"] not in ("rejected", "admin_rejected")), None)


def spike_view(bug_id: Optional[int], key: str) -> discord.ui.View:
    v = discord.ui.View(timeout=None)
    if bug_id:
        v.add_item(discord.ui.Button(label=f"Post #{bug_id} as a known issue", emoji="📌", style=discord.ButtonStyle.primary,
                                     custom_id=f"spike:known:{bug_id}"))
    v.add_item(discord.ui.Button(label="Dismiss", style=discord.ButtonStyle.secondary, custom_id=f"spike:ok:{key[:60]}"))
    return v


async def check_spike(r) -> bool:
    """Called for every new report: many reports about one area in a short time → alert the admins once."""
    if not cfg("spike_enabled") or r is None:
        return False
    area = r["area"] or ""
    minutes = cfg("spike_minutes")
    rows = store.spike_bugs(area or None, minutes)
    if len(rows) < cfg("spike_count"):
        return False
    key, now, st = area or "-", int(time.time()), store.spike_state()
    last = st.get(key)
    if last and now - last["ts"] < SPIKE_QUIET:
        last["count"] = len(rows)
        put_raw("spike_state", json.dumps(st))
        return False
    root = spike_root(rows)
    known = bool(root and root["public"])
    name = area or "no area chosen"
    lines = [f"🚨 **{len(rows)} bug reports about “{name}” in the last {minutes} minutes** – something may be broken."]
    for x in rows[-6:]:
        lines.append(f"• #{x['id']} {store.bug_summary(x)[:70]}" + (f" *(duplicate of #{x['duplicate_of']})*" if x["duplicate_of"] else ""))
    if root is not None:
        lines.append(f"\nBug **#{root['id']}** is already on the known issues list." if known else
                     f"\nPost bug **#{root['id']}** as a known issue so players see it before they report.")
    msg_id = None
    ch = alert_chan("admin_channel_id")
    if ch is not None:
        try:
            m = await ch.send(_cap(staff_ping("admin")[0] + " " + "\n".join(lines)),
                              view=spike_view(root["id"] if root is not None and not known else None, key), allowed_mentions=_ROLE_PING)
            msg_id = m.id
        except discord.HTTPException:
            pass
    st[key] = {"ts": now, "count": len(rows), "bug": root["id"] if root is not None else None, "area": area, "msg": msg_id}
    put_raw("spike_state", json.dumps(st))
    log_event("bug", f"Spike: {len(rows)} reports about “{name}” in {minutes} minutes", None, brand())
    return True


async def auto_known(bug_id: Optional[int] = None) -> list:
    """Put bugs on the known issues list by themselves once enough players have them (Bugs → Settings).
    Checks one bug, or all open ones. Returns the ids that were added."""
    added = []
    for r in store.auto_known_candidates():
        if bug_id is not None and r["id"] != bug_id:
            continue
        set_bug(r["id"], public=1)
        added.append(r["id"])
        log_event("bug", f"Bug #{r['id']} is now a known issue by itself – {store.affected_players(r['id'])} players have it", None, brand())
    if added:
        await safe_refresh_board()
    return added


async def make_known(r, who: str, who_id=None) -> bool:
    """Put a bug on the known issues list (website + board). False if it already was."""
    if r["public"]:
        return False
    set_bug(r["id"], public=1)
    log_event("bug", f"Bug #{r['id']} marked as a known issue by {who}", who_id, who)
    await safe_refresh_board()
    return True


def spike_dismiss(key: str):
    st = store.spike_state()
    if key in st:
        st[key]["dismissed"] = True
        put_raw("spike_state", json.dumps(st))


def active_spikes() -> list:
    now = int(time.time())
    return [{"key": k, "area": v.get("area") or "", "count": v.get("count"), "bug": v.get("bug"), "ts": v["ts"],
             "known": bool(v.get("bug") and (get_bug(v["bug"]) or {"public": 0})["public"])}
            for k, v in store.spike_state().items() if now - v["ts"] < SPIKE_QUIET and not v.get("dismissed")]


async def handle_spike_button(interaction: discord.Interaction):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Only staff can do this.", ephemeral=True)
    _, what, arg = interaction.data["custom_id"].split(":", 2)
    who = interaction.user.display_name
    if what == "known":
        r = get_bug(int(arg))
        if r is None or r["duplicate_of"] or r["status"] in ("rejected", "admin_rejected"):
            return await interaction.response.send_message("That bug is closed now.", ephemeral=True)
        if not store.can_be_known(r):
            return await interaction.response.send_message(f"Bug #{r['id']}: {store.NOT_KNOWN_YET}", ephemeral=True)
        await interaction.response.defer()
        await make_known(r, who, interaction.user.id)
        note = f"\n📌 Bug #{r['id']} posted as a known issue by {who}."
    else:
        await interaction.response.defer()
        spike_dismiss(arg)
        note = f"\n✔️ Dismissed by {who}."
    try:
        await interaction.message.edit(content=_cap(interaction.message.content + note), view=None)
    except discord.HTTPException:
        pass


# --------------------------------------------------------------- message reports
REPORT_LIMIT, REPORT_WINDOW = 5, 600      # reports per player per 10 minutes


def msg_report_embed(r) -> discord.Embed:
    people = json.loads(r["reporters"])
    e = discord.Embed(title=f"🚩 Reported message #{r['id']}", color=0xED4245 if r["status"] == "open" else 0x6B7790,
                      description=(r["content"] or "*(no text)*")[:1800])
    e.add_field(name="Written by", value=f"<@{r['target_id']}> · {store.active_warnings(r['target_id'])} active warning(s)", inline=True)
    e.add_field(name="Where", value=f"<#{r['channel_id']}> · [jump](https://discord.com/channels/{GUILD_ID}/{r['channel_id']}/{r['message_id']})", inline=True)
    e.add_field(name=f"Reported by {len(people)}", inline=False,
                value="\n".join(f"<@{p['id']}>" + (f" – {p['reason']}" if p["reason"] else "") for p in people[:6])[:1000])
    files = json.loads(r["attachments"])
    if files:
        e.add_field(name="Attachments", value="\n".join(files[:4])[:1000], inline=False)
    if r["status"] != "open":
        e.set_footer(text=f"{r['action']} – {r['handled_name']}")
    return e


def msg_report_view(rid: int) -> discord.ui.View:
    v = discord.ui.View(timeout=None)
    for label, emoji, act, style in (("Delete", "🗑️", "delete", discord.ButtonStyle.secondary),
                                     ("Delete + warn", "⚠️", "warn", discord.ButtonStyle.danger),
                                     ("Delete + timeout 1 h", "🔇", "timeout", discord.ButtonStyle.danger),
                                     ("Nothing wrong", "✅", "dismiss", discord.ButtonStyle.secondary)):
        v.add_item(discord.ui.Button(label=label, emoji=emoji, style=style, custom_id=f"mr:{act}:{rid}"))
    return v


async def file_msg_report(reporter, message: discord.Message, reason: str) -> tuple:
    """Put a chat message in the moderators' queue. Returns (row, is_new)."""
    context = []
    try:
        async for m in message.channel.history(limit=4, before=message):
            context.append({"name": m.author.display_name[:40], "text": (m.content or "")[:300], "ts": int(m.created_at.timestamp())})
    except discord.HTTPException:
        pass
    context.reverse()
    r, new = store.add_msg_report(reporter.id, reporter.display_name, reason, message.author.id, message.author.display_name,
                                  message.channel.id, getattr(message.channel, "name", ""), message.id, message.content,
                                  [a.url for a in message.attachments], context)
    if new:
        staff_push_soon("reports", "Reported message", f"{message.author.display_name}: {(message.content or '(a file)')[:120]}", "./#players/moderation", f"report-{r['id']}")
    ch = alert_chan("mod_channel_id")
    if ch is not None:
        try:
            if new:
                m = await ch.send(embed=msg_report_embed(r), view=msg_report_view(r["id"]), allowed_mentions=discord.AllowedMentions.none())
                db.execute("UPDATE msg_reports SET alert_msg_id=? WHERE id=?", (m.id, r["id"]))
                db.commit()
            elif r["alert_msg_id"]:
                await ch.get_partial_message(r["alert_msg_id"]).edit(embed=msg_report_embed(r))
        except discord.HTTPException:
            pass
    if new:
        log_event("mod", f"{reporter.display_name} reported a message by {message.author.display_name} in #{getattr(message.channel, 'name', '?')}",
                  reporter.id, reporter.display_name)
    return store.get_msg_report(r["id"]), new


async def tell_appeal(user_id: int):
    """After a timeout / before a ban: tell the player where they can appeal (if the website address is set)."""
    url = store.site_base()
    if url and cfg("appeals_enabled"):
        await dm(user_id, T("dm.appeal_hint", lang_for(user_id), url=url + "appeal.html"))


async def timeout_member(member, minutes: int, reason: Optional[str], mod_id, mod_name: str) -> int:
    """Time a member out, keep the case, tell them (with the appeal link). Raises discord.HTTPException."""
    await member.timeout(timedelta(minutes=minutes), reason=(reason or "")[:500] or None)
    c = store.add_case(member.id, member.display_name, "timeout", reason, mod_id, mod_name, minutes=minutes)
    log_event("mod", f"{member.display_name} timed out for {minutes} min by {mod_name}: {reason or '–'}", mod_id, mod_name)
    await dm_t(member.id, "dm.timeout", reason=reason, minutes=minutes)
    await tell_appeal(member.id)
    return c


async def kick_member(member, reason: str, mod_id, mod_name: str) -> int:
    """Remove a member from the server (they can join again with an invite). The DM goes first – after the
    kick the bot shares no server with them and can't reach them. Raises discord.HTTPException."""
    await dm_t(member.id, "dm.kicked", reason=reason)
    await member.kick(reason=(reason or "")[:500] or None)
    c = store.add_case(member.id, member.display_name, "kick", reason, mod_id, mod_name)
    log_event("mod", f"{member.display_name} kicked by {mod_name}: {reason or '–'}", mod_id, mod_name)
    return c


async def act_on_report(r, action: str, by_id, by_name: str, reason: Optional[str] = None, minutes: int = 60):
    """A moderator decides on a reported message: delete | warn | timeout | dismiss (warn and timeout also delete it)."""
    if r["status"] != "open":
        raise ValueError("Someone already handled this report.")
    if action not in ("delete", "warn", "timeout", "dismiss"):
        raise ValueError("Unknown action.")
    g = bot.get_guild(GUILD_ID)
    did = []
    if action != "dismiss":
        ch = g.get_channel_or_thread(r["channel_id"]) if g else None
        try:
            if ch is not None:
                store.mark_bot_delete(r["message_id"])
                await ch.get_partial_message(r["message_id"]).delete()
                did.append("message deleted")
        except discord.NotFound:
            did.append("message was already gone")
        except discord.HTTPException:
            did.append("couldn't delete the message (permissions)")
    if action in ("warn", "timeout"):
        member = g.get_member(r["target_id"]) if g else None
        why = (reason or "").strip()[:300] or f"Reported message in #{r['channel_name'] or 'chat'}"
        if member is None:
            did.append("the member has left")
        elif is_mod(member) or member.bot:
            did.append("staff can't be warned here")
        elif action == "warn":
            out = await warn_member(member, why, by_id, by_name)
            did.append(f"warned ({out['warnings']} active)" + {"timeout": " → timed out", "ban": " → banned"}.get(out["action"], ""))
        else:
            try:
                await timeout_member(member, minutes, why, by_id, by_name)
                did.append(f"timed out for {minutes} min")
            except discord.HTTPException:
                did.append("couldn't time out (permissions)")
    summary = "Nothing wrong" if action == "dismiss" else ", ".join(did).capitalize()
    r = store.close_msg_report(r["id"], "dismissed" if action == "dismiss" else "actioned", summary, by_id, by_name)
    log_event("mod", f"Reported message #{r['id']} ({r['target_name']}): {summary.lower()} – {by_name}", by_id, by_name)
    ch = alert_chan("mod_channel_id")
    if ch is not None and r["alert_msg_id"]:
        try:
            await ch.get_partial_message(r["alert_msg_id"]).edit(embed=msg_report_embed(r), view=None)
        except discord.HTTPException:
            pass
    return r


async def handle_msg_report_button(interaction: discord.Interaction):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Only moderators can do this.", ephemeral=True)
    _, action, rid = interaction.data["custom_id"].split(":")
    r = store.get_msg_report(int(rid))
    if r is None:
        return await interaction.response.send_message("I can't find this report any more.", ephemeral=True)
    await interaction.response.defer()
    try:
        await act_on_report(r, action, interaction.user.id, interaction.user.display_name)
    except ValueError as exc:
        await interaction.followup.send(str(exc), ephemeral=True)


class ReportMsgModal(discord.ui.Modal):
    def __init__(self, message: discord.Message, lg):
        super().__init__(title=T("report.title", lg)[:45])
        self.message, self.lg = message, lg
        self.why = discord.ui.TextInput(label=T("report.label", lg)[:45], required=False, max_length=300,
                                        style=discord.TextStyle.paragraph)
        self.add_item(self.why)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        _, new = await file_msg_report(interaction.user, self.message, str(self.why.value or "").strip())
        await interaction.followup.send(T("report.thanks" if new else "report.again", self.lg), ephemeral=True)


@bot.tree.context_menu(name="Report to moderators", guild=_GUILD)
async def report_message_menu(interaction: discord.Interaction, message: discord.Message):
    lg = ilang(interaction)
    problem = ("report.off" if not cfg("msg_reports_enabled") else
               "report.self" if message.author.id == interaction.user.id else
               "report.bot" if message.author.bot else
               "report.limit" if store.reports_by(interaction.user.id, REPORT_WINDOW) >= REPORT_LIMIT else None)
    if problem:
        return await interaction.response.send_message(T(problem, lg), ephemeral=True)
    await interaction.response.send_modal(ReportMsgModal(message, lg))


# --------------------------------------------------------------- appeals
async def appeal_case(user_id: int) -> Optional[dict]:
    """What this player can appeal right now: an active timeout or a ban. None if neither."""
    g = bot.get_guild(GUILD_ID)
    if g is None:
        return None
    m = g.get_member(user_id)
    if m is not None:
        until = getattr(m, "timed_out_until", None)
        if until is not None and until.timestamp() > time.time():
            c = store.last_case(user_id, "timeout")
            return {"kind": "timeout", "case": c, "reason": c["reason"] if c else None, "until": int(until.timestamp())}
        return None
    try:
        ban = await g.fetch_ban(discord.Object(id=user_id))
    except discord.HTTPException:
        return None
    c = store.last_case(user_id, "ban")
    return {"kind": "ban", "case": c, "reason": (c["reason"] if c else None) or ban.reason, "until": None}


def appeal_embed(a) -> discord.Embed:
    e = discord.Embed(title=f"📨 Appeal #{a['id']} – {a['kind']}", description=a["text"][:3500],
                      color={"open": 0xFFC15E, "accepted": 0x5BE0A8}.get(a["status"], 0x6B7790))
    e.add_field(name="From", value=f"<@{a['user_id']}> ({a['user_name']})", inline=True)
    e.add_field(name="Punished for", value=(a["case_reason"] or "no reason recorded")[:300], inline=True)
    if a["status"] != "open":
        e.set_footer(text=f"{a['status'].capitalize()} by {a['handled_name']}" + (f" – {a['note']}" if a["note"] else ""))
    return e


def appeal_view(a) -> discord.ui.View:
    v = discord.ui.View(timeout=None)
    v.add_item(discord.ui.Button(label="Accept – remove the " + a["kind"], emoji="✅", style=discord.ButtonStyle.success, custom_id=f"ap:yes:{a['id']}"))
    v.add_item(discord.ui.Button(label="Decline", emoji="✖️", style=discord.ButtonStyle.secondary, custom_id=f"ap:no:{a['id']}"))
    return v


async def submit_appeal(user_id: int, user_name: str, text: str):
    """From the website. One appeal per timeout / ban."""
    if not cfg("appeals_enabled"):
        raise ValueError("Appeals are switched off right now.")
    text = (text or "").strip()
    if not 20 <= len(text) <= 1500:
        raise ValueError("Write between 20 and 1500 characters.")
    info = await appeal_case(user_id)
    if info is None:
        raise ValueError("You are not banned or timed out right now.")
    c = info["case"]
    if store.appeal_for(user_id, info["kind"], c["id"] if c else None) is not None:
        raise ValueError("You already sent an appeal for this.")
    if c is None and info["reason"]:
        c = {"id": None, "reason": info["reason"], "ts": None}
    aid = store.add_appeal(user_id, user_name, info["kind"], c, text)
    a = store.get_appeal(aid)
    log_event("mod", f"{user_name} sent an appeal against their {info['kind']}", user_id, user_name)
    staff_push_soon("reports", "New appeal", f"{user_name} appeals their {info['kind']}", "./#players/moderation", f"appeal-{aid}")
    ch = alert_chan("mod_channel_id")
    if ch is not None:
        try:
            m = await ch.send(embed=appeal_embed(a), view=appeal_view(a), allowed_mentions=discord.AllowedMentions.none())
            put_raw(f"appeal_msg_{aid}", str(m.id))
        except discord.HTTPException:
            pass
    return a


async def decide_appeal(a, accept: bool, note: Optional[str], by_id, by_name: str, admin: bool):
    if a["status"] != "open":
        raise ValueError("Someone already decided this appeal.")
    if a["kind"] == "ban" and not admin:
        raise ValueError("Only admins can decide on a ban appeal.")
    g = bot.get_guild(GUILD_ID)
    if accept:
        try:
            if a["kind"] == "ban":
                await g.unban(discord.Object(id=a["user_id"]), reason=f"Appeal #{a['id']} accepted by {by_name}"[:500])
                store.add_case(a["user_id"], a["user_name"], "unban", f"Appeal #{a['id']} accepted", by_id, by_name)
                store.clear_temp_ban(a["user_id"])
            else:
                m = g.get_member(a["user_id"])
                if m is not None:
                    await m.timeout(None, reason=f"Appeal #{a['id']} accepted by {by_name}"[:500])
                store.add_case(a["user_id"], a["user_name"], "pardon", f"Timeout removed – appeal #{a['id']} accepted", by_id, by_name)
        except discord.NotFound:
            pass                                             # already unbanned by hand
        except discord.HTTPException:
            raise ValueError("Discord refused – the bot needs “Ban Members” / “Moderate Members” and a role above theirs.")
    a = store.decide_appeal(a["id"], "accepted" if accept else "declined", note, by_id, by_name)
    log_event("mod", f"Appeal #{a['id']} from {a['user_name']} ({a['kind']}) {a['status']} by {by_name}"
              + (f" – “{a['note'][:120]}”" if a["note"] else ""), by_id, by_name)
    key = ("dm.appeal_unbanned" if a["kind"] == "ban" else "dm.appeal_untimeout") if accept else "dm.appeal_declined"
    await dm_t(a["user_id"], key, reason=a["note"])
    ch, mid = alert_chan("mod_channel_id"), get_raw(f"appeal_msg_{a['id']}")
    if ch is not None and mid:
        try:
            await ch.get_partial_message(int(mid)).edit(embed=appeal_embed(a), view=None)
        except discord.HTTPException:
            pass
    return a


async def handle_appeal_button(interaction: discord.Interaction):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Only staff can do this.", ephemeral=True)
    _, what, aid = interaction.data["custom_id"].split(":")
    a = store.get_appeal(int(aid))
    if a is None:
        return await interaction.response.send_message("I can't find this appeal any more.", ephemeral=True)
    await interaction.response.defer()
    try:
        await decide_appeal(a, what == "yes", None, interaction.user.id, interaction.user.display_name, is_admin(interaction.user))
    except ValueError as exc:
        await interaction.followup.send(str(exc), ephemeral=True)


# --------------------------------------------------------------- message log, temporary bans, player card
def remember_message(message: discord.Message):
    """Keep chat messages for a few days so staff can read what was deleted or edited (Moderation → Deleted messages)."""
    if not cfg("msglog_enabled") or message.guild is None or message.guild.id != GUILD_ID:
        return
    if isinstance(message.channel, discord.Thread) and message.channel.is_private():
        return                                              # bug-report tickets are stored with the report already
    store.log_message(message.id, message.channel.id, getattr(message.channel, "name", ""), message.author.id,
                      message.author.display_name, message.content, [a.url for a in message.attachments],
                      int(message.created_at.timestamp()))


async def ban_user(user, reason: str, by_id, by_name: str, days: int = 0) -> int:
    """Ban a member or a user id. days > 0 = the bot lifts the ban by itself after that many days. Returns the case number."""
    g = bot.get_guild(GUILD_ID)
    uid, name = user.id, getattr(user, "display_name", None) or getattr(user, "name", None) or f"User …{str(user.id)[-4:]}"
    until = int(time.time()) + days * 86400 if days else None
    why = reason + (f" (for {days} day{'s' if days != 1 else ''})" if days else "")
    await dm_t(uid, "dm.banned_days" if days else "dm.banned", reason=reason, days=days)
    await tell_appeal(uid)
    await g.ban(discord.Object(id=uid), reason=why[:500], delete_message_seconds=0)
    c = store.add_case(uid, name, "ban", why, by_id, by_name, minutes=days * 1440 if days else None)
    if until:
        store.set_temp_ban(uid, name, until, c)
    else:
        store.clear_temp_ban(uid)
    log_event("mod", f"{name} banned by {by_name}" + (f" for {days} day{'s' if days != 1 else ''}" if days else "") + f": {reason}", by_id, by_name)
    return c


async def lift_temp_bans(now: Optional[int] = None) -> int:
    """Every few minutes: unban the players whose temporary ban is over."""
    g, n = bot.get_guild(GUILD_ID), 0
    for t in store.due_temp_bans(now):
        try:
            await g.unban(discord.Object(id=t["user_id"]), reason="Temporary ban is over")
        except discord.NotFound:
            pass                                             # already unbanned by hand
        except discord.HTTPException as exc:
            log_event("system", f"Could not lift the temporary ban of {t['user_name']}: {exc}", None, brand())
            continue
        store.clear_temp_ban(t["user_id"])
        store.add_case(t["user_id"], t["user_name"], "unban", "Temporary ban is over", None, brand(), auto=True)
        log_event("mod", f"Temporary ban of {t['user_name']} is over – unbanned", None, brand())
        n += 1
    return n
