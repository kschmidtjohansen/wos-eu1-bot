# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ============================================================ community tools (MEE6-style, all in this one bot)
# ------------------------------------------------------------ role menus: buttons or a dropdown to pick roles
def role_menu_message(m):
    roles = json.loads(m["roles"] or "[]")
    e = discord.Embed(title=m["title"][:256], description=(m["description"] or "")[:3000], color=0x7DE3F4)
    lines = [f"{r.get('emoji') or '•'} <@&{r['role_id']}>" + (f" – {r['desc']}" if r.get("desc") else "") for r in roles]
    if lines:
        e.add_field(name="Roles", value="\n".join(lines)[:1024], inline=False)
    e.set_footer(text=f"{brand()} · " + ("pick one – picking another swaps it" if m["mode"] == "single" else "tap again to remove a role"))
    view = discord.ui.View(timeout=None)
    if m["style"] == "select" and roles:
        opts = [discord.SelectOption(label=(r.get("label") or "Role")[:100], value=str(r["role_id"]), description=(r.get("desc") or None) and r["desc"][:100],
                                     emoji=(discord.PartialEmoji.from_str(r["emoji"]) if r.get("emoji") else None)) for r in roles[:25]]
        view.add_item(discord.ui.Select(custom_id=f"rm:{m['id']}:sel", placeholder="Pick your roles…", options=opts,
                                        min_values=0, max_values=1 if m["mode"] == "single" else len(opts)))
    else:
        for r in roles[:25]:
            view.add_item(discord.ui.Button(custom_id=f"rm:{m['id']}:{r['role_id']}", label=(r.get("label") or "Role")[:80],
                                            emoji=(discord.PartialEmoji.from_str(r["emoji"]) if r.get("emoji") else None),
                                            style=discord.ButtonStyle.secondary))
    return e, view


async def publish_role_menu(mid: int):
    m = store.get_role_menu(mid)
    ch = bot.get_channel(m["channel_id"]) if m and m["channel_id"] else None
    if ch is None:
        raise ValueError("Choose a channel the bot can see.")
    e, view = role_menu_message(m)
    if m["message_id"]:
        try:
            await ch.get_partial_message(m["message_id"]).edit(embed=e, view=view)
            return m["message_id"]
        except discord.NotFound:
            pass
    msg = await ch.send(embed=e, view=view)
    store.save_role_menu(mid, message_id=msg.id)
    return msg.id


async def remove_role_menu(mid: int):
    m = store.get_role_menu(mid)
    if m and m["message_id"]:
        ch = bot.get_channel(m["channel_id"])
        if ch is not None:
            try:
                await ch.get_partial_message(m["message_id"]).delete()
            except discord.HTTPException:
                pass
    store.delete_role_menu(mid)


async def handle_role_menu(interaction: discord.Interaction):
    parts = (interaction.data or {}).get("custom_id", "").split(":")
    m = store.get_role_menu(int(parts[1])) if len(parts) == 3 and parts[1].isdigit() else None
    member = interaction.user
    if m is None or not isinstance(member, discord.Member):
        return await interaction.response.send_message("This role menu isn't active any more.", ephemeral=True)
    menu_ids = [int(r["role_id"]) for r in json.loads(m["roles"] or "[]")]
    have = {r.id for r in member.roles}
    if parts[2] == "sel":
        want = {int(v) for v in (interaction.data.get("values") or []) if str(v).isdigit()} & set(menu_ids)
        add, remove = [i for i in want if i not in have], [i for i in menu_ids if i in have and i not in want]
    else:
        rid = int(parts[2]) if parts[2].isdigit() else 0
        if rid not in menu_ids:
            return await interaction.response.send_message("That role isn't in this menu any more.", ephemeral=True)
        if rid in have:
            add, remove = [], [rid]
        else:
            add, remove = [rid], ([i for i in menu_ids if i in have and i != rid] if m["mode"] == "single" else [])
    g = interaction.guild
    try:
        if add:
            await member.add_roles(*[g.get_role(i) for i in add if g.get_role(i)], reason=f"Role menu: {m['title']}")
        if remove:
            await member.remove_roles(*[g.get_role(i) for i in remove if g.get_role(i)], reason=f"Role menu: {m['title']}")
    except discord.Forbidden:
        return await interaction.response.send_message("I'm not allowed to give that role – an admin needs to move my role above it.", ephemeral=True)
    parts_txt = ([f"✅ Added {' '.join(f'<@&{i}>' for i in add)}"] if add else []) + ([f"➖ Removed {' '.join(f'<@&{i}>' for i in remove)}"] if remove else [])
    await interaction.response.send_message("\n".join(parts_txt) or "Nothing changed.", ephemeral=True)


# ------------------------------------------------------------ language chats + "pick your device" gate
# Everything here only runs when an admin presses a button on the staff page (Access & languages).
LANG_GUESS = {  # channel name (without flag and "-chat") -> (role name, button label)
    "eng": ("English", "English"), "en": ("English", "English"), "english": ("English", "English"),
    "arab": ("Arabic", "العربية"), "ar": ("Arabic", "العربية"), "id": ("Indonesian", "Bahasa Indonesia"),
    "pl": ("Polish", "Polski"), "de": ("German", "Deutsch"), "fr": ("French", "Français"), "ph": ("Filipino", "Filipino"),
    "sp": ("Spanish", "Español"), "es": ("Spanish", "Español"), "tr": ("Turkish", "Türkçe"), "nl": ("Dutch", "Nederlands"),
    "ind": ("India", "India"), "in": ("India", "India"), "hi": ("Hindi", "हिन्दी"), "br": ("Brazil", "Português (BR)"),
    "pt": ("Portuguese", "Português"), "cn": ("Chinese", "中文"), "zh": ("Chinese", "中文"), "ru": ("Russian", "Русский"),
    "it": ("Italian", "Italiano"), "jp": ("Japanese", "日本語"), "kr": ("Korean", "한국어"), "vn": ("Vietnamese", "Tiếng Việt"),
    "th": ("Thai", "ไทย"), "ua": ("Ukrainian", "Українська"), "ro": ("Romanian", "Română"),
}
_LEAD_EMOJI = re.compile(r"^([^\w\s-]+)[-\s]*")
# The right flag for each language – used instead of the channel's emoji (some channel names use a look-alike flag).
LANG_FLAG = {"Arabic": "🇸🇦", "Indonesian": "🇮🇩", "Polish": "🇵🇱", "German": "🇩🇪", "French": "🇫🇷", "Filipino": "🇵🇭",
             "Spanish": "🇪🇸", "Turkish": "🇹🇷", "Dutch": "🇳🇱", "India": "🇮🇳", "Hindi": "🇮🇳", "Brazil": "🇧🇷", "Portuguese": "🇵🇹",
             "Chinese": "🇨🇳", "Russian": "🇷🇺", "Italian": "🇮🇹", "Japanese": "🇯🇵", "Korean": "🇰🇷", "Vietnamese": "🇻🇳",
             "Thai": "🇹🇭", "Ukrainian": "🇺🇦", "Romanian": "🇷🇴",
             "Philippines": "🇵🇭", "Tagalog": "🇵🇭", "Pilipino": "🇵🇭", "Indonesia": "🇮🇩", "Poland": "🇵🇱", "Germany": "🇩🇪",
             "France": "🇫🇷", "Spain": "🇪🇸", "Turkey": "🇹🇷", "Netherlands": "🇳🇱", "China": "🇨🇳", "Russia": "🇷🇺"}


def guess_language(channel_name: str) -> dict:
    """'🇩🇪de-chat' -> {'emoji': '🇩🇪', 'role': 'German', 'label': 'Deutsch', 'chat': True}."""
    m = _LEAD_EMOJI.match(channel_name)
    emoji = m.group(1) if m else ""
    rest = channel_name[m.end():] if m else channel_name
    key = re.sub(r"[-_\s]*chat$", "", rest.lower()).strip("-_ ")
    role, label = LANG_GUESS.get(key, (key.replace("-", " ").title() or channel_name, key.replace("-", " ").title() or channel_name))
    emoji = LANG_FLAG.get(role, emoji)
    return {"emoji": emoji, "role": role, "label": label, "chat": bool(re.search(r"chat$", rest.lower())) and key not in ("general", "")}


async def fix_language_flags():
    """Once after the update: language chats set up with a look-alike flag (e.g. Philippines) get the right flag –
    in the role name and in the language menu."""
    a = access_cfg()
    langs, g = a.get("langs") or [], bot.get_guild(GUILD_ID)
    if not langs or g is None:
        return
    changed = False
    for x in langs:
        want = LANG_FLAG.get(x.get("role") or "")
        if want and x.get("emoji") != want:
            x["emoji"] = want
            changed = True
            role = g.get_role(int(x["role_id"]))
            if role is not None:
                try:
                    await role.edit(name=f"{want} {x['role']}"[:100], reason="Correct flag for this language")
                except discord.HTTPException:
                    pass
    if not changed:
        return
    save_access(a)
    menu = store.get_role_menu(a["lang_menu"]) if a.get("lang_menu") else None
    if menu is not None:
        flags = {str(x["role_id"]): x["emoji"] for x in langs}
        items = json.loads(menu["roles"] or "[]")
        for it in items:
            if str(it.get("role_id")) in flags:
                it["emoji"] = flags[str(it["role_id"])]
        store.save_role_menu(menu["id"], roles=json.dumps(items))
        try:
            await publish_role_menu(menu["id"])
        except Exception as exc:  # noqa: BLE001
            print(f"[language flags] {exc!r}")
    log_event("settings", "Language chats: corrected the flags in the language menu and role names", None, brand())


def access_cfg() -> dict:
    try:
        return json.loads(get_raw("access") or "{}")
    except ValueError:
        return {}


def save_access(d: dict):
    put_raw("access", json.dumps(d))


async def _role(g, rid, name: str, **kw):
    r = g.get_role(int(rid)) if rid else None
    if r is None:
        r = discord.utils.get(g.roles, name=name)
    if r is None:
        r = await g.create_role(name=name, reason="Staff page: Access & languages", **kw)
    return r


def _need(g, *perms):
    me = g.me
    missing = [p.replace("_", " ").title() for p in perms if not getattr(me.guild_permissions, p)]
    if missing:
        raise ValueError("The bot needs these permissions first: " + ", ".join(missing) + ".")


async def setup_languages(rows: list, menu_channel_id: int, actor_id=None, actor="Dashboard") -> dict:
    """rows: [{"channel_id", "label", "role", "emoji"}]. One role per language chat + "All languages".
    The chats are hidden for everyone else; a button menu lets players pick (tap again to leave)."""
    g = bot.get_guild(GUILD_ID)
    if g is None:
        raise ValueError("The bot isn't connected to the server.")
    _need(g, "manage_roles", "manage_channels")
    if not rows:
        raise ValueError("Pick at least one language chat.")
    a = access_cfg()
    old = {int(x["channel_id"]): x for x in a.get("langs", [])}
    all_role = await _role(g, a.get("all_role"), "🌍 All languages")
    sr = staff_roles_in(g)
    staff = list({r.id: r for r in [x for x in (g.get_role(MOD_ROLE_ID), g.get_role(ADMIN_ROLE_ID)) if x] + sr["mod"] + sr["admin"]}.values())
    langs, menu_roles = [], []
    for row in rows:
        ch = g.get_channel(int(row["channel_id"]))
        if not isinstance(ch, discord.TextChannel):
            continue
        name = f"{row.get('emoji') or ''} {row.get('role') or ch.name}".strip()[:100]
        prev = old.get(ch.id)
        role = await _role(g, prev and prev.get("role_id"), name)
        if role.name != name:
            await role.edit(name=name, reason="Language chat renamed")
        ow = dict(ch.overwrites)
        ow[g.default_role] = discord.PermissionOverwrite(**{**dict(ow.get(g.default_role, discord.PermissionOverwrite())), "view_channel": False})
        for r in (role, all_role, *staff):
            ow[r] = discord.PermissionOverwrite(**{**dict(ow.get(r, discord.PermissionOverwrite())), "view_channel": True})
        ow[g.me] = discord.PermissionOverwrite(**{**dict(ow.get(g.me, discord.PermissionOverwrite())), "view_channel": True,
                                                  "send_messages": True, "read_message_history": True})
        await ch.edit(overwrites=ow, reason=f"Language chat set up by {actor}")
        langs.append({"channel_id": str(ch.id), "role_id": str(role.id), "label": (row.get("label") or row.get("role") or ch.name)[:80],
                      "role": row.get("role") or "", "emoji": row.get("emoji") or ""})
        menu_roles.append({"role_id": str(role.id), "label": langs[-1]["label"], "emoji": row.get("emoji") or "", "desc": ""})
    menu_roles.append({"role_id": str(all_role.id), "label": "All languages", "emoji": "🌍", "desc": "See every language chat"})
    fields = dict(channel_id=int(menu_channel_id), title="🌍 Pick your language chats",
                  description="Tap the languages you want to chat in – their channels show up for you. Tap again to hide them.\n"
                              "🌍 **All languages** shows every language chat.", style="buttons", mode="multi", roles=json.dumps(menu_roles))
    menu = store.get_role_menu(a["lang_menu"]) if a.get("lang_menu") else None
    if menu and menu["channel_id"] != int(menu_channel_id):
        await remove_role_menu(menu["id"]); menu = None
    mid = store.save_role_menu(menu["id"] if menu else None, **fields)
    await publish_role_menu(mid)
    # chats that were set up before but are now unticked: show them to everyone again
    keep = {int(x["channel_id"]) for x in langs}
    for cid, x in old.items():
        ch = g.get_channel(cid)
        if cid not in keep and isinstance(ch, discord.TextChannel):
            ow = dict(ch.overwrites)
            if g.default_role in ow:
                o = ow[g.default_role]; o.view_channel = None
                ow[g.default_role] = o
            await ch.edit(overwrites=ow, reason=f"No longer a language chat ({actor})")
    a.update(langs=langs, all_role=str(all_role.id), lang_menu=mid, lang_menu_channel=str(menu_channel_id))
    save_access(a)
    log_event("settings", f"Language chats set up by {actor}: {len(langs)} chat(s) + All languages", actor_id, actor)
    return a


# ---- the device question: new members see nothing until they answer
GATE_TEXT = ("Welcome to **{server}**! 👋\n\nBefore you can see the channels, tell us which device you play on. "
             "Tap a button below – it takes one second.")


def gate_message(a: dict):
    e = discord.Embed(title="📱 Which device do you play on?", color=0x7DE3F4,
                      description=(a.get("gate_text") or GATE_TEXT).replace("{server}", bot.get_guild(GUILD_ID).name if bot.get_guild(GUILD_ID) else ""))
    e.set_footer(text=f"{brand()} · you can change it later by tapping the other button")
    v = discord.ui.View(timeout=None)
    v.add_item(discord.ui.Button(custom_id="gate:ios", label="iOS", emoji="🍎", style=discord.ButtonStyle.primary))
    v.add_item(discord.ui.Button(custom_id="gate:android", label="Android / Emulator", emoji="🤖", style=discord.ButtonStyle.success))
    return e, v


async def setup_access_roles(member_role_id=None, ios_role_id=None, android_role_id=None, actor_id=None, actor="Dashboard") -> dict:
    g = bot.get_guild(GUILD_ID)
    if g is None:
        raise ValueError("The bot isn't connected to the server.")
    _need(g, "manage_roles")
    a = access_cfg()
    member = await _role(g, member_role_id or a.get("member_role"), "Member")
    ios = await _role(g, ios_role_id or a.get("ios_role"), "🍎 iOS")
    android = await _role(g, android_role_id or a.get("android_role"), "🤖 Android / Emulator")
    a.update(member_role=str(member.id), ios_role=str(ios.id), android_role=str(android.id))
    save_access(a)
    log_event("settings", f"Access roles set by {actor}: {member.name}, {ios.name}, {android.name}", actor_id, actor)
    return a


async def post_gate(channel_id: int, text: Optional[str] = None, actor_id=None, actor="Dashboard") -> dict:
    g = bot.get_guild(GUILD_ID)
    a = access_cfg()
    if not a.get("member_role"):
        raise ValueError("Set the roles first (step 1).")
    ch = g.get_channel(int(channel_id)) if g else None
    if not isinstance(ch, discord.TextChannel):
        raise ValueError("Pick a normal text channel for the question.")
    if text is not None:
        a["gate_text"] = text.strip()[:1500] or None
    e, v = gate_message(a)
    msg = None
    if a.get("gate_msg") and str(a.get("gate_channel")) == str(ch.id):
        try:
            msg = await ch.get_partial_message(int(a["gate_msg"])).edit(embed=e, view=v)
        except discord.NotFound:
            msg = None
    if msg is None:
        msg = await ch.send(embed=e, view=v)
    a.update(gate_channel=str(ch.id), gate_msg=str(msg.id))
    save_access(a)
    log_event("settings", f"Device question posted in #{ch.name} by {actor}", actor_id, actor)
    return a


async def handle_gate(interaction: discord.Interaction):
    a = access_cfg()
    member, g = interaction.user, interaction.guild
    if g is None or not hasattr(member, "roles") or not a.get("member_role"):
        return await interaction.response.send_message("This isn't set up yet – please ask a moderator.", ephemeral=True)
    if store.raid_state()["active"] and g.get_role(int(a["member_role"])) not in member.roles:
        return await interaction.response.send_message(T("raid.wait", ilang(interaction)), ephemeral=True)
    pick = interaction.data.get("custom_id", "").split(":")[1]
    want, other = (a.get("ios_role"), a.get("android_role")) if pick == "ios" else (a.get("android_role"), a.get("ios_role"))
    add = [r for r in (g.get_role(int(want)) if want else None, g.get_role(int(a["member_role"]))) if r and r not in member.roles]
    remove = [r for r in (g.get_role(int(other)) if other else None,) if r and r in member.roles]
    new = g.get_role(int(a["member_role"])) not in member.roles
    try:
        if add:
            await member.add_roles(*add, reason="Picked their device")
        if remove:
            await member.remove_roles(*remove, reason="Picked their device")
    except discord.Forbidden:
        return await interaction.response.send_message("I'm not allowed to give that role – an admin needs to move my role higher.", ephemeral=True)
    device = "🍎 iOS" if pick == "ios" else "🤖 Android / Emulator"
    menu = f" Now pick your language chats in <#{a['lang_menu_channel']}>." if a.get("lang_menu_channel") else ""
    await interaction.response.send_message((f"✅ Welcome in! You're set as **{device}** – the channels are open for you now.{menu}"
                                             if new else f"✅ Changed to **{device}**."), ephemeral=True)
    if new:
        log_event("welcome", f"{member.display_name} picked {device} and got access", member.id, member.display_name)


async def run_backfill():
    """Give the Member role to everyone who was already here (and to all bots), so nobody loses access."""
    a = access_cfg()
    g = bot.get_guild(GUILD_ID)
    b = a.get("backfill") or {}
    role = g.get_role(int(a["member_role"])) if g and a.get("member_role") else None
    if role is None:
        return
    if not g.chunked:
        await g.chunk()
    cutoff = b.get("cutoff") or time.time()
    todo = [m for m in g.members if role not in m.roles and (m.bot or (m.joined_at and m.joined_at.timestamp() <= cutoff))]
    start = b.get("done", 0)
    b.update(state="running", total=start + len(todo), cutoff=cutoff)
    a["backfill"] = b; save_access(a)
    failed = 0
    for i, m in enumerate(todo, 1):
        try:
            await m.add_roles(role, reason="Already a member before the device question")
        except discord.NotFound:
            pass
        except discord.HTTPException:
            failed += 1
        if i % 20 == 0 or i == len(todo):
            a = access_cfg(); a["backfill"].update(done=start + i, failed=failed); save_access(a)
        await asyncio.sleep(0.25)
    a = access_cfg(); a["backfill"].update(state="done", finished=int(time.time())); save_access(a)
    log_event("settings", f"Member role given to {len(todo) - failed} existing member(s)" + (f" ({failed} failed)" if failed else ""), None, brand())


_backfill_task = [None]


def start_backfill(actor_id=None, actor="Dashboard") -> dict:
    a = access_cfg()
    if not a.get("member_role"):
        raise ValueError("Set the roles first (step 1).")
    if _backfill_task[0] and not _backfill_task[0].done():
        return a
    b = a.get("backfill") or {}
    if b.get("state") != "running":
        a["backfill"] = {"state": "running", "done": 0, "total": 0, "cutoff": time.time()}
    a["gate_on"] = True                                  # from now on, new members answer the question first
    save_access(a)
    _backfill_task[0] = spawn(run_backfill(), "member backfill")
    log_event("settings", f"{actor} started giving the Member role to everyone already here", actor_id, actor)
    return a


async def lock_server(actor_id=None, actor="Dashboard") -> dict:
    """New members only see the device question: View Channels moves from @everyone to the Member role.
    Everything changed is remembered, so 'Undo' puts it back exactly."""
    g = bot.get_guild(GUILD_ID)
    a = access_cfg()
    if not (a.get("member_role") and a.get("gate_msg")):
        raise ValueError("Do steps 1 and 2 first.")
    if (a.get("backfill") or {}).get("state") != "done":
        raise ValueError("Wait until everyone already here has the Member role (step 3) – otherwise they'd lose the channels.")
    if a.get("locked"):
        return a
    _need(g, "manage_roles", "manage_channels")
    member = g.get_role(int(a["member_role"]))
    if member is None:
        raise ValueError("The Member role no longer exists – choose or create it again in step 1.")
    if g.get_channel(int(a["gate_channel"])) is None:
        raise ValueError("The question channel no longer exists – post the question again in step 2.")
    if g.me not in member.members:
        await g.me.add_roles(member, reason="The bot must keep seeing the channels")
    gate_ch = g.get_channel(int(a["gate_channel"]))
    undo = {"everyone_perms": g.default_role.permissions.value, "member_perms": member.permissions.value, "channels": {}}
    p = g.default_role.permissions; p.update(view_channel=False)
    mp = member.permissions; mp.update(view_channel=True)
    await member.edit(permissions=mp, reason=f"Member role sees the channels ({actor})")
    await g.default_role.edit(permissions=p, reason=f"New members answer the device question first ({actor})")
    for ch in g.channels:
        if ch.id == gate_ch.id:
            continue
        o = ch.overwrites.get(g.default_role)
        if o is not None and o.view_channel is True:       # explicitly open to everyone → open to members instead
            undo["channels"][str(ch.id)] = True
            ow = dict(ch.overwrites)
            o.view_channel = None
            ow[g.default_role] = o
            mo = ow.get(member, discord.PermissionOverwrite()); mo.view_channel = True; ow[member] = mo
            await ch.edit(overwrites=ow, reason=f"Visible to members only ({actor})")
    ow = dict(gate_ch.overwrites)
    undo["gate"] = {str(k.id): [v.pair()[0].value, v.pair()[1].value] for k, v in ow.items() if isinstance(k, discord.Role)}
    eo = ow.get(g.default_role, discord.PermissionOverwrite())
    eo.update(view_channel=True, read_message_history=True, send_messages=False, add_reactions=False)
    ow[g.default_role] = eo
    await gate_ch.edit(overwrites=ow, reason=f"Device question visible to new members ({actor})")
    a.update(locked=True, lock_undo=undo, locked_at=int(time.time()))
    save_access(a)
    log_event("settings", f"{actor} switched on the device question: new members only see #{gate_ch.name} until they answer", actor_id, actor)
    return a


async def unlock_server(actor_id=None, actor="Dashboard") -> dict:
    g = bot.get_guild(GUILD_ID)
    a = access_cfg()
    u = a.get("lock_undo")
    if not a.get("locked") or not u:
        return a
    member = g.get_role(int(a["member_role"])) if a.get("member_role") else None
    await g.default_role.edit(permissions=discord.Permissions(u["everyone_perms"]), reason=f"Device question switched off ({actor})")
    if member is not None:
        await member.edit(permissions=discord.Permissions(u["member_perms"]), reason=f"Device question switched off ({actor})")
    for cid in u.get("channels", {}):
        ch = g.get_channel(int(cid))
        if ch is None:
            continue
        ow = dict(ch.overwrites)
        o = ow.get(g.default_role, discord.PermissionOverwrite()); o.view_channel = True; ow[g.default_role] = o
        if member is not None and member in ow:
            mo = ow[member]; mo.view_channel = None
            if mo.is_empty():
                ow.pop(member)
            else:
                ow[member] = mo
        await ch.edit(overwrites=ow, reason=f"Device question switched off ({actor})")
    gate_ch = g.get_channel(int(a["gate_channel"])) if a.get("gate_channel") else None
    if gate_ch is not None and "gate" in u:
        ow = {k: v for k, v in gate_ch.overwrites.items() if not isinstance(k, discord.Role)}
        for rid, (al, de) in u["gate"].items():
            r = g.get_role(int(rid))
            if r is not None:
                ow[r] = discord.PermissionOverwrite.from_pair(discord.Permissions(al), discord.Permissions(de))
        await gate_ch.edit(overwrites=ow, reason=f"Device question switched off ({actor})")
    a.update(locked=False, gate_on=False, lock_undo=None)
    save_access(a)
    log_event("settings", f"{actor} switched off the device question – everyone sees the channels again", actor_id, actor)
    return a


def access_status() -> dict:
    g = bot.get_guild(GUILD_ID)
    a = access_cfg()
    langs = {int(x["channel_id"]): x for x in a.get("langs", [])}
    detected = []
    if g is not None:
        for ch in sorted(g.text_channels, key=lambda c: (c.category.position if c.category else -1, c.position)):
            gl = guess_language(ch.name)
            cur = langs.get(ch.id)
            detected.append({"channel_id": str(ch.id), "name": ch.name, "category": ch.category.name if ch.category else "",
                             "emoji": (cur or {}).get("emoji") or gl["emoji"], "role": (cur or {}).get("role") or gl["role"],
                             "label": (cur or {}).get("label") or gl["label"], "checked": bool(cur) if langs else gl["chat"],
                             "role_id": (cur or {}).get("role_id")})
    me = g.me.guild_permissions if g else None
    return {"config": {k: v for k, v in a.items() if k != "lock_undo"}, "detected": detected,
            "perms": {"manage_roles": bool(me and me.manage_roles), "manage_channels": bool(me and me.manage_channels)},
            "members": g.member_count if g else 0}


# ------------------------------------------------------------ warnings with escalation + cases
async def warn_member(member, reason: str, mod_id, mod_name: str, auto: bool = False) -> dict:
    """Give a warning; at the thresholds the member is timed out / banned automatically. Returns what happened."""
    cid = store.add_case(member.id, member.display_name, "warn", reason, mod_id, mod_name, auto=auto)
    n = store.active_warnings(member.id)
    out = {"case": cid, "warnings": n, "action": None}
    t_at, b_at = cfg("warn_timeout_at"), cfg("warn_ban_at")
    if b_at and n >= b_at:
        try:
            await dm_t(member.id, "dm.banned", reason=f"{n} warnings")
            await tell_appeal(member.id)
            await member.ban(reason=f"{n} warnings – last: {reason}"[:500], delete_message_seconds=0)
            store.add_case(member.id, member.display_name, "ban", f"Automatic: {n} warnings", None, brand(), auto=True)
            out["action"] = "ban"
        except discord.HTTPException:
            out["action"] = "ban_failed"
    elif t_at and n >= t_at:
        minutes = cfg("warn_timeout_minutes")
        try:
            await member.timeout(timedelta(minutes=minutes), reason=f"{n} warnings – last: {reason}"[:500])
            store.add_case(member.id, member.display_name, "timeout", f"Automatic: {n} warnings", None, brand(), minutes=minutes, auto=True)
            out["action"] = "timeout"
            await tell_appeal(member.id)
        except discord.HTTPException:
            out["action"] = "timeout_failed"
    if out["action"] != "ban":
        await dm_t(member.id, "dm.warned", reason=None, n=n, why=reason or "–",
                   next=T("warn.next_timeout", lang_for(member.id), n=t_at) if t_at and n < t_at else "")
    extra = {"timeout": f" → timed out for {cfg('warn_timeout_minutes')} min", "ban": " → banned",
             "timeout_failed": " (couldn't time out – check the bot's permissions)", "ban_failed": " (couldn't ban – check the bot's permissions)"}.get(out["action"], "")
    log_event("mod", f"{member.display_name} warned by {mod_name} ({n} active): {reason or '–'}{extra}", mod_id, mod_name)
    return out


def cases_embed(user, rows) -> discord.Embed:
    icon = {"warn": "⚠️", "timeout": "🔇", "kick": "👢", "softban": "🍯", "ban": "⛔", "unban": "♻️", "pardon": "🕊️"}
    e = discord.Embed(title=f"Cases – {getattr(user, 'display_name', user)}", color=0xFFC15E)
    e.description = "\n".join(f"`#{r['id']}` {icon.get(r['kind'], '•')} **{r['kind']}**" + (f" {r['minutes']} min" if r["minutes"] else "")
                              + (" ~~(pardoned)~~" if r["kind"] == "warn" and not r["active"] else "")
                              + f" – {r['reason'] or 'no reason'} · {r['moderator_name'] or '?'} · <t:{r['ts']}:R>" for r in rows)[:4000] or "No cases."
    e.set_footer(text=f"Active warnings: {store.active_warnings(user.id)}")
    return e


@bot.tree.command(name="warn", description="Warn a member (moderators) – they get a DM, repeat offenders are timed out or banned", guild=_GUILD)
@app_commands.describe(member="Who", reason="Why – the member sees this")
@app_commands.guild_only()
async def warn_cmd(interaction: discord.Interaction, member: discord.Member, reason: app_commands.Range[str, 3, 400]):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    if is_mod(member) or member.bot:
        return await interaction.response.send_message("You can't warn staff or bots.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    r = await warn_member(member, reason, interaction.user.id, interaction.user.display_name)
    extra = {"timeout": f" They were timed out for {cfg('warn_timeout_minutes')} minutes.", "ban": " They were banned.",
             "timeout_failed": " ⚠️ I couldn't time them out (permissions).", "ban_failed": " ⚠️ I couldn't ban them (permissions)."}.get(r["action"], "")
    await interaction.followup.send(f"⚠️ {member.mention} warned – case #{r['case']}, {r['warnings']} active warning(s).{extra}", ephemeral=True)


@bot.tree.command(name="warnings", description="See a member's warnings and other cases (moderators)", guild=_GUILD)
@app_commands.guild_only()
async def warnings_cmd(interaction: discord.Interaction, member: discord.Member):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    await interaction.response.send_message(embed=cases_embed(member, store.cases_for(member.id)), ephemeral=True)


@bot.tree.command(name="pardon", description="Remove a warning (moderators)", guild=_GUILD)
@app_commands.describe(case="The case number, e.g. 12")
@app_commands.guild_only()
async def pardon_cmd(interaction: discord.Interaction, case: int):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    r = store.pardon_case(case)
    if r is None:
        return await interaction.response.send_message("That isn't an active warning.", ephemeral=True)
    store.add_case(r["user_id"], r["user_name"], "pardon", f"Warning #{case} removed", interaction.user.id, interaction.user.display_name)
    log_event("mod", f"Warning #{case} for {r['user_name']} removed by {interaction.user.display_name}", interaction.user.id, interaction.user.display_name)
    await interaction.response.send_message(f"🕊️ Warning #{case} removed – {r['user_name']} now has {store.active_warnings(r['user_id'])}.", ephemeral=True)


@bot.tree.command(name="timeout", description="Time a member out (moderators)", guild=_GUILD)
@app_commands.describe(member="Who", minutes="How long", reason="Why")
@app_commands.guild_only()
async def timeout_cmd(interaction: discord.Interaction, member: discord.Member, minutes: app_commands.Range[int, 1, 40320], reason: Optional[str] = None):
    if not is_mod(interaction.user) or is_mod(member):
        return await interaction.response.send_message("Moderators only – and not on staff.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    try:
        c = await timeout_member(member, minutes, reason, interaction.user.id, interaction.user.display_name)
    except discord.HTTPException:
        return await interaction.followup.send("I couldn't – give me the “Moderate Members” permission and put my role above theirs.", ephemeral=True)
    await interaction.followup.send(f"🔇 {member.mention} timed out for {minutes} min – case #{c}.", ephemeral=True)


@bot.tree.command(name="kick", description="Remove a member from the server – they can join again (moderators)", guild=_GUILD)
@app_commands.describe(member="Who", reason="Why – the member sees this")
@app_commands.guild_only()
async def kick_cmd(interaction: discord.Interaction, member: discord.Member, reason: str):
    if not is_mod(interaction.user) or is_mod(member):
        return await interaction.response.send_message("Moderators only – and not on staff.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    try:
        c = await kick_member(member, reason, interaction.user.id, interaction.user.display_name)
    except discord.HTTPException:
        return await interaction.followup.send("I couldn't – I need the “Kick Members” permission and a role above theirs.", ephemeral=True)
    await interaction.followup.send(f"👢 {member.display_name} kicked – case #{c}.", ephemeral=True)


@bot.tree.command(name="ban", description="Ban a member (admins) – for good, or for a number of days", guild=_GUILD)
@app_commands.describe(member="Who", reason="Why – the member sees this", days="Leave empty for a permanent ban. With days, the bot unbans by itself.")
@app_commands.guild_only()
async def ban_cmd(interaction: discord.Interaction, member: discord.Member, reason: str, days: Optional[app_commands.Range[int, 1, 365]] = None):
    if not is_admin(interaction.user) or is_mod(member):
        return await interaction.response.send_message("Admins only – and not on staff.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    try:
        c = await ban_user(member, reason, interaction.user.id, interaction.user.display_name, days or 0)
    except discord.HTTPException:
        return await interaction.followup.send("I couldn't – I need the “Ban Members” permission and a role above theirs.", ephemeral=True)
    await interaction.followup.send(f"⛔ {member.display_name} banned" + (f" for {days} day{'s' if days != 1 else ''} – I'll unban them myself" if days else "")
                                    + f" – case #{c}.", ephemeral=True)


# ------------------------------------------------------------ /purge and /lockdown
async def purge_messages(channel, count: int, member=None, contains: Optional[str] = None, by_id=None, by_name: str = "") -> int:
    """Delete the last `count` messages in a channel (optionally only from one member / containing a word).
    The message log keeps a copy, so staff can still read what was removed."""
    want = (contains or "").lower().strip()
    picked, cutoff = [], discord.utils.utcnow() - timedelta(days=14)
    async for m in channel.history(limit=min(500, count * 5 if (member or want) else count)):
        if member is not None and m.author.id != member.id:
            continue
        if want and want not in (m.content or "").lower():
            continue
        picked.append(m)
        if len(picked) >= count:
            break
    for m in picked:
        store.mark_bot_delete(m.id)
    young = [m for m in picked if m.created_at > cutoff]
    old = [m for m in picked if m.created_at <= cutoff]
    for i in range(0, len(young), 100):                  # bulk delete: up to 100 at a time, under 14 days old
        chunk = young[i:i + 100]
        if len(chunk) == 1:
            await chunk[0].delete()
        else:
            await channel.delete_messages(chunk)
    for m in old:                                       # older ones one by one
        try:
            await m.delete()
        except discord.HTTPException:
            pass
    log_event("mod", f"{by_name} deleted {len(picked)} message(s) in #{getattr(channel, 'name', '?')}"
              + (f" from {member.display_name}" if member is not None else "") + (f" containing “{contains}”" if want else ""), by_id, by_name)
    return len(picked)


@bot.tree.command(name="purge", description="Delete recent messages in this channel (moderators)", guild=_GUILD)
@app_commands.describe(count="How many messages (1–100)", member="Only this member's messages", contains="Only messages containing this text")
@app_commands.guild_only()
async def purge_cmd(interaction: discord.Interaction, count: app_commands.Range[int, 1, 100], member: Optional[discord.Member] = None,
                    contains: Optional[str] = None):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    try:
        n = await purge_messages(interaction.channel, count, member, contains, interaction.user.id, interaction.user.display_name)
    except discord.Forbidden:
        return await interaction.followup.send("I need the “Manage Messages” and “Read Message History” permissions in this channel.", ephemeral=True)
    except discord.HTTPException as exc:
        return await interaction.followup.send(f"Discord refused: {exc.text or exc}", ephemeral=True)
    await interaction.followup.send(f"🧹 Deleted {n} message(s)." + (" Copies are in Moderation → Deleted messages." if cfg("msglog_enabled") else ""),
                                    ephemeral=True)


def lockdown_state() -> dict:
    try:
        return json.loads(get_raw("lockdown") or "{}")
    except ValueError:
        return {}


def _chat_channels(g) -> list:
    """Channels where everyone can talk today – the ones a lockdown closes. The honeypot stays open on purpose."""
    everyone = g.default_role
    return [c for c in g.text_channels if c.id != cfg("honeypot_channel_id")
            and c.permissions_for(everyone).view_channel and c.permissions_for(everyone).send_messages]


async def lockdown(on: bool, channels=None, by_id=None, by_name: str = "", reason: str = "") -> dict:
    """Stop @everyone from writing (on) or give the channels back exactly as they were (off). Staff roles keep writing
    if they have their own permission. Returns {"changed": n, "failed": [names], "active": bool}."""
    g = bot.get_guild(GUILD_ID)
    st = lockdown_state()
    locked = st.get("channels", {})                   # channel id -> previous @everyone [send_messages, send_messages_in_threads]
    changed, failed = 0, []
    if on:
        for c in (channels if channels is not None else _chat_channels(g)):
            if str(c.id) in locked:
                continue
            ow = c.overwrites_for(g.default_role)
            prev = [ow.send_messages, ow.send_messages_in_threads]
            ow.send_messages = False
            ow.send_messages_in_threads = False
            try:
                await c.set_permissions(g.default_role, overwrite=ow, reason=f"Lockdown by {by_name}: {reason}"[:500])
                locked[str(c.id)] = prev
                changed += 1
                try:
                    await c.send("🔒 " + T("lockdown.on", cfg("default_language")) + (f"\n> {reason}" if reason else ""))
                except discord.HTTPException:
                    pass
            except discord.HTTPException:
                failed.append(c.name)
        st = {"channels": locked, "since": st.get("since") or int(time.time()), "by": st.get("by") or by_name, "reason": st.get("reason") or reason}
    else:
        keep = {}
        targets = {str(c.id) for c in channels} if channels is not None else set(locked)
        for cid, prev in locked.items():
            c = g.get_channel(int(cid))
            if cid not in targets:
                keep[cid] = prev
                continue
            if c is None:
                continue
            ow = c.overwrites_for(g.default_role)
            ow.send_messages, ow.send_messages_in_threads = prev if isinstance(prev, list) else (prev, None)
            try:
                await c.set_permissions(g.default_role, overwrite=None if ow.is_empty() else ow, reason=f"Lockdown lifted by {by_name}"[:500])
                changed += 1
                try:
                    await c.send("🔓 " + T("lockdown.off", cfg("default_language")))
                except discord.HTTPException:
                    pass
            except discord.HTTPException:
                failed.append(c.name)
                keep[cid] = prev
        st = {"channels": keep, "since": st.get("since") if keep else None, "by": st.get("by") if keep else None, "reason": st.get("reason") if keep else None}
    put_raw("lockdown", json.dumps(st))
    if changed:
        log_event("mod", f"{'Locked' if on else 'Unlocked'} {changed} channel(s) – {by_name}" + (f": {reason}" if reason and on else "")
                  + (f". Failed: {', '.join(failed)[:200]}" if failed else ""), by_id, by_name)
    return {"changed": changed, "failed": failed, "active": bool(st.get("channels"))}


def lockdown_dict() -> dict:
    st = lockdown_state()
    g = bot.get_guild(GUILD_ID)
    names = [getattr(g.get_channel(int(c)), "name", "?") for c in st.get("channels", {})] if g else []
    return {"active": bool(st.get("channels")), "channels": names, "since": st.get("since"), "by": st.get("by") or "", "reason": st.get("reason") or ""}


@bot.tree.command(name="lockdown", description="Stop everyone from writing – this channel or all chat channels (moderators)", guild=_GUILD)
@app_commands.describe(action="Lock or unlock", where="This channel or every channel where players chat", reason="Shown in the locked channels")
@app_commands.choices(action=[app_commands.Choice(name="Lock", value="on"), app_commands.Choice(name="Unlock", value="off")],
                      where=[app_commands.Choice(name="This channel", value="here"), app_commands.Choice(name="All chat channels", value="all")])
@app_commands.guild_only()
async def lockdown_cmd(interaction: discord.Interaction, action: app_commands.Choice[str], where: app_commands.Choice[str], reason: Optional[str] = None):
    if not is_mod(interaction.user):
        return await interaction.response.send_message("Moderators only.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    chans = [interaction.channel] if where.value == "here" else None
    res = await lockdown(action.value == "on", chans, interaction.user.id, interaction.user.display_name, reason or "")
    if not res["changed"] and not res["failed"]:
        return await interaction.followup.send("Nothing to change – " + ("already locked." if action.value == "on" else "nothing is locked."), ephemeral=True)
    await interaction.followup.send(f"{'🔒 Locked' if action.value == 'on' else '🔓 Unlocked'} {res['changed']} channel(s)."
                                    + (f" Couldn't change: {', '.join(res['failed'])[:300]} – I need “Manage Channels” there." if res["failed"] else ""),
                                    ephemeral=True)


# ------------------------------------------------------------ more auto-mod rules
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i"})
_recent_text: dict = {}           # user_id -> [(ts, normalized text)]


def _badword_re():
    words = [w.strip().lower() for w in (cfg("automod_badwords") or "").splitlines() if w.strip()]
    if not words:
        return None
    parts = [re.escape(w[:-1]) + r"\w*" if w.endswith("*") else re.escape(w) for w in words]
    return re.compile(r"(?<![a-z0-9])(" + "|".join(parts) + r")(?![a-z0-9])")


def automod_reason(message) -> Optional[tuple]:
    """(rule, what the member is told) or None."""
    text = message.content or ""
    if cfg("automod_badwords_on"):
        rx = _badword_re()
        norm = re.sub(r"(.)\1{2,}", r"\1\1", text.lower().translate(_LEET))
        if rx and rx.search(norm):
            return "bad words", "please keep the language friendly"
    if cfg("automod_mentions_on"):
        n = len({u.id for u in message.mentions if not u.bot}) + len(message.role_mentions)
        if n >= cfg("automod_mentions_max"):
            return f"mass mention ({n})", "please don't mention that many people at once"
    if cfg("automod_caps_on"):
        clean = re.sub(r"<[^>]+>|https?://\S+|:\w+:", "", text)
        letters = [c for c in clean if c.isalpha()]
        if len(letters) >= 15 and sum(c.isupper() for c in letters) / len(letters) >= 0.75:
            return "ALL CAPS", "please don't write in ALL CAPS"
    if cfg("automod_repeat_on"):
        norm = re.sub(r"\s+", " ", text.lower()).strip()
        if len(norm) >= 3:
            now = time.time()
            items = [x for x in _recent_text.get(message.author.id, []) if now - x[0] < 60] + [(now, norm)]
            _recent_text[message.author.id] = items[-8:]
            if sum(1 for x in items if x[1] == norm) >= 3:
                return "repeated message", "please don't send the same message again and again"
    return None


async def automod_message(message) -> bool:
    if message.guild is None or message.guild.id != GUILD_ID or is_mod(message.author) or getattr(message.author, "bot", False):
        return False
    hit = automod_reason(message)
    if not hit:
        return False
    rule, tell = hit
    try:
        store.mark_bot_delete(message.id)
        await message.delete()
    except discord.HTTPException:
        pass
    try:
        await message.channel.send(f"{message.author.mention}, {tell}.", delete_after=8,
                                   allowed_mentions=discord.AllowedMentions(users=[message.author]))
    except discord.HTTPException:
        pass
    log_event("guard", f"Auto-mod removed a message from {message.author.display_name} in #{getattr(message.channel, 'name', '?')} ({rule})",
              message.author.id, message.author.display_name)
    if cfg("automod_warn") and isinstance(message.author, discord.Member):
        await warn_member(message.author, f"Auto-mod: {rule}", None, brand(), auto=True)
    return True
