# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ------------------------------------------------------------- welcome message
def welcome_text(member) -> str:
    return render_welcome(cfg("welcome_message"), member.mention, member.display_name,
                          member.guild.name, member.guild.member_count)


async def send_welcome(member: discord.Member) -> bool:
    """Greet and tag a new member in the welcome channel. Returns True if a message was sent."""
    channel = chan("welcome_channel_id")
    if not cfg("welcome_enabled") or channel is None:
        return False
    await channel.send(welcome_text(member), allowed_mentions=discord.AllowedMentions(users=[member]))
    return True


class WelcomeModal(discord.ui.Modal, title="Edit the welcome message"):
    text = discord.ui.TextInput(label="Message ({user} tags the new member)",
                                style=discord.TextStyle.paragraph, max_length=1500)

    def __init__(self):
        super().__init__()
        self.text.default = cfg("welcome_message")

    async def on_submit(self, interaction: discord.Interaction):
        try:
            set_cfg("welcome_message", str(self.text))
        except ValueError as exc:
            return await interaction.response.send_message(f"⚠️ {exc}", ephemeral=True)
        log_event("welcome", "Welcome message edited", interaction.user.id, interaction.user.display_name)
        await interaction.response.send_message(
            "✅ Welcome message saved. Preview:\n\n" + welcome_text(interaction.user)
            + "\n\n*Placeholders: `{user}` `{username}` `{server}` `{member_count}`*", ephemeral=True)


welcome = app_commands.Group(name="welcome", description="Welcome message for new members (admins only)",
                             guild_ids=[GUILD_ID], guild_only=True,
                             default_permissions=discord.Permissions(administrator=True))


@welcome.command(name="message", description="Edit the welcome message")
async def welcome_message(interaction: discord.Interaction):
    if not is_admin(interaction.user):
        return await interaction.response.send_message("Admins only.", ephemeral=True)
    await interaction.response.send_modal(WelcomeModal())


@welcome.command(name="channel", description="Choose the channel where new members are welcomed")
@app_commands.describe(channel="The welcome channel")
async def welcome_channel(interaction: discord.Interaction, channel: discord.TextChannel):
    if not is_admin(interaction.user):
        return await interaction.response.send_message("Admins only.", ephemeral=True)
    set_cfg("welcome_channel_id", channel.id)
    log_event("welcome", f"Welcome channel set to #{channel.name}", interaction.user.id,
              interaction.user.display_name)
    await interaction.response.send_message(f"Welcome messages will be posted in {channel.mention}.", ephemeral=True)


@welcome.command(name="toggle", description="Turn welcome messages on or off")
@app_commands.describe(enabled="On or off")
async def welcome_toggle(interaction: discord.Interaction, enabled: bool):
    if not is_admin(interaction.user):
        return await interaction.response.send_message("Admins only.", ephemeral=True)
    set_cfg("welcome_enabled", enabled)
    log_event("welcome", f"Welcome messages turned {'on' if enabled else 'off'}", interaction.user.id,
              interaction.user.display_name)
    note = "" if chan("welcome_channel_id") else "\n⚠️ No welcome channel yet – use `/welcome channel`."
    await interaction.response.send_message(f"Welcome messages are now **{'on' if enabled else 'off'}**.{note}",
                                            ephemeral=True)


@welcome.command(name="preview", description="Show the current welcome message (only you see it)")
async def welcome_preview(interaction: discord.Interaction):
    if not is_admin(interaction.user):
        return await interaction.response.send_message("Admins only.", ephemeral=True)
    state = "on" if cfg("welcome_enabled") else "off"
    ch = chan("welcome_channel_id")
    await interaction.response.send_message(
        f"**Welcome messages are {state}** · channel: {ch.mention if ch else '(not set)'}\n\n"
        + welcome_text(interaction.user), ephemeral=True)



# ------------------------------------------------------------- panel message
def panel_embed(title: str, text: str) -> discord.Embed:
    e = discord.Embed(title=title, description=text, color=0x5865F2)
    e.set_footer(text=brand())
    return e


async def publish_panel(title: str, text: str, channel_id: int,
                        actor_id: Optional[int] = None, actor_name: str = "Dashboard") -> discord.Message:
    """Post the panel in the bug report channel, or edit it in place if it is already there."""
    channel = bot.get_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        raise ValueError("Pick a normal text channel for the panel.")
    perms = channel.permissions_for(channel.guild.me)
    need = {"view_channel": "View Channel", "send_messages": "Send Messages", "embed_links": "Embed Links",
            "read_message_history": "Read Message History",
            "manage_messages": "Manage Messages"}
    missing = [label for attr, label in need.items() if not getattr(perms, attr)]
    if missing:
        raise ValueError(f"The bot is missing permissions in #{channel.name}: {', '.join(missing)}.")

    embed = panel_embed(title, text)
    old_ch, old_msg = get_raw("panel_channel_id"), get_raw("panel_msg_id")
    msg = None
    if old_ch and old_msg and int(old_ch) == channel.id:
        try:
            msg = await channel.fetch_message(int(old_msg))
            await msg.edit(embed=embed, view=PanelView(store.default_language()))
            try:
                await msg.clear_reactions()
            except discord.HTTPException:
                pass
        except discord.NotFound:
            msg = None
    if msg is None:
        if old_ch and old_msg:                      # remove the panel from its previous place
            old_channel = bot.get_channel(int(old_ch))
            if old_channel:
                try:
                    await old_channel.get_partial_message(int(old_msg)).delete()
                except discord.HTTPException:
                    pass
        msg = await channel.send(embed=embed, view=PanelView(store.default_language()))
    put_raw("panel_buttons", "1")

    set_cfg("panel_title", title)
    set_cfg("panel_text", text)
    set_cfg("report_channel_id", channel.id)
    put_raw("panel_channel_id", str(channel.id))
    put_raw("panel_msg_id", str(msg.id))
    bot.panel_msg_id = msg.id
    log_event("panel", f"Panel message published in #{channel.name}", actor_id, actor_name)
    return msg


# ------------------------------------------------------------- info channel
PLAYER_COMMANDS = [
    ("/mybugs", "See the status of your bug reports and ideas"),
    ("/codes", "Show the active gift codes"),
    ("/link", "Link your in-game account (chief name + UID) – fills in your bug reports and lets the bot redeem gift codes for you"),
    ("/unlink", "Remove that link"),
    ("/invites show", "See how many people you (or someone else) invited"),
    ("/invites top", "See who has invited the most people"),
    ("/language", "Choose the language the bot uses with you"),
    ("/members", "How many members the server has"),
    ("Translate", "Long-press (phone) or right-click any message → Apps → Translate, to read it in your language"),
    ("Report to moderators", "Long-press or right-click a message that breaks the rules → Apps → Report to moderators. Only the moderators see who reported it"),
]


def info_embeds() -> list:
    report = chan("report_channel_id")
    where = report.mention if report else "the bug report channel"
    rules = discord.Embed(title="📜 Server rules", description=cfg("info_rules")[:4000], color=0xE67E22)
    cmds = discord.Embed(title="⌨️ Commands you can use", color=0x5865F2,
                         description="\n".join(f"`{c}` – {d}" if c.startswith("/") else f"**{c}** – {d}" for c, d in PLAYER_COMMANDS))
    how = discord.Embed(title="🐛 How to report a bug or suggest an idea", color=0x2ECC71, description=(
        f"1️⃣ Go to {where}\n"
        "2️⃣ Press **🐛 Report a bug** – or **💡 Suggest an idea**\n"
        "3️⃣ Fill in the short form – where it happened, a short title, what happened, and a screenshot if you have one\n"
        "4️⃣ Press **Submit** – done ✅\n\n"
        "Only you can see the form. If the bug is already known, the bot tells you straight away.\n"
        "📬 Keep your DMs open: the bot tells you when your report is accepted, investigated or fixed."))
    for e in (rules, cmds, how):
        e.set_footer(text=brand())
    return [rules, cmds, how]


async def publish_info(channel_id: int, actor_id=None, actor_name: str = "Dashboard"):
    """Post the info messages (rules, commands, how to report) – or update them in place."""
    channel = bot.get_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        raise ValueError("Pick a normal text channel for the info messages.")
    perms = channel.permissions_for(channel.guild.me)
    missing = [l for a, l in (("view_channel", "View Channel"), ("send_messages", "Send Messages"), ("embed_links", "Embed Links"))
               if not getattr(perms, a)]
    if missing:
        raise ValueError(f"The bot is missing permissions in #{channel.name}: {', '.join(missing)}.")
    embeds = info_embeds()
    try:
        old = json.loads(get_raw("info_msgs") or "{}")
    except ValueError:
        old = {}
    ids = []
    if old.get("channel") == channel.id and len(old.get("ids", [])) == len(embeds):
        try:
            for mid, e in zip(old["ids"], embeds):
                await channel.get_partial_message(mid).edit(embed=e)
            ids = old["ids"]
        except discord.NotFound:
            ids = []
    if not ids:
        if old.get("channel") and old.get("ids"):
            prev = bot.get_channel(old["channel"])
            for mid in old["ids"]:
                try:
                    await prev.get_partial_message(mid).delete()
                except (discord.HTTPException, AttributeError):
                    pass
        for e in embeds:
            ids.append((await channel.send(embed=e)).id)
    put_raw("info_msgs", json.dumps({"channel": channel.id, "ids": ids}))
    set_cfg("info_channel_id", channel.id)
    log_event("panel", f"Info messages published in #{channel.name}", actor_id, actor_name)
    return ids


# ------------------------------------------------------------- bot profile
def profile_info() -> dict:
    guild = bot.get_guild(GUILD_ID)
    return {
        "username": bot.user.name,
        "avatar_url": str(bot.user.display_avatar.replace(size=256).url),
        "banner_url": str(bot.user.banner.replace(size=1024).url) if getattr(bot.user, "banner", None) else None,
        "server_icon": bool(guild and guild.icon), "server_banner": bool(guild and guild.banner),
        "nickname": guild.me.nick if guild and guild.me else None,
        "status": cfg("bot_status"),
        "activity_type": cfg("activity_type"),
        "activity_text": cfg("activity_text"),
    }


async def update_profile(data: dict) -> list:
    """Apply profile changes from the dashboard. Returns a list of warning strings."""
    warnings, changed = [], []
    guild = bot.get_guild(GUILD_ID)

    username = (data.get("username") or "").strip()
    if username and username != bot.user.name:
        if not 2 <= len(username) <= 32:
            raise ValueError("Username must be 2–32 characters.")
        try:
            await bot.user.edit(username=username)
            changed.append("username")
        except discord.HTTPException as exc:
            warnings.append(f"Username not changed: {exc.text or exc} (Discord allows 2 changes per hour).")

    def image(value, label):
        try:
            raw = base64.b64decode(value.split(",", 1)[-1], validate=True)
        except Exception:  # noqa: BLE001
            raise ValueError(f"The {label} image could not be read.")
        if len(raw) > 8 * 1024 * 1024:
            raise ValueError(f"The {label} image is larger than 8 MB.")
        return raw

    if data.get("use_server_art") and guild is not None:
        # the server's own icon and banner (full quality); the bundled banner if the server has none
        assets = Path(__file__).with_name("assets")
        icon = await guild.icon.replace(size=1024, static_format="png").read() if guild.icon else (assets / "icon-fallback.png").read_bytes()
        banner = await guild.banner.replace(size=1024, static_format="png").read() if guild.banner else (assets / "banner.png").read_bytes()
        try:
            await bot.user.edit(avatar=icon, banner=banner)
            changed.append("avatar and banner (from the server)")
        except discord.HTTPException as exc:
            warnings.append(f"Icon/banner not changed: {exc.text or exc} (Discord limits how often this can change – try again in an hour).")

    if data.get("banner"):
        try:
            await bot.user.edit(banner=image(data["banner"], "banner"))
            changed.append("banner")
        except discord.HTTPException as exc:
            warnings.append(f"Banner not changed: {exc.text or exc}")

    avatar = data.get("avatar")
    if avatar:
        try:
            raw = base64.b64decode(avatar.split(",", 1)[-1], validate=True)
        except Exception:  # noqa: BLE001
            raise ValueError("The avatar image could not be read.")
        if len(raw) > 8 * 1024 * 1024:
            raise ValueError("The avatar image is larger than 8 MB.")
        try:
            await bot.user.edit(avatar=raw)
            changed.append("avatar")
        except discord.HTTPException as exc:
            warnings.append(f"Avatar not changed: {exc.text or exc}")

    if "nickname" in data and guild is not None:
        nick = (data.get("nickname") or "").strip() or None
        if nick and len(nick) > 32:
            raise ValueError("Server nickname must be at most 32 characters.")
        if nick != guild.me.nick:
            try:
                await guild.me.edit(nick=nick)
                changed.append("server nickname")
            except discord.HTTPException as exc:
                warnings.append(f"Nickname not changed: {exc.text or exc}")

    keymap = {"status": "bot_status", "activity_type": "activity_type", "activity_text": "activity_text"}
    wanted = {keymap[k]: store.coerce(keymap[k], data[k]) for k in keymap if k in data}  # validate first
    if wanted:
        if any(cfg(k) != v for k, v in wanted.items()):
            changed.append("status/activity")
        for k, v in wanted.items():
            set_cfg(k, v)
        await bot.apply_presence()

    if changed:
        log_event("profile", "Bot profile updated from the dashboard: " + ", ".join(sorted(set(changed))),
                  None, "Dashboard")
    return warnings
