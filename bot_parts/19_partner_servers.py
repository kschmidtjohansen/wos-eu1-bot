# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# --------------------------------------------------------------- promoter (partner) servers
# A promoter adds the bot to their own server with a personal link from the dashboard. The bot DMs them two pickers
# (announcements channel, gift-codes channel) and then copies our patch notes, weekly post and new gift codes there.
# Nothing else runs in those servers – no moderation, welcome, logging or commands.
PARTNER_PERMS = 510976           # View Channel, Send Messages, Embed Links, Attach Files, Read History, Mention Everyone, External Emojis
PARTNER_GRACE = 180              # seconds a server may wait for its link to be confirmed before the bot leaves
_partner_claims: dict = {}       # guild_id -> (promoter, user_id) from the add link, waiting for on_guild_join


def partner_can_post(c, g=None) -> bool:
    p = c.permissions_for((g or c.guild).me)
    return bool(p.view_channel and p.send_messages and p.embed_links)


def partner_channels(g, postable: bool = False) -> list:
    """Every text and announcement channel in a partner server, in Discord's own order (category, then position).
    postable=True keeps only those the bot can post in already."""
    out = [c for c in g.channels if getattr(c, "type", None) in (discord.ChannelType.text, discord.ChannelType.news)]
    if postable:
        out = [c for c in out if partner_can_post(c, g)]

    def order(c):
        cat = getattr(c, "category", None)
        return (getattr(cat, "position", -1) if cat else -1, getattr(c, "position", 0))
    out.sort(key=order)
    return out


def partner_status(p) -> str:
    if p["left_ts"]:
        return "left"
    if p["paused"]:
        return "paused"
    if p["problem"]:
        return "problem"
    return "ok" if (p["ann_channel"] or p["gift_channel"]) else "setup"


PARTNER_PAGE = 23                    # channels per page in the DM (Discord allows 25 options: + "Don't post this" + current)


class PartnerSetupView(discord.ui.View):
    """Sent by DM to the promoter: three channel pickers (announcements, gift codes, bug reports), a test button and ◀ ▶
    when the server has more channels than fit in one list. Every option says which list it belongs to, so the chosen
    channel reads "📢 Announcements → #news" and the lists can't be mixed up. Persistent (custom ids carry server + page)."""

    def __init__(self, g, lg=None, page: int = 0):
        super().__init__(timeout=None)
        p = store.get_partner(g.id)
        chans = partner_channels(g)
        pages = max(1, -(-len(chans) // PARTNER_PAGE))
        page = min(max(0, page), pages - 1)
        shown = chans[page * PARTNER_PAGE:(page + 1) * PARTNER_PAGE]
        cant = T("partner.cant", lg)
        for kind, row in (("ann", 0), ("gift", 1), ("bug", 2)):
            cur = p[f"{kind}_channel"] if p else None
            tag = T(f"partner.{kind}_short", lg)
            opts = [discord.SelectOption(label=f"{tag} → {T('partner.none', lg)}"[:100], value="0", default=not cur)]
            cur_ch = g.get_channel(cur) if cur else None
            if cur_ch is not None and cur_ch not in shown:
                opts.append(discord.SelectOption(label=f"{tag} → #{cur_ch.name}"[:100], value=str(cur_ch.id), default=True))
            for c in shown:
                cat = c.category.name if getattr(c, "category", None) else ""
                desc = (cat + (" · " if cat else "") + cant) if not partner_can_post(c, g) else cat
                opts.append(discord.SelectOption(label=f"{tag} → #{c.name}"[:100], value=str(c.id), default=cur == c.id,
                                                 description=desc[:100] or None))
            ph = T(f"partner.{kind}", lg) + (f" ({page + 1}/{pages})" if pages > 1 else "")
            self.add_item(discord.ui.Select(placeholder=ph[:150], options=opts, row=row, custom_id=f"pt:{kind}:{g.id}:{page}"))
        opts = []
        for kind in ("ann", "gift"):
            cur = (p[f"{kind}_ping"] if p else None) or ""
            for who, label in (("everyone", "@everyone"), ("here", T("partner.ping_here", lg))):
                opts.append(discord.SelectOption(label=f"{T(f'partner.{kind}_short', lg)} → {T('partner.ping_tag', lg, who=label)}"[:100],
                                                 value=f"{kind}:{who}", default=cur == who))
        self.add_item(discord.ui.Select(placeholder=T("partner.ping", lg)[:150], row=3, custom_id=f"pt:ping:{g.id}:{page}",
                                        options=opts, min_values=0, max_values=len(opts)))
        self.add_item(discord.ui.Button(label=T("partner.test", lg)[:80], emoji="🧪", style=discord.ButtonStyle.secondary,
                                        custom_id=f"pt:test:{g.id}:{page}", row=4))
        if pages > 1:
            self.add_item(discord.ui.Button(emoji="◀", style=discord.ButtonStyle.secondary, disabled=page == 0,
                                            custom_id=f"pt:page:{g.id}:{page - 1}", row=4))
            self.add_item(discord.ui.Button(label=f"{page + 1} / {pages}", style=discord.ButtonStyle.secondary, disabled=True,
                                            custom_id=f"pt:noop:{g.id}:{page}", row=4))
            self.add_item(discord.ui.Button(emoji="▶", style=discord.ButtonStyle.secondary, disabled=page >= pages - 1,
                                            custom_id=f"pt:page:{g.id}:{page + 1}", row=4))


PARTNER_KIND = {"ann": "announcements", "gift": "gift codes", "bug": "bug reports"}


async def partner_bug_panel(g, only_if_missing: bool = False):
    """Post (or move, or remove) the "Report a bug" message in a promoter server's bug report channel.
    only_if_missing: leave it alone if it is still there (used by the 30-minute check and the test button)."""
    p = store.get_partner(g.id)
    if p is None:
        return
    if only_if_missing:
        if not p["bug_channel"] or p["paused"]:
            return
        ch = g.get_channel(p["bug_msg_ch"]) if p["bug_msg"] and p["bug_msg_ch"] == p["bug_channel"] else None
        if ch is not None:
            try:
                msg = await ch.fetch_message(p["bug_msg"])
                e, v, sig = partner_panel(g.id)
                if p["bug_msg_sig"] != sig:                  # our panel text changed (or the old one-button message)
                    await msg.edit(embed=e, view=v)
                    store.save_partner(g.id, bug_msg_sig=sig)
                return                                       # still there
            except discord.NotFound:
                pass
            except discord.HTTPException:
                return                                       # can't tell right now – don't post a second one
        store.save_partner(g.id, bug_msg=None, bug_msg_ch=None)
        p = store.get_partner(g.id)
    old_ch = g.get_channel(p["bug_msg_ch"]) if p["bug_msg_ch"] else None
    if p["bug_msg"] and old_ch is not None:                   # remove the old button message first
        try:
            await old_ch.get_partial_message(p["bug_msg"]).delete()
        except discord.HTTPException:
            pass
    if p["bug_msg"]:
        store.save_partner(g.id, bug_msg=None, bug_msg_ch=None)
    ch = g.get_channel(p["bug_channel"]) if p["bug_channel"] else None
    if ch is None or p["paused"]:
        return
    e, v, sig = partner_panel(g.id)
    try:
        msg = await ch.send(embed=e, view=v)
        store.save_partner(g.id, bug_msg=msg.id, bug_msg_ch=ch.id, bug_msg_sig=sig)
    except discord.HTTPException as exc:
        await partner_problem(p, partner_missing(ch, g) or f"couldn't post the bugs & ideas message in #{ch.name} ({exc.status})")


def partner_panel(guild_id: int):
    """The same "Bugs & suggestions" message as our own panel, with buttons that work in the promoter's server.
    Returns (embed, view, signature) – the signature changes when our panel text does."""
    lg = store.default_language()
    title, text = cfg("panel_title"), cfg("panel_text")
    v = discord.ui.View(timeout=None)
    v.add_item(discord.ui.Button(label=T("form.bug_btn", lg)[:80], emoji=BUG_EMOJI, style=discord.ButtonStyle.primary, custom_id=f"ptbug:{guild_id}"))
    v.add_item(discord.ui.Button(label=T("form.idea_btn", lg)[:80], emoji=SUGGEST_EMOJI, style=discord.ButtonStyle.secondary,
                                 custom_id=f"ptidea:{guild_id}"))
    sig = hashlib.sha1(json.dumps([title, text, lg, T("form.bug_btn", lg), T("form.idea_btn", lg)]).encode()).hexdigest()[:16]
    return panel_embed(title, text), v, sig


async def handle_partner_bug(interaction: discord.Interaction):
    """A member of a promoter server pressed "Report a bug" or "Suggest an idea": the same forms as on our own server,
    and it lands in our moderator channel marked with the promoter server."""
    kind = "suggestion" if interaction.data["custom_id"].startswith("ptidea:") else "bug"
    gid = int(interaction.data["custom_id"].split(":")[1])
    lg = ilang(interaction)
    p = store.get_partner(gid)
    if p is None or p["left_ts"] or p["paused"] or not p["bug_channel"] or interaction.guild_id != gid:
        return await interaction.response.send_message(T("partner.bug_off", lg), ephemeral=True)
    why = report_gate(interaction.user, kind, lg)
    if why:
        return await interaction.response.send_message(_cap(why), ephemeral=True)
    if kind == "suggestion":
        return await interaction.response.send_modal(IdeaFormModal(lg))
    await interaction.response.send_modal(BugFormModal(lg, store.get_link(interaction.user.id)))


def partner_setup_text(g, lg=None) -> str:
    text = T("partner.hello", lg, bot=bot.user.display_name if bot.user else brand(), server=g.name)
    if len(partner_channels(g)) > PARTNER_PAGE:
        text += "\n" + T("partner.pages", lg)
    return text


async def send_partner_setup(guild_id: int, user_id: Optional[int] = None, problem: Optional[str] = None) -> bool:
    """DM the promoter the channel pickers. True if it arrived."""
    g = bot.get_guild(guild_id)
    p = store.get_partner(guild_id)
    if g is None or p is None:
        return False
    uid = user_id or p["added_by"] or g.owner_id
    lg = lang_for(uid)
    text = partner_setup_text(g, lg) if not problem else T("partner.problem", lg, server=g.name, problem=problem)
    try:
        user = bot.get_user(uid) or await bot.fetch_user(uid)
        await user.send(text, view=PartnerSetupView(g, lg))
        return True
    except discord.HTTPException:
        return False


def _can_manage(user_id: int, g) -> bool:
    p = store.get_partner(g.id)
    m = g.get_member(user_id)
    return bool((p and p["added_by"] == user_id) or (m and (m.guild_permissions.manage_guild or m.guild_permissions.administrator)))


async def handle_partner_setup(interaction: discord.Interaction):
    parts = interaction.data["custom_id"].split(":")
    what, gid = parts[1], parts[2]
    page = int(parts[3]) if len(parts) > 3 and parts[3].lstrip("-").isdigit() else 0
    g = bot.get_guild(int(gid))
    lg = ilang(interaction)
    p = store.get_partner(int(gid))
    if g is None or p is None or p["left_ts"]:
        return await interaction.response.send_message("I'm no longer in that server.", ephemeral=True)
    if not _can_manage(interaction.user.id, g):
        return await interaction.response.send_message(T("partner.only_admin", lg, server=g.name), ephemeral=True)
    if what == "page":
        return await interaction.response.edit_message(view=PartnerSetupView(g, lg, page))
    if what == "noop":
        return await interaction.response.defer()
    if what == "ping":
        picked = set(interaction.data.get("values") or [])
        upd = {}
        for kind in ("ann", "gift"):                      # @everyone wins if both were ticked for the same kind
            upd[f"{kind}_ping"] = "everyone" if f"{kind}:everyone" in picked else "here" if f"{kind}:here" in picked else None
        store.save_partner(g.id, **upd)
        log_event("admin", f"Promoter server {g.name}: tags – announcements {('@' + upd['ann_ping']) if upd['ann_ping'] else 'nobody'}, "
                  f"gift codes {('@' + upd['gift_ping']) if upd['gift_ping'] else 'nobody'}", interaction.user.id, interaction.user.display_name)
        await interaction.response.edit_message(view=PartnerSetupView(g, lg, page))
        p = store.get_partner(g.id)
        for kind in ("ann", "gift"):
            ch = g.get_channel(p[f"{kind}_channel"]) if p[f"{kind}_channel"] else None
            if p[f"{kind}_ping"] and ch is not None and not ch.permissions_for(g.me).mention_everyone:
                await interaction.followup.send(T("partner.ping_noperm", lg, who="@" + p[f"{kind}_ping"], channel=ch.name))
        return
    if what in ("ann", "gift", "bug"):
        val = int((interaction.data.get("values") or ["0"])[0])
        ch = g.get_channel(val) if val else None
        if val and (ch is None or not (ch.permissions_for(g.me).send_messages and ch.permissions_for(g.me).embed_links)):
            return await interaction.response.send_message(T("partner.no_perm", lg, where="#" + (ch.name if ch else "?")), ephemeral=True)
        p = store.save_partner(g.id, **{f"{what}_channel": val or None, "problem": None, "problem_ts": None})
        log_event("admin", f"Promoter server {g.name}: {PARTNER_KIND[what]} → "
                  f"{'#' + ch.name if ch else 'off'} (by {interaction.user.display_name})", interaction.user.id, interaction.user.display_name)
        name = lambda cid: "#" + g.get_channel(cid).name if cid and g.get_channel(cid) else "–"  # noqa: E731
        try:
            await interaction.response.edit_message(view=PartnerSetupView(g, lg, page))
        except discord.HTTPException:
            await interaction.response.defer()
        await interaction.followup.send(T("partner.saved", lg, ann=name(p["ann_channel"]), gift=name(p["gift_channel"]),
                                          bug=name(p["bug_channel"])), ephemeral=False)
        if what == "bug":
            await partner_bug_panel(g)
        if what == "gift" and ch is not None:
            spawn(partner_backfill_codes(g.id), "promoter codes")
        return
    # test post – also brings an old setup message up to date (lists added later appear) and checks the bug button
    try:
        await interaction.response.edit_message(view=PartnerSetupView(g, lg, page))
    except discord.HTTPException:
        await interaction.response.defer()
    if p["bug_channel"]:
        await partner_bug_panel(g, only_if_missing=True)
        p = store.get_partner(g.id)
    targets = {c for c in (p["ann_channel"], p["gift_channel"]) if c}
    if not targets:
        return await interaction.followup.send(T("partner.ann", lg) + " / " + T("partner.gift", lg))
    done = []
    for cid in targets:
        ch = g.get_channel(cid)
        try:
            await ch.send(T("partner.test_text", None, bot=bot.user.display_name if bot.user else brand(), home=brand()),
                          allowed_mentions=discord.AllowedMentions.none())
            done.append("#" + ch.name)
        except (discord.HTTPException, AttributeError):
            await interaction.followup.send(T("partner.no_perm", lg, where="#" + (ch.name if ch else "?")))
    if p["bug_channel"] and p["bug_msg"] and g.get_channel(p["bug_channel"]):
        done.append("🐞 #" + g.get_channel(p["bug_channel"]).name)
    if done:
        await interaction.followup.send(T("partner.tested", lg, where=", ".join(done)))


async def partner_problem(p, text: str):
    """A post failed: remember why and tell the promoter once a day."""
    now = int(time.time())
    first = not p["problem_ts"] or now - p["problem_ts"] > 86400
    store.save_partner(p["guild_id"], problem=text[:200], problem_ts=now if first else p["problem_ts"], fails=(p["fails"] or 0) + 1)
    if first:
        log_event("system", f"Promoter server {p['name']}: {text}", None, brand())
        await send_partner_setup(p["guild_id"], problem=text)
        ch = chan("admin_channel_id")
        if ch is not None:
            try:
                await ch.send(f"⚠️ **Promoter server {p['name'] or p['guild_id']}** ({p['promoter'] or 'no name'}): {text}. "
                              "I sent the promoter the setup message again. See Posts → Promoter servers.",
                              allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                pass


def partner_missing(ch, g) -> str:
    """Why the bot can't post in a promoter's channel, in words they can act on ("" = it can)."""
    try:
        pm = ch.permissions_for(g.me)
    except AttributeError:
        return ""
    miss = [n for ok, n in ((pm.view_channel, "View Channel"), (pm.send_messages, "Send Messages"), (pm.embed_links, "Embed Links")) if not ok]
    if not miss:
        return ""
    role = getattr(getattr(g.me, "top_role", None), "name", None) or (bot.user.display_name if bot.user else brand())
    return (f"no permission to post in #{ch.name} – missing {', '.join(miss)}. Fix: Edit channel → Permissions → add the "
            f"“{role}” role → allow {', '.join(miss)}. (If the channel is read-only for members, that's fine – only I need it.)")


def partner_issues(p, g=None) -> list:
    """What would stop our next post in this promoter server right now (checked live)."""
    g = g or bot.get_guild(p["guild_id"])
    if g is None or p["paused"]:
        return []
    out = []
    for kind, label in PARTNER_KIND.items():
        cid = p[f"{kind}_channel"]
        if not cid:
            continue
        ch = g.get_channel(cid)
        if ch is None:
            out.append(f"the {label} channel no longer exists")
        elif not partner_can_post(ch, g):
            out.append(partner_missing(ch, g) or f"no permission to post in #{ch.name}")
        elif kind in ("ann", "gift") and p[f"{kind}_ping"] and not ch.permissions_for(g.me).mention_everyone:
            out.append(f"no permission to tag @{p[kind + '_ping']} in #{ch.name} (Mention @everyone, @here and All Roles)")
    return out


async def partner_check():
    """Every 30 minutes: warn about promoter servers where the bot lost access, and clear the warning once it's back.
    Also puts back a "Report a bug" button that is missing (deleted, or never posted)."""
    for p in store.partners(active_only=True):
        g = bot.get_guild(p["guild_id"])
        if g is not None and p["bug_channel"] and not p["paused"]:
            try:
                await partner_bug_panel(g, only_if_missing=True)
                p = store.get_partner(p["guild_id"])
            except Exception as exc:  # noqa: BLE001
                print(f"[promoter bug button] {p['guild_id']}: {exc!r}")
        issues = partner_issues(p)
        if issues:
            if not p["problem"]:
                await partner_problem(p, "; ".join(issues))
        elif p["problem"] and bot.get_guild(p["guild_id"]) is not None:
            store.save_partner(p["guild_id"], problem=None, problem_ts=None)
            log_event("system", f"Promoter server {p['name']}: posting works again", None, brand())


async def partner_send(kind: str, build, ref=None) -> int:
    """Send to every active promoter server that wants this kind ('ann' or 'gift'). build(guild) -> dict for channel.send.
    Returns how many servers got it."""
    n = 0
    for p in store.partners(active_only=True):
        cid = p[f"{kind}_channel"]
        if p["paused"] or not cid:
            continue
        g = bot.get_guild(p["guild_id"])
        ch = g.get_channel(cid) if g else None
        if ch is None:
            await partner_problem(p, "the chosen channel no longer exists")
            continue
        try:
            kw = build(g)
            kw.setdefault("allowed_mentions", discord.AllowedMentions.none())
            ping = p[f"{kind}_ping"] if kind in ("ann", "gift") else None
            if ping and ch.permissions_for(g.me).mention_everyone:
                kw["content"] = f"@{ping}" + (" " + kw["content"] if kw.get("content") else "")
                kw["allowed_mentions"] = discord.AllowedMentions(everyone=True)
            msg = await ch.send(**kw)
            store.partner_post_add(g.id, ch.id, msg.id, kind, ref)
            n += 1
        except discord.Forbidden:
            await partner_problem(p, partner_missing(ch, g) or f"no permission to post in #{ch.name}")
        except discord.HTTPException as exc:
            print(f"[promoter post] {p['guild_id']}: {exc!r}")
    return n


async def partner_codes(rows) -> int:
    """New gift codes → promoter servers (the same text and 📋 Copy button; tagged as each promoter chose)."""
    if not rows:
        return 0
    ids = [r["id"] for r in rows]
    parts = _chunks((T("gift.new_one") if len(rows) == 1 else T("gift.new_many", n=len(rows))) + "\n", [gift_block(r) for r in rows])
    total = 0
    for part in parts:
        def build(g, part=part):
            return {"content": part, "view": GiftCopyView()}
        total += await partner_send("gift", build, ids)
    return total


async def partner_list(p, parts=None) -> bool:
    """Keep the same self-updating "Active gift codes" list as ours in a promoter's gift-codes channel."""
    g = bot.get_guild(p["guild_id"])
    ch = g.get_channel(p["gift_channel"]) if g and p["gift_channel"] and not p["paused"] else None
    try:
        ids = [int(x) for x in json.loads(p["list_msgs"] or "[]")]
    except ValueError:
        ids = []
    if ch is None:
        return False
    parts = parts or gift_list_parts()
    sig = f"{ch.id}:" + hashlib.sha1(json.dumps([parts, site_url()]).encode()).hexdigest()
    if ids and len(ids) == len(parts) and p["list_sig"] == sig:
        return False
    old_ch = (p["list_sig"] or "").split(":")[0]
    if ids and old_ch != str(ch.id):                              # the promoter picked another channel: remove the old list
        oc = g.get_channel(int(old_ch)) if old_ch.isdigit() else None
        for mid in ids:
            try:
                if oc is not None:
                    await oc.get_partial_message(mid).delete()
            except discord.HTTPException:
                pass
        ids = []
    first = not ids
    new_ids = []
    try:
        for n, part in enumerate(parts):
            view = GiftListView() if n == len(parts) - 1 else None
            mid = ids[n] if n < len(ids) else None
            if mid:
                try:
                    await ch.get_partial_message(mid).edit(content=part, view=view, allowed_mentions=discord.AllowedMentions.none())
                    new_ids.append(mid)
                    continue
                except discord.NotFound:
                    pass
            msg = await ch.send(content=part, view=view, allowed_mentions=discord.AllowedMentions.none())
            new_ids.append(msg.id)
        for mid in ids[len(parts):]:
            try:
                await ch.get_partial_message(mid).delete()
            except discord.HTTPException:
                pass
    except discord.Forbidden:
        await partner_problem(p, partner_missing(ch, g) or f"no permission to post in #{ch.name}")
        return False
    store.save_partner(p["guild_id"], list_msgs=json.dumps(new_ids), list_sig=sig)
    if first:                                     # the list replaces the old one-post-per-code messages for codes it shows
        listed = {r["id"] for r in list_rows()}
        for pp in store.partner_gift_posts():
            refs = json.loads(pp["ref"] or "[]")
            if pp["guild_id"] == p["guild_id"] and refs and all(i in listed for i in refs):
                try:
                    await ch.get_partial_message(pp["message_id"]).delete()
                except discord.HTTPException:
                    pass
                store.partner_post_drop(pp["id"])
    return True


async def partner_lists() -> int:
    parts, n = gift_list_parts(), 0
    for p in store.partners(active_only=True):
        if p["gift_channel"] and not p["paused"]:
            try:
                n += await partner_list(p, parts)
            except Exception as exc:  # noqa: BLE001
                print(f"[promoter list] {p['guild_id']}: {exc!r}")
    return n


async def partner_backfill_codes(guild_id: int):
    """A promoter just picked a gift-codes channel: the self-updating list, plus the codes still in their 'new' post."""
    p = store.get_partner(guild_id)
    if p is None or not p["gift_channel"]:
        return
    await partner_list(p)
    p = store.get_partner(guild_id)
    if db.execute("SELECT 1 FROM partner_posts WHERE guild_id=? AND kind='gift'", (guild_id,)).fetchone():
        return
    listed = {r["id"] for r in list_rows()}
    rows = [r for r in store.active_gift_codes() if r["id"] not in listed]
    if not rows:
        return
    g = bot.get_guild(guild_id)
    ch = g.get_channel(p["gift_channel"]) if g else None
    if ch is None:
        return
    for part in _chunks(T("gift.new_many", n=len(rows)) + "\n" if len(rows) > 1 else T("gift.new_one") + "\n", [gift_block(r) for r in rows]):
        try:
            msg = await ch.send(content=part, view=GiftCopyView(), allowed_mentions=discord.AllowedMentions.none())
            store.partner_post_add(guild_id, ch.id, msg.id, "gift", [r["id"] for r in rows])
        except discord.HTTPException:
            return


async def partner_clean_codes(now: Optional[int] = None) -> int:
    """Remove promoter gift-code posts whose codes have all expired."""
    now = now or int(time.time())
    active = {r["id"] for r in store.active_gift_codes(now)}
    n = 0
    for pp in store.partner_gift_posts():
        ids = json.loads(pp["ref"] or "[]")
        if not ids or any(i in active for i in ids):
            continue
        g = bot.get_guild(pp["guild_id"])
        ch = g.get_channel(pp["channel_id"]) if g else None
        try:
            if ch is not None:
                await ch.get_partial_message(pp["message_id"]).delete()
        except discord.HTTPException:
            pass
        store.partner_post_drop(pp["id"])
        n += 1
    return n


async def partner_claim(guild_id: int, promoter: str, user_id: int, user_name: str) -> bool:
    """The add link came back from Discord: tie the server to the promoter and send the setup DM."""
    _partner_claims[guild_id] = (promoter, user_id, user_name)
    g = bot.get_guild(guild_id)
    if g is None:                                         # on_guild_join hasn't arrived yet – it will finish the job
        return True
    return await partner_welcome(g)


async def partner_welcome(g) -> bool:
    claim = _partner_claims.pop(g.id, None)
    old = store.get_partner(g.id)
    if claim is None and (old is None or old["left_ts"]):
        return False
    promoter, uid, uname = claim if claim else (old["promoter"], old["added_by"], old["added_name"])
    store.save_partner(g.id, name=g.name[:100], icon=str(g.icon.url) if g.icon else None, promoter=promoter, added_by=uid,
                       added_name=uname, left_ts=None, problem=None, problem_ts=None)
    log_event("admin", f"Promoter {promoter} added the bot to their server {g.name} ({g.member_count} members)", uid, uname)
    if not await send_partner_setup(g.id, uid):
        log_event("system", f"Promoter server {g.name}: couldn't DM {uname} – they have DMs from server members closed. "
                  "Pick the channels on the dashboard instead.", None, brand())
    return True


async def partner_joined(g):
    """on_guild_join for any server but ours. Unknown servers (no valid link) are left after a short wait."""
    if await partner_welcome(g):
        return
    for _ in range(PARTNER_GRACE // 5):
        await asyncio.sleep(5)
        if g.id in _partner_claims:
            await partner_welcome(g)
            return
    p = store.get_partner(g.id)
    if p is not None and not p["left_ts"]:
        return
    log_event("system", f"Someone added the bot to {g.name} without a promoter link – left it again.", None, brand())
    try:
        owner = bot.get_user(g.owner_id) or await bot.fetch_user(g.owner_id)
        await owner.send(T("partner.unknown", None, home=brand(), server=g.name))
    except (discord.HTTPException, AttributeError):
        pass
    try:
        await g.leave()
    except discord.HTTPException:
        pass


async def partner_remove(guild_id: int, by: str) -> bool:
    g = bot.get_guild(guild_id)
    store.save_partner(guild_id, left_ts=int(time.time()))
    log_event("admin", f"Promoter server {(store.get_partner(guild_id) or {'name': guild_id})['name']} removed by {by}", None, by)
    if g is not None:
        try:
            await g.leave()
        except discord.HTTPException:
            return False
    return True


async def partner_set(guild_id: int, ann=None, gift=None, paused=None, by: str = "Dashboard", bug=None, ping=None, ann_ping=None) -> dict:
    """Change a promoter server from the dashboard. ann / gift / bug: channel id, 0 = off, None = unchanged."""
    g = bot.get_guild(guild_id)
    p = store.get_partner(guild_id)
    if p is None:
        raise ValueError("Unknown server.")
    upd = {}
    if ping is not None:
        upd["gift_ping"] = ping if ping in ("everyone", "here") else None
    if ann_ping is not None:
        upd["ann_ping"] = ann_ping if ann_ping in ("everyone", "here") else None
    for k, v in (("ann_channel", ann), ("gift_channel", gift), ("bug_channel", bug)):
        if v is None:
            continue
        if v and (g is None or g.get_channel(int(v)) is None):
            raise ValueError("That channel isn't in their server.")
        upd[k] = int(v) or None
    if paused is not None:
        upd["paused"] = 1 if paused else 0
    if upd:
        upd.update(problem=None, problem_ts=None)
        store.save_partner(guild_id, **upd)
        log_event("admin", f"Promoter server {p['name']} changed by {by}", None, by)
        if upd.get("gift_channel"):
            spawn(partner_backfill_codes(guild_id), "promoter codes")
        if "bug_channel" in upd and g is not None:
            await partner_bug_panel(g)
    return partner_info(store.get_partner(guild_id))


def partner_info(p) -> dict:
    g = bot.get_guild(p["guild_id"])
    issues = partner_issues(p, g)
    status = partner_status(p) if g or p["left_ts"] else "left"
    if issues and status == "ok":
        status = "problem"
    ch = lambda cid: {"id": str(cid), "name": g.get_channel(cid).name} if cid and g and g.get_channel(cid) else None  # noqa: E731
    return {"id": str(p["guild_id"]), "name": (g.name if g else p["name"]) or "?", "icon": (str(g.icon.url) if g and g.icon else p["icon"]) or "",
            "members": g.member_count if g else None, "promoter": p["promoter"] or "", "added_by": p["added_name"] or "",
            "added_by_id": str(p["added_by"]) if p["added_by"] else None, "added_ts": p["added_ts"],
            "ann": ch(p["ann_channel"]), "gift": ch(p["gift_channel"]), "bug": ch(p["bug_channel"]), "ping": p["gift_ping"] or "", "ann_ping": p["ann_ping"] or "",
            "reports": store.db.execute("SELECT COUNT(*) FROM bug_reports WHERE via_guild=?", (p["guild_id"],)).fetchone()[0],
            "ideas": store.db.execute("SELECT COUNT(*) FROM suggestions WHERE via_guild=?", (p["guild_id"],)).fetchone()[0], "paused": bool(p["paused"]), "problem": p["problem"] or "",
            "status": status, "last_post_ts": p["last_post_ts"], "posts": p["posts"],
            "posts_30d": store.partner_posts_since(p["guild_id"], int(time.time()) - 30 * 86400), "fails": p["fails"] or 0,
            "issues": issues,
            "channels": [{"id": str(c.id), "name": c.name, "ok": partner_can_post(c, g),
                          "category": c.category.name if getattr(c, "category", None) else ""} for c in partner_channels(g)] if g else []}


async def partner_test(guild_id: int) -> list:
    p = store.get_partner(guild_id)
    g = bot.get_guild(guild_id)
    if p is None or g is None:
        raise ValueError("The bot isn't in that server.")
    done = []
    for cid in {c for c in (p["ann_channel"], p["gift_channel"]) if c}:
        ch = g.get_channel(cid)
        if ch is None:
            continue
        try:
            await ch.send(T("partner.test_text", None, bot=bot.user.display_name if bot.user else brand(), home=brand()),
                          allowed_mentions=discord.AllowedMentions.none())
            done.append("#" + ch.name)
        except discord.HTTPException:
            await partner_problem(p, partner_missing(ch, g) or f"no permission to post in #{ch.name}")
            raise ValueError(f"I can't post in #{ch.name} – they need to give the bot access.")
    if not done:
        raise ValueError("No channels are picked yet.")
    return done
