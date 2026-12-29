# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# --------------------------------------------------------------- the game's website: download + server status
GAME_EVERY = 600                 # seconds between checks
_STATE_WORDS = {"online": "online", "up": "online", "operational": "online", "running": "online", "ok": "online",
                "offline": "offline", "down": "offline", "unreachable": "offline",
                "maintenance": "maintenance", "degraded": "degraded", "partial": "degraded"}


def _page_lines(html_text: str) -> list:
    import html as _html
    t = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html_text or "")
    t = re.sub(r"(?i)<br\s*/?>|</?(p|div|li|tr|td|th|h[1-6]|section|article|header|footer|dt|dd|ul|ol|table|span|b|strong|em|small|a|label|time)\b[^>]*>", "\n", t)
    t = _html.unescape(re.sub(r"<[^>]+>", " ", t))
    return [re.sub(r"\s+", " ", x).strip(" :–-·|") for x in t.split("\n") if x.strip(" :–-·|\t\r ")]


def parse_game_front(html_text: str, base: str) -> dict:
    """Download link, version and SHA-256 from the game's front page."""
    from urllib.parse import urljoin
    out = {}
    hrefs = re.findall(r"""href\s*=\s*["']([^"']+)["']""", html_text or "", re.I)
    apk = next((h for h in hrefs if re.search(r"\.apk(\?|#|$)", h, re.I)), None)
    if apk:
        out["apk"] = urljoin(base, apk)
    st = next((h for h in hrefs if re.search(r"status", h, re.I)), None)
    out["status_url"] = urljoin(base, st) if st else urljoin(base, "status.html")
    text = " ".join(_page_lines(html_text))
    m = re.search(r"(?:version|android|download|\bv)\s*v?(\d+\.\d+(?:\.\d+){0,2})", text, re.I) or re.search(r"\b(\d+\.\d+\.\d+)\b", text)
    if m:
        out["version"] = m.group(1)
    if not out.get("version") and apk:
        m = re.search(r"(\d+\.\d+\.\d+)", apk)
        if m:
            out["version"] = m.group(1)
    m = re.search(r"\b([a-fA-F0-9]{64})\b", html_text or "")
    if m:
        out["sha256"] = m.group(1).lower()
    return out


def parse_game_status(html_text: str) -> dict:
    """Services and their state from the game's status page ("Website online", "Game server: offline" …)."""
    lines, items, note = _page_lines(html_text), [], ""
    words = "|".join(_STATE_WORDS)
    for i, ln in enumerate(lines):
        m = re.fullmatch(rf"(.{{2,40}}?)\s*(?:is|:|–|-)?\s*\b({words})\b\.?", ln, re.I)
        if m and not re.search(r"status|checked", m.group(1), re.I):
            items.append({"name": m.group(1).strip(" :–-").capitalize(), "state": _STATE_WORDS[m.group(2).lower()]})
        elif re.fullmatch(rf"({words})\.?", ln, re.I) and i and not re.fullmatch(rf"({words})", lines[i - 1], re.I) \
                and len(lines[i - 1]) <= 40 and not re.search(r"status", lines[i - 1], re.I):
            items.append({"name": lines[i - 1].capitalize(), "state": _STATE_WORDS[ln.rstrip(".").lower()]})
        if re.search(r"checked|updated|last check", ln, re.I) and not note:
            note = ln[:200]
    seen, uniq = set(), []
    for it in items:
        if it["name"].lower() not in seen:
            seen.add(it["name"].lower()); uniq.append(it)
    return {"items": uniq[:8], "note": note}


async def _probe(host_port: str) -> Optional[dict]:
    """Optional live check: can the game server's port be reached right now?"""
    hp = (host_port or "").strip()
    if not hp:
        return None
    host, _, port = hp.rpartition(":")
    if not host or not port.isdigit():
        return {"state": "unknown", "error": "Write it as host:port"}
    t0 = time.monotonic()
    try:
        _, w = await asyncio.wait_for(asyncio.open_connection(host.strip("[]"), int(port)), timeout=6)
        w.close()
        return {"state": "online", "ms": int((time.monotonic() - t0) * 1000)}
    except Exception:  # noqa: BLE001
        return {"state": "offline"}


async def check_game(force: bool = False) -> dict:
    """Read the game's website (download link, version) and its status page. Kept for the players' website and the dashboard."""
    old = store.game_status()
    now = int(time.time())
    if not cfg("game_enabled") or not (cfg("game_site_url") or "").strip():
        return old
    if not force and now - int(old.get("checked") or 0) < GAME_EVERY - 30:
        return old
    base = cfg("game_site_url").strip()
    new = {"checked": now, "source": base, "site": "offline", "items": old.get("items") or [], "note": old.get("note", ""),
           "version": old.get("version"), "apk": old.get("apk"), "sha256": old.get("sha256"), "status_url": old.get("status_url"),
           "since": dict(old.get("since") or {})}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15), headers={"User-Agent": "WOS-EU1-bot"}) as s:
            async with s.get(base) as r:
                front = await r.text(errors="replace")
                new["site"] = "online" if r.status < 500 else "offline"
            if new["site"] == "online":
                new.update({k: v for k, v in parse_game_front(front, base).items() if v})
                try:
                    async with s.get(new["status_url"]) as r:
                        if r.status < 400:
                            st = parse_game_status(await r.text(errors="replace"))
                            if st["items"]:
                                new["items"], new["note"] = st["items"], st["note"]
                except Exception:  # noqa: BLE001
                    pass
    except Exception as exc:  # noqa: BLE001
        new["error"] = str(exc)[:200] or exc.__class__.__name__
    live = await _probe(cfg("game_check_host"))
    if live:
        new["live"] = live
    new["game"] = (live or {}).get("state") if live and live.get("state") != "unknown" else \
        next((i["state"] for i in new["items"] if re.search(r"game|server", i["name"], re.I)), None) or \
        ("offline" if new["site"] == "offline" and not new["items"] else None)
    if new["game"] != old.get("game"):
        new["since"]["game"] = now
    if new["site"] != old.get("site"):
        new["since"]["site"] = now
    put_raw("game_status", json.dumps(new))
    if old and old.get("game") and new["game"] and old.get("game") != new["game"] and cfg("game_status_alert"):
        ch = alert_chan("admin_channel_id")
        if ch is not None:
            icon_ = {"online": "🟢", "offline": "🔴"}.get(new["game"], "🟠")
            try:
                await ch.send(f"{icon_} **Game server is {new['game']}** (was {old['game']}) – from {new.get('status_url') or base}",
                              allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                pass
        log_event("system", f"Game server is {new['game']} (was {old.get('game')})", None, brand())
    if new.get("version") and new["version"] != old.get("version") and old.get("version"):
        log_event("system", f"New game version on the game's website: {new['version']} (was {old['version']})", None, brand())
    return new


# --------------------------------------------------------------- raid mode
_recent_joins: list = []          # (ts, member_id)


def raid_view() -> discord.ui.View:
    v = discord.ui.View(timeout=None)
    v.add_item(discord.ui.Button(label="Lift raid mode", emoji="✅", style=discord.ButtonStyle.success, custom_id="raid:lift"))
    return v


async def start_raid(by: str, by_id=None, joins=None, auto: bool = False) -> dict:
    st = store.raid_state()
    if st["active"]:
        return st
    joins = [str(x) for x in (joins or [])][-500:]
    gate = bool(access_cfg().get("member_role"))
    text = (f"🛡️ **Raid mode is ON** – {len(joins)} accounts joined within {cfg('raid_minutes')} minutes." if auto
            else f"🛡️ **Raid mode switched ON by {by}.**")
    text += ("\nNew members can't get past the device question and aren't welcomed until someone lifts it." if gate else
             "\nNew members aren't welcomed until someone lifts it. (Set up the device question under Members to also keep them out of the channels.)")
    alert = None
    ch = alert_chan("mod_channel_id")
    if ch is not None:
        try:
            m = await ch.send(f"{staff_ping('mod')[0]} {text}", view=raid_view(), allowed_mentions=_ROLE_PING)
            alert = m.id
        except discord.HTTPException:
            pass
    st = {"active": True, "since": int(time.time()), "by": by, "joins": joins, "ended": None, "alert": alert}
    store.save_raid(st)
    log_event("mod", f"Raid mode ON – {len(joins)} joins in {cfg('raid_minutes')} min" if auto else f"Raid mode switched on by {by}", by_id, by)
    if cfg("raid_lockdown"):
        try:
            await lockdown(True, None, by_id, by, "Raid mode")
        except Exception as exc:  # noqa: BLE001 – raid mode itself is already on
            print(f"[raid lockdown] {exc!r}")
    return store.raid_state()


async def lift_raid(by: str, by_id=None) -> dict:
    st = store.raid_state()
    if not st["active"]:
        return st
    st.update(active=False, ended=int(time.time()))
    store.save_raid(st)
    _recent_joins.clear()
    log_event("mod", f"Raid mode lifted by {by} – {len(st['joins'])} joined while it was on", by_id, by)
    if lockdown_state().get("reason") == "Raid mode":
        try:
            await lockdown(False, None, by_id, by)
        except Exception as exc:  # noqa: BLE001
            print(f"[raid lockdown] {exc!r}")
    ch = alert_chan("mod_channel_id")
    if ch is not None and st.get("alert"):
        try:
            await ch.get_partial_message(st["alert"]).edit(
                content=f"🛡️ Raid mode was on for {max(1, (st['ended'] - st['since']) // 60)} min – lifted by {by}. "
                        f"{len(st['joins'])} joined meanwhile; they can answer the device question now.", view=None)
        except discord.HTTPException:
            pass
    return store.raid_state()


async def raid_join(member) -> bool:
    """Called for every join. True while raid mode is on (the new member is held at the door)."""
    st = store.raid_state()
    if st["active"]:
        st["joins"] = (st["joins"] + [str(member.id)])[-500:]
        store.save_raid(st)
        return True
    if not cfg("raid_enabled"):
        return False
    now = time.time()
    _recent_joins.append((now, member.id))
    window = cfg("raid_minutes") * 60
    _recent_joins[:] = [x for x in _recent_joins if now - x[0] <= window][-500:]
    if len(_recent_joins) >= cfg("raid_joins"):
        await start_raid(brand(), None, [x[1] for x in _recent_joins], auto=True)
        return True
    return False


async def raid_tick():
    """Lift raid mode by itself when that is switched on and the joins have calmed down."""
    st = store.raid_state()
    mins = cfg("raid_auto_lift_minutes")
    if st["active"] and mins and time.time() - st["since"] >= mins * 60:
        await lift_raid(f"{brand()} (after {mins} min)")


@bot.tree.command(name="raid", description="Switch raid mode on or off (moderators)", guild=_GUILD)
@app_commands.describe(mode="on = hold new members at the door · off = let them in again")
@app_commands.choices(mode=[app_commands.Choice(name="on", value="on"), app_commands.Choice(name="off", value="off")])
@app_commands.guild_only()
async def raid_cmd(interaction: discord.Interaction, mode: app_commands.Choice[str]):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    who = interaction.user.display_name
    if mode.value == "on":
        await start_raid(who, interaction.user.id)
        await interaction.followup.send("🛡️ Raid mode is on. New members wait at the door until you use `/raid off`.", ephemeral=True)
    else:
        st = await lift_raid(who, interaction.user.id)
        await interaction.followup.send(f"✅ Raid mode is off. {len(st['joins'])} joined while it was on.", ephemeral=True)


async def handle_raid_button(interaction: discord.Interaction):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Only staff can do this.", ephemeral=True)
    await interaction.response.defer()
    await lift_raid(interaction.user.display_name, interaction.user.id)


async def community_tick():
    """Every minute: finish giveaways and post timed messages."""
    for g in store.due_giveaways():
        try:
            await end_giveaway(g["id"])
        except Exception as exc:  # noqa: BLE001
            store.db.execute("UPDATE giveaways SET ended=1 WHERE id=?", (g["id"],)); store.db.commit()
            log_event("system", f"Giveaway #{g['id']} could not be drawn: {exc}", None, brand())
    await run_timers()
    try:
        await raid_tick()
    except Exception as exc:  # noqa: BLE001
        print(f"[raid mode] {exc!r}")
    try:
        await lift_temp_bans()
    except Exception as exc:  # noqa: BLE001
        print(f"[temporary bans] {exc!r}")
    try:
        await check_game()
    except Exception as exc:  # noqa: BLE001
        print(f"[game status] {exc!r}")


async def run_schedules(now=None):
    """Called every few minutes: posts the weekly digest when it is due.
    Returns the names of what was posted."""
    from datetime import datetime, timedelta
    now = now or datetime.now(store.tz())
    done = []
    try:
        await partner_clean_codes()
    except Exception as exc:  # noqa: BLE001
        print(f"[promoter codes] {exc!r}")
    try:
        while store.purge_msg_log(cfg("msglog_days"), batch=500) == 500:      # in small steps, giving Discord a turn between them
            await asyncio.sleep(0.05)
    except Exception as exc:  # noqa: BLE001
        print(f"[message log] {exc!r}")
    try:
        if await scan_duplicates():
            done.append("duplicates")
    except Exception as exc:  # noqa: BLE001
        print(f"[duplicate scan] {exc!r}")
    if cfg("digest_enabled"):
        days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
        monday = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        due = monday + timedelta(days=days.index(cfg("digest_weekday")), hours=cfg("digest_hour"))
        week = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}"
        if due <= now < due + timedelta(hours=36) and get_raw("digest_last") != week:
            try:
                await post_digest()
                put_raw("digest_last", week)
                done.append("digest")
            except (ValueError, discord.HTTPException) as exc:
                put_raw("digest_last", week)               # don't retry every 10 minutes
                log_event("system", f"Could not post the weekly digest: {exc}", None, brand())
    if cfg("devlist_enabled") and cfg("devlist_channel_id"):
        today = now.strftime("%Y-%m-%d")
        due = now.replace(hour=cfg("devlist_hour"), minute=0, second=0, microsecond=0)
        if now >= due and get_raw("devlist_day") != today:
            put_raw("devlist_day", today)                  # once a day, even if Discord refuses
            try:
                await post_dev_list()
                done.append("devlist")
            except (ValueError, discord.HTTPException) as exc:
                log_event("system", f"Could not post the developers' list: {exc}", None, brand())
    if cfg("weekly_enabled") and cfg("weekly_channel_id"):
        days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
        monday = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
        due = monday + timedelta(days=days.index(cfg("weekly_weekday")), hours=cfg("weekly_hour"))
        week = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}"
        if due <= now < due + timedelta(hours=36) and get_raw("weekly_last") != week:
            put_raw("weekly_last", week)
            try:
                await post_weekly()
                done.append("weekly")
            except (ValueError, discord.HTTPException) as exc:
                log_event("system", f"Could not publish the weekly post: {exc}", None, brand())
    return done


def snapshot_members():
    """Keeps today's member count current; on the very first run rebuilds the last 90 days from join dates."""
    g = bot.get_guild(GUILD_ID)
    if g is None or not g.member_count:
        return
    joined = [m.joined_at.timestamp() for m in g.members if m.joined_at and not m.bot]
    if g.chunked and len(joined) >= g.member_count * 0.9:
        store.backfill_members(joined, g.member_count)
    store.record_members(g.member_count)


@tasks.loop(minutes=1)
async def gift_loop():
    """Keeps the gift-code announcements and list exact to the minute; giveaways and timed messages too."""
    await run_step("reason prompts", sweep_prompts)
    await run_step("scheduled gift codes", publish_scheduled_codes)
    await run_step("automatic patch notes", patch_auto_check)
    if int(time.time()) // 60 % 10 == 0:                  # every 10 minutes: the Action column of the bug sheet
        await run_step("bug sheet actions", sheet_action_check)
    await run_step("bug sheet update", sheet_hourly_check)  # every hour (setting): new bugs into the shared sheet
    if cfg("giftcodes_enabled"):
        await run_step("gift codes", sync_gift_messages)
        await run_step("gift codes ending", remind_ending_codes)
    await run_step("giveaways & timers", community_tick)


@gift_loop.before_loop
async def _before_gift():
    await bot.wait_until_ready()


@tasks.loop(minutes=10)
async def schedule_loop():
    # each step on its own: one failing step used to skip everything after it for 10 minutes
    await run_step("member count", snapshot_members)
    await run_step("known issues board", safe_refresh_board)
    await run_step("gift-code redeem start", start_redeem)
    await run_step("waiting bug pings", ping_waiting_bugs)
    await run_step("info tickets", check_info_tickets)
    await run_step("scheduled posts", run_schedules)
    await run_step("memory clean-up", prune_caches)


@schedule_loop.before_loop
async def _before_schedule():
    await bot.wait_until_ready()


@bot.tree.command(name="digest", description="Post the weekly bug digest now (admins)", guild=_GUILD)
@app_commands.default_permissions(administrator=True)
@app_commands.guild_only()
async def digest_cmd(interaction: discord.Interaction):
    if not is_admin(interaction.user):
        return await interaction.response.send_message("Admins only.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    try:
        ch = await post_digest(force=True)
    except ValueError as exc:
        return await interaction.followup.send(f"⚠️ {exc}", ephemeral=True)
    await interaction.followup.send(f"✅ Posted in {ch.mention}.", ephemeral=True)


@bot.tree.command(name="duplicate", description="Close a bug as a duplicate of another bug (moderators)",
                  guild=_GUILD)
@app_commands.describe(bug="The bug number to close", of="The number of the original bug")
@app_commands.guild_only()
async def duplicate_cmd(interaction: discord.Interaction, bug: int, of: int):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    r = get_bug(bug)
    if r is None:
        return await interaction.response.send_message(f"Bug #{bug} doesn't exist.", ephemeral=True)
    if r["status"] not in MOD_OPEN and not is_admin(interaction.user):
        return await interaction.response.send_message(
            f"Bug #{bug} has already been handled – only admins can change it now.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    try:
        await apply_bug_status(r, "rejected", interaction.user.display_name, interaction.user.id,
                               duplicate_of=of, log_kind="mod")
    except ValueError as exc:
        return await interaction.followup.send(f"⚠️ {exc}", ephemeral=True)
    await interaction.followup.send(f"Bug #{bug} closed as a duplicate of #{of}. The reporter was told.",
                                    ephemeral=True)


@bot.tree.command(name="reply", description="Send the reporter of a bug a message by DM (moderators)",
                  guild=_GUILD)
@app_commands.describe(bug="The bug number", canned="A ready-made reply (edit them on the dashboard)",
                       custom="Your own text (added after the ready-made reply)")
@app_commands.guild_only()
async def reply_cmd(interaction: discord.Interaction, bug: int, canned: Optional[str] = None,
                    custom: Optional[str] = None):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    parts = []
    if canned:
        row = next((x for x in store.list_replies() if str(x["id"]) == canned), None)
        if row is None:
            return await interaction.response.send_message("I don't know that ready-made reply.", ephemeral=True)
        parts.append(row["text"])
    if custom:
        parts.append(custom)
    if not parts:
        return await interaction.response.send_message("Pick a ready-made reply or write your own text.",
                                                       ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    try:
        ok = await send_bug_reply(bug, "\n\n".join(parts), interaction.user.display_name, interaction.user.id)
    except ValueError as exc:
        return await interaction.followup.send(f"⚠️ {exc}", ephemeral=True)
    await interaction.followup.send("✅ Sent." if ok else "⚠️ I couldn't DM them (their DMs are closed).",
                                    ephemeral=True)


@reply_cmd.autocomplete("canned")
async def reply_autocomplete(interaction: discord.Interaction, current: str):
    return [app_commands.Choice(name=x["title"][:100], value=str(x["id"]))
            for x in store.list_replies() if current.lower() in x["title"].lower()][:25]


@bot.tree.command(name="mybugs", description="See the status of your bug reports and suggestions", guild=_GUILD)
@app_commands.guild_only()
async def mybugs_cmd(interaction: discord.Interaction):
    uid = interaction.user.id
    lg = lang_for(uid)
    bugs = db.execute("SELECT * FROM bug_reports WHERE reporter_id=? ORDER BY id DESC LIMIT 10", (uid,)).fetchall()
    sugs = db.execute("SELECT * FROM suggestions WHERE author_id=? ORDER BY id DESC LIMIT 5", (uid,)).fetchall()
    if not bugs and not sugs:
        return await interaction.response.send_message(T("my.none", lg), ephemeral=True)
    e = discord.Embed(title=T("my.title", lg), color=0x5865F2)
    if bugs:
        lines = []
        for x in bugs:
            extra = f" (duplicate of #{x['duplicate_of']})" if x["duplicate_of"] else ""
            lines.append(f"**#{x['id']}** {store.bug_summary(x)[:70]}\n└ {T('st.' + x['status'], lg)}{extra}")
        e.add_field(name="🐛 " + T("my.bugs", lg), value="\n".join(lines)[:1024], inline=False)
    if sugs:
        lines = [f"**#{x['id']}** {x['text'].splitlines()[0][:70]}\n└ {T('st.sug_' + x['status'], lg)}" for x in sugs]
        e.add_field(name="💡 " + T("my.sugs", lg), value="\n".join(lines)[:1024], inline=False)
    e.set_footer(text="Only the latest ones are shown · " + brand())
    await interaction.response.send_message(embed=e, ephemeral=True)


@bot.tree.command(name="block", description="Stop a player from sending reports/suggestions (moderators)",
                  guild=_GUILD)
@app_commands.describe(user="The player", reason="Why (only staff see this)",
                       days="For how many days (leave empty = until you unblock them)")
@app_commands.guild_only()
async def block_cmd(interaction: discord.Interaction, user: discord.Member, reason: Optional[str] = None,
                    days: Optional[app_commands.Range[int, 1, 365]] = None):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    if user.bot or is_mod(user) or user.id == interaction.user.id:
        return await interaction.response.send_message("You can't block that person.", ephemeral=True)
    store.block_user(user.id, reason or "", days, interaction.user.display_name)
    log_event("block", f"{user.display_name} blocked by {interaction.user.display_name}"
              + (f" for {days} day(s)" if days else "") + (f": {reason}" if reason else ""),
              interaction.user.id, interaction.user.display_name)
    await interaction.response.send_message(
        f"🚫 {user.mention} can no longer open tickets" + (f" for {days} day(s)." if days else " until you unblock them."),
        ephemeral=True)


@bot.tree.command(name="unblock", description="Let a blocked player send reports again (moderators)", guild=_GUILD)
@app_commands.describe(user="The player")
@app_commands.guild_only()
async def unblock_cmd(interaction: discord.Interaction, user: discord.User):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    if store.unblock_user(user.id):
        log_event("block", f"{user.display_name} unblocked by {interaction.user.display_name}",
                  interaction.user.id, interaction.user.display_name)
        return await interaction.response.send_message(f"✅ {user.mention} can send reports again.", ephemeral=True)
    await interaction.response.send_message("That person isn't blocked.", ephemeral=True)


@bot.tree.command(name="blocklist", description="Show who is blocked (moderators)", guild=_GUILD)
@app_commands.guild_only()
async def blocklist_cmd(interaction: discord.Interaction):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    rows = store.list_blocks()
    if not rows:
        return await interaction.response.send_message("Nobody is blocked.", ephemeral=True)
    lines = [f"<@{x['user_id']}>" + (f" · until <t:{x['until']}:d>" if x["until"] else " · until removed")
             + (f" · {x['reason']}" if x["reason"] else "") for x in rows[:25]]
    await interaction.response.send_message("**Blocked players**\n" + "\n".join(lines)[:1900], ephemeral=True)
