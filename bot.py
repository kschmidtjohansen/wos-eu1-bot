"""WOS EU1 – reaction-based bug & suggestion bot with a web dashboard API.

Players:   react 🐛 (Report a bug) or 💡 (Create a suggestion) on the panel message.
           🐛  -> a private ticket thread opens with the bug questions. The player
                  answers in one message, gets a preview and presses
                  Submit (send to mods + close ticket) / Edit (restart, old text
                  shown for copy/paste) / Delete (discard + close ticket).
           💡  -> a private ticket thread opens; the player writes the suggestion freehand,
                  gets the same preview (Submit / Edit / Delete) and it goes to the MOD channel.
Players:   /mybugs shows the status of their own reports.
Everyone:  /members, /mybugs, /codes, /link, /unlink
Admins:    /digest (weekly summary now)
Mods:      /duplicate, /reply, /block, /unblock, /blocklist; react on a bug report:  ✅ Pass  |  🔍 Investigate  |  ❌ Duplicate/Reject
           react on a suggestion (mod channel):  ✅ Accept (also posted in the suggestions channel)  |  ❌ Reject
Admins:    react on a bug in the admin channel:  🔍 Being investigated | ✅ Fixed | ❌ Rejected
           /patchnotes publish posts everything fixed since the last time.
Reminders: a digest is posted when bugs wait too long for mods / admins.
Welcome:   new members are greeted (and tagged) in the welcome channel; edit the text with
           /welcome message or on the dashboard.
           manage everything from the dashboard page (see api.py / dashboard-v2.html),
           or run /setup_panel in Discord.

Channels, toggles and limits are stored in the database and edited from the dashboard.
"""
import asyncio
from datetime import datetime, timedelta
import json
import re
import types
import base64
import math
import os
import gzip
import hashlib
import io
import time
import traceback
from pathlib import Path
from typing import Optional, Tuple
import aiohttp

import discord
from discord import app_commands
from discord.ext import tasks

import store
from store import (cfg, db, get_bug, get_bug_by_admin_msg, get_bug_by_msg, get_raw, get_suggestion,
                   get_suggestion_by_msg, get_ticket, log_event, put_raw, render_welcome, set_bug,
                   set_cfg, set_suggestion, set_ticket)
from store import record_action
import texts
import drive
import translate


def BACKUP_PATH(name):  # noqa: N802
    return store.BACKUP_DIR / name

BOT_NAME = "WOS EU1"  # fallback; the live bot username is used when available
TOKEN = os.environ["DISCORD_TOKEN"]
GUILD_ID = int(os.environ["GUILD_ID"])
MOD_ROLE_ID = int(os.environ["MOD_ROLE_ID"])
ADMIN_ROLE_ID = int(os.environ["ADMIN_ROLE_ID"])

DASHBOARD_API_KEY = os.environ.get("DASHBOARD_API_KEY", "").strip()
DASHBOARD_HOST = os.environ.get("DASHBOARD_HOST", "127.0.0.1").strip()
DASHBOARD_PORT = int(os.environ.get("DASHBOARD_PORT", "8080"))
DASHBOARD_ORIGINS = [o.strip().rstrip("/") for o in os.environ.get("DASHBOARD_ORIGINS", "").split(",") if o.strip()]

BUG_EMOJI = "🐛"
SUGGEST_EMOJI = "💡"
PASS_EMOJI = "✅"
INVESTIGATE_EMOJI = "🔍"
REJECT_EMOJI = "❌"
# admin channel (same symbols, different channel): 🔍 being investigated · ✅ fixed · ❌ rejected
ADMIN_INVESTIGATING_EMOJI, ADMIN_FIXED_EMOJI, ADMIN_REJECT_EMOJI = "🔍", "✅", "❌"
# suggestions channel: ✅ accept · ❌ reject (moderators and admins only)
SUGGEST_ACCEPT_EMOJI, SUGGEST_REJECT_EMOJI = "✅", "❌"



class NotConfigured(Exception):
    """A channel needed for this action has not been selected on the dashboard."""


# ------------------------------------------------------------------ the rest of the bot: one file per topic
# bot_parts/ holds the bot's features (tickets, gift codes, moderation, …). They run here, in file-name order, inside
# this file's namespace – exactly as if they were still written in this file. So every function sees every other one
# by name, and replacing a name here (bot.chan = …, as the tests do) replaces it for all of them.
# Error messages and tracebacks point at the real file and line in bot_parts/.
for _part in sorted(Path(__file__).with_name("bot_parts").glob("[0-9][0-9]_*.py")):
    exec(compile(_part.read_text(encoding="utf-8"), str(_part), "exec"), globals())   # noqa: S102 – our own files
del _part


if __name__ == "__main__":
    bot.run(TOKEN)
