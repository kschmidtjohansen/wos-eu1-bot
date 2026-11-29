# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ------------------------------------------------------------ giveaways
GIVEAWAY_EMOJI = "🎉"


def parse_duration(text: str) -> int:
    """'30m', '2h', '1d 12h', '90' (minutes) -> minutes."""
    text = (text or "").strip().lower()
    if text.isdigit():
        return int(text)
    total = 0
    for n, u in re.findall(r"(\d+)\s*([dhm])", text):
        total += int(n) * {"d": 1440, "h": 60, "m": 1}[u]
    if not total:
        raise ValueError("Write the time like 30m, 2h or 1d.")
    return total


def giveaway_embed(g, winners=None) -> discord.Embed:
    ended = bool(g["ended"])
    e = discord.Embed(title=f"🎉 {g['prize'][:200]}", color=0x5C6370 if ended else 0xFF8A3D)
    if ended:
        w = winners if winners is not None else json.loads(g["winner_ids"] or "[]")
        e.description = (f"**Winner{'s' if len(w) != 1 else ''}:** " + " ".join(f"<@{i}>" for i in w)) if w else "No valid entries – nobody won."
        e.description += f"\n-# Ended <t:{g['ends_at']}:R> · {g['entries'] or 0} entries"
    else:
        e.description = (f"React with {GIVEAWAY_EMOJI} to enter!\nEnds <t:{g['ends_at']}:R> (<t:{g['ends_at']}:f>)\n"
                         f"**{g['winners']}** winner{'s' if g['winners'] != 1 else ''}"
                         + (f"\nOnly for <@&{g['role_id']}>" if g["role_id"] else ""))
    e.set_footer(text=f"{brand()} · hosted by {g['host_name'] or 'the team'}")
    return e


async def start_giveaway(channel_id: int, prize: str, minutes: int, winners: int, role_id, host_id, host_name: str):
    ch = bot.get_channel(int(channel_id))
    if ch is None:
        raise ValueError("Choose a channel the bot can see.")
    if not (1 <= minutes <= 60 * 24 * 60) or not (1 <= winners <= 20) or not (2 <= len(prize.strip()) <= 200):
        raise ValueError("Use 1 minute to 60 days, 1–20 winners and a prize of 2–200 characters.")
    gid = store.db.execute("INSERT INTO giveaways (channel_id, prize, winners, ends_at, role_id, host_id, host_name, created) VALUES (?,?,?,?,?,?,?,?)",
                           (ch.id, prize.strip(), winners, int(time.time()) + minutes * 60, role_id, host_id, host_name, int(time.time()))).lastrowid
    store.db.commit()
    msg = await ch.send(embed=giveaway_embed(store.get_giveaway(gid)))
    await msg.add_reaction(GIVEAWAY_EMOJI)
    store.db.execute("UPDATE giveaways SET message_id=? WHERE id=?", (msg.id, gid)); store.db.commit()
    log_event("admin", f"Giveaway #{gid} started by {host_name}: {prize} ({winners} winner(s), {minutes} min)", host_id, host_name)
    return gid


async def end_giveaway(gid: int, reroll: bool = False) -> list:
    """Draw the winners (or new ones). Returns the winner IDs."""
    import random
    g = store.get_giveaway(gid)
    if g is None:
        raise ValueError("Giveaway not found.")
    ch = bot.get_channel(g["channel_id"])
    if ch is None:
        raise ValueError("The giveaway's channel is gone.")
    msg = await ch.fetch_message(g["message_id"])
    users = []
    for r in msg.reactions:
        if str(r.emoji) == GIVEAWAY_EMOJI:
            users = [u async for u in r.users(limit=None)]
    guild = ch.guild
    old = set(json.loads(g["winner_ids"] or "[]")) if reroll else set()
    pool = []
    for u in users:
        if u.bot or u.id in old:
            continue
        m = guild.get_member(u.id)
        if m is None or (g["role_id"] and not any(r.id == g["role_id"] for r in m.roles)):
            continue
        pool.append(u.id)
    winners = random.sample(pool, min(g["winners"], len(pool))) if pool else []
    store.db.execute("UPDATE giveaways SET ended=1, winner_ids=?, entries=? WHERE id=?", (json.dumps(winners), len(pool) + len(old), gid))
    store.db.commit()
    g = store.get_giveaway(gid)
    await msg.edit(embed=giveaway_embed(g, winners))
    if winners:
        await ch.send(f"🎉 Congratulations {' '.join(f'<@{i}>' for i in winners)}! You won **{g['prize']}**" + (" (reroll)" if reroll else "") + ".",
                      reference=msg, allowed_mentions=discord.AllowedMentions(users=[discord.Object(id=i) for i in winners]))
    else:
        await ch.send("Nobody could win this giveaway – there were no valid entries.", reference=msg)
    log_event("admin", f"Giveaway #{gid} {'rerolled' if reroll else 'ended'}: {len(winners)} winner(s) from {len(pool)} entries", None, brand())
    return winners


giveaway_group = app_commands.Group(name="giveaway", description="Giveaways (moderators)", guild_ids=[GUILD_ID], guild_only=True)


@giveaway_group.command(name="start", description="Start a giveaway in this channel")
@app_commands.describe(prize="What people can win", duration="How long, e.g. 30m, 2h, 1d", winners="How many winners", role="Only members with this role can win")
async def giveaway_start(interaction: discord.Interaction, prize: str, duration: str, winners: app_commands.Range[int, 1, 20] = 1,
                         role: Optional[discord.Role] = None):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    try:
        gid = await start_giveaway(interaction.channel_id, prize, parse_duration(duration), winners, role.id if role else None,
                                   interaction.user.id, interaction.user.display_name)
    except (ValueError, discord.HTTPException) as exc:
        return await interaction.response.send_message(f"⚠️ {exc}", ephemeral=True)
    await interaction.response.send_message(f"🎉 Giveaway #{gid} started.", ephemeral=True)


@giveaway_group.command(name="end", description="End a giveaway now and draw the winners")
async def giveaway_end_cmd(interaction: discord.Interaction, giveaway: int):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    try:
        w = await end_giveaway(giveaway)
    except (ValueError, discord.HTTPException) as exc:
        return await interaction.followup.send(f"⚠️ {exc}", ephemeral=True)
    await interaction.followup.send(f"Done – {len(w)} winner(s).", ephemeral=True)


@giveaway_group.command(name="reroll", description="Draw new winners for an ended giveaway")
async def giveaway_reroll_cmd(interaction: discord.Interaction, giveaway: int):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    try:
        w = await end_giveaway(giveaway, reroll=True)
    except (ValueError, discord.HTTPException) as exc:
        return await interaction.followup.send(f"⚠️ {exc}", ephemeral=True)
    await interaction.followup.send(f"Rerolled – {len(w)} new winner(s).", ephemeral=True)


bot.tree.add_command(giveaway_group)


# ------------------------------------------------------------ timed messages
async def send_timer(t, now: Optional[int] = None) -> bool:
    ch = bot.get_channel(t["channel_id"])
    now = int(now or time.time())
    ok = False
    if ch is not None:
        if t["delete_previous"] and t["last_msg_id"]:
            try:
                await ch.get_partial_message(t["last_msg_id"]).delete()
            except discord.HTTPException:
                pass
        content = (f"<@&{t['role_id']}> " if t["role_id"] else "") + t["content"]
        try:
            msg = await ch.send(content[:2000], allowed_mentions=discord.AllowedMentions(roles=[discord.Object(id=t["role_id"])] if t["role_id"] else []))
            store.db.execute("UPDATE timers SET last_run=?, last_msg_id=? WHERE id=?", (now, msg.id, t["id"]))
            ok = True
        except discord.HTTPException as exc:
            log_event("system", f"Timed message “{t['name']}” could not be posted: {exc}", None, brand())
    else:
        log_event("system", f"Timed message “{t['name']}”: its channel is gone", None, brand())
    store.db.execute("UPDATE timers SET next_run=? WHERE id=?", (store.timer_next_run(t, now), t["id"]))
    store.db.commit()
    return ok


async def run_timers(now: Optional[int] = None) -> int:
    n = 0
    for t in store.due_timers(now):
        if await send_timer(t, now):
            n += 1
    return n
