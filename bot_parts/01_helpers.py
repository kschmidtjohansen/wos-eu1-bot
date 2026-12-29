# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ------------------------------------------------------------------ helpers
def brand() -> str:
    return bot.user.name if bot.user else BOT_NAME


def chan(key: str):
    cid = cfg(key)
    return bot.get_channel(cid) if cid else None


STATUS = {
    "new": ("🆕 New", 0x5865F2),
    "investigating": ("🔍 Investigating – ticket open", 0xFEE75C),
    "passed": ("✅ Passed to admins", 0x57F287),
    "rejected": ("❌ Rejected – duplicate / working as intended", 0xED4245),
    "being_investigated": ("🔍 Being investigated by the admins", 0xE67E22),
    "fixed": ("✔️ Fixed", 0x2ECC71),
    "admin_rejected": ("❌ Rejected by the admins", 0xED4245),
}
MOD_OPEN = ("new", "investigating")          # moderators can only act on these
ADMIN_OPEN = ("passed", "being_investigated")  # admins can act on these


SEVERITY = {"critical": "🚨 Critical", "major": "🟠 Major", "minor": "🟡 Minor"}


def bug_embed(r, note: Optional[str] = None) -> discord.Embed:
    label, color = STATUS[r["status"]]
    e = discord.Embed(title=f"Bug #{r['id']} – {store.bug_summary(r)}"[:256], description=r["text"][:4000], color=color)
    if "steps" in r.keys() and r["steps"]:
        e.add_field(name="🔁 Steps to make it happen", value=r["steps"][:1024], inline=False)
    if "staff_note" in r.keys() and r["staff_note"]:
        e.add_field(name="📝 Note for the developers", value=r["staff_note"][:1024], inline=False)
    if r["extra"]:
        e.add_field(name="Attachment links", value=r["extra"], inline=False)
    via = ""
    if r["via_guild"]:
        vp = store.get_partner(r["via_guild"])
        via = f"\nvia promoter server **{(vp['name'] if vp else None) or r['via_guild']}**"
    e.add_field(name="Reporter", value=(f"<@{r['reporter_id']}>" if r["reporter_id"]
                                        else f"{r['chief_name'] or 'Unknown'} (website)") + via, inline=True)
    e.add_field(name="Status", value=label, inline=True)
    if r["severity"]:
        e.add_field(name="Severity", value=SEVERITY[r["severity"]], inline=True)
    if r["area"]:
        e.add_field(name="Area", value=r["area"], inline=True)
    if r["game_version"]:
        e.add_field(name="Game version", value=r["game_version"], inline=True)
    if r["chief_name"] or r["player_uid"]:
        e.add_field(name="In-game account", value=" · ".join(
            x for x in (r["chief_name"], f"UID {r['player_uid']}" if r["player_uid"] else None) if x), inline=True)
    if r["contact"]:
        e.add_field(name="Contact", value=r["contact"][:200], inline=True)
    if r["duplicate_of"]:
        e.add_field(name="Duplicate of", value=f"Bug #{r['duplicate_of']}", inline=True)
    if r["status"] in ("rejected", "admin_rejected") and r["reject_reason"]:
        e.add_field(name="💬 Reason (sent to the player)", value=r["reject_reason"][:1024], inline=False)
    if r["dup_suggest"] and r["status"] in store.OPEN_STATUSES and not r["duplicate_of"]:
        e.add_field(name="🔁 Looks like a duplicate", value=f"of bug #{r['dup_suggest']} ({r['dup_score']}% match)", inline=False)
    votes = store.vote_count(r["id"])
    if votes:
        e.add_field(name="👥 Players affected", value=f"{votes} more said “I have this too”", inline=True)
    dups = store.duplicates_of(r["id"])
    if dups:
        shown = ", ".join(f"#{d['id']}" for d in dups[:8]) + (f" +{len(dups) - 8}" if len(dups) > 8 else "")
        e.add_field(name=f"Also reported by {len(dups)} more", value=shown, inline=True)
    e.set_footer(text=brand() + (f" · {note}" if note else ""))
    return e


def has_role(user, role_id: int) -> bool:
    return isinstance(user, discord.Member) and any(x.id == role_id for x in user.roles)


def _in_home(user) -> bool:
    """A member of our own server (not a promoter's server, not a DM)."""
    gid = getattr(getattr(user, "guild", None), "id", None)
    return isinstance(user, discord.Member) and not (isinstance(gid, int) and gid != GUILD_ID)


def staff_roles_in(g) -> dict:
    """{'admin': [...], 'mod': [...]} – the roles picked under Settings → Staff roles plus the two given at install."""
    return store.staff_role_objs(g, ADMIN_ROLE_ID, MOD_ROLE_ID)


def _has_any(user, roles_) -> bool:
    ids = {r.id for r in roles_}
    return any(x.id in ids for x in getattr(user, "roles", []))


def is_mod(user) -> bool:
    if not _in_home(user):
        return False
    return has_role(user, MOD_ROLE_ID) or is_admin(user) or _has_any(user, staff_roles_in(user.guild)["mod"])


def is_admin(user) -> bool:
    """Only the full-access roles in our own server (and its owner) – Discord's “Administrator” permission alone isn't
    enough, and nobody in a promoter's server ever counts as staff."""
    if not _in_home(user):
        return False
    owner = getattr(getattr(user, "guild", None), "owner_id", None)
    return (has_role(user, ADMIN_ROLE_ID) or (isinstance(owner, int) and user.id == owner)
            or _has_any(user, staff_roles_in(user.guild)["admin"]))


def staff_ping(kind: str = "mod"):
    """(mention text, AllowedMentions) for every moderator role ('mod') or every full-access role ('admin')."""
    g = bot.get_guild(GUILD_ID)
    ids = [r.id for r in staff_roles_in(g)[kind]] if g else []
    base = MOD_ROLE_ID if kind == "mod" else ADMIN_ROLE_ID
    if base not in ids:
        ids.insert(0, base)
    return " ".join(f"<@&{i}>" for i in ids), discord.AllowedMentions(roles=[discord.Object(id=i) for i in ids], users=False, everyone=False)


async def dm(user_id: int, text: str, embed: Optional[discord.Embed] = None, file: Optional[discord.File] = None):
    """DM a reporter about their report (can be switched off on the dashboard)."""
    if not cfg("dm_notifications") or not user_id:   # reporter_id 0 = report from the website
        return
    try:
        user = await bot.fetch_user(user_id)
        kw = {"embed": embed} if embed is not None else {}
        if file is not None:
            kw["file"] = file
        await user.send(text, **kw)
    except discord.HTTPException:
        pass


def report_copy(r, lg: str, kind: str = "bug"):
    """A copy of the player's own report under every status message – so “#28 was fixed” says which bug."""
    if kind == "suggestion":
        e = discord.Embed(title=T("dm.copy_sug", lg, id=r["id"]), description=(r["text"] or "")[:1500], color=0xFEE75C)
        if r["created_at"]:
            e.set_footer(text=f"{T('dm.copy_sent', lg)} {datetime.fromtimestamp(r['created_at'], store.tz()):%d %b %Y}")
        return e, None
    title = store.bug_summary(r)
    body = "\n".join(line for line in (r["text"] or "").splitlines()
                     if line.strip() and line.strip().strip("*#>-: ").lower().rstrip("?:") not in store._TEMPLATE_LINES)
    color = {"fixed": 0x57F287, "rejected": 0x99AAB5, "admin_rejected": 0x99AAB5}.get(r["status"], 0x5865F2)
    e = discord.Embed(title=T("dm.copy_bug", lg, id=r["id"]), color=color,
                      description=(f"**{title}**\n\n" if title else "") + (body[:1200] + ("…" if len(body) > 1200 else "")))
    if r["area"]:
        e.add_field(name=T("dm.copy_area", lg), value=r["area"], inline=True)
    if r["game_version"]:
        e.add_field(name=T("dm.copy_version", lg), value=r["game_version"], inline=True)
    fixed_in = r["fixed_version"] if "fixed_version" in r.keys() else None
    if r["status"] == "fixed" and fixed_in:
        e.add_field(name=T("dm.copy_fixed_in", lg), value=fixed_in, inline=True)
    if r["created_at"]:
        e.set_footer(text=f"{T('dm.copy_sent', lg)} {datetime.fromtimestamp(r['created_at'], store.tz()):%d %b %Y}")
    # their first screenshot, so they recognise it at a glance
    for f in store.bug_files(r["id"]):
        if f["filename"].lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):
            path = store.ATTACH_DIR / f["path"]
            if path.exists() and path.stat().st_size <= 8 * 1024 * 1024:
                name = "report" + path.suffix.lower()
                e.set_image(url=f"attachment://{name}")
                return e, discord.File(str(path), filename=name)
            break
    return e, None


T, lang_for = store.T, store.lang_for


def ilang(interaction: discord.Interaction) -> str:
    """The player's language, learning it from their Discord settings the first time."""
    try:
        store.remember_locale(interaction.user.id, interaction.locale)
    except Exception:  # noqa: BLE001
        pass
    return lang_for(interaction.user.id)


async def dm_t(user_id: int, key: str, reason: Optional[str] = None, bug=None, suggestion=None, **kw):
    """DM a player in their own language (texts.py / the dashboard's Translations page). A reason from the
    team (why a report was closed) is added underneath, and a copy of their report (bug= / suggestion=)."""
    if not user_id:
        return
    lg = lang_for(user_id)
    embed = file = None
    try:
        if bug is not None:
            embed, file = report_copy(get_bug(bug["id"]) or bug, lg)
        elif suggestion is not None:
            embed, file = report_copy(get_suggestion(suggestion["id"]) or suggestion, lg, "suggestion")
    except Exception as exc:  # noqa: BLE001 – the message itself must always go out
        print(f"[report copy] {exc!r}")
    await dm(user_id, T(key, lg, **kw) + (T("dm.reason", lg, reason=reason[:900]) if reason else ""), embed, file)
