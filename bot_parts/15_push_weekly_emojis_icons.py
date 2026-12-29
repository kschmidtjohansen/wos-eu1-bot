# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ------------------------------------------------------------ phone notifications (web push)
# Players who press "Notify me" on the website (or in the installed app) get a notification on their phone for
# new gift codes and the weekly post. The keys are made once and kept in the database.
try:
    from pywebpush import webpush, WebPushException
except ImportError:  # the update installs it; until then notifications are simply off
    webpush = None


def vapid_keys():
    """(private PEM, public key for browsers) – created the first time they are needed."""
    if get_raw("push_vapid_private") and get_raw("push_vapid_public"):
        return get_raw("push_vapid_private"), get_raw("push_vapid_public")
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    raw = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    pub = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    put_raw("push_vapid_private", pem)
    put_raw("push_vapid_public", pub)
    return pem, pub


def push_ready() -> bool:
    return webpush is not None and bool(cfg("push_enabled"))


async def push_send(topic: str, title: str, body: str, url: str = "index.html") -> dict:
    """Send one notification to every device signed up for the topic. Dead devices are forgotten."""
    counts = {"sent": 0, "gone": 0, "failed": 0}
    if not push_ready():
        return counts
    rows = store.push_targets(topic)
    if not rows:
        return counts
    data = json.dumps({"title": title[:80], "body": body[:200], "url": url, "tag": topic})
    counts = await push_deliver(rows, data, store.push_unsubscribe)
    log_event("system", f"Phone notification “{title[:60]}” sent to {counts['sent']} device(s)"
              + (f", {counts['gone']} removed" if counts["gone"] else "") + (f", {counts['failed']} failed" if counts["failed"] else ""), None, brand())
    return counts


async def push_deliver(rows, data: str, forget) -> dict:
    """Send one prepared notification to these devices, 8 at a time, in helper threads. forget(endpoint) for dead ones."""
    counts = {"sent": 0, "gone": 0, "failed": 0}
    pem, _ = vapid_keys()
    from py_vapid import Vapid01
    vapid = Vapid01.from_pem(pem.encode())
    loop = asyncio.get_running_loop()
    sem = asyncio.Semaphore(8)

    def one(r):
        try:
            webpush({"endpoint": r["endpoint"], "keys": {"p256dh": r["p256dh"], "auth": r["auth"]}}, data,
                    vapid_private_key=vapid, vapid_claims={"sub": "mailto:noreply@wos-eu1.invalid"}, ttl=86400, timeout=10)
            return "sent"
        except WebPushException as exc:
            code = getattr(getattr(exc, "response", None), "status_code", 0)
            return "gone" if code in (404, 410) else "failed"
        except Exception:  # noqa: BLE001
            return "failed"

    async def run(r):
        async with sem:
            res = await loop.run_in_executor(None, one, r)
        counts[res] += 1
        if res == "gone":
            forget(r["endpoint"])

    await asyncio.gather(*(run(r) for r in rows))
    return counts


def push_soon(topic: str, title: str, body: str, url: str = "index.html"):
    """Fire and forget (never slows down what triggered it)."""
    if not push_ready():
        return
    async def go():
        try:
            await push_send(topic, title, body, url)
        except Exception as exc:  # noqa: BLE001
            print(f"[push] {exc!r}")
    spawn(go(), "phone notification")


# ------------------------------------------------------------ staff notifications (the staff app on phones and computers)
# Each staff member turns them on per device in the staff app (profile menu → Notifications) and picks what they want:
# new bugs, bugs close to the first-answer deadline, bugs passed to the admins, reported messages and appeals.
def staff_push_ready() -> bool:
    return webpush is not None          # separate from the players' switch: staff notifications always work once installed


def staff_push_allowed(row, topic: str) -> bool:
    """Is this device's owner still staff (and an admin, for the admins' queue)? Checked at every send."""
    uid = row["uid"]
    if uid.startswith("dev:"):
        return store.get_dev_account(int(uid[4:])) is not None if uid[4:].isdigit() else False
    g = bot.get_guild(GUILD_ID)
    m = g.get_member(int(uid)) if g and uid.isdigit() else None
    if m is None:
        return False
    return is_admin(m) if "mod" not in store.STAFF_PUSH_TOPICS.get(topic, ("mod",)) else (is_mod(m) or is_admin(m))


async def staff_push_send(topic: str, title: str, body: str, url: str, tag: str) -> dict:
    if not staff_push_ready():
        return {"sent": 0, "gone": 0, "failed": 0}
    rows = []
    for r in store.staff_push_targets(topic):
        if staff_push_allowed(r, topic):
            rows.append(r)
        else:
            store.staff_push_drop(r["endpoint"])          # no longer staff: stop sending to that device
    if not rows:
        return {"sent": 0, "gone": 0, "failed": 0}
    data = json.dumps({"title": title[:80], "body": body[:180], "url": url, "tag": tag, "staff": True})
    return await push_deliver(rows, data, lambda ep: store.staff_push_drop(ep))


def staff_push_soon(topic: str, title: str, body: str, url: str, tag: str):
    """Fire and forget – never slows down what triggered it."""
    if not staff_push_ready():
        return
    async def go():
        try:
            await staff_push_send(topic, title, body, url, tag)
        except Exception as exc:  # noqa: BLE001
            print(f"[staff push] {exc!r}")
    spawn(go(), "staff notification")


def staff_push_bug(topic: str, r):
    """A notification about one bug; tapping it opens the bug in the staff app."""
    head = {"new_bug": "New bug", "due_soon": "Answer soon: bug", "admin_queue": "For the admins: bug"}[topic]
    text = (r["summary"] or (r["text"] or "")[:120] or "").strip()
    staff_push_soon(topic, f"{head} #{r['id']}", text or "(no text)", f"./#bug-{r['id']}", f"bug-{r['id']}")


async def staff_push_test(endpoint: str) -> dict:
    r = store.staff_push_get(endpoint)
    if r is None or not staff_push_ready():
        raise ValueError("Notifications aren't on for this device.")
    data = json.dumps({"title": "Notifications work", "body": "This is how new bugs will show up on this device.", "url": "./#inbox", "tag": "test", "staff": True})
    return await push_deliver([r], data, lambda ep: store.staff_push_drop(ep))


def staff_push_info() -> dict:
    return {"ready": staff_push_ready(), "key": vapid_keys()[1] if staff_push_ready() else None}


async def staff_push_due_check():
    """Once per bug: a new bug that nobody answered is close to its deadline."""
    if not staff_push_ready():
        return
    rows = store.due_soon_bugs(int(cfg("reminder_mod_hours") or 24))
    for r in rows[:10]:
        staff_push_bug("due_soon", r)
    if rows:
        store.mark_due_warned([r["id"] for r in rows[:10]])


# ------------------------------------------------------------ weekly public post ("This week in WOS EU1")
def weekly_embed(d: dict) -> discord.Embed:
    from datetime import datetime
    start = datetime.fromtimestamp(d["since"], store.tz()).strftime("%d %b")
    end = datetime.now(store.tz()).strftime("%d %b")
    e = discord.Embed(title=f"❄️ This week in {brand()}", description=f"{start} – {end} · thanks for playing, chiefs!", color=0x7DE3F4)
    fx = f"**{d['fixed_total']}** bug{'s' if d['fixed_total'] != 1 else ''} fixed"
    if d["fixed_public"]:
        fx += "\n" + "\n".join(f"✔️ {x['title'][:80]}" for x in d["fixed_public"][:8])
        if d["fixed_total"] > len(d["fixed_public"][:8]):
            fx += f"\n-# …and {d['fixed_total'] - len(d['fixed_public'][:8])} more"
    e.add_field(name="🩹 Fixes", value=fx[:1024], inline=False)
    if d["codes"]:
        e.add_field(name="🎁 New gift codes", value="\n".join(f"`{c['code']}`" + (f" – {c['reward']}" if c["reward"] else "")
                                                       + (f" · until <t:{c['expires']}:R>" if c["expires"] else "") for c in d["codes"])[:1024]
                    + f"\n-# {d['codes_active']} codes are active right now – /codes", inline=False)
    if d["ideas"]:
        e.add_field(name="💡 Your ideas we added", value="\n".join(f"• {x['changes'][:120]}" for x in d["ideas"][:5])[:1024], inline=False)
    elif d["ideas_accepted"]:
        e.add_field(name="💡 Ideas", value=f"{d['ideas_accepted']} player idea{'s' if d['ideas_accepted'] != 1 else ''} accepted this week", inline=False)
    if d["known"]:
        e.add_field(name="🔍 Still working on", value="\n".join(f"• {k['title'][:80]}" + (f" (👥 {k['votes']})" if k["votes"] else "")
                                                         for k in d["known"])[:1024], inline=False)
    e.add_field(name="🐛 Reports", value=f"{d['reports']} received – keep them coming", inline=True)
    if d["members"]:
        e.add_field(name="👥 Members", value=f"{d['members']:,}" + (f" ({d['joined'] - d['left']:+})" if d["joined"] or d["left"] else ""), inline=True)
    site = (cfg("giftcodes_site_url") or "").rsplit("/", 1)[0]
    e.set_footer(text=brand() + (f" · {site}/" if site.startswith("http") else ""))
    return e


async def post_announcement(title: str, text: str, channel_id: Optional[int], role_id: Optional[int], partners: bool,
                            by_name: str, by_id=None, image_url: Optional[str] = None, media=None) -> dict:
    """A one-off announcement from the dashboard: an embed in our channel (optionally tagging a role) and, if wanted,
    the same post in every promoter server (never with a tag there).
    media = (file name, bytes) of a video or picture: then it's posted like a normal Discord message – the tag, the
    title in bold, the text and the video playing right under it (an embed can't hold a video)."""
    title, text = (title or "").strip()[:200], (text or "").strip()[:3800]
    if len(text) < 2:
        raise ValueError("Write the announcement first.")
    g = bot.get_guild(GUILD_ID)
    ch = g.get_channel(int(channel_id)) if channel_id and g else (chan("announce_channel_id") or chan("patchnotes_channel_id"))
    if ch is None:
        raise ValueError("Choose the channel to post in.")
    tag = str(role_id or "").strip().lstrip("@")
    role = g.get_role(int(tag)) if tag.isdigit() and g else None
    ping = "@everyone" if tag == "everyone" else "@here" if tag == "here" else role.mention if role else None

    def embed():
        e = discord.Embed(title=title or None, description=text, color=0x7DE3F4)
        if image_url and image_url.lower().startswith("https://"):
            e.set_image(url=image_url)
        e.set_footer(text=brand())
        return e
    mentions = discord.AllowedMentions(roles=[role] if role else [], everyone=tag in ("everyone", "here"), users=False)
    n = 0
    if media:
        fname, data = media
        limit = getattr(g, "filesize_limit", 0) or 10 * 2**20
        if len(data) > limit:
            raise ValueError(f"The file is {len(data) / 2**20:.1f} MB – this server can take {limit // 2**20} MB per upload "
                             "(Discord's limit; boosting the server raises it). Make the video shorter or smaller.")
        file = lambda: discord.File(io.BytesIO(data), filename=fname)   # noqa: E731 – a new one per message
        body = "\n\n".join(x for x in ((f"**{title}**" if title else ""), text) if x)
        plain = len(body) + len(ping or "") + 1 <= 2000                  # Discord's limit for a normal message
        if plain:
            msg = await ch.send(content=(f"{ping} " if ping else "") + body, file=file(), allowed_mentions=mentions)
        else:                                                            # too long: the embed, the video right after it
            msg = await ch.send(content=ping, embed=embed(), allowed_mentions=mentions)
            await ch.send(file=file(), allowed_mentions=discord.AllowedMentions.none())
        if partners:
            def build(gg):
                kw = {"content": body} if plain else {"embed": embed()}
                if len(data) <= (getattr(gg, "filesize_limit", 0) or 10 * 2**20):
                    kw["file"] = file()
                return kw
            n = await partner_send("ann", build)
    else:
        msg = await ch.send(content=ping, embed=embed(), allowed_mentions=mentions)
        if partners:
            n = await partner_send("ann", lambda gg: {"embed": embed()})
    store.put_raw("announce_channel_last", str(ch.id))
    log_event("admin", f"Announcement “{title or text[:40]}” posted in #{ch.name}" + (" with a video" if media and media[0].lower().endswith((".mp4", ".mov", ".webm", ".m4v")) else " with a picture" if media else "") + (f" tagging {ping}" if ping else "") + (f" and {n} promoter server{'s' if n != 1 else ''}" if n else "")
              + f" by {by_name}", by_id, by_name)
    push_soon("news", ("📢 " + (title or brand()))[:80], text[:140], "index.html")
    return {"url": msg.jump_url, "channel": ch.name, "partners": n}


async def post_weekly(force: bool = False):
    ch = chan("weekly_channel_id")
    if ch is None:
        raise ValueError("Choose a channel for the weekly post first (Channels page).")
    data = await asyncio.to_thread(store.weekly_data)
    await ch.send(embed=weekly_embed(data), allowed_mentions=discord.AllowedMentions.none())
    try:
        await partner_send("ann", lambda g: {"embed": weekly_embed(data)})
    except Exception as exc:  # noqa: BLE001
        print(f"[promoter weekly] {exc!r}")
    log_event("system", "Weekly post published" + (" (sent manually)" if force else ""), None, brand())
    if not force:
        push_soon("news", "❄️ This week in " + brand(), "Fixes, new gift codes and more – have a look.", "index.html")
    return ch


# ------------------------------------------------------------ animated emoji pack
EMOJI_DIR = Path(__file__).with_name("assets") / "emojis"


def emoji_pack() -> list:
    try:
        return json.loads((EMOJI_DIR / "pack.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def emoji_status() -> dict:
    g = bot.get_guild(GUILD_ID)
    have = {e.name.lower() for e in (g.emojis if g else [])}
    animated = sum(1 for e in (g.emojis if g else []) if e.animated)
    return {"items": [{**e, "installed": e["name"].lower() in have} for e in emoji_pack()],
            "used": animated, "limit": g.emoji_limit if g else 0,
            "used_static": sum(1 for e in (g.emojis if g else []) if not e.animated)}


async def install_emojis(ids=None, actor_id=None, actor_name: str = "Dashboard") -> dict:
    g = bot.get_guild(GUILD_ID)
    if g is None:
        raise ValueError("The bot can't see the server right now.")
    if not g.me.guild_permissions.manage_expressions:
        raise ValueError("Give the bot the “Manage Expressions” permission (Server Settings → Roles) and try again.")
    have = {e.name.lower() for e in g.emojis}
    free = {True: g.emoji_limit - sum(1 for e in g.emojis if not e.animated),       # still emojis and animated ones
            False: g.emoji_limit - sum(1 for e in g.emojis if e.animated)}          # have separate slots
    added, skipped, failed = [], [], []
    for e in emoji_pack():
        if ids and e["id"] not in ids:
            continue
        if e["name"].lower() in have:
            skipped.append(e["name"])
            continue
        still = bool(e.get("static"))
        if free[still] <= 0:
            failed.append(f"{e['name']}: no free {'emoji' if still else 'animated emoji'} slots")
            continue
        try:
            await g.create_custom_emoji(name=e["name"], image=(EMOJI_DIR / f"{e['id']}.{'png' if still else 'gif'}").read_bytes(),
                                        reason=f"Frostline emoji pack – {actor_name}")
            added.append(e["name"])
            free[still] -= 1
        except discord.HTTPException as exc:
            failed.append(f"{e['name']}: {exc.text or exc}")
    if added:
        log_event("profile", f"Added {len(added)} emoji{'s' if len(added) != 1 else ''}: {', '.join(':' + a + ':' for a in added[:8])}"
                  + (" …" if len(added) > 8 else ""), actor_id, actor_name)
    return {"added": added, "skipped": skipped, "failed": failed}


# ------------------------------------------------------------ staff role icons (Frostline set, assets/roleicons)
ROLEICON_DIR = Path(__file__).with_name("assets") / "roleicons"


def role_icon_list() -> list:
    try:
        return json.loads((ROLEICON_DIR / "icons.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def role_icon_status() -> dict:
    """The icons, which staff role each fits (by name), and whether the server can show role icons at all."""
    g = bot.get_guild(GUILD_ID)
    roles_ = [r for r in (g.roles if g else []) if not r.is_default() and not r.managed]
    out = []
    for ic in role_icon_list():
        guess = next((r for r in roles_ if store.norm_role(r.name) == store.norm_role(ic["label"])), None)
        out.append({**ic, "role_id": str(guess.id) if guess else "", "has_icon": bool(guess and guess.display_icon)})
    return {"icons": out, "supported": bool(g and "ROLE_ICONS" in g.features),
            "roles": [{"id": str(r.id), "name": r.name, "icon": bool(r.display_icon)} for r in sorted(roles_, key=lambda x: -x.position)]}


async def set_role_icon(icon_id: str, role_id: int, actor_id=None, actor_name: str = "Dashboard") -> str:
    """Put one of the icons on a role. Needs Boost level 2 and the bot's role above that role."""
    g = bot.get_guild(GUILD_ID)
    if g is None:
        raise ValueError("The bot can't see the server right now.")
    if "ROLE_ICONS" not in g.features:
        raise ValueError("Role icons need server Boost level 2 – Discord doesn't allow them before that.")
    ic = next((x for x in role_icon_list() if x["id"] == icon_id), None)
    role = g.get_role(int(role_id))
    if ic is None or role is None:
        raise ValueError("Pick an icon and a role.")
    if not g.me.guild_permissions.manage_roles or role >= g.me.top_role:
        raise ValueError(f"Move the bot's role above @{role.name} (Server Settings → Roles) and make sure it has Manage Roles.")
    try:
        await role.edit(display_icon=(ROLEICON_DIR / f"{icon_id}.png").read_bytes(), reason=f"Staff role icon – {actor_name}")
    except discord.HTTPException as exc:
        raise ValueError(f"Discord refused: {exc.text or exc}")
    log_event("profile", f"Role icon “{ic['label']}” set on @{role.name}", actor_id, actor_name)
    return role.name
