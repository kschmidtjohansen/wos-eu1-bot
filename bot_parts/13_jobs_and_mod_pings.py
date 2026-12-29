# Part of the bot (bot.py loads this file into its own namespace, in file-name order).
# Every name defined in bot.py and in the other parts is available here as if it were one file.

# ------------------------------------------------------------ stability: background jobs never take each other down
_jobs: dict = {}                   # job name -> {"ok": ts, "err": ts, "error": str, "fails": n, "logged": ts}
_bg_tasks: set = set()             # keeps fire-and-forget tasks alive until they finish (asyncio only holds weak references)


def job_failed(name: str, exc: BaseException):
    """Remember a failure (Status page), print the full traceback (journalctl) and put it in the activity log –
    at most once an hour per job, so a broken job can't flood the log."""
    now = int(time.time())
    j = _jobs.setdefault(name, {})
    j.update(err=now, error=f"{type(exc).__name__}: {exc}"[:300], fails=j.get("fails", 0) + 1)
    print(f"[{name}] {exc!r}")
    traceback.print_exception(type(exc), exc, exc.__traceback__)
    if now - j.get("logged", 0) > 3600:
        j["logged"] = now
        try:
            log_event("system", f"Background job “{name}” failed: {j['error']}"[:500], None, brand())
        except Exception:  # noqa: BLE001 – the database itself may be the problem
            pass


def job_ok(name: str):
    j = _jobs.setdefault(name, {})
    j["ok"], j["fails"] = int(time.time()), 0


async def run_step(name: str, fn, *args):
    """Run one step of a background loop. A failing step is recorded and skipped – the next steps still run."""
    try:
        res = fn(*args)
        if asyncio.iscoroutine(res):
            res = await res
        job_ok(name)
        return res
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        job_failed(name, exc)
        return None


UI_ERROR_DAYS = 1      # a button/form/command error leaves the Status page after a day without a new one


def job_health() -> list:
    """For the Status page: every background job, when it last worked and its last error. Buttons, forms and commands
    have no "worked again" signal, so their errors are shown for a day after the last one."""
    now = int(time.time())
    out = []
    for n, j in sorted(_jobs.items()):
        if not j.get("ok") and not j.get("err"):          # counters such as "slow taps" aren't jobs
            continue
        fails = j.get("fails", 0)
        if n.split(":", 1)[0] in ("button", "form", "command") and now - (j.get("err") or 0) > UI_ERROR_DAYS * 86400:
            fails = 0
        out.append({"name": n, "ok": j.get("ok"), "err": j.get("err"), "error": j.get("error", ""), "fails": fails})
    return out


def _too_late(err) -> bool:
    """Discord dropped the tap: the bot answered after Discord's 3-second limit (10062), or it was already answered
    (40060, e.g. a double tap). Nothing is broken – the player just taps again."""
    return isinstance(err, discord.HTTPException) and getattr(err, "code", 0) in (10062, 40060)


async def safe_task(coro, label: str):
    try:
        await coro
        job_ok(label)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        job_failed(label, exc)


def spawn(coro, label: str) -> asyncio.Task:
    """Start a background task that is kept alive until it finishes and whose errors are recorded."""
    t = asyncio.get_running_loop().create_task(safe_task(coro, label))
    _bg_tasks.add(t)
    t.add_done_callback(_bg_tasks.discard)
    return t


def prune_caches():
    """Short-lived memories used by the guards – drop what is too old to matter, so memory stays flat for months."""
    now = time.time()
    for d, keep in ((_recent_posts, 600), (_recent_text, 600)):
        for k in [k for k, v in d.items() if not v or now - v[-1][0] > keep]:
            d.pop(k, None)
    for k in [k for k, t in _honey_seen.items() if now - t > 3600]:
        _honey_seen.pop(k, None)
    for k in [k for k, v in _invite_gone.items() if now - (v[3] if len(v) > 3 else 0) > 86400]:
        _invite_gone.pop(k, None)
    del _invite_pool[:-200]


async def _reply_error(interaction: discord.Interaction, text: str):
    try:
        if interaction.response.is_done():
            await interaction.followup.send(text, ephemeral=True)
        else:
            await interaction.response.send_message(text, ephemeral=True)
    except discord.HTTPException:
        pass


async def _ui_error(where: str, interaction: discord.Interaction, error: Exception):
    """Any button, menu, form or command that crashes: the user gets a clear answer instead of “This interaction
    failed”, and staff see it on the Status page."""
    err = getattr(error, "original", error)
    if _too_late(err):
        now = int(time.time())
        j = _jobs.setdefault("slow taps", {})
        j["count"] = j.get("count", 0) + 1
        print(f"[{where}] answered too late for Discord ({getattr(err, 'code', '')}) – the player can tap again")
        if now - j.get("logged", 0) > 3600:
            j["logged"] = now
            log_event("system", f"A tap on “{where}” reached Discord too late (the bot was busy for a moment) – the player "
                      "saw “This interaction failed” and can simply try again.", None, brand())
        return
    if isinstance(err, discord.Forbidden):
        msg = "⚠️ I'm missing a Discord permission for that. Staff can check the Status page on the dashboard."
    elif isinstance(err, discord.NotFound):
        msg = "⚠️ That message or channel no longer exists."
    else:
        msg = "⚠️ Something went wrong. Please try again in a moment – the team can see the error."
    job_failed(where, err)
    await _reply_error(interaction, msg)


async def _view_on_error(self, interaction, error, item):
    await _ui_error(f"button: {type(self).__name__}", interaction, error)


async def _modal_on_error(self, interaction, error):
    await _ui_error(f"form: {type(self).__name__}", interaction, error)


discord.ui.View.on_error = _view_on_error
discord.ui.Modal.on_error = _modal_on_error


async def add_translate_buttons():
    """Once after the update: put 🌐 Translate under the open bugs and suggestions that were posted before it."""
    if get_raw("translate_buttons_v2"):
        return
    put_raw("translate_buttons_v2", "1")
    mod, admin = chan("mod_channel_id"), chan("admin_channel_id")
    marks = ",".join("?" * len(store.OPEN_STATUSES))
    for r in store.db.execute(f"SELECT * FROM bug_reports WHERE status IN ({marks}) ORDER BY id DESC LIMIT 150",
                              store.OPEN_STATUSES).fetchall():
        for ch, mid, view in ((mod, r["msg_id"], DupView("confirm", r["dup_suggest"])
                               if r["dup_suggest"] and not r["duplicate_of"] and r["status"] in MOD_OPEN else DupView()),
                              (admin, r["admin_msg_id"], DupView())):
            if ch is not None and mid:
                try:
                    await ch.get_partial_message(mid).edit(view=view)
                except discord.HTTPException:
                    pass
    for r in store.db.execute("SELECT * FROM suggestions WHERE status='new' ORDER BY id DESC LIMIT 100").fetchall():
        if mod is not None and r["msg_id"]:
            try:
                await mod.get_partial_message(r["msg_id"]).edit(view=TranslateView())
            except discord.HTTPException:
                pass


class DupView(discord.ui.View):
    """Buttons on a bug in the mod channel: confirm a suspected duplicate, or reopen one closed automatically.
    Always carries the 🌐 Translate button too."""

    def __init__(self, show: Optional[str] = None, target: Optional[int] = None):
        super().__init__(timeout=None)
        if target:
            self.confirm.label = f"Close as duplicate of #{target}"
        if show != "all":
            if show != "confirm":
                self.remove_item(self.confirm)
            if show != "reopen":
                self.remove_item(self.reopen)
        self.add_item(known_button())
        self.add_item(note_button())
        self.add_item(translate_button())

    @discord.ui.button(label="Close as duplicate", emoji="🔁", style=discord.ButtonStyle.secondary, custom_id="dup:confirm")
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        r = get_bug_by_msg(interaction.message.id)
        if not is_mod(interaction.user) or r is None:
            return await interaction.response.send_message("Only moderators can do this.", ephemeral=True)
        if r["status"] not in MOD_OPEN or not r["dup_suggest"]:
            return await interaction.response.edit_message(view=DupView())
        await interaction.response.send_modal(ReasonModal("bug", r["id"], "rejected", dup_first=True))

    @discord.ui.button(label="Not a duplicate – reopen", emoji="↩️", style=discord.ButtonStyle.secondary, custom_id="dup:reopen")
    async def reopen(self, interaction: discord.Interaction, button: discord.ui.Button):
        r = get_bug_by_msg(interaction.message.id)
        if not is_mod(interaction.user) or r is None:
            return await interaction.response.send_message("Only moderators can do this.", ephemeral=True)
        await interaction.response.defer()
        await reopen_bug(r, interaction.user.display_name, interaction.user.id)
        try:
            await interaction.message.edit(view=DupView())
        except discord.HTTPException:
            pass


async def reopen_bug(r, who: str, actor_id=None):
    set_bug(r["id"], status="new", duplicate_of=None, reject_reason=None, dup_suggest=None, mod_pinged=None,
            dup_dismissed=1, auto_closed=None)          # "not a duplicate": never suggested or auto-closed again
    record_action("bug", r["id"], "reopened", actor_id, who)
    r = get_bug(r["id"])
    await sync_bug_messages(r, f"Reopened by {who}")
    log_event("mod", f"Bug #{r['id']} reopened by {who} – not a duplicate", actor_id, who)
    await dm_t(r["reporter_id"], "dm.reopened", id=r["id"], bug=r)
    return r


async def scan_duplicates() -> int:
    """Every few minutes: compare open bugs with the reports that came before. In 'auto' mode, reports nobody has
    handled yet that match at least dup_auto_percent are closed; lower matches are flagged for the moderators."""
    if cfg("dup_mode") == "off":
        return 0
    for r in store.bugs_needing_translation(10):    # older reports in other languages, a few per run
        if not await translate_for_match(r) and translate.remaining() < MATCH_RESERVE:
            break
    mod, n, closed = chan("mod_channel_id"), 0, 0
    auto, need = cfg("dup_mode") == "auto", cfg("dup_auto_percent")
    if auto:   # bugs marked earlier that are over the limit: close them now
        for r in store.flagged_dups(need):
            if r["status"] in MOD_OPEN and get_bug(r["dup_suggest"]) is not None:
                await auto_close_dup(r, r["dup_suggest"], r["dup_score"])
                closed += 1
    for r in store.bugs_needing_dup_check():
        best, pct = store.find_duplicate(r)
        if best is None or pct < 35:
            continue
        if auto and pct >= need and r["status"] in MOD_OPEN:
            await auto_close_dup(r, best["id"], pct)
            closed += 1
            continue
        set_bug(r["id"], dup_suggest=best["id"], dup_score=pct)
        n += 1
        r = get_bug(r["id"])
        if mod is not None and r["msg_id"] and r["status"] in MOD_OPEN:
            try:
                await mod.get_partial_message(r["msg_id"]).edit(embed=bug_embed(r), view=DupView("confirm", best["id"]))
            except discord.HTTPException:
                pass
    if n:
        log_event("bug", f"Found {n} possible duplicate(s) among the open bugs", None, brand())
    return n + closed


async def dup_dismissed(r):
    """A moderator said 'not a duplicate' on the staff page: take the suggestion off the Discord post too."""
    mod = chan("mod_channel_id")
    if mod is not None and r["msg_id"]:
        try:
            await mod.get_partial_message(r["msg_id"]).edit(embed=bug_embed(r), view=DupView())
        except discord.HTTPException:
            pass


async def auto_close_dup(r, orig_id: int, pct: int):
    """Close a report as a duplicate by itself. The player is told which bug it matches (and hears when that one is
    fixed); the Discord post gets a 'Not a duplicate' button, and the staff page can reopen it too."""
    await apply_bug_status(r, "rejected", brand(), None, duplicate_of=orig_id, log_kind="bug",
                           reason=store.REJECT_PRESETS["duplicate"])
    set_bug(r["id"], auto_closed=1, dup_suggest=None, dup_score=None)
    log_event("bug", f"Bug #{r['id']} closed automatically as a duplicate of #{orig_id} ({pct}% match)", None, brand())
    mod = chan("mod_channel_id")
    if mod is not None and r["msg_id"]:
        try:
            await mod.get_partial_message(r["msg_id"]).edit(view=DupView("reopen"))
        except discord.HTTPException:
            pass


async def check_duplicate(r):
    """Right after a report arrives: close clear duplicates of an open bug (the player is told which one and gets
    a message when it's fixed), or mark likely ones for the moderators. Returns 'auto', 'flag' or None."""
    mode = cfg("dup_mode")
    if mode == "off" or r is None:
        return None
    best, pct = store.find_duplicate(r)
    if best is None or pct < 35:
        return None
    mod = chan("mod_channel_id")
    if mode == "auto" and pct >= cfg("dup_auto_percent") and r["status"] in MOD_OPEN and not r["dup_dismissed"]:
        await auto_close_dup(r, best["id"], pct)
        return "auto"
    set_bug(r["id"], dup_suggest=best["id"], dup_score=pct)
    r = get_bug(r["id"])
    if mod is not None and r["msg_id"]:
        try:
            await mod.get_partial_message(r["msg_id"]).edit(embed=bug_embed(r), view=DupView("confirm", best["id"]))
        except discord.HTTPException:
            pass
    return "flag"


MATCH_RESERVE = 100_000      # translation characters per month always kept free for staff pressing 🌐 Translate


async def english_for_match(title: Optional[str], text: str) -> Tuple[Optional[str], str]:
    """English version of a report, only for the duplicate check (never posted), and its language.
    English: ('-', 'en'). None when no Google key is set or the month's translation allowance is nearly used."""
    body = store.clean_report(text or "")
    joined = "\n".join(x for x in ((title or "").strip(), body) if x)[:1500]
    lang = store.detect_language(joined)
    if not joined.strip() or store.looks_english(joined):
        return "-", "en"
    if not translate.key() or translate.remaining() - len(joined) < MATCH_RESERVE:
        return None, lang
    try:
        out, src = await asyncio.wait_for(translate.text(joined, "en"), timeout=12)
    except Exception as exc:  # noqa: BLE001 – matching still works on the original words
        print(f"[match translate] {exc!r}")
        return None, lang
    src = (src or lang or "?").split("-")[0].lower()
    return ("-" if translate.same_language(src, "en") else out[:4000]), src


async def translate_for_match(r) -> bool:
    """Store the English version (and language) of one bug for matching. True when something was stored."""
    if r is None or r["match_en"] is not None or (r["text_en"] or ""):
        return False
    en, lang = await english_for_match(r["summary"], r["text"] or "")
    if en is None:
        if lang and lang != "?" and not r["match_lang"]:
            set_bug(r["id"], match_lang=lang)
        return False
    set_bug(r["id"], match_en=en, match_lang=lang)
    return True


async def safe_check_duplicate(bug_id: int):
    try:
        await check_spike(get_bug(bug_id))
    except Exception as exc:  # noqa: BLE001
        print(f"[spike alert] {exc!r}")
    try:
        await translate_for_match(get_bug(bug_id))
    except Exception as exc:  # noqa: BLE001
        print(f"[match translate] {exc!r}")
    try:
        res = await check_duplicate(get_bug(bug_id))
    except Exception as exc:  # noqa: BLE001 – the report itself is already safe
        print(f"[duplicates] {exc!r}")
        res = None
    return res


# ------------------------------------------------------------ ping moderators about untouched bugs
async def ping_waiting_bugs(now: Optional[float] = None) -> int:
    """Tag the moderator role once per bug that nobody has reacted to within N hours (default 4)."""
    hours = cfg("mod_ping_hours")
    ch = chan("mod_channel_id")
    if not hours or ch is None:
        return 0
    now = int(now or time.time())
    rows = db.execute("SELECT * FROM bug_reports WHERE status='new' AND msg_id IS NOT NULL AND mod_pinged IS NULL "
                      "AND created_at<=? ORDER BY id", (now - hours * 3600,)).fetchall()
    if not rows:
        return 0
    ping, allow = staff_ping("mod")
    link = lambda r: f"https://discord.com/channels/{GUILD_ID}/{ch.id}/{r['msg_id']}"
    try:
        if len(rows) == 1:
            r = rows[0]
            await ch.send(f"{ping} ⏰ **Bug #{r['id']}** has waited {hours} h without a moderator – {store.bug_summary(r)[:80]}",
                          reference=discord.MessageReference(message_id=r["msg_id"], channel_id=ch.id, fail_if_not_exists=False),
                          allowed_mentions=allow)
        else:
            lines = "\n".join(f"• [#{r['id']}]({link(r)}) {store.bug_summary(r)[:60]}" for r in rows[:15])
            more = f"\n…and {len(rows) - 15} more" if len(rows) > 15 else ""
            await ch.send(f"{ping} ⏰ **{len(rows)} bugs** have waited {hours} h without a moderator:\n{lines}{more}"[:1990],
                          allowed_mentions=allow)
    except discord.HTTPException as exc:
        log_event("system", f"Could not tag the moderators about waiting bugs: {exc}", None, brand())
        return 0
    db.executemany("UPDATE bug_reports SET mod_pinged=? WHERE id=?", [(now, r["id"]) for r in rows])
    db.commit()
    log_event("system", f"Tagged the moderators: {len(rows)} bug(s) waited over {hours} h", None, brand())
    return len(rows)
