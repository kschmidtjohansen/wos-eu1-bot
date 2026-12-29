# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ============================================================ weekly digest
def digest_embed(d: dict) -> discord.Embed:
    diff = d["reported"] - d["reported_prev"]
    trend = f" ({'+' if diff >= 0 else ''}{diff} vs last week)" if d["reported_prev"] or diff else ""
    e = discord.Embed(title=f"📊 Weekly bug digest – last {d['days']} days", color=0x5865F2)
    e.description = (f"🐛 **{d['reported']}** new reports{trend}" + (f" · {d['web']} from the website" if d["web"] else "")
                     + f"\n✅ **{d['fixed']}** fixed · ❌ **{d['rejected']}** closed"
                     + (f"\n⏱️ Average time to fix: **{d['fix_hours']} h**" if d["fix_hours"] is not None else "")
                     + (f"\n💡 **{d['suggestions']}** suggestions ({d['suggestions_accepted']} accepted)" if d["suggestions"] else ""))
    o = d["open"]
    e.add_field(name="Waiting right now", value=f"Moderators: **{o['new'] + o['investigating']}**\n"
                                                f"Admins: **{o['passed']}** · investigating: **{o['being_investigated']}**", inline=True)
    if d["areas"]:
        e.add_field(name="Busiest areas", value="\n".join(f"{a} – {n}" for a, n in d["areas"]), inline=True)
    if d["reporters"]:
        e.add_field(name="Top reporters", value="\n".join(f"<@{u}> – {n}" for u, n in d["reporters"]), inline=True)
    if d["critical"]:
        e.add_field(name="🚨 Critical and still open", inline=False,
                    value="\n".join(f"#{c['id']} {c['title'][:70]}" for c in d["critical"][:5]))
    if d["oldest"]:
        e.add_field(name="Waiting longest (with the admins)", inline=False,
                    value="\n".join(f"#{x['id']} {x['title'][:60]} – **{x['age_days']} days**" for x in d["oldest"]))
    e.set_footer(text=brand())
    return e


async def post_digest(force: bool = False):
    """Post the weekly summary to the digest channel (default: the admin channel). Returns the channel or None."""
    ch = chan("digest_channel_id") or chan("admin_channel_id")
    if ch is None:
        raise ValueError("Choose the admin channel (or a digest channel) first.")
    await ch.send(embed=digest_embed(await asyncio.to_thread(store.digest_data)), allowed_mentions=discord.AllowedMentions.none())
    log_event("system", "Weekly digest posted" + (" (sent manually)" if force else ""), None, brand())
    return ch


SEV_NAME = {"critical": "Critical", "major": "Major", "minor": "Minor"}


def _dev_pictures(bug_id: int, side: int, files=None) -> list:
    """Screenshots (and the first frame of each video) of a bug as small JPEGs: [(bytes, w, h, is_video)].
    files: the bug's file rows, looked up beforehand when this runs in a helper thread."""
    from PIL import Image
    out = []
    for f in (store.bug_files(bug_id) if files is None else files):
        p, name = store.ATTACH_DIR / f["path"], f["filename"].lower()
        try:
            if name.endswith(store._IMG_EXT):
                im = Image.open(p)
                im.load()
                video = False
            elif name.endswith(store._VID_EXT):
                frames = store.video_frames(p, 1)
                if not frames:
                    continue
                im, video = frames[0], True
            else:
                continue
            im = im.convert("RGB")
            im.thumbnail((side, side), Image.LANCZOS)
            if video:                                      # ▶ on the frame so it's clear it's a video
                from PIL import ImageDraw
                d, c, r = ImageDraw.Draw(im, "RGBA"), (im.width // 2, im.height // 2), max(14, min(im.size) // 8)
                d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=(0, 0, 0, 150))
                d.polygon([(c[0] - r * 0.35, c[1] - r * 0.5), (c[0] - r * 0.35, c[1] + r * 0.5), (c[0] + r * 0.55, c[1])], fill=(255, 255, 255, 230))
            b = io.BytesIO()
            im.save(b, "JPEG", quality=72)
            out.append((b.getvalue(), im.width, im.height, video))
        except Exception:  # noqa: BLE001 – a broken file is just left out
            continue
    return out[:4]


def dev_prefetch(items: list) -> dict:
    """Everything the developers' list needs from the database, looked up on the bot's own thread, so the slow part
    (pictures, video frames, Excel, zip) can run in a helper thread without freezing buttons and commands."""
    return {"rows": _dev_rows(items), "files": {it["r"]["id"]: list(store.bug_files(it["r"]["id"])) for it in items}}


def _dev_rows(items: list) -> list:
    tzone = store.tz()
    fmt = lambda ts: datetime.fromtimestamp(ts, tzone).strftime("%Y-%m-%d %H:%M") if ts else ""  # noqa: E731
    rows = []
    for it in items:
        r = it["r"]
        rows.append([fmt(r["created_at"]), r["id"], r["area"] or "", r["game_version"] or "", store.bug_summary(r),
                     "\n".join(x for x in (store.clean_report(ln) for ln in (r["text"] or "").splitlines()) if x)
                     + (f"\n\nTicket conversation:\n{r['ticket_log']}" if r["ticket_log"] else ""),
                     store.dev_english(r), ", ".join(f"#{d}" for d in it["dups"]), r["chief_name"] or "", r["player_uid"] or ""])
    return rows


def dev_list_file(items: list, when, pictures: int = 900, pre: Optional[dict] = None) -> tuple:
    """The developers' list as an Excel file with the screenshots in it (CSV if openpyxl is missing).
    pictures = longest side of the stored pictures in pixels, 0 = none. pre = dev_prefetch(items) (needed when this
    runs in a helper thread). Returns (filename, bytes)."""
    head = ["Reported", "Bug", "Area", "Game version", "Title", "What happened (player)", "English translation",
            "Duplicates", "Chief name", "Player UID"]
    rows = pre["rows"] if pre else _dev_rows(items)
    stamp = when.strftime("%Y-%m-%d")
    try:
        from openpyxl import Workbook
        from openpyxl.drawing.image import Image as XLImage
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError:
        import csv
        b = io.StringIO()
        w = csv.writer(b)
        w.writerow(head)
        w.writerows(rows)
        return f"bugs-for-developers-{stamp}.csv", ("﻿" + b.getvalue()).encode("utf-8")
    wb = Workbook()
    ws = wb.active
    ws.title = "Bugs for developers"
    shot_col = len(head) + 1
    ws.append(head + (["Screenshots / videos"] if pictures else []))
    for row in rows:
        ws.append(row)
    for i, w in enumerate([17, 7, 14, 13, 40, 70, 60, 14, 16, 14], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for k in range(1, len(head) + (5 if pictures else 1)):
        c = ws.cell(1, k)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3A5F")
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=True)
    if pictures:
        show_h = 220                                       # pixels high in the sheet; click a picture to see it full size
        widest = 0
        for n, it in enumerate(items, start=2):
            pics = _dev_pictures(it["r"]["id"], pictures, pre["files"].get(it["r"]["id"]) if pre else None)
            if not pics:
                continue
            for k, (data, w, h, _video) in enumerate(pics):
                img = XLImage(io.BytesIO(data))
                img.height, img.width = show_h, int(w * show_h / h)
                img.anchor = f"{get_column_letter(shot_col + k)}{n}"
                ws.add_image(img)
                widest = max(widest, img.width)
            ws.row_dimensions[n].height = show_h * 0.75 + 6
            if any(p[3] for p in pics):
                ws.cell(1, shot_col).value = "Screenshots / videos (▶ = first frame of a video, the video is in the zip)"
        for k in range(4):
            ws.column_dimensions[get_column_letter(shot_col + k)].width = max(20, widest / 7 + 2)
    ws.freeze_panes = "C2"
    ws.page_setup.orientation = "landscape"                 # prints on one page width
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.auto_filter.ref = f"A1:{get_column_letter(len(head))}{len(rows) + 1}"
    b = io.BytesIO()
    wb.save(b)
    return f"bugs-for-developers-{stamp}.xlsx", b.getvalue()


def dev_videos_zip(items: list, limit: int, pre: Optional[dict] = None) -> Optional[bytes]:
    """The videos of the listed bugs in one zip (they can't go inside Excel), if it fits Discord's upload limit."""
    import zipfile
    files = [(it["r"]["id"], f) for it in items for f in (pre["files"].get(it["r"]["id"], []) if pre else store.bug_files(it["r"]["id"]))
             if f["filename"].lower().endswith(store._VID_EXT)]
    if not files:
        return None
    b, size = io.BytesIO(), 0
    with zipfile.ZipFile(b, "w", zipfile.ZIP_STORED) as z:
        for bug_id, f in files:
            p = store.ATTACH_DIR / f["path"]
            if not p.exists():
                continue
            size += p.stat().st_size
            if size > limit - 200_000:
                return None
            z.write(p, f"bug-{bug_id}/{f['filename']}")
    data = b.getvalue()
    return data if len(data) < limit else None


_DEV_SAY = {"working": "Working on it", "fixed": "Fixed", "need_info": "Need more info"}


def _md_safe(text: str) -> str:
    """Player text as plain text in Discord: no formatting, no headings or quotes, no pings."""
    out = discord.utils.escape_mentions(discord.utils.escape_markdown(text or ""))
    return re.sub(r"(?m)^(\s*)(-#|#|>)", lambda m: m.group(1) + "\\" + m.group(2), out)


def dev_list_messages(items: list, when, limit: int = 1990) -> list:
    """The developers' list as Discord messages, ready to paste on: per bug its number, title and the full
    description (English if it was translated) – no UIDs, areas or counts. Split between bugs so each message fits."""
    if not items:
        return []
    blocks = []
    for it in items:
        r = it["r"]
        head = f"**#{r['id']} · {_md_safe(store.bug_summary(r))[:180]}**"
        body = _md_safe((store.dev_english(r) or r["text"] or "").strip())
        body = re.sub(r"\n{3,}", "\n\n", body)
        if r["staff_note"]:
            body = f"*Team:* {_md_safe(r['staff_note'].strip())}\n{body}"
        if r["steps"]:
            body += f"\n*Steps:* {_md_safe(r['steps'].strip())}"
        dev = _DEV_SAY.get(r["dev_state"] or "")
        tail = f"\n*Developers: {dev}" + (f" – {_md_safe(r['dev_note'])[:200]}" if r["dev_note"] else "") + "*" if dev else ""
        room = limit - len(head) - len(tail) - 60
        if len(body) > room:
            body = body[:room].rsplit(" ", 1)[0] + " … *(the rest is on the developers' page)*"
        blocks.append(f"{head}\n{body}{tail}")
    msgs = [f"🐞 **{brand()} – open bugs ({when:%d %b})**\nScreenshots and videos for each bug are in the file above and on the developers' page."]
    for b in blocks:
        if len(msgs[-1]) + 2 + len(b) <= limit:
            msgs[-1] += "\n\n" + b
        else:
            msgs.append(b)
    return msgs


_SHEET_CLOSED = {"fixed": "Fixed", "rejected": "Closed – not a bug", "admin_rejected": "Closed",
                 "new": "Back with the moderators", "investigating": "Back with the moderators"}


def sheet_action_now(r) -> str:
    """What the Action column shows for an open bug: "Investigating" once someone is on it, else empty."""
    return "Investigating" if r["status"] == "being_investigated" or r["dev_state"] == "working" else ""


async def add_found_bugs(got: dict) -> int:
    """Rows the team added at the bottom of the Bugs tab (no bug number, a Title): each becomes a bug – Fixed in Action
    → fixed (in the next patch notes), Investigating → being investigated, empty → with the admins; Close → ignored.
    The new number is written into the row, so its notes stay with it. Never added twice."""
    import drive, hashlib
    try:
        made = json.loads(get_raw("sheet_found") or "{}")
    except ValueError:
        made = {}
    pairs, done = [], 0
    for row in got["new"]:
        act = row["action"].lower()
        if act == "close":
            continue
        key = hashlib.sha1(" ".join(row["title"].lower().split()).encode()).hexdigest()[:16]
        old = made.get(key)
        if isinstance(old, list) and time.time() - old[1] < 2 * 86400 and store.get_bug(old[0]):
            pairs.append((row["row"], old[0]))                # made before, the number just didn't reach the sheet
            continue
        status = {"fixed": "fixed", "investigating": "being_investigated"}.get(act, "passed")
        no = store.add_found_bug(row["title"], row["text"], status, row.get("fixed", ""))
        made[key] = [no, int(time.time())]
        put_raw("sheet_found", json.dumps(dict(list(made.items())[-300:])))
        pairs.append((row["row"], no))
        log_event("bug", f"Bug sheet: #{no} added by the team ({'fixed' if status == 'fixed' else 'open'}) – {row['title'][:80]}", None, "Bug sheet")
        done += 1
    if pairs:
        await drive.write_numbers(got["tab"], pairs)
    return done


async def apply_sheet_actions() -> int:
    """Carry out what people picked in the sheet's Action column, like the developers' page does:
    Investigating → being investigated, Fixed → fixed (players told), Close → closed by the admins. Rows the team added
    themselves become bugs (add_found_bugs). Returns how many changes."""
    import drive
    got = await drive.read_input()
    wanted = got["actions"]
    done = await add_found_bugs(got)
    for no, txt in got.get("fixed", {}).items():          # "What was fixed" → that bug's line in the next patch notes
        r = store.get_bug(no)
        if r is not None and not r["patched_at"] and (txt or None) != (r["fix_note"] or None):
            set_bug(no, fix_note=(txt or "")[:600] or None)
    for no, act in wanted.items():
        r = store.get_bug(no)
        if r is None or r["duplicate_of"] or r["status"] not in ("passed", "being_investigated"):
            continue                                      # already handled elsewhere – the next update moves it
        if act.lower() == sheet_action_now(r).lower() or act.lower() not in ("investigating", "fixed", "close"):
            continue
        try:
            if act.lower() == "close":
                await apply_bug_status(r, "admin_rejected", "Developers (sheet)", log_kind="bug")
            else:
                await dev_update(r, "working" if act.lower() == "investigating" else "fixed")
        except (ValueError, discord.HTTPException) as exc:
            log_event("bug", f"Bug sheet: could not mark #{no} {act}: {exc}", None, "Developers (sheet)")
            continue
        log_event("bug", f"Bug sheet: #{no} marked {act.capitalize()}", None, "Developers (sheet)")
        done += 1
    return done


async def sheet_action_check():
    """Every 10 minutes: pick up the Action column; if anything changed, bring the sheet up to date."""
    import drive
    if not cfg("devsheet_enabled") or not (drive.load_conf() or {}).get("sheet_id"):
        return
    try:
        if await apply_sheet_actions():
            await drive.sync_sheet(dev_sheet_rows(store.dev_list()), dev_sheet_closed, f"{brand()} – bugs for the developers")
    except drive.DriveError:
        pass                                              # shown on the staff page (last error) – tried again soon


def dev_sheet_rows(items: list) -> list:
    """One row per open bug for the shared Google Sheet (drive.BOT_COLS order)."""
    tzone = store.tz()
    rows = []
    for it in items:
        r = it["r"]
        text = "\n".join(x for x in (store.clean_report(ln) for ln in (r["text"] or "").splitlines()) if x)
        plain = lambda t: (t or "").replace("**", "").replace("__", "")      # Discord bold marks read as noise in a sheet
        rows.append([r["id"], sheet_action_now(r), datetime.fromtimestamp(r["created_at"], tzone).strftime("%d %b %Y") if r["created_at"] else "",
                     store.bug_summary(r), plain(text), plain(store.dev_english(r)), r["chief_name"] or "", r["player_uid"] or "",
                     store.sheet_file_links(r["id"]), plain(r["steps"]), store.sheet_preview_url(r["id"]),
                     r["staff_note"] or "", {"critical": "Critical", "major": "High", "minor": "Normal"}.get(r["severity"] or "", "")])
    return rows


def dev_sheet_closed(bid: int):
    r = store.get_bug(bid)
    if r is None:
        return "Deleted"
    if r["duplicate_of"]:
        return f"Closed – duplicate of #{r['duplicate_of']}"
    when = ""
    a = store.db.execute("SELECT MAX(ts) FROM actions WHERE kind='bug' AND item_id=? AND action=?", (bid, r["status"])).fetchone()[0]
    if a:
        when = " " + datetime.fromtimestamp(a, store.tz()).strftime("%d %b")
    label = _SHEET_CLOSED.get(r["status"])
    return (label + (when if r["status"] == "fixed" else "")) if label else None


async def sync_dev_sheet(quiet: bool = False) -> str:
    """Update the shared Google Sheet with every open bug passed to the admins. Returns its link."""
    import drive
    await apply_sheet_actions()                           # what people picked in the sheet first – never overwrite it
    url = await drive.sync_sheet(dev_sheet_rows(store.dev_list()), dev_sheet_closed, f"{brand()} – bugs for the developers")
    if not quiet:
        log_event("system", "Shared bug sheet for the developers updated", None, brand())
    return url


async def sheet_hourly_check(now=None):
    """Every few hours (setting, default every hour, at half past): bring the shared sheet up to date, so new bugs
    passed to the admins show up during the day, not only with the daily list. Only once the sheet has been made."""
    import drive
    every = cfg("devsheet_every_hours")
    t = time.gmtime(now or time.time())
    if not every or t.tm_min != 30 or t.tm_hour % every:
        return
    c = drive.load_conf()
    if not cfg("devsheet_enabled") or c is None or not c.get("sheet_id"):
        return
    try:
        await sync_dev_sheet(quiet=True)
        put_raw("devsheet_auto_error", "")
    except drive.DriveError as exc:
        if get_raw("devsheet_auto_error") != str(exc):      # tell the admins once, not every hour
            put_raw("devsheet_auto_error", str(exc))
            log_event("admin", f"The shared bug sheet couldn't be updated: {exc}", None, brand())


async def post_dev_list(force: bool = False):
    """Post today's list of bugs with the admins (not duplicates) as a file in the developers' channel."""
    ch = chan("devlist_channel_id")
    if ch is None:
        raise ValueError("Choose the developers' list channel first (Channels page).")
    now = datetime.now(store.tz())
    since = int(get_raw("devlist_last_ts") or 0) or None
    items = store.dev_list(since)
    sheet = None
    import drive
    if cfg("devsheet_enabled") and drive.load_conf() is not None:
        try:
            sheet = await sync_dev_sheet()
        except drive.DriveError as exc:
            log_event("admin", f"The shared bug sheet couldn't be updated: {exc}", None, brand())
    sheet_line = (f"📊 **Shared sheet** – everyone with the link can add notes: {sheet}") if sheet else ""
    new = sum(1 for it in items if it["new"])
    if not items:
        await ch.send(f"📋 **Bugs for the developers – {now:%d %b %Y}**\nNothing is waiting with the admins today. ✅"
                      + (f"\n{sheet_line}" if sheet_line else ""))
    else:
        crit = sum(1 for it in items if it["r"]["severity"] == "critical")
        lines = [f"📋 **Bugs for the developers – {now:%d %b %Y}**",
                 f"**{len(items)}** bug{'s' if len(items) != 1 else ''} passed to the admins and still open"
                 + (f" · **{new} new** since the last list" if since else "") + (f" · 🚨 {crit} critical" if crit else "")
                 + ". Duplicates are left out (they're counted under *Players affected*)."]
        if sheet_line:
            lines.append(sheet_line)
        top = [it for it in items if it["new"]][:10] if since else items[:10]
        for it in top:
            r = it["r"]
            lines.append(f"• **#{r['id']}** {store.bug_summary(r)[:80]}" + (f" – {r['area']}" if r["area"] else "")
                         + (f" · 👥 {it['affected']}" if it["affected"] > 1 else ""))
        limit = getattr(ch.guild, "filesize_limit", 10 * 1024 * 1024) if getattr(ch, "guild", None) else 10 * 1024 * 1024
        pre = dev_prefetch(items)                         # the slow part runs in a helper thread – buttons stay quick
        name, data = await asyncio.to_thread(dev_list_file, items, now, 900 if cfg("devlist_files") else 0, pre)
        for side in (600, 380):                           # too big for Discord: smaller pictures
            if len(data) <= limit - 100_000 or not cfg("devlist_files"):
                break
            name, data = await asyncio.to_thread(dev_list_file, items, now, side, pre)
        if len(data) > limit - 100_000:
            name, data = await asyncio.to_thread(dev_list_file, items, now, 0, pre)
            lines.append("*The screenshots made the file too big for Discord – they're on the staff page.*")
        files = [discord.File(io.BytesIO(data), filename=name)]
        if cfg("devlist_files"):
            z = await asyncio.to_thread(dev_videos_zip, items, limit - len(data), pre)
            if z:
                files.append(discord.File(io.BytesIO(z), filename=f"videos-{now:%Y-%m-%d}.zip"))
            elif any(f["filename"].lower().endswith(store._VID_EXT) for it in items for f in store.bug_files(it["r"]["id"])):
                lines.append("*The videos were too big to attach – the first frame is in the file, the videos are on the staff page.*")
        await ch.send(_cap("\n".join(lines)), files=files, allowed_mentions=discord.AllowedMentions.none())
        if cfg("devlist_text"):                         # the same bugs as text, ready to paste on to the developers
            for m in dev_list_messages(items, now):
                await ch.send(m, allowed_mentions=discord.AllowedMentions.none())
    put_raw("devlist_last_ts", str(int(now.timestamp())))
    log_event("system", f"Developers' list posted: {len(items)} bugs ({new} new)" + (" (sent manually)" if force else ""), None, brand())
    return ch


async def delete_bugs(ids, discord_too: bool, by_name: str, by_id=None, reset_numbers: bool = False) -> int:
    """Delete bugs from the database and (optionally) their messages and info tickets in Discord."""
    rows = store.delete_bugs(ids, reset_numbers)
    if discord_too:
        mod, adm = chan("mod_channel_id"), chan("admin_channel_id")
        for r in rows:
            for ch, mid in ((mod, r["msg_id"]), (adm, r["admin_msg_id"])):
                if ch is not None and mid:
                    try:
                        await ch.get_partial_message(mid).delete()
                    except discord.HTTPException:
                        pass                      # already gone or no permission – the bug is deleted anyway
            if r["ticket_thread_id"]:
                try:
                    th = bot.get_channel(r["ticket_thread_id"]) or await bot.fetch_channel(r["ticket_thread_id"])
                    await th.delete()
                except discord.HTTPException:
                    pass
    if rows:
        nums = ", ".join(f"#{r['id']}" for r in rows[:15]) + (" …" if len(rows) > 15 else "")
        log_event("admin", f"Deleted {len(rows)} bug{'s' if len(rows) != 1 else ''}: {nums}"
                  + (" (numbering restarts at #1)" if reset_numbers and not store.all_bug_ids() else ""), by_id, by_name)
    return len(rows)


def version_info() -> dict:
    """The installed version, written by deploy/update.sh (empty when installed by hand)."""
    here = Path(__file__).parent
    read = lambda n: (here / n).read_text(encoding="utf-8").strip() if (here / n).exists() else ""  # noqa: E731
    return {"version": read("VERSION"), "changes": read("CHANGES")}


async def announce_update():
    """After "Update bugbot": post the new version and what changed in the admin channel (once per version)."""
    info = version_info()
    if not info["version"] or get_raw("version_announced") == info["version"]:
        return
    put_raw("version_announced", info["version"])
    ch = chan("admin_channel_id")
    if not cfg("update_notice_enabled") or ch is None:
        return
    lines = [x for x in info["changes"].splitlines() if x.strip()]
    if lines and lines[0].startswith("ROLLBACK"):
        e = discord.Embed(title="⚠️ Update failed – previous version restored",
                          description=f"Version **{lines[0].split(' ', 1)[-1]}** did not start, so the bot went back to "
                                      f"**{info['version']}**. Nothing was lost. Tell Claude the update failed.",
                          color=0xF1C40F)
    else:
        body = "\n".join(f"• {x.lstrip('•- ').strip()}" for x in lines[:15]) or "Small fixes and improvements."
        if len(lines) > 15:
            body += f"\n…and {len(lines) - 15} more"
        e = discord.Embed(title=f"🔄 {brand()} updated to version {info['version']}", description=body[:4000], color=0x5865F2)
    e.set_footer(text="Installed with “Update bugbot”")
    await ch.send(embed=e, allowed_mentions=discord.AllowedMentions.none())
    log_event("system", f"Update notice posted for version {info['version']}", None, brand())


# ------------------------------------------------------------- translation (Google)
_ONLY_NOISE = re.compile(r"(<a?:\w+:\d+>|<[@#][!&]?\d+>|https?://\S+|[\W\d_])+", re.UNICODE)


def lang_label(code: str) -> str:
    code = (code or "").lower()
    return texts.LANGUAGE_NAMES.get(code) or texts.LANGUAGE_NAMES.get(code.split("-")[0]) or code.upper() or "?"


def worth_translating(text: str) -> bool:
    return len(_ONLY_NOISE.sub("", text or "")) >= 2


async def feed_translation(message: discord.Message):
    """Messages in the chosen language channels are posted, translated, in the feed channel."""
    f = translate.feed()
    feed_ch = bot.get_channel(f["channel_id"]) if f["channel_id"] else None
    if feed_ch is None or not translate.key() or not worth_translating(message.content):
        return
    try:
        out, src = await translate.text(message.content, f["target"])
    except translate.TranslateError as exc:
        if get_raw("translate_warned") != translate.month():
            put_raw("translate_warned", translate.month())
            log_event("system", f"Translation feed paused: {exc}", None, brand())
        return
    if translate.same_language(src, f["target"]):
        return                                           # already in the feed's language – nothing to translate
    e = discord.Embed(description=out[:4000], color=0x5865F2, url=message.jump_url)
    e.set_author(name=message.author.display_name, icon_url=message.author.display_avatar.url, url=message.jump_url)
    e.set_footer(text=f"#{message.channel.name} · {lang_label(src)} → {lang_label(f['target'])}")
    await feed_ch.send(embed=e, allowed_mentions=discord.AllowedMentions.none())


@bot.tree.context_menu(name="Translate", guild=_GUILD)
async def translate_message(interaction: discord.Interaction, message: discord.Message):
    """Right-click (or long-press) a message → Apps → Translate: only you see the translation, in your Discord language."""
    lg = ilang(interaction)
    target = str(interaction.locale or "en").lower()
    if not translate.key():
        return await interaction.response.send_message(T("tr.off", lg), ephemeral=True)
    content = message.content or " ".join(e.description or "" for e in message.embeds)
    if not worth_translating(content):
        return await interaction.response.send_message(T("tr.empty", lg), ephemeral=True)
    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        out, src = await translate.text(content, target)
    except translate.TranslateError as exc:
        return await interaction.followup.send(T("tr.limit", lg) if "limit" in str(exc) else f"⚠️ {exc}", ephemeral=True)
    if translate.same_language(src, target):
        return await interaction.followup.send(T("tr.same", lg, language=lang_label(src)), ephemeral=True)
    e = discord.Embed(description=out[:4000], color=0x5865F2)
    e.set_author(name=message.author.display_name, icon_url=message.author.display_avatar.url, url=message.jump_url)
    e.set_footer(text=T("tr.from", lg, language=lang_label(src)))
    await interaction.followup.send(embed=e, ephemeral=True)


async def fill_translations(lang: Optional[str] = None):
    """Machine-translate the bot texts that are still missing – only when an admin presses the button
    (one language, or all switched-on languages)."""
    if not translate.key():
        return 0
    total = 0
    for lg in ([lang] if lang else store.languages()):
        try:
            n = await translate.fill_language(lg)
        except translate.TranslateError as exc:
            log_event("system", f"Could not translate the bot texts into {lang_label(lg)}: {exc}", None, brand())
            break
        if n:
            total += n
            log_event("settings", f"Bot texts translated into {lang_label(lg)} automatically ({n} texts)", None, brand())
    return total


# ------------------------------------------------------------- info tickets nobody answers
async def check_info_tickets(now: Optional[float] = None):
    """Remind the reporter when a moderator's question waits too long, and close the ticket after a while.
    The bug then goes back to the moderators (status New) – nothing is rejected automatically."""
    remind_h, close_h = cfg("info_remind_hours"), cfg("info_close_hours")
    if not remind_h and not close_h:
        return
    now = now or time.time()
    try:
        state = json.loads(get_raw("info_tickets") or "{}")
    except ValueError:
        state = {}
    rows = db.execute("SELECT * FROM bug_reports WHERE status='investigating' AND ticket_thread_id IS NOT NULL").fetchall()
    for r in rows:
        key = str(r["id"])
        st = state.get(key, {})
        try:
            thread = bot.get_channel(r["ticket_thread_id"]) or await bot.fetch_channel(r["ticket_thread_id"])
            history = [m async for m in thread.history(limit=25)]
        except discord.HTTPException:
            continue
        waiting_since = None
        for m in history:                                   # newest first
            if m.id in st.get("reminders", []):
                continue                                    # our own reminder doesn't restart the clock
            if m.author.id == r["reporter_id"]:
                break                                       # the player answered last – nothing to do
            waiting_since = m.created_at.timestamp()
            break
        if waiting_since is None:
            state.pop(key, None)
            continue
        hours = (now - waiting_since) / 3600
        lg = lang_for(r["reporter_id"])
        if close_h and hours >= close_h and (st.get("since") == waiting_since or not remind_h):
            try:
                await thread.send(T("info.closed", lg, id=r["id"]))
                await thread.edit(archived=True, locked=True)
            except discord.HTTPException:
                pass
            set_bug(r["id"], status="new", ticket_thread_id=None)
            record_action("bug", r["id"], "ticket_closed", None, brand())
            await sync_bug_messages(get_bug(r["id"]), "Info ticket closed – no answer from the reporter")
            log_event("mod", f"Bug #{r['id']}: info ticket closed after {round(hours)} h without an answer – back to the moderators",
                      None, brand())
            state.pop(key, None)
        elif remind_h and hours >= remind_h and st.get("since") != waiting_since:
            mention = f"<@{r['reporter_id']}>"
            left = max(1, round(close_h - hours)) if close_h else 0
            try:
                msg = await thread.send(T("info.reminder", lg, player=mention, id=r["id"], hours=left) if close_h
                                        else T("info.reminder", lg, player=mention, id=r["id"], hours="?").split(". ")[0] + ".",
                                        allowed_mentions=discord.AllowedMentions(users=True))
            except discord.HTTPException:
                continue
            await dm_t(r["reporter_id"], "dm.info_reminder", id=r["id"], link=thread.jump_url, bug=r)
            state[key] = {"since": waiting_since, "reminders": (st.get("reminders", []) + [msg.id])[-5:]}
            log_event("mod", f"Bug #{r['id']}: reminded the reporter to answer the info ticket", None, brand())
    put_raw("info_tickets", json.dumps(state))
