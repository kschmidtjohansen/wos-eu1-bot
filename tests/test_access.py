import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time, types, datetime as dt
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import discord, bot, store, json
class Role:
    _n = 100
    def __init__(s, name, default=False, perms=0):
        Role._n += 1; s.id = Role._n; s.name = name; s._d = default; s.permissions = discord.Permissions(perms); s.members = []; s.mention = f"<@&{s.id}>"
    def is_default(s): return s._d
    async def edit(s, name=None, permissions=None, reason=None):
        if name: s.name = name
        if permissions is not None: s.permissions = permissions
    def __hash__(s): return s.id
    def __eq__(s, o): return getattr(o, "id", None) == s.id
class Member:
    def __init__(s, i, roles, botf=False, joined=None):
        s.id = i; s.roles = list(roles); s.bot = botf; s.display_name = f"m{i}"; s.joined_at = joined or discord.utils.utcnow() - dt.timedelta(days=30)
        s.created_at = discord.utils.utcnow() - dt.timedelta(days=900)
    async def add_roles(s, *rs, reason=None): s.roles += [r for r in rs if r not in s.roles]; [r.members.append(s) for r in rs]
    async def remove_roles(s, *rs, reason=None): s.roles = [r for r in s.roles if r not in rs]
    def __hash__(s): return s.id
    def __eq__(s, o): return getattr(o, "id", None) == s.id
def text_ch(i, name):
    c = MagicMock(spec=discord.TextChannel); c.id = i; c.name = name; c.category = None; c.position = i; c.overwrites = {}; c.mention = f"<#{i}>"
    async def edit(overwrites=None, reason=None): c.overwrites = overwrites
    c.edit = edit
    sent = []
    async def send(embed=None, view=None, **k): m = types.SimpleNamespace(id=9000 + len(sent)); sent.append((embed, view)); return m
    c.send = send; c.sent = sent
    pm = MagicMock(); pm.edit = AsyncMock(); c.get_partial_message = lambda mid: pm
    return c
everyone = Role("@everyone", True, discord.Permissions(view_channel=True, send_messages=True).value)
mod = Role("Mod")
names = ["🌍general", "🇺🇸eng-chat", "🇩🇪de-chat", "🇸🇦arab-chat", "🇨🇳cn-chat", "roles", "welcome", "staff", "🇸🇽ph-chat"]
chans = [text_ch(i + 1, n) for i, n in enumerate(names)]
chans[7].overwrites = {everyone: discord.PermissionOverwrite(view_channel=False), mod: discord.PermissionOverwrite(view_channel=True)}   # staff stays private
chans[0].overwrites = {everyone: discord.PermissionOverwrite(view_channel=True)}   # explicitly public
g = MagicMock(); g.id = bot.GUILD_ID; g.name = "WOS EU1"; g.default_role = everyone; g.roles = [everyone, mod]; g.text_channels = chans; g.channels = chans; g.chunked = True
g.get_channel = lambda i: next((c for c in chans if c.id == i), None)
g.get_role = lambda i: next((r for r in g.roles if r.id == i), None)
async def create_role(name, reason=None, **k): r = Role(name); g.roles.append(r); return r
g.create_role = create_role
me = Member(1, [], True); me.guild_permissions = discord.Permissions(manage_roles=True, manage_channels=True); g.me = me
old1, old2 = Member(2, [everyone]), Member(3, [everyone])
g.members = [me, old1, old2]; g.member_count = 3
bot.bot.get_guild = lambda i: g
bot.bot.get_channel = lambda i: g.get_channel(i)
bot.MOD_ROLE_ID = mod.id
async def main():
    st = bot.access_status()
    det = {d["name"]: d for d in st["detected"]}
    assert det["🇩🇪de-chat"]["checked"] and det["🇩🇪de-chat"]["label"] == "Deutsch" and det["🇩🇪de-chat"]["emoji"] == "🇩🇪"
    assert not det["🌍general"]["checked"] and not det["roles"]["checked"]
    assert det["🇸🇽ph-chat"]["emoji"] == "🇵🇭" and det["🇸🇽ph-chat"]["role"] == "Filipino"   # look-alike flag replaced
    rows = [{"channel_id": d["channel_id"], "label": d["label"], "role": d["role"], "emoji": d["emoji"]} for d in st["detected"] if d["checked"]]
    assert len(rows) == 5
    await bot.setup_languages(rows, 6)
    a = bot.access_cfg(); assert len(a["langs"]) == 5 and a["all_role"]
    de = chans[2]; deo = de.overwrites
    assert deo[everyone].view_channel is False and any(r.name == "🇩🇪 German" and o.view_channel for r, o in deo.items() if isinstance(r, Role))
    assert deo[me].view_channel and deo[mod].view_channel
    menu = store.get_role_menu(a["lang_menu"]); import json; labels = [r["label"] for r in json.loads(menu["roles"])]
    assert labels == ["English", "Deutsch", "العربية", "中文", "Filipino", "All languages"], labels
    # an older setup saved with the wrong flag is corrected after the update
    a = bot.access_cfg(); ph = next(x for x in a["langs"] if x["role"] == "Filipino"); ph["emoji"] = "🇸🇽"; bot.save_access(a)
    await bot.fix_language_flags()
    assert next(x for x in bot.access_cfg()["langs"] if x["role"] == "Filipino")["emoji"] == "🇵🇭"
    assert any(r.name == "🇵🇭 Filipino" for r in g.roles)
    assert next(i for i in json.loads(store.get_role_menu(a["lang_menu"])["roles"]) if i["label"] == "Filipino")["emoji"] == "🇵🇭"
    # run again: no duplicate roles, untick cn-chat -> visible to everyone again
    n_roles = len(g.roles)
    await bot.setup_languages(rows[:3], 6); assert len(g.roles) == n_roles and chans[4].overwrites[everyone].view_channel is None
    # ---- device gate
    await bot.setup_access_roles(); a = bot.access_cfg(); assert a["member_role"] and a["ios_role"] and a["android_role"]
    try: await bot.lock_server(); raise SystemExit("lock before steps")
    except ValueError: pass
    await bot.post_gate(7); a = bot.access_cfg(); assert a["gate_msg"] and chans[6].sent
    bot.start_backfill(); await bot._backfill_task[0]
    member = g.get_role(int(a["member_role"]))
    assert member in old1.roles and member in old2.roles and member in me.roles and bot.access_cfg()["backfill"]["state"] == "done"
    await bot.lock_server(); a = bot.access_cfg()
    assert a["locked"] and not everyone.permissions.view_channel and member.permissions.view_channel
    assert chans[0].overwrites[everyone].view_channel is None and chans[0].overwrites[member].view_channel   # general: members only
    assert chans[6].overwrites[everyone].view_channel and chans[6].overwrites[everyone].send_messages is False   # gate open
    assert chans[7].overwrites[everyone].view_channel is False                                             # staff untouched
    # a new member answers
    newbie = Member(50, [everyone]); g.members.append(newbie)
    i = MagicMock(); i.user = newbie; i.guild = g; i.data = {"custom_id": "gate:android"}; i.response.send_message = AsyncMock()
    await bot.handle_gate(i)
    android = g.get_role(int(a["android_role"])); assert android in newbie.roles and member in newbie.roles
    assert "Welcome in" in i.response.send_message.call_args.args[0] and "<#6>" in i.response.send_message.call_args.args[0]
    i.data = {"custom_id": "gate:ios"}; await bot.handle_gate(i)
    assert android not in newbie.roles and g.get_role(int(a["ios_role"])) in newbie.roles and "Changed" in i.response.send_message.call_args.args[0]
    # undo puts everything back
    await bot.unlock_server()
    assert everyone.permissions.view_channel and chans[0].overwrites[everyone].view_channel and member not in chans[0].overwrites
    assert not bot.access_cfg()["locked"]
    print("access ok")
asyncio.run(main())
