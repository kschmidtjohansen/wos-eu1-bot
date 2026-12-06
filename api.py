"""Small JSON API (aiohttp) that lets the dashboard page manage the bot.

Runs inside the bot process. Every /api route needs `Authorization: Bearer <DASHBOARD_API_KEY>`.
All Discord IDs are sent as strings (they are too large for JavaScript numbers).
"""
import csv
import hmac
import os
import io
import collections
import json
import re
import time
import asyncio
import shutil
import platform
from pathlib import Path
from collections import defaultdict

STARTED = time.time()
SESSION_COOKIE = "wos_session"
DISCORD_API = "https://discord.com/api/v10"   # when the bot process started (for the uptime on the Server status page)

import discord
from aiohttp import web

import store
import texts as _texts

PERM_LABELS = {
    "view_channel": "View Channel",
    "send_messages": "Send Messages",
    "embed_links": "Embed Links",
    "attach_files": "Attach Files",
    "add_reactions": "Add Reactions",
    "read_message_history": "Read Message History",
    "manage_messages": "Manage Messages",
    "create_private_threads": "Create Private Threads",
    "send_messages_in_threads": "Send Messages in Threads",
    "manage_threads": "Manage Threads",
    "manage_webhooks": "Manage Webhooks",
}
_BASE = ["view_channel", "send_messages", "embed_links"]
CHANNEL_NEEDS = {
    "report_channel_id": ("Bug report channel", _BASE + [
        "add_reactions", "read_message_history", "manage_messages",
        "create_private_threads", "send_messages_in_threads", "manage_threads"]),
    "mod_channel_id": ("Mod channel", _BASE + [
        "attach_files", "add_reactions", "read_message_history", "manage_messages",
        "create_private_threads", "send_messages_in_threads", "manage_threads"]),
    "suggestions_channel_id": ("Suggestions channel", list(_BASE)),
    "admin_channel_id": ("Admin channel", _BASE + ["attach_files", "add_reactions", "read_message_history",
                                                   "manage_messages"]),
    "welcome_channel_id": ("Welcome channel", list(_BASE)),
    "patchnotes_channel_id": ("Patch notes channel", list(_BASE)),
    "backup_channel_id": ("Backup channel", _BASE + ["attach_files"]),
    "digest_channel_id": ("Weekly digest channel", _BASE),
    "devlist_channel_id": ("Developers' list channel", _BASE + ["attach_files"]),
    "alerts_channel_id": ("Staff alerts channel", _BASE + ["manage_messages", "manage_webhooks"]),   # webhook: down alerts
    "announce_channel_id": ("Announcements channel", list(_BASE)),
    "giftcodes_channel_id": ("Gift codes channel", _BASE + ["read_message_history"]),
    "board_channel_id": ("Known issues board channel", _BASE + ["read_message_history"]),
    "log_channel_id": ("Bot log channel", list(_BASE)),
    "invites_channel_id": ("Invite log channel", list(_BASE)),
    "honeypot_channel_id": ("Honeypot channel", _BASE + ["manage_messages", "read_message_history"]),
}
OPTIONAL_CHANNELS = ("welcome_channel_id", "patchnotes_channel_id", "backup_channel_id", "digest_channel_id", "devlist_channel_id", "alerts_channel_id", "announce_channel_id",
                     "giftcodes_channel_id", "board_channel_id", "log_channel_id", "invites_channel_id", "honeypot_channel_id")
# accepted suggestions are only posted here; moderators decide in the mod channel


MEDIA_VIDEO = (".mp4", ".mov", ".webm")
MEDIA_ALLOWED = (".png", ".jpg", ".jpeg", ".gif", ".webp") + MEDIA_VIDEO
MEDIA_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
               ".webp": "image/webp", ".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}
MAX_FILES, MAX_FILE, MAX_TOTAL = 4, 8 * 2**20, 24 * 2**20


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


API_PARTS = Path(__file__).with_name("api_parts")
_API_CODE: dict = {}


def build_app(client: discord.Client, guild_id: int, api_key: str, origins: list,
              hooks: dict, roles: dict) -> web.Application:
    """The dashboard and website API. Its code lives in api_parts/, one file per topic. The files run here, in
    file-name order, inside one namespace made for this app – just as when they were all written inside this
    function: each app gets its own helpers, counters and routes, and client/hooks/roles are plain names there.
    Names from the top of this file are read when the app is built."""
    ns = dict(globals())
    ns.update(client=client, guild_id=guild_id, api_key=api_key, origins=origins, hooks=hooks, roles=roles)
    for part in sorted(API_PARTS.glob("[0-9][0-9]_*.py")):
        code = _API_CODE.get(part)
        if code is None:
            code = _API_CODE[part] = compile(part.read_text(encoding="utf-8"), str(part), "exec")
        exec(code, ns)   # noqa: S102 – our own files
    return ns["app"]


async def start_api(client, guild_id, api_key, origins, host, port, hooks, roles):
    app = build_app(client, guild_id, api_key, origins, hooks, roles)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, host, port).start()
    return runner
