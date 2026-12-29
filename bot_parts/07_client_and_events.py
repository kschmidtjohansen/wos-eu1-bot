# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ---------------------------------------------------------------------- bot
class WosBot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True  # needed to read ticket answers (enable in the dev portal!)
        intents.members = True          # needed to see new members join (enable in the dev portal!)
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self.panel_msg_id: Optional[int] = None
        self.started_at = time.time()
        self._announced = False
        self.api_runner = None

    async def apply_presence(self):
        text = cfg("activity_text")
        activity = discord.Activity(type=getattr(discord.ActivityType, cfg("activity_type")),
                                    name=text) if text else None
        await self.change_presence(status=discord.Status(cfg("bot_status")), activity=activity)

    async def setup_hook(self):
        value = get_raw("panel_msg_id")
        self.panel_msg_id = int(value) if value else None
        self.add_view(PreviewView())   # keep Submit/Edit/Delete working after a restart
        self.add_view(DetailsView())   # ...and the area menu / Add details button
        self.add_view(LangView())      # ...and the language menu in suggestion tickets
        self.add_view(PanelView())     # ...and the Report a bug / Suggest an idea buttons
        self.add_view(GiftCopyView())  # ...and the Copy button under gift codes
        self.add_view(GiftListView())  # ...and the Link button under the gift-codes list
        self.add_view(PatchReadyView())  # ...and the Post patch notes button in the admin channel
        self.add_view(BoardView())     # ...and the Known issues menu
        self.add_view(DupView("all"))  # ...and the duplicate + Translate buttons on bug posts
        await self.tree.sync(guild=discord.Object(id=GUILD_ID))
        if not reminder_loop.is_running():
            reminder_loop.start()
        if not backup_loop.is_running():
            backup_loop.start()
        if not schedule_loop.is_running():
            schedule_loop.start()
        if not gift_loop.is_running():
            gift_loop.start()
        if not log_loop.is_running():
            log_loop.start()
        if not alive_loop.is_running():
            alive_loop.start()

        if DASHBOARD_API_KEY:
            if len(DASHBOARD_API_KEY) < 20:
                print("Dashboard API NOT started: DASHBOARD_API_KEY must be at least 20 characters.")
            else:
                from api import start_api
                hooks = {"publish_panel": publish_panel, "profile_info": profile_info,
                         "update_profile": update_profile, "apply_presence": self.apply_presence,
                         "set_bug_status": apply_bug_status, "send_reply": send_bug_reply,
                         "publish_patchnotes": publish_patchnotes, "set_dev_note": set_dev_note, "repost_patchnotes": repost_patchnotes,
                         "default_patch_title": default_patch_title, "submit_web_report": submit_web_report,
                         "set_severity": set_severity, "post_dev_list": post_dev_list, "dev_update": dev_update, "ticket_from_dashboard": ticket_from_dashboard, "ticket_messages": ticket_messages,
                         "ticket_send": ticket_send, "ticket_close": ticket_close,
                         "web_ticket_reply": web_ticket_reply, "web_follow_url": web_follow_url, "submit_web_idea": submit_web_idea, "honeypot_notice_refresh": honeypot_notice_refresh, "job_health": job_health, "lockdown": lockdown, "lockdown_dict": lockdown_dict, "idea_chat_view": idea_chat_view, "idea_can_write": idea_can_write, "idea_reply": idea_reply, "idea_staff_send": idea_staff_send, "idea_follow_url": idea_follow_url, "web_ticket_view": web_ticket_view, "web_can_write": web_can_write, "active_spikes": active_spikes, "spike_dismiss": spike_dismiss,
                         "make_known": make_known, "act_on_report": act_on_report, "appeal_case": appeal_case, "submit_appeal": submit_appeal,
                         "decide_appeal": decide_appeal, "start_raid": start_raid, "lift_raid": lift_raid, "ban_user": ban_user, "kick_member": kick_member, "timeout_member": timeout_member, "check_game": check_game, "post_announcement": post_announcement, "partner_claim": partner_claim, "partner_info": partner_info, "partner_set": partner_set,
                         "partner_remove": partner_remove, "partner_test": partner_test, "send_partner_setup": send_partner_setup, "dup_dismissed": dup_dismissed, "reopen_bug": reopen_bug,
                         "run_backup": run_backup, "post_digest": post_digest,
                         "delete_bugs": delete_bugs, "delete_suggestions": delete_suggestions,
                         "decide_suggestion": decide_suggestion, "version_info": version_info,
                         "add_gift_code": add_gift_code, "publish_scheduled_now": publish_scheduled_now, "end_gift_code": end_gift_code, "remove_gift_code": remove_gift_code,
                         "drive_backup": drive_backup, "sync_dev_sheet": sync_dev_sheet, "fill_translations": fill_translations,
                         "access_status": access_status, "setup_languages": setup_languages, "setup_access_roles": setup_access_roles,
                         "post_gate": post_gate, "start_backfill": start_backfill, "lock_server": lock_server, "unlock_server": unlock_server,
                         "publish_info": publish_info, "publish_role_menu": publish_role_menu, "remove_role_menu": remove_role_menu,
                         "warn_member": warn_member, "staff_push_info": staff_push_info, "staff_push_test": staff_push_test, "start_giveaway": start_giveaway, "end_giveaway": end_giveaway, "send_timer": send_timer, "push_key": lambda: vapid_keys()[1] if push_ready() else None, "push_send": push_send, "post_weekly": post_weekly, "invite_perm": lambda: bool(_invite_uses) or bool(bot.get_guild(GUILD_ID) and bot.get_guild(GUILD_ID).me.guild_permissions.manage_guild), "sticker_status": sticker_status, "install_stickers": install_stickers, "emoji_status": emoji_status, "install_emojis": install_emojis, "role_icon_status": role_icon_status, "set_role_icon": set_role_icon, "suggestion_changes": post_suggestion_changes, "refresh_gift_list": safe_refresh_gift_list, "add_gift_codes": add_gift_codes,
                         "refresh_board": safe_refresh_board, "redeem_one": redeem_one, "start_redeem": start_redeem,
                         "redeem_ready": redeem_ready}
                roles = {"Moderator role": MOD_ROLE_ID, "Admin role": ADMIN_ROLE_ID}
                self.api_runner = await start_api(self, GUILD_ID, DASHBOARD_API_KEY, DASHBOARD_ORIGINS,
                                                  DASHBOARD_HOST, DASHBOARD_PORT, hooks, roles)
                print(f"Dashboard API listening on http://{DASHBOARD_HOST}:{DASHBOARD_PORT}")
        else:
            print("Dashboard API is off (set DASHBOARD_API_KEY in .env to turn it on).")

    async def on_ready(self):
        print(f"{brand()}: logged in as {self.user} – ready.")
        await self.apply_presence()
        if not self._announced:
            self._announced = True
            ver = Path(__file__).with_name("VERSION")
            log_event("system", "Bot started" + (f" – version {ver.read_text().strip()}" if ver.exists() else ""), None, brand())
            store.add_server_languages()
            try:
                import_seed_codes()
            except Exception as exc:  # noqa: BLE001
                print(f"[codes] {exc!r}")
            await safe_refresh_gift_list()
            await safe_refresh_board()
            start_redeem()
            spawn(add_translate_buttons(), "translate buttons")
            spawn(fix_language_flags(), "language flags")
            spawn(honeypot_notice_refresh(), "honeypot warning")
            if (access_cfg().get("backfill") or {}).get("state") == "running":
                _backfill_task[0] = spawn(run_backfill(), "member backfill")
            if not await cache_invites():
                log_event("system", "Invite tracker: give the bot the “Manage Server” permission so it can see who invited whom.", None, brand())
            try:
                await refresh_panel_buttons()
            except Exception as exc:  # noqa: BLE001
                print(f"[panel] {exc!r}")
            try:
                await announce_update()
            except Exception as exc:  # noqa: BLE001 – never stop the bot over a notice
                print(f"[update notice] {exc!r}")

    async def on_interaction(self, interaction: discord.Interaction):
        cid = (interaction.data or {}).get("custom_id", "") if interaction.type == discord.InteractionType.component else ""
        if cid == "bug:known":
            try:
                await handle_known_button(interaction)
            except Exception as exc:  # noqa: BLE001
                print(f"[known button] {exc!r}")
        if cid == "bug:note":
            try:
                await handle_note_button(interaction)
            except Exception as exc:  # noqa: BLE001
                print(f"[note button] {exc!r}")
        if cid == "tr:item":
            try:
                await handle_translate_button(interaction)
            except Exception as exc:  # noqa: BLE001
                print(f"[translate button] {exc!r}")
        if cid.startswith("gate:"):
            try:
                await handle_gate(interaction)
            except Exception as exc:  # noqa: BLE001
                print(f"[device question] {exc!r}")
        for prefix, fn, label in (("pt:", handle_partner_setup, "promoter setup"), ("spike:", handle_spike_button, "spike alert"), ("mr:", handle_msg_report_button, "message report"),
                                  ("ap:", handle_appeal_button, "appeal"), ("ptbug:", handle_partner_bug, "promoter bug report"), ("ptidea:", handle_partner_bug, "promoter idea"), ("dq:", handle_dev_question_button, "developer question"), ("raid:", handle_raid_button, "raid mode")):
            if cid.startswith(prefix):
                try:
                    await fn(interaction)
                except Exception as exc:  # noqa: BLE001
                    print(f"[{label}] {exc!r}")
        if cid.startswith("rm:"):
            try:
                await handle_role_menu(interaction)
            except Exception as exc:  # noqa: BLE001
                print(f"[role menu] {exc!r}")
        # talk to each player in their Discord language (unless they picked another one)
        if interaction.user and interaction.guild_id == GUILD_ID and not getattr(interaction.user, "bot", False):
            try:
                store.remember_locale(interaction.user.id, interaction.locale)
            except Exception:  # noqa: BLE001
                pass

    async def on_member_join(self, member: discord.Member):
        if member.guild.id != GUILD_ID or member.bot:
            return
        store.record_members(member.guild.member_count, joined=1)
        held = False
        try:
            held = await raid_join(member)
        except Exception as exc:  # noqa: BLE001
            print(f"[raid mode] {exc!r}")
        try:
            await track_join(member)
        except Exception as exc:  # noqa: BLE001 – never block the welcome over invites
            print(f"[invites] {exc!r}")
        if held:
            return                                           # raid mode: no welcome until staff lift it
        try:
            if await send_welcome(member):
                log_event("welcome", f"Welcomed {member.display_name}", member.id, member.display_name)
        except discord.HTTPException as exc:
            log_event("system", f"Could not send the welcome message: {exc}", member.id, member.display_name)

    async def on_raw_message_delete(self, payload: discord.RawMessageDeleteEvent):
        if payload.guild_id == GUILD_ID:
            store.log_message_deleted([payload.message_id])

    async def on_raw_bulk_message_delete(self, payload: discord.RawBulkMessageDeleteEvent):
        if payload.guild_id == GUILD_ID:
            store.log_message_deleted(list(payload.message_ids), "staff (bulk delete)")

    async def on_raw_message_edit(self, payload: discord.RawMessageUpdateEvent):
        try:
            if payload.guild_id == GUILD_ID and "content" in (payload.data or {}):
                store.log_message_edit(payload.message_id, payload.data.get("content") or "")
        except Exception as exc:  # noqa: BLE001
            print(f"[message log] {exc!r}")
        if _import_watch:
            try:
                await on_leaderboard_edit(payload)
            except Exception as exc:  # noqa: BLE001
                print(f"[invite import] {exc!r}")

    async def on_member_remove(self, member: discord.Member):
        if member.guild.id != GUILD_ID or member.bot:
            return
        store.record_members(member.guild.member_count, left=1)
        try:
            await track_leave(member)
        except Exception as exc:  # noqa: BLE001
            print(f"[invites] {exc!r}")

    async def on_invite_create(self, invite: discord.Invite):
        if invite.guild and invite.guild.id == GUILD_ID:
            _invite_uses[invite.code] = (invite.uses or 0, invite.inviter.id if invite.inviter else None, invite.max_uses or 0)
            _snapshot_invites()

    async def on_invite_delete(self, invite: discord.Invite):
        if invite.guild and invite.guild.id == GUILD_ID and invite.code in _invite_uses:
            v = _invite_uses.pop(invite.code)               # keep it for 2 minutes: a used-up one-time link is deleted before the join arrives
            _invite_gone[invite.code] = (*v, time.time())
            _snapshot_invites()

    async def on_message(self, message: discord.Message):
        if message.author.bot or (message.guild is not None and message.guild.id != GUILD_ID):
            return                                           # promoter servers: we only post there
        try:
            remember_message(message)
        except Exception as exc:  # noqa: BLE001
            print(f"[message log] {exc!r}")
        try:
            if await honeypot_message(message) or await guard_message(message) or await automod_message(message):
                return
        except Exception as exc:  # noqa: BLE001 – the guard must never break normal chat
            print(f"[guard] {exc!r}")
        try:
            if await typed_reason(message):
                return
        except Exception as exc:  # noqa: BLE001
            print(f"[reason reply] {exc!r}")
        if message.guild and cfg("translate_feed_on") and message.channel.id in translate.feed()["sources"]:
            try:
                await feed_translation(message)
            except Exception as exc:  # noqa: BLE001 – translation must never break the rest
                print(f"[translate feed] {exc!r}")
        if not isinstance(message.channel, discord.Thread):
            return
        await handle_ticket_message(message)

    async def on_error(self, event_method: str, *args, **kwargs):
        """An event handler crashed (a message, a reaction, a join …): record it and keep going."""
        import sys
        exc = sys.exc_info()[1]
        if exc is not None:
            job_failed(f"event: {event_method}", exc)

    async def on_guild_join(self, guild: discord.Guild):
        if guild.id != GUILD_ID:
            spawn(partner_joined(guild), "promoter server")

    async def on_guild_remove(self, guild: discord.Guild):
        p = store.get_partner(guild.id)
        if p is not None and not p["left_ts"]:
            store.save_partner(guild.id, left_ts=int(time.time()))
            log_event("system", f"The bot was removed from promoter server {p['name']}", None, brand())

    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        if payload.guild_id != GUILD_ID or payload.user_id == self.user.id:
            return
        emoji = str(payload.emoji)
        if payload.message_id == self.panel_msg_id and emoji in (BUG_EMOJI, SUGGEST_EMOJI):
            await handle_panel(payload, emoji)
        elif payload.channel_id == cfg("mod_channel_id") and emoji in (
                SUGGEST_ACCEPT_EMOJI, SUGGEST_REJECT_EMOJI) and get_suggestion_by_msg(payload.message_id):
            await handle_suggestion(payload, emoji)
        elif payload.channel_id == cfg("mod_channel_id") and emoji in (
                PASS_EMOJI, INVESTIGATE_EMOJI, REJECT_EMOJI):
            await handle_mod(payload, emoji)
        elif payload.channel_id == cfg("admin_channel_id") and emoji in (
                ADMIN_INVESTIGATING_EMOJI, ADMIN_FIXED_EMOJI, ADMIN_REJECT_EMOJI):
            await handle_admin(payload, emoji)


bot = WosBot()
bot.tree.add_command(welcome)


class PanelModal(discord.ui.Modal, title="Set the reaction message"):
    panel_title = discord.ui.TextInput(label="Title", max_length=100)
    panel_text = discord.ui.TextInput(label="Message players will see",
                                      style=discord.TextStyle.paragraph, max_length=2000)

    def __init__(self):
        super().__init__()
        self.panel_title.default = cfg("panel_title")
        self.panel_text.default = cfg("panel_text")

    async def on_submit(self, interaction: discord.Interaction):
        channel = interaction.channel
        if not isinstance(channel, discord.TextChannel):
            return await interaction.response.send_message(
                "Run /setup_panel in a normal text channel.", ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        try:
            await publish_panel(str(self.panel_title).strip(), str(self.panel_text).strip(), channel.id,
                                interaction.user.id, interaction.user.display_name)
        except ValueError as exc:
            return await interaction.followup.send(f"⚠️ {exc}", ephemeral=True)
        await interaction.followup.send(
            f"Panel posted in {channel.mention} and set as the bug report channel.", ephemeral=True)


@bot.tree.command(name="setup_panel",
                  description="Set the message players react to for bugs/suggestions (admins only)",
                  guild=discord.Object(id=GUILD_ID))
@app_commands.default_permissions(administrator=True)
@app_commands.guild_only()
async def setup_panel(interaction: discord.Interaction):
    if not is_admin(interaction.user):
        return await interaction.response.send_message("Admins only.", ephemeral=True)
    await interaction.response.send_modal(PanelModal())
