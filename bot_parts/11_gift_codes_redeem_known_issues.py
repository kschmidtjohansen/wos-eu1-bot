# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ------------------------------------------------------------- gift codes
# Flow: new codes get their own announcement (code blocks + Copy button) for the "new" period (24 h by default,
# the same as the website's "New" section). After that they leave the announcement – which is deleted when it
# is empty – and join the "Active gift codes" list. An expired code disappears from wherever it is.

def gift_ping():
    """(content, allowed_mentions) for the announcement, from the dashboard setting."""
    p, role = cfg("giftcodes_ping"), (cfg("giftcodes_role_id") or "").strip()
    if p == "everyone":
        return "@everyone", discord.AllowedMentions(everyone=True)
    if p == "here":
        return "@here", discord.AllowedMentions(everyone=True)
    if p == "role" and role.isdigit():
        return f"<@&{role}>", discord.AllowedMentions(roles=[discord.Object(id=int(role))])
    return None, discord.AllowedMentions.none()


def gift_block(r) -> str:
    """One code in code format, with its reward and time left underneath."""
    info = []
    if r["reward"]:
        info.append(f"🎁 {r['reward']}")
    if r["expires_at"]:
        t = r["expires_at"]
        info.append("⏳ " + T("gift.until", time=f"<t:{t}:f>", relative=f"<t:{t}:R>"))
    else:
        info.append("♾️ " + T("gift.never"))
    return f"```\n{r['code']}\n```-# {' · '.join(info)}\n"


def _chunks(head: str, blocks: list, tail: str = "", limit: int = 1950) -> list:
    """Split blocks over as few messages as possible (Discord allows 2,000 characters per message)."""
    out, cur = [], head
    for b in blocks:
        if len(cur) + len(b) > limit - len(tail):
            out.append(cur)
            cur = ""
        cur += b
    out.append(cur + tail)
    return out


def site_url() -> Optional[str]:
    u = (cfg("giftcodes_site_url") or "").strip()
    return u if u.lower().startswith(("http://", "https://")) else None


def announced_rows(msg_id: int, now=None):
    """Codes that still belong in this announcement: active and still new."""
    now = now or int(time.time())
    return [r for r in db.execute("SELECT * FROM gift_codes WHERE msg_id=? ORDER BY id", (msg_id,)).fetchall()
            if store.gift_code_state(r, now) == "new"]


def announcement_text(rows, ping: Optional[str] = None) -> str:
    head = (f"{ping}\n" if ping else "") + (T("gift.new_one") if len(rows) == 1 else T("gift.new_many", n=len(rows))) + "\n"
    return head + "".join(gift_block(r) for r in rows)


class GiftCopyView(discord.ui.View):
    """📋 Copy under an announcement (persistent): sends each code privately as plain text, one per
    message, so phone players can hold it and copy it without any formatting."""

    def __init__(self):
        super().__init__(timeout=None)
        self.copy.label = T("gift.copy_btn")[:80]
        url = site_url()
        if url:
            self.add_item(discord.ui.Button(label=T("gift.website")[:80], url=url, emoji="🌐"))

    @discord.ui.button(label="Copy code", emoji="📋", style=discord.ButtonStyle.secondary, custom_id="gift:copy")
    async def copy(self, interaction: discord.Interaction, button: discord.ui.Button):
        codes = gift_codes_from_message(interaction.message)
        active = {r["code"] for r in store.active_gift_codes()}
        codes = [c for c in codes if c in active] or codes
        if not codes:
            return await interaction.response.send_message(T("gift.none", ilang(interaction)), ephemeral=True)
        await interaction.response.send_message(codes[0], ephemeral=True)
        for c in codes[1:10]:
            await interaction.followup.send(c, ephemeral=True)


def gift_codes_from_message(msg) -> list:
    if msg is None:
        return []
    found = re.findall(r"```\s*([^`\s]+)\s*```", msg.content or "")
    if not found:
        for e in msg.embeds:
            found += re.findall(r"`([^`\s]+)`", e.description or "")
    return found


async def add_gift_codes(items, by_name: str, by_id=None, announce: bool = True):
    """Save one or more codes [(code, reward, hours)] and announce them together.
    Returns (rows, skipped [(code, why)], warning or None)."""
    rows, skipped = [], []
    for code, reward, hours in items:
        try:
            rows.append(store.add_gift_code(code, reward, hours, by_name))
        except ValueError as exc:
            skipped.append((code, str(exc)))
    warning = None
    ch = chan("giftcodes_channel_id")
    if rows and announce and ch is None:
        warning = "Saved, but no gift-codes channel is chosen, so it wasn't announced (Channels page)."
    elif rows and announce:
        ping, mentions = gift_ping()
        parts = _chunks((f"{ping}\n" if ping else "") + (T("gift.new_one") if len(rows) == 1 else T("gift.new_many", n=len(rows))) + "\n",
                        [gift_block(r) for r in rows])
        i = 0
        try:
            for n, part in enumerate(parts):
                count = part.count("```") // 2
                msg = await ch.send(content=part, view=GiftCopyView(), allowed_mentions=mentions if n == 0 else discord.AllowedMentions.none())
                for r in rows[i:i + count]:
                    store.set_gift_code(r["id"], msg_id=msg.id)
                i += count
        except discord.HTTPException as exc:
            warning = f"Saved, but Discord refused the announcement: {exc.text or exc}"
    for r in rows:
        log_event("admin", f"Gift code {r['code']} added ({store.gift_duration_label((r['expires_at'] - r['created_at']) // 3600 if r['expires_at'] else None)})",
                  by_id, by_name)
    if rows:
        await safe_refresh_gift_list()
        start_redeem()
        if announce:
            try:
                await partner_codes(rows)
            except Exception as exc:  # noqa: BLE001 – promoters must never block our own announcement
                print(f"[promoter codes] {exc!r}")
            first = rows[0]
            push_soon("codes", "🎁 New gift code" + ("s" if len(rows) > 1 else "") + "!",
                      (first["code"] + (f" – {first['reward']}" if first["reward"] else "")) if len(rows) == 1
                      else ", ".join(r["code"] for r in rows[:4]) + (" …" if len(rows) > 4 else ""), "codes.html")
    return [store.get_gift_code(r["id"]) for r in rows], skipped, warning


async def add_gift_code(code: str, reward: str, hours, by_name: str, by_id=None, announce: bool = True):
    """Save a code and announce it. Returns (row, warning or None)."""
    rows, skipped, warning = await add_gift_codes([(code, reward, hours)], by_name, by_id, announce)
    if skipped:
        raise ValueError(skipped[0][1])
    return rows[0], warning


_schedule_lock = asyncio.Lock()


async def publish_scheduled_codes(now=None) -> int:
    """Publish the scheduled gift codes whose time has come, exactly as if they were added by hand then.
    If the bot was offline at that moment they go out as soon as it is back. Returns how many were published."""
    async with _schedule_lock:
        return await _publish_due(now)


async def _publish_due(now=None) -> int:
    now = now or int(time.time())
    active = {g["code"].lower() for g in store.active_gift_codes(now)}
    for r in store.scheduled_gift_codes():          # left half-way by a crash: finish it, never post it twice
        if r["state"] == "publishing":
            if r["code"].lower() in active:
                store.delete_scheduled_code(r["id"])
            else:
                store.set_scheduled_code(r["id"], state="waiting")
    done = 0
    for r in store.due_scheduled_codes(now):
        store.set_scheduled_code(r["id"], state="publishing")          # never twice, even if this runs again meanwhile
        late = now - r["publish_at"]
        by = (r["created_by"] or "Staff") + " (scheduled)"
        try:
            rows, skipped, warning = await add_gift_codes([(r["code"], r["reward"] or "", r["hours"])], by, r["created_by_id"],
                                                          announce=bool(r["announce"]))
        except Exception as exc:  # noqa: BLE001 – keep it visible instead of losing it
            rows, skipped, warning = [], [(r["code"], f"{exc!r}"[:200])], None
        if rows:
            store.delete_scheduled_code(r["id"])
            done += 1
            log_event("admin", f"Scheduled gift code {r['code']} published" + (f" ({late // 60} min late – the bot was offline)" if late >= 300 else "")
                      + (f". {warning}" if warning else ""), r["created_by_id"], by)
            if warning:
                await scheduled_code_problem(r, warning)
        else:
            why = skipped[0][1] if skipped else "unknown reason"
            store.set_scheduled_code(r["id"], state="failed", note=why[:300])
            log_event("admin", f"Scheduled gift code {r['code']} was NOT published: {why}", r["created_by_id"], by)
            await scheduled_code_problem(r, f"It was not published: {why}")
    return done


async def scheduled_code_problem(r, text: str):
    """Tell the admins in the staff alerts channel when a scheduled code didn't go out as planned."""
    ch = chan("alerts_channel_id") or chan("admin_channel_id")
    if ch is None:
        return
    try:
        await ch.send(f"⚠️ Scheduled gift code `{r['code']}`: {text}", allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        pass


async def publish_scheduled_now(sid: int, by_name: str, by_id=None):
    r = store.get_scheduled_code(sid)
    if r is None or r["state"] != "waiting":
        raise ValueError("That scheduled code is gone or already handled.")
    store.set_scheduled_code(sid, publish_at=int(time.time()))
    log_event("admin", f"Scheduled gift code {r['code']} posted early", by_id, by_name)
    await publish_scheduled_codes()
    return store.get_scheduled_code(sid)


async def sync_announcement(msg_id: int, now=None):
    """Make one announcement show only the codes that are still new and active; delete it when none are left."""
    ch = chan("giftcodes_channel_id")
    rows = announced_rows(msg_id, now)
    if ch is None:
        return
    keep = [r["id"] for r in rows]                       # codes that left the announcement no longer point at it
    db.execute(f"UPDATE gift_codes SET msg_id=NULL WHERE msg_id=? AND id NOT IN ({','.join('?' * len(keep)) or 'NULL'})",
               (msg_id, *keep))
    db.commit()
    p = ch.get_partial_message(msg_id)
    if not rows:
        try:
            await p.delete()
        except discord.HTTPException:
            pass
        db.execute("UPDATE gift_codes SET msg_id=NULL WHERE msg_id=?", (msg_id,))
        db.commit()
        return
    try:
        msg = await ch.fetch_message(msg_id) if hasattr(ch, "fetch_message") else None
    except discord.NotFound:
        db.execute("UPDATE gift_codes SET msg_id=NULL WHERE msg_id=?", (msg_id,))   # deleted by hand – codes go to the list
        db.commit()
        return
    except discord.HTTPException:
        msg = None
    content = (msg.content if msg is not None else "") or ""
    first = content.split("\n", 1)[0] if content else ""
    ping = first if first.startswith(("@everyone", "@here", "<@&")) else None
    want = announcement_text(rows, ping)
    if msg is not None and content == want and not msg.embeds:
        return
    try:
        await p.edit(content=want, embed=None, view=GiftCopyView(), allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        pass


async def sync_gift_messages(now=None):
    """Called every minute: move codes whose "new" time is over into the list, remove expired codes."""
    now = now or int(time.time())
    delete = cfg("giftcodes_delete_expired")
    for r in db.execute("SELECT * FROM gift_codes WHERE expires_at IS NOT NULL AND expires_at<=?", (now,)).fetchall():
        if delete:
            store.delete_gift_code(r["id"])
            log_event("system", f"Gift code {r['code']} expired and was removed", None, brand())
        elif not r["expired_noted"]:
            store.set_gift_code(r["id"], expired_noted=1)
            log_event("system", f"Gift code {r['code']} expired", None, brand())
        if r["msg_id"]:
            await sync_announcement(r["msg_id"], now)
    for (mid,) in db.execute("SELECT DISTINCT msg_id FROM gift_codes WHERE msg_id IS NOT NULL").fetchall():
        rows = db.execute("SELECT * FROM gift_codes WHERE msg_id=?", (mid,)).fetchall()
        if any(store.gift_code_state(r, now) != "new" for r in rows):
            await sync_announcement(mid, now)
    await safe_refresh_gift_list()


def import_seed_codes():
    """Once: add the codes in seed/giftcodes.txt (permanent, without announcing each one)."""
    f = Path(__file__).with_name("seed") / "giftcodes.txt"
    if not f.exists() or get_raw("seed_codes") == str(int(f.stat().st_size)):
        return
    added, skipped = store.import_gift_codes(f.read_text(encoding="utf-8").splitlines(), "Import")
    put_raw("seed_codes", str(int(f.stat().st_size)))
    if added:
        log_event("admin", f"Imported {len(added)} permanent gift codes" + (f" ({len(skipped)} already there)" if skipped else ""),
                  None, brand())


async def end_expired_code(code: str):
    """Auto-redeem found out the game no longer accepts this code: end it everywhere right away."""
    for r in store.active_gift_codes():
        if r["code"].lower() == code.lower():
            store.set_gift_code(r["id"], expires_at=int(time.time()), expired_noted=1)
            if r["msg_id"]:
                await sync_announcement(r["msg_id"])
            await safe_refresh_gift_list()
            log_event("system", f"Gift code {r['code']} ended by itself – the game says it has expired", None, brand())


async def remind_ending_codes(now=None):
    """'Last chance' post in the gift-codes channel this many hours before a code expires (Gift codes → Settings; 0 = off)."""
    hours = int(cfg("giftcodes_remind_hours") or 0)
    ch = chan("giftcodes_channel_id")
    if hours <= 0 or ch is None:
        return 0
    now, sent = now or int(time.time()), 0
    for r in store.active_gift_codes(now):
        exp = r["expires_at"]
        if not exp or r["reminded"] or exp - now > hours * 3600 or exp <= now:
            continue
        store.set_gift_code(r["id"], reminded=1)
        if r["created_at"] > exp - hours * 3600:
            continue                                    # it never lived longer than the reminder: the announcement is enough
        try:
            await ch.send(T("gift.ending", code=r["code"], relative=f"<t:{exp}:R>"), allowed_mentions=discord.AllowedMentions.none())
            sent += 1
        except discord.HTTPException:
            pass
    return sent


async def end_gift_code(cid: int, by_name: str, by_id=None):
    r = store.get_gift_code(cid)
    store.set_gift_code(cid, expires_at=int(time.time()), expired_noted=1)
    if r["msg_id"]:
        await sync_announcement(r["msg_id"])
    await safe_refresh_gift_list()
    log_event("admin", f"Gift code {r['code']} ended early", by_id, by_name)


async def remove_gift_code(cid: int, discord_too: bool, by_name: str, by_id=None):
    r = store.get_gift_code(cid)
    store.delete_gift_code(cid)
    if discord_too and r["msg_id"]:
        await sync_announcement(r["msg_id"])
    log_event("admin", f"Gift code {r['code']} deleted", by_id, by_name)
    await safe_refresh_gift_list()


def list_rows(now=None):
    """Codes for the "Active gift codes" list: every active code except those still in their announcement."""
    now = now or int(time.time())
    return [r for r in store.active_gift_codes(now) if not (r["msg_id"] and store.gift_code_state(r, now) == "new")]


def gift_list_parts(now=None) -> list:
    rows = list_rows(now)
    head = T("gift.list_head", n=len(rows)) + "\n"
    tail = "-# " + T("gift.list_note", hours=cfg("giftcodes_new_hours"))
    if not rows:
        return [head + T("gift.none") + "\n" + tail]
    return _chunks(head, [gift_block(r) for r in rows], "\n" + tail)


class GiftListView(discord.ui.View):
    """Under the "Active gift codes" list: copy a code, link your game account, open the website."""

    def __init__(self):
        super().__init__(timeout=None)
        self.copy.label = T("gift.copy_btn")[:80]
        self.link.label = T("link.btn")[:80]
        url = site_url()
        if url:
            self.add_item(discord.ui.Button(label=T("gift.website")[:80], url=url, emoji="🌐"))

    @discord.ui.button(label="Copy code", emoji="📋", style=discord.ButtonStyle.primary, custom_id="gift:copylist")
    async def copy(self, interaction: discord.Interaction, button: discord.ui.Button):
        rows = list_rows()
        if not rows:
            return await interaction.response.send_message(T("gift.none", ilang(interaction)), ephemeral=True)
        await interaction.response.send_message(T("gift.copy_pick", ilang(interaction)), view=CodePickView(rows), ephemeral=True)

    @discord.ui.button(label="Link my game account", emoji="🔗", style=discord.ButtonStyle.secondary, custom_id="gift:link")
    async def link(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(LinkModal(ilang(interaction), store.get_link(interaction.user.id)))


class CodePickView(discord.ui.View):
    """Private menu (up to 125 codes): pick one and get it as plain text to copy."""

    def __init__(self, rows):
        super().__init__(timeout=600)
        for i in range(0, min(len(rows), 125), 25):
            part = rows[i:i + 25]
            sel = discord.ui.Select(placeholder=f"{part[0]['code']} … {part[-1]['code']}"[:150] if len(rows) > 25 else T("gift.copy_pick")[:150],
                                    options=[discord.SelectOption(label=r["code"][:100], value=r["code"][:100],
                                                                  description=(r["reward"] or None) and r["reward"][:100]) for r in part])
            sel.callback = self._make(sel)
            self.add_item(sel)

    def _make(self, sel):
        async def cb(interaction: discord.Interaction):
            await interaction.response.send_message(sel.values[0], ephemeral=True)
        return cb


async def refresh_gift_list():
    """Create or update the "Active gift codes" list (one or more messages). Only edits Discord when it changed."""
    ch = chan("giftcodes_channel_id")
    if ch is None or not cfg("giftcodes_enabled") or not cfg("giftcodes_list"):
        return
    parts = gift_list_parts()
    sig = hashlib.sha1(json.dumps([parts, site_url(), T("gift.copy_btn"), T("link.btn")]).encode()).hexdigest()
    try:
        ids = [int(x) for x in json.loads(get_raw("gift_list_msgs") or "[]")]
    except ValueError:
        ids = []
    if not ids and get_raw("gift_list_msg_id"):
        ids = [int(get_raw("gift_list_msg_id"))]                 # the single embed message from before
    if get_raw("gift_list_chan") != str(ch.id):
        ids = []
    if ids and len(ids) == len(parts) and get_raw("gift_list_sig") == sig:
        return
    new_ids = []
    for n, part in enumerate(parts):
        view = GiftListView() if n == len(parts) - 1 else None
        mid = ids[n] if n < len(ids) else None
        if mid:
            try:
                await ch.get_partial_message(mid).edit(content=part, embed=None, view=view,
                                                       allowed_mentions=discord.AllowedMentions.none())
                new_ids.append(mid)
                continue
            except discord.NotFound:
                pass
        msg = await ch.send(content=part, view=view, allowed_mentions=discord.AllowedMentions.none())
        new_ids.append(msg.id)
    for mid in ids[len(parts):]:                                  # the list got shorter
        try:
            await ch.get_partial_message(mid).delete()
        except discord.HTTPException:
            pass
    put_raw("gift_list_msgs", json.dumps(new_ids))
    put_raw("gift_list_msg_id", str(new_ids[0]))
    put_raw("gift_list_chan", str(ch.id))
    put_raw("gift_list_sig", sig)


async def safe_refresh_gift_list():
    try:
        await refresh_gift_list()
    except Exception as exc:  # noqa: BLE001 – never break adding/removing codes over the list
        print(f"[gift list] {exc!r}")
    try:
        await partner_lists()
    except Exception as exc:  # noqa: BLE001
        print(f"[promoter lists] {exc!r}")


def codes_embed(lang: Optional[str] = None, uid: Optional[str] = None) -> discord.Embed:
    rows = store.active_gift_codes()
    mine = store.redeemed_codes_for(uid) if uid else set()
    e = discord.Embed(title=T("gift.list", lang), color=0xF1C40F)
    if not rows:
        e.description = T("gift.none", lang)
    for r in rows[:20]:
        new = store.gift_code_state(r) == "new"
        until = (T("gift.until", lang, time=f"<t:{r['expires_at']}:f>", relative=f"<t:{r['expires_at']}:R>")
                 if r["expires_at"] else T("gift.never", lang))
        e.add_field(name=("✅ " if r["code"] in mine else "🆕 " if new else "") + r["code"], value=(f"{r['reward']}\n" if r["reward"] else "") + until, inline=False)
    e.set_footer(text=brand() + (f" · {T('gift.redeemed_note', lang)}" if mine else ""))
    return e


# ------------------------------------------------------- linking the game account (button + form)
class LinkModal(discord.ui.Modal):
    """Chief name + UID. Opened from the Link button under the gift-codes list (or anywhere else)."""

    def __init__(self, lg: Optional[str], link=None):
        super().__init__(title=T("link.title", lg)[:45], timeout=900)
        self.lg = lg
        self.uid = discord.ui.TextInput(max_length=24, min_length=4, default=(link["player_uid"] if link else None))
        self.name = discord.ui.TextInput(max_length=50, required=False, default=(link["chief_name"] if link else None) or None)
        self.add_item(discord.ui.Label(text=T("link.uid", self.lg)[:45], component=self.uid))
        self.add_item(discord.ui.Label(text=T("link.name", self.lg)[:45], component=self.name))

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.send_message(await do_link(interaction.user, str(self.uid.value), str(self.name.value or ""), self.lg),
                                                ephemeral=True)


async def do_link(user, uid: str, chief: str, lg: Optional[str]) -> str:
    """Save the link, start redeeming active codes for the player, return the reply text."""
    try:
        store.set_link(user.id, uid, chief)
    except ValueError:
        return T("link.bad", lg)
    lk = store.get_link(user.id)
    log_event("link", f"{user.display_name} linked to UID {lk['player_uid']} ({lk['chief_name'] or '?'})", user.id, user.display_name)
    text = T("link.done", lg, name=lk["chief_name"] or user.display_name, uid=lk["player_uid"])
    if redeem_ready():
        text += "\n" + T("link.done_redeem", lg)
        start_redeem()
    return text


# ------------------------------------------------------------ known issues board + "I have this too"
def board_embed() -> discord.Embed:
    rows = store.board_bugs(25)
    e = discord.Embed(title=T("board.title"), color=0x5865F2)
    lines = []
    for r in rows:
        st = T("st." + r["status"]).split(" ", 1)
        votes = f" · 👥 {r['votes']}" if r["votes"] else ""
        lines.append(f"{st[0]} **#{r['id']}** {store.bug_summary(r)[:90]}{votes}")
    e.description = "\n".join(lines)[:3800] if lines else T("board.empty")
    fixed = store.recently_fixed_public(7, 8)
    if fixed:
        e.add_field(name=T("board.fixed"), value="\n".join(
            f"✔️ **#{r['id']}** {store.bug_summary(r)[:80]}" + (f" ({r['fixed_version']})" if r["fixed_version"] else "")
            for r in fixed)[:1024], inline=False)
    e.set_footer(text=f"{brand()} · {T('board.footer')}"[:2048])
    return e


class BoardSelect(discord.ui.Select):
    def __init__(self, rows):
        opts = [discord.SelectOption(label=f"#{r['id']} {store.bug_summary(r)}"[:100], value=str(r["id"]),
                                     description=(T("board.affected", n=r["votes"]) if r["votes"] else None))
                for r in rows[:25]] or [discord.SelectOption(label="–", value="0")]
        super().__init__(custom_id="board:metoo", placeholder=T("board.pick")[:150], min_values=1, max_values=1,
                         options=opts, disabled=not rows)

    async def callback(self, interaction: discord.Interaction):
        lg = ilang(interaction)
        bug_id = int(self.values[0]) if self.values and self.values[0].isdigit() else 0
        r = get_bug(bug_id) if bug_id else None
        if r is None or not r["public"] or r["status"] not in ("passed", "being_investigated"):
            return await interaction.response.send_message(T("board.gone", lg), ephemeral=True)
        on = store.toggle_vote(bug_id, interaction.user.id)
        n = store.vote_count(bug_id)
        await interaction.response.send_message(
            T("board.voted", lg, n=n, id=bug_id) if on else T("board.unvoted", lg, id=bug_id), ephemeral=True)
        log_event("bug", f"{interaction.user.display_name} {'also has' if on else 'no longer has'} bug #{bug_id} ({n} affected)",
                  interaction.user.id, interaction.user.display_name)
        await sync_bug_messages(get_bug(bug_id))
        await safe_refresh_board(force=True)       # also resets the menu


class BoardView(discord.ui.View):
    def __init__(self, rows=None):
        super().__init__(timeout=None)
        self.add_item(BoardSelect(store.board_bugs(25) if rows is None else rows))
        self.report.label = T("board.report")[:80]

    @discord.ui.button(label="Report a new bug", emoji=BUG_EMOJI, style=discord.ButtonStyle.secondary, custom_id="board:report")
    async def report(self, interaction: discord.Interaction, button: discord.ui.Button):
        lg = ilang(interaction)
        why = report_gate(interaction.user, "bug", lg)
        if why:
            return await interaction.response.send_message(_cap(why), ephemeral=True)
        await interaction.response.send_modal(BugFormModal(lg, store.get_link(interaction.user.id)))


async def refresh_board(force: bool = False):
    """Create or update the Known issues board message. Only edits Discord when something changed."""
    ch = chan("board_channel_id")
    if ch is None:
        return
    rows = store.board_bugs(25)
    e = board_embed()
    sig = hashlib.sha1((json.dumps(e.to_dict(), sort_keys=True) + T("board.pick")).encode()).hexdigest()
    mid, where = get_raw("board_msg_id"), get_raw("board_chan")
    if mid and where == str(ch.id):
        if get_raw("board_sig") == sig and not force:
            return
        try:
            await ch.get_partial_message(int(mid)).edit(embed=e, view=BoardView(rows))
            put_raw("board_sig", sig)
            return
        except discord.NotFound:
            pass
    msg = await ch.send(embed=e, view=BoardView(rows), allowed_mentions=discord.AllowedMentions.none())
    put_raw("board_msg_id", str(msg.id))
    put_raw("board_chan", str(ch.id))
    put_raw("board_sig", sig)


async def safe_refresh_board(force: bool = False):
    try:
        await refresh_board(force)
    except Exception as exc:  # noqa: BLE001 – the board must never break a status change
        print(f"[board] {exc!r}")


# ------------------------------------------------------------ automatic gift-code redeem
_redeem_lock = asyncio.Lock()
_redeem_task = None


def redeem_ready() -> bool:
    return bool(cfg("redeem_enabled") and (cfg("redeem_url") or "").strip())


def _redeem_headers() -> dict:
    h = {}
    for line in (get_raw("redeem_header") or "").splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            if k.strip():
                h[k.strip()] = v.strip()
    return h


async def redeem_one(code: str, uid: str, session=None):
    """Ask the game server to redeem one code for one player. Returns (status, message):
    ok | already | expired | failed."""
    import aiohttp
    from urllib.parse import quote
    url = (cfg("redeem_url") or "").strip().replace("{uid}", quote(uid)).replace("{code}", quote(code))
    if not url.lower().startswith(("http://", "https://")):
        return "failed", "The redeem address must start with http:// or https://"
    esc = lambda v: json.dumps(v)[1:-1]
    body = (cfg("redeem_body") or "").replace("{uid}", esc(uid)).replace("{code}", esc(code))
    headers = _redeem_headers()
    method = cfg("redeem_method")
    kw = {}
    if method == "POST" and body.strip():
        try:
            kw["json"] = json.loads(body)
        except ValueError:
            kw["data"] = body
            headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    own = session is None
    session = session or aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20))
    try:
        async with session.request(method, url, headers=headers, **kw) as resp:
            text = (await resp.text(errors="replace"))[:2000]
            status = resp.status
    except Exception as exc:  # noqa: BLE001 – network trouble is a normal "failed"
        return "failed", f"Could not reach the game server: {exc.__class__.__name__}"
    finally:
        if own:
            await session.close()
    low = text.lower()
    if any(x.strip() and x.strip() in low for x in (cfg("redeem_expired_text") or "").lower().split("|")):
        return "expired", text[:200]
    already, ok_text = (cfg("redeem_already_text") or "").strip().lower(), (cfg("redeem_ok_text") or "").strip().lower()
    if already and already in low:
        return "already", text[:200]
    if 200 <= status < 300 and (not ok_text or ok_text in low):
        return "ok", text[:200]
    return "failed", f"HTTP {status}: {text[:200]}"


def redeem_queue(limit: int = 250) -> list:
    """(code, uid, discord_id) pairs still to do: every active code × every linked player.
    Failed tries are retried after 6 hours."""
    codes = [r["code"] for r in store.active_gift_codes()]
    if not codes:
        return []
    links = db.execute("SELECT discord_id, player_uid FROM links").fetchall()
    retry_before = int(time.time()) - 6 * 3600
    done = {(r[0], r[1]) for r in db.execute(
        "SELECT code, uid FROM redemptions WHERE status IN ('ok','already') OR ts>?", (retry_before,))}
    out = []
    for lk in links:
        for c in codes:
            if (c, lk["player_uid"]) not in done:
                out.append((c, lk["player_uid"], lk["discord_id"]))
                if len(out) >= limit:
                    return out
    return out


async def run_redeem(limit: int = 250) -> dict:
    """Work through the queue (one at a time, with the delay from the dashboard). Returns counts."""
    import aiohttp
    counts = {"ok": 0, "already": 0, "expired": 0, "failed": 0}
    if not redeem_ready() or _redeem_lock.locked():
        return counts
    async with _redeem_lock:
        todo = redeem_queue(limit)
        if not todo:
            return counts
        per_code = {}
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as session:
            ended = set()
            for i, (code, uid, did) in enumerate(todo):
                if not redeem_ready():
                    break
                if code in ended:
                    continue
                if i:
                    await asyncio.sleep(cfg("redeem_delay"))
                status, msg = await redeem_one(code, uid, session)
                store.save_redemption(code, uid, did, status, msg)
                counts[status] += 1
                per_code.setdefault(code, {"ok": 0, "already": 0, "expired": 0, "failed": 0})[status] += 1
                if status == "expired":
                    ended.add(code)
                    await end_expired_code(code)
                if status == "ok" and cfg("redeem_dm") and did:
                    await dm_t(did, "dm.redeemed", code=code)
        for code, c in per_code.items():
            log_event("system", f"Gift code {code} auto-redeemed: {c['ok']} done, {c['already']} already had it"
                      + (f", {c['failed']} failed" if c["failed"] else ""), None, brand())
    return counts


def start_redeem():
    """Kick off a redeem run in the background (no-op if one is running)."""
    global _redeem_task
    if not redeem_ready() or (_redeem_task is not None and not _redeem_task.done()):
        return
    _redeem_task = spawn(run_redeem(), "gift-code redeem")
