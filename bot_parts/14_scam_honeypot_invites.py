# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ------------------------------------------------------------ scam & phishing guard
# Deletes messages that look like the usual Discord scams (fake Nitro/Steam/gems, look-alike links, hacked
# accounts spamming the same link in several channels), times the sender out, and logs it for the staff.
_URL = re.compile(r"(?:https?://|www\.)([^\s/<>\]\)\"']+)", re.I)
_INVITE = re.compile(r"(?:discord(?:app)?\.com/invite|discord\.gg)/([a-z0-9-]+)", re.I)
_SCAM_WORDS = re.compile(r"(free\s*nitro|nitro\s*(?:for\s*)?free|discord\s*nitro.*(?:free|gift|claim)|steam\s*(?:gift|community).*(?:free|claim)"
                         r"|claim\s+(?:your|the)\s+(?:gift|reward|prize|nitro)|free\s*(?:gems|diamonds|gift\s*codes?|skins?)\s*(?:here|now|at|:)"
                         r"|gift\s*code\s*generator|crypto\s*airdrop|airdrop.*(?:claim|free)|i'?m\s+leaving\s+cs|someone\s+gifted\s+you)", re.I)
_LOOKALIKE = ("discord.com", "discord.gg", "discordapp.com", "discord.gift", "steamcommunity.com", "steampowered.com",
              "centurygame.com", "whiteoutsurvival.com")
_recent_posts: dict = {}          # user_id -> [(ts, channel_id, message_id, fingerprint)]


def _edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _host(d: str) -> str:
    d = d.lower().split("@")[-1].split(":")[0].strip(".")
    return d[4:] if d.startswith("www.") else d


def scam_reason(text: str) -> Optional[str]:
    """Why this message looks like a scam, or None."""
    text = text or ""
    allow = {x.strip().lower() for x in (cfg("guard_allow_domains") or "").splitlines() if x.strip()}
    own = re.match(r"https?://([^/:]+)", cfg("giftcodes_site_url") or "")
    if own:
        allow.add(own.group(1).lower())                  # the server's own website is always fine
    hosts = [_host(m.group(1)) for m in _URL.finditer(text)]
    ok = lambda h: any(h == a or h.endswith("." + a) for a in allow)
    for h in hosts:
        if ok(h):
            continue
        if h.startswith("xn--") or ".xn--" in h:
            return f"disguised link ({h})"
        for real in _LOOKALIKE:
            if h != real and (_edit_distance(h, real) <= 3 or (real.split(".")[0] in h and not h.endswith(real))):
                return f"look-alike of {real} ({h})"
        if re.search(r"(nitro|free-?gift|steam-?gift|gift-?code|claim|airdrop)", h):
            return f"scam-style address ({h})"
    if hosts and _SCAM_WORDS.search(text):
        return "fake giveaway / free Nitro or gems with a link"
    if hosts and re.search(r"@(everyone|here)", text) and re.search(r"(free|gift|nitro|giveaway|claim)", text, re.I):
        return "mass ping with a giveaway link"
    if cfg("guard_block_invites"):
        for code in _INVITE.findall(text):
            if code.lower() not in {c.lower() for c in _invite_uses} | {"wos-eu1"}:
                return f"invite to another server ({code})"
    return None


def _burst(message) -> list:
    """The same link posted in 3+ channels within a minute (typical for hacked accounts): returns those messages."""
    if not _URL.search(message.content or ""):
        return []
    now = time.time()
    fp = re.sub(r"\s+", " ", (message.content or "").lower())[:200]
    items = [x for x in _recent_posts.get(message.author.id, []) if now - x[0] < 60] + [(now, message.channel.id, message.id, fp)]
    _recent_posts[message.author.id] = items[-10:]
    same = [x for x in items if x[3] == fp]
    return same if len({x[1] for x in same}) >= 3 else []


def _defang(s: str) -> str:
    return re.sub(r"https?://", "hxxp://", s).replace(".", "[.]")[:300]


async def guard_message(message) -> bool:
    """True when the message was removed."""
    if not cfg("guard_enabled") or message.guild is None or message.guild.id != GUILD_ID:
        return False
    if is_mod(message.author) or getattr(message.author, "bot", False):
        return False
    reason = scam_reason(message.content)
    burst = _burst(message) if not reason else []
    if burst:
        reason = f"same link posted in {len({x[1] for x in burst})} channels within a minute (hacked account?)"
    if not reason:
        return False
    removed = 0
    for cid, mid in ({(message.channel.id, message.id)} | {(x[1], x[2]) for x in burst}):
        ch = bot.get_channel(cid)
        try:
            store.mark_bot_delete(mid)
            await (ch.get_partial_message(mid) if ch else message).delete()
            removed += 1
        except discord.HTTPException:
            pass
    minutes = cfg("guard_timeout_minutes")
    timed = False
    if minutes and isinstance(message.author, discord.Member):
        try:
            await message.author.timeout(timedelta(minutes=minutes), reason=f"Scam guard: {reason}")
            timed = True
        except discord.HTTPException:
            pass
    await dm_t(message.author.id, "dm.guard", minutes=minutes if timed else 0)
    log_event("guard", f"Removed a message from {message.author.display_name} in #{getattr(message.channel, 'name', '?')}: {reason}"
              + (f" – timed out for {minutes} min" if timed else "") + f". Text: {_defang(message.content)}",
              message.author.id, message.author.display_name)
    return True


# ------------------------------------------------------------ honeypot
# A channel no real player posts in (the bot keeps a warning at the top). Spam bots and hacked accounts post in every
# channel they can see, so anyone who posts here is removed: soft-ban (ban + unban – deletes their recent messages
# everywhere, they may rejoin), kick, ban or timeout. Staff are never touched. Replaces a separate honeypot bot.
_honey_seen: dict = {}             # user id -> time, so a burst of messages is handled once


def honeypot_stats() -> dict:
    try:
        return json.loads(get_raw("honeypot_stats") or "{}")
    except ValueError:
        return {}


async def honeypot_message(message) -> bool:
    """True when the message was in the honeypot channel and was handled."""
    cid = cfg("honeypot_channel_id")
    if not cfg("honeypot_enabled") or not cid or message.guild is None or message.guild.id != GUILD_ID or message.channel.id != cid:
        return False
    m = message.author
    if getattr(m, "bot", False) or is_mod(m) or not isinstance(m, discord.Member):
        return False
    try:
        store.mark_bot_delete(message.id)
        await message.delete()
    except discord.HTTPException:
        pass
    now = time.time()
    if now - _honey_seen.get(m.id, 0) < 60:
        return True                                  # already being handled
    _honey_seen[m.id] = now
    g, action = message.guild, cfg("honeypot_action")
    hours, minutes = cfg("honeypot_delete_hours"), cfg("honeypot_timeout_minutes")
    chname = getattr(message.channel, "name", "honeypot")
    reason = f"Honeypot: posted in #{chname}"
    age_days = (discord.utils.utcnow() - m.created_at).days if getattr(m, "created_at", None) else None
    joined_days = (discord.utils.utcnow() - m.joined_at).days if getattr(m, "joined_at", None) else None
    # tell them first – after a kick or ban the bot can't DM them any more
    lg = lang_for(m.id)
    extra = {"softban": "honeypot.rejoin", "kick": "honeypot.rejoin", "ban": "honeypot.banned", "timeout": "honeypot.timeout"}[action]
    await dm(m.id, T("dm.honeypot", lg) + "\n\n" + T(extra, lg, minutes=minutes))
    if action == "ban":
        await tell_appeal(m.id)
    fail = None
    try:
        if action == "timeout":
            await m.timeout(timedelta(minutes=minutes), reason=reason)
        elif action == "kick":
            await m.kick(reason=reason)
        else:
            await g.ban(m, reason=reason + (" (soft-ban: messages cleaned, may rejoin)" if action == "softban" else ""),
                        delete_message_seconds=hours * 3600)
            if action == "softban":
                await g.unban(m, reason="Honeypot soft-ban – may rejoin")
    except discord.Forbidden:
        fail = {"timeout": "Timeout Members", "kick": "Kick Members"}.get(action, "Ban Members")
        fail = f"the bot is missing the “{fail}” permission (or its role is below theirs)"
    except discord.HTTPException as exc:
        fail = f"Discord refused: {exc.text or exc}"
    did = {"softban": "soft-banned (removed, recent messages deleted)", "kick": "kicked", "ban": "banned",
           "timeout": f"timed out for {minutes} min"}[action]
    if not fail:
        store.add_case(m.id, m.display_name, action, reason, None, brand(), minutes=minutes if action == "timeout" else None, auto=True)
    st = honeypot_stats()
    st["count"], st["last"] = int(st.get("count", 0)) + (0 if fail else 1), int(now)
    put_raw("honeypot_stats", json.dumps(st))
    who = f"{m.display_name} ({m.name}, id {m.id})"
    log_event("guard", f"🍯 Honeypot: {who} posted in #{chname} – " + (f"could NOT be removed: {fail}" if fail else did)
              + (f". Account {age_days} day(s) old" if age_days is not None else "") + f". Text: {_defang(message.content or '(files only)')}",
              m.id, m.display_name)
    ch = chan("alerts_channel_id") or chan("mod_channel_id")
    if ch is not None:
        e = discord.Embed(title="🍯 Honeypot caught someone" if not fail else "🍯 Honeypot: action failed",
                          color=0xF5A524 if not fail else 0xED4245,
                          description=f"{m.mention} posted in <#{cid}>.\n**{('Could not act: ' + fail) if fail else did.capitalize()}**")
        e.add_field(name="Account", value=f"{m.name} · id {m.id}\nCreated {age_days if age_days is not None else '?'} day(s) ago"
                    + (f" · joined {joined_days} day(s) ago" if joined_days is not None else ""), inline=False)
        e.add_field(name="Message", value=f"```{_defang(message.content or '(files only)')[:900]}```", inline=False)
        try:
            await ch.send(embed=e, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            pass
    return True


async def honeypot_notice_refresh():
    """Keep one warning message at the top of the honeypot channel (and remove it from an old channel)."""
    raw = (get_raw("honeypot_notice") or "").split(":")
    old_ch, old_id = (int(raw[0]), int(raw[1])) if len(raw) == 2 and raw[0].isdigit() and raw[1].isdigit() else (None, None)
    cid = cfg("honeypot_channel_id") if cfg("honeypot_enabled") and cfg("honeypot_notice") else None
    if old_ch and old_ch != cid:                               # turned off or moved: take the old warning down
        och = bot.get_channel(old_ch)
        if och is not None:
            try:
                await och.get_partial_message(old_id).delete()
            except discord.HTTPException:
                pass
        put_raw("honeypot_notice", "")
        old_ch = old_id = None
    if not cid:
        return
    ch = bot.get_channel(cid)
    if ch is None:
        return
    lang = cfg("default_language")
    e = discord.Embed(title=T("honeypot.title", lang), description=T("honeypot.text", lang), color=0xED4245)
    e.set_footer(text=f"{brand()} · 🍯")
    if old_id:
        try:
            await ch.get_partial_message(old_id).edit(embed=e)
            return
        except discord.NotFound:
            pass
    msg = await ch.send(embed=e)
    put_raw("honeypot_notice", f"{cid}:{msg.id}")
    try:
        await msg.pin(reason="Honeypot warning")
    except discord.HTTPException:
        pass


# ------------------------------------------------------------ invite tracker
# Remembers how often each invite link was used; when someone joins, the link whose count went up is theirs.
# Needs the bot permission "Manage Server" to read the invite list.
_invite_uses: dict = {}            # code -> (uses, inviter_id, max_uses)
_vanity_uses = [None]


_invite_gone: dict = {}            # code -> (uses, inviter_id, max_uses, deleted_at) – a one-time link is deleted the moment it's used
_invite_pool: list = []            # [(code, inviter_id)] uses we have seen but not yet matched to a join
_invite_lock = asyncio.Lock()


def _snapshot_invites():
    """Kept in the database, so joins while the bot was restarting can still be counted afterwards."""
    put_raw("invite_snapshot", json.dumps({"ts": int(time.time()), "codes": {c: list(v) for c, v in _invite_uses.items()},
                                          "vanity": _vanity_uses[0]}))


async def _fetch_invites(g) -> Optional[dict]:
    try:
        return {i.code: (i.uses or 0, i.inviter.id if i.inviter else None, i.max_uses or 0) for i in await g.invites()}
    except discord.HTTPException:
        return None


async def cache_invites(guild=None) -> bool:
    """On start: read every invite link. Joins that happened while the bot was offline are counted from the saved snapshot."""
    g = guild or bot.get_guild(GUILD_ID)
    if g is None:
        return False
    now = await _fetch_invites(g)
    if now is None:
        return False
    try:
        snap = json.loads(get_raw("invite_snapshot") or "{}")
    except ValueError:
        snap = {}
    _invite_uses.clear(); _invite_uses.update(now)
    if "VANITY_URL" in g.features:
        try:
            vi = await g.vanity_invite()          # None when the server has the feature but no vanity link set
            _vanity_uses[0] = vi.uses if vi else None
        except discord.HTTPException:
            pass
    if snap.get("codes") and cfg("invites_enabled"):
        try:
            await catch_up_joins(g, snap, now)
        except Exception as exc:  # noqa: BLE001
            print(f"[invites catch-up] {exc!r}")
    _snapshot_invites()
    return True


async def catch_up_joins(g, snap: dict, now: dict):
    """Members who joined while the bot was offline: give each one to an invite link that was used in that time."""
    before = {c: tuple(v) for c, v in snap["codes"].items()}
    credits = []
    for c, v in now.items():
        credits += [(c, v[1])] * max(0, v[0] - before.get(c, (0,))[0])
    for c, v in before.items():                          # one-time links used up while offline
        if c not in now and v[2] and v[0] + 1 >= v[2]:
            credits.append((c, v[1]))
    since = snap.get("ts") or 0
    known = {r["member_id"] for r in store.db.execute("SELECT member_id FROM invite_joins WHERE ts>=?", (since - 60,)).fetchall()}
    missed = sorted((m for m in g.members if not m.bot and m.joined_at and m.joined_at.timestamp() > since and m.id not in known),
                    key=lambda m: m.joined_at)
    days = cfg("invites_fake_days")
    n = 0
    for m in missed:
        code, inviter = credits.pop(0) if credits else (None, None)
        fake = bool(days) and (m.joined_at - m.created_at).days < days or (inviter == m.id)
        store.record_join(m.id, m.display_name, inviter, code, fake)
        n += 1
    if n:
        log_event("invite", f"Counted {n} member(s) who joined while the bot was restarting", None, brand())


def _take_credit(member_id: int):
    """Match the oldest unclaimed invite use to this join. When several people joined at the same moment the
    totals per inviter stay right even if the exact pairing can't be known."""
    if not _invite_pool:
        return None, None
    return _invite_pool.pop(0)


async def find_inviter(member):
    """(inviter_id, code) for a member who just joined, or (None, None) / (None, 'vanity')."""
    g = member.guild
    async with _invite_lock:                             # joins at the same moment are handled one by one
        before = dict(_invite_uses)
        now = await _fetch_invites(g)
        if now is None:
            return None, None
        _invite_uses.clear(); _invite_uses.update(now)
        for c, v in now.items():
            _invite_pool.extend([(c, v[1])] * max(0, v[0] - before.get(c, (0,))[0]))
        cutoff = time.time() - 120
        for c, v in list(_invite_gone.items()):          # a one-time link that ran out (Discord deletes it on use)
            if v[3] < cutoff:
                _invite_gone.pop(c, None)
        if not _invite_pool:
            gone = [c for c, v in before.items() if c not in now and v[2] and v[0] + 1 >= v[2]]
            gone += [c for c, v in _invite_gone.items() if c not in gone and v[2] and v[0] + 1 >= v[2]]
            if gone:
                c = gone[0]
                v = before.get(c) or _invite_gone.get(c)
                _invite_gone.pop(c, None)
                _snapshot_invites()
                return v[1], c
        if _invite_pool:
            res = _take_credit(member.id)
            _snapshot_invites()
            return res[1], res[0]
        if "VANITY_URL" in g.features:
            try:
                vi = await g.vanity_invite()
                v = vi.uses if vi else None
                old = _vanity_uses[0]
                _vanity_uses[0] = v
                if old is not None and v is not None and v > old:
                    _snapshot_invites()
                    return None, "vanity"
            except discord.HTTPException:
                pass
        _snapshot_invites()
        return None, None


async def track_join(member):
    if not cfg("invites_enabled"):
        return
    inviter_id, code = await find_inviter(member)
    days = cfg("invites_fake_days")
    fake = bool(days) and (discord.utils.utcnow() - member.created_at).days < days or inviter_id == member.id   # new account or self-invite
    store.record_join(member.id, member.display_name, inviter_id, code, fake)
    if inviter_id:
        c = store.invite_counts(inviter_id)
        text = f"{member.display_name} joined – invited by <@{inviter_id}> ({c['regular']} invite{'s' if c['regular'] != 1 else ''})"
        im = member.guild.get_member(inviter_id)
        name = im.display_name if im else f"user …{str(inviter_id)[-4:]}"
        log_event("invite", f"{member.display_name} joined – invited by {name} (now {c['regular']} invites, link {code})", inviter_id, name)
    else:
        text = f"{member.display_name} joined" + (" through the server's own link" if code == "vanity" else " – inviter unknown")
        log_event("invite", text, member.id, member.display_name)
    ch = chan("invites_channel_id")
    if ch is not None:
        age = (discord.utils.utcnow() - member.created_at).days
        why = "invited themselves" if inviter_id == member.id else f"account is only {age} day{'s' if age != 1 else ''} old"
        e = discord.Embed(description=f"📥 {member.mention} joined" + (f" – invited by <@{inviter_id}>" if inviter_id else
                          " via the server link" if code == "vanity" else " – inviter unknown"),
                          color=0xF0A33A if fake else 0x5BE0A8)
        e.add_field(name="Account", value=f"⚠️ **Fake** – {why}" if fake else f"✅ Real – {age} day{'s' if age != 1 else ''} old", inline=True)
        if code and code != "vanity":
            e.add_field(name="Link", value=f"`{code}`", inline=True)
        if inviter_id:
            e.set_footer(text=f"{c['regular']} invites · {c['total']} joined · {c['left']} left · {c['fake']} fake"
                              + (f" · {c['bonus']} bonus" if c.get("bonus") else ""))
        try:
            await ch.send(embed=e, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            pass


async def track_leave(member):
    if not cfg("invites_enabled"):
        return
    r = store.record_leave(member.id)
    if r is not None and r["inviter_id"]:
        im = member.guild.get_member(r["inviter_id"])
        name = im.display_name if im else f"user …{str(r['inviter_id'])[-4:]}"
        log_event("invite", f"{member.display_name} left – had been invited by {name}", r["inviter_id"], name)
    ch = chan("invites_channel_id")
    if ch is not None and r is not None:
        try:
            await ch.send(embed=discord.Embed(description=f"📤 {member.mention} left" + (f" – had been invited by <@{r['inviter_id']}>" if r["inviter_id"] else "")
                                              + (" · ⚠️ was a fake account" if r["fake"] else ""),
                                              color=0x5C6370), allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            pass


invites_group = app_commands.Group(name="invites", description="Who invited whom", guild_ids=[GUILD_ID], guild_only=True)


@invites_group.command(name="show", description="How many people someone has invited")
@app_commands.describe(user="Someone else (optional)")
async def invites_show(interaction: discord.Interaction, user: Optional[discord.Member] = None):
    who = user or interaction.user
    c = store.invite_counts(who.id)
    await interaction.response.send_message(
        f"📨 {who.mention} has **{c['regular']}** invite{'s' if c['regular'] != 1 else ''}"
        f" ({c['total']} joined · {c['left']} left" + (f" · {c['fake']} new accounts" if c["fake"] else "")
        + (f" · {c['bonus']} bonus" if c.get("bonus") else "") + ")",
        ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


@invites_group.command(name="bonus", description="Admins: give or take bonus invites")
@app_commands.describe(user="Who gets the bonus", amount="How many – use a minus to take away, e.g. -2")
async def invites_bonus(interaction: discord.Interaction, user: discord.Member, amount: app_commands.Range[int, -1000, 1000]):
    if not is_admin(interaction.user):
        return await interaction.response.send_message("Only admins can give bonus invites.", ephemeral=True)
    c = store.add_invite_bonus(user.id, amount, user.display_name)
    who = interaction.user.display_name
    log_event("invite", f"{who} gave {user.display_name} {amount:+d} bonus invite(s) – now {c['regular']} invites", interaction.user.id, who)
    await interaction.response.send_message(f"✅ {user.mention} {'got' if amount >= 0 else 'lost'} **{abs(amount)}** bonus invite"
                                            f"{'s' if abs(amount) != 1 else ''} – now **{c['regular']}** invites ({c['bonus']} bonus).",
                                            ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


@invites_group.command(name="top", description="Who has invited the most people")
async def invites_top(interaction: discord.Interaction):
    rows = store.invite_top(10)
    e = discord.Embed(title="📨 Top inviters", color=0x7DE3F4)
    e.description = "\n".join(f"**{i + 1}.** <@{r['inviter_id']}> – **{r['regular']}**" + (f" ({r['left']} left)" if r["left"] else "")
                              for i, r in enumerate(rows)) or "Nobody has invited anyone yet."
    e.set_footer(text="Counts people who are still here" + (" – including the counts carried over from Invite Tracker."
                     if store.invite_base_info()["players"] else ", from the day the bot started tracking."))
    await interaction.response.send_message(embed=e, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


# ---- carry over the counts from the old Invite Tracker bot, so nobody starts from zero
_IT_LINE = re.compile(r"<@!?(\d{15,21})>[^\n(]*?\(\s*(-?\d+)\s*regular\s*,\s*(-?\d+)\s*left\s*,\s*(-?\d+)\s*fake\s*,\s*(-?\d+)\s*bonus\s*\)", re.I)
_import_watch: dict = {}      # leaderboard message id -> (until, interaction) – next pages are imported as they are opened


def parse_invite_tracker(message_or_embeds) -> list:
    """[(user_id, joined, left, fake, bonus)] from an Invite Tracker leaderboard or /invites message."""
    embeds = getattr(message_or_embeds, "embeds", message_or_embeds) or []
    parts = [getattr(message_or_embeds, "content", "") or ""]
    for e in embeds:
        parts += [e.title or "", e.description or ""] + [f"{f.name}\n{f.value}" for f in e.fields]
    text = re.sub(r"[*_`]", "", "\n".join(parts))
    found = {}
    for m in _IT_LINE.finditer(text):
        found[int(m.group(1))] = tuple(int(x) for x in m.groups()[1:])
    return [(uid, *v) for uid, v in found.items()]


def import_invite_rows(rows, guild=None) -> list:
    out = []
    for uid, joined, left, fake, bonus in rows:
        m = guild.get_member(uid) if guild else None
        c = store.set_invite_base(uid, joined, left, fake, bonus, m.display_name if m else "")
        out.append((uid, c["regular"]))
    return out


@bot.tree.context_menu(name="Import invite counts", guild=_GUILD)
async def import_invites_menu(interaction: discord.Interaction, message: discord.Message):
    """Admins: right-click (long-press) Invite Tracker's leaderboard → Apps → Import invite counts."""
    if not is_admin(interaction.user):
        return await interaction.response.send_message("Only admins can import invite counts.", ephemeral=True)
    rows = parse_invite_tracker(message)
    if not rows:
        return await interaction.response.send_message(
            "I couldn't find any invite counts in that message. Use it on Invite Tracker's `/leaderboard invites` "
            "(or `/invites`) message – the lines that say “… regular, … left, … fake, … bonus”.", ephemeral=True)
    done = import_invite_rows(rows, interaction.guild)
    _import_watch[message.id] = (time.time() + 14 * 60, interaction)
    who = interaction.user.display_name
    log_event("invite", f"{who} carried over the invite counts of {len(done)} player(s) from Invite Tracker", interaction.user.id, who)
    lines = "\n".join(f"<@{u}> – **{n}** invites" for u, n in done[:10])
    await interaction.response.send_message(
        f"✅ Carried over **{len(done)}** player(s):\n{lines}\n\nNow press ▶ on the leaderboard to go through the next pages – "
        "I pick up every page you open for the next 14 minutes. Importing a page twice is safe.",
        ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


async def on_leaderboard_edit(payload: discord.RawMessageUpdateEvent):
    w = _import_watch.get(payload.message_id)
    if not w:
        return
    until, interaction = w
    if time.time() > until:
        _import_watch.pop(payload.message_id, None)
        return
    data = payload.data or {}
    embeds = [discord.Embed.from_dict(e) for e in data.get("embeds") or []]
    rows = parse_invite_tracker(embeds)
    if not rows:
        return
    done = import_invite_rows(rows, bot.get_guild(GUILD_ID))
    who = interaction.user.display_name
    log_event("invite", f"{who} carried over the invite counts of {len(done)} more player(s) from Invite Tracker", interaction.user.id, who)
    try:
        await interaction.followup.send(f"✅ Next page: carried over **{len(done)}** more player(s) "
                                        f"({', '.join(f'<@{u}> {n}' for u, n in done[:10])}).",
                                        ephemeral=True, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        pass


bot.tree.add_command(invites_group)
