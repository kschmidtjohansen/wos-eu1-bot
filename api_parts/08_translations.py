# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ---------------------------------------------------------- translations
@routes.get("/api/translations")
async def get_translations(request):
    import texts
    langs = store.languages()
    lang = (request.query.get("lang") or (langs[1] if len(langs) > 1 else "en")).lower()
    if lang not in langs:
        raise ApiError(400, "That language is not switched on.")
    import translate
    over, counts, auto = store.translations(), store.language_counts(), translate.auto_texts()
    keys = [{"key": k, "group": texts.GROUPS[k], "en": texts.DEFAULTS["en"][k],
             "builtin": texts.DEFAULTS.get(lang, {}).get(k) or (auto.get(lang) or {}).get(k),
             "auto": k not in texts.DEFAULTS.get(lang, {}) and k in (auto.get(lang) or {}),
             "custom": (over.get(lang) or {}).get(k),
             "placeholders": sorted(texts.placeholders(texts.DEFAULTS["en"][k]))} for k in texts.KEYS]
    return web.json_response({
        "lang": lang, "default": store.default_language(), "keys": keys,
        "languages": [{"code": c, "name": texts.lang_name(c), "builtin": c in texts.DEFAULTS,
                       "auto": len((auto.get(c) or {})),
                       "custom": len(over.get(c) or {}), "players": counts.get(c, 0)} for c in langs],
        "known": [{"code": c, "name": n} for c, n in texts.LANGUAGE_NAMES.items()]})

def translate_info():
    import translate
    k = translate.key()
    return {"key_set": bool(k), "key_hint": ("…" + k[-4:]) if k else "", "usage": translate.usage(),
            "feed_on": bool(store.cfg("translate_feed_on")),
            "limit": store.cfg("translate_monthly_limit"), "feed": {**translate.feed(),
            "channel_id": str(translate.feed()["channel_id"]) if translate.feed()["channel_id"] else None,
            "sources": [str(x) for x in translate.feed()["sources"]]}}

@routes.get("/api/translate")
async def get_translate(request):
    return web.json_response(translate_info())

@routes.put("/api/translate")
async def put_translate(request):
    import translate
    data = await body_json(request)
    if "key" in data:
        k = str(data["key"] or "").strip()
        if k and not re.fullmatch(r"[A-Za-z0-9_\-]{20,100}", k):
            raise ApiError(400, "That doesn't look like a Google API key (it starts with AIza…).")
        store.put_raw("translate_key", k)
        if k:
            try:
                out, _ = await translate.text("Hi", "da")
            except translate.TranslateError as exc:
                store.put_raw("translate_key", "")
                raise ApiError(400, f"The key didn't work: {exc}")
        store.log_event("settings", "Google translation key " + ("saved" if k else "removed"), who_id(request), who(request))
    if "feed_on" in data:
        store.set_cfg("translate_feed_on", bool(data["feed_on"]))
    if "limit" in data:
        try:
            store.set_cfg("translate_monthly_limit", int(data["limit"]))
        except (ValueError, TypeError) as exc:
            raise ApiError(400, str(exc))
    if "feed" in data:
        f = data["feed"] or {}
        ids = [str(x) for x in (f.get("sources") or [])]
        if not all(x.isdigit() for x in ids) or (f.get("channel_id") and not str(f["channel_id"]).isdigit()):
            raise ApiError(400, "Choose channels from the list.")
        target = str(f.get("target") or "en").lower()
        if target not in texts_langs():
            raise ApiError(400, "Unknown language.")
        translate.save_feed(f.get("channel_id"), ids, target)
        store.log_event("settings", f"Translation feed updated ({len(ids)} channel(s))", who_id(request), who(request))
    return web.json_response(translate_info())

def texts_langs():
    import texts
    return list(texts.LANGUAGE_NAMES)

@routes.post("/api/translate/fill")
async def fill_translate(request):
    import translate
    if not translate.key():
        raise ApiError(400, "Add a Google translation key first.")
    lang = str((await body_json(request)).get("lang") or "").lower() if request.can_read_body else ""
    if lang and lang not in store.languages():
        raise ApiError(400, "That language is not switched on.")
    n = await hooks["fill_translations"](lang or None)
    return web.json_response({"filled": n, **translate_info()})

@routes.put("/api/translations")
async def put_translations(request):
    import texts
    data = await body_json(request)
    lang = str(data.get("lang") or "").lower()
    if lang not in store.languages():
        raise ApiError(400, "That language is not switched on.")
    items = data.get("items")
    if not isinstance(items, dict) or len(items) > len(texts.KEYS):
        raise ApiError(400, "Nothing to save.")
    over = store.translations()
    mine = dict(over.get(lang) or {})
    for k, v in items.items():
        v = "" if v is None else str(v).strip()
        if k not in texts.GROUPS:
            raise ApiError(400, f"Unknown text '{k}'.")
        if not v or v == texts.DEFAULTS.get(lang, {}).get(k):
            mine.pop(k, None)                       # empty / same as built-in = use the built-in text
            continue
        problem = texts.check_translation(k, v)
        if problem:
            raise ApiError(400, f"{texts.GROUPS[k]} – “{texts.DEFAULTS['en'][k][:40]}…”: {problem}")
        mine[k] = v
    over[lang] = mine
    store.save_translations(over)
    store.log_event("settings", f"Dashboard: translations for {texts.lang_name(lang)} saved ({len(items)} text(s))",
                    who_id(request), who(request))
    return web.json_response({"ok": True, "custom": len(mine)})

@routes.post("/api/giftcodes/import")
async def import_codes(request):
    data = await body_json(request)
    lines = str(data.get("codes") or "").replace(",", "\n").splitlines()
    if not any(x.strip() for x in lines) or len(lines) > 300:
        raise ApiError(400, "Paste 1–300 codes, one per line.")
    hours = data.get("hours")
    hours = int(hours) if str(hours or "").isdigit() and int(hours) > 0 else None
    if data.get("announce") and "add_gift_codes" in hooks:
        items = [(x.split("#", 1)[0].strip(), "", hours) for x in lines if x.split("#", 1)[0].strip()]
        rows, bad, warn = await hooks["add_gift_codes"](items, who(request), who_id(request), announce=True)
        return web.json_response({"added": [r["code"] for r in rows], "skipped": [c for c, _ in bad], "warning": warn})
    added, skipped = store.import_gift_codes(lines, who(request), hours, backdate=not data.get("as_new"))
    store.log_event("admin", f"Added {len(added)} gift codes at once", who_id(request), who(request))
    if "refresh_gift_list" in hooks:
        await hooks["refresh_gift_list"]()
    if "start_redeem" in hooks:
        hooks["start_redeem"]()
    return web.json_response({"added": added, "skipped": skipped})
