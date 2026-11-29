import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, json, types
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
from aiohttp import web
import store, translate, texts, bot, api
from aiohttp.test_utils import TestClient, TestServer
calls = []
async def google(r):
    assert r.query["key"] == "AIzaTESTKEY0123456789abcd"
    j = await r.json(); calls.append(j)
    out = []
    for q in j["q"]:
        if j["format"] == "html":
            # pretend-translate: keep tags, uppercase the words outside notranslate spans
            import re
            parts = re.split(r'(<span class="notranslate">.*?</span>|<[^>]+>)', q)
            out.append({"translatedText": "".join(p if p.startswith("<") else p.upper() for p in parts)})
        else:
            src = "en" if q.isascii() and "merhaba" not in q.lower() else "tr"
            out.append({"translatedText": "[" + j["target"] + "] " + q, "detectedSourceLanguage": src})
    return web.json_response({"data": {"translations": out}})
async def main():
    app = web.Application(); app.add_routes([web.post("/t", google)])
    run = web.AppRunner(app); await run.setup(); await web.TCPSite(run, "127.0.0.1", 8771).start()
    translate.URL = "http://127.0.0.1:8771/t"
    # html round trip keeps placeholders, bold and line breaks
    src = "✅ Your bug report **#{id}** was accepted.\nSee `/points` and <@123>."
    back = translate._from_html(translate._to_html(src)); assert back == src, back
    # no key -> clear error
    try: await translate.text("hi", "da"); raise SystemExit("no key accepted")
    except translate.TranslateError as e: assert "key" in str(e)
    store.put_raw("translate_key", "AIzaTESTKEY0123456789abcd")
    # fill: every switched-on language without built-in texts gets machine translations, placeholders intact
    store.set_cfg("languages", "en\npl\nda\ntr")
    n = await translate.fill_language("da"); assert n == len(texts.KEYS), n
    assert store.T("dm.passed", "da", id=7).startswith("✅ YOUR BUG REPORT **#7**"), store.T("dm.passed", "da", id=7)
    assert await translate.fill_language("da") == 0 and await translate.fill_language("pl") == 0
    # admin edit still wins over the machine translation
    over = store.translations(); over["da"] = {"dm.passed": "✅ Godkendt #{id}"}; store.save_translations(over)
    assert store.T("dm.passed", "da", id=3) == "✅ Godkendt #3"
    # message translation is cached
    c0 = len(calls); out, srcl = await translate.text("Merhaba arkadaşlar", "en"); assert srcl == "tr" and out.startswith("[en]")
    await translate.text("Merhaba arkadaşlar", "en"); assert len(calls) == c0 + 1
    # monthly cap
    store.set_cfg("translate_monthly_limit", translate.usage()["chars"] + 5)
    try: await translate.text("a much longer message here", "de"); raise SystemExit("limit ignored")
    except translate.TranslateError as e: assert "limit" in str(e)
    store.set_cfg("translate_monthly_limit", 450000)
    # feed: Turkish message is posted translated; English message is skipped
    feed = MagicMock(); feed.send = AsyncMock()
    bot.bot = MagicMock(); bot.bot.get_channel = lambda i: feed if i == 900 else None; bot.brand = lambda: "WOS EU1"
    translate.save_feed(900, [55], "en")
    def msg(t): 
        m = MagicMock(); m.content = t; m.channel.id = 55; m.channel.name = "türkçe"; m.author.display_name = "Ali"; m.author.display_avatar.url = "http://a"; m.jump_url = "http://j"; return m
    await bot.feed_translation(msg("Merhaba arkadaşlar, bugün etkinlik var")); assert feed.send.await_count == 1
    e = feed.send.call_args.kwargs["embed"]; assert "Türkçe" in e.footer.text and e.description.startswith("[en]")
    await bot.feed_translation(msg("Hello everyone, event today")); assert feed.send.await_count == 1
    await bot.feed_translation(msg("😀😀 https://x.y")); assert feed.send.await_count == 1
    # Translate context menu: into the clicker's Discord language
    i = MagicMock(); i.locale = "da"; i.user.id = 5; i.response.send_message = AsyncMock(); i.response.defer = AsyncMock(); i.followup.send = AsyncMock()
    await bot.translate_message.callback(i, msg("Merhaba dünya"))
    e = i.followup.send.call_args.kwargs["embed"]; assert e.description.startswith("[da]"), e.description
    i.locale = "en-US"; await bot.translate_message.callback(i, msg("Hello world"))
    assert "already in English" in i.followup.send.call_args.args[0]
    # API: key check, feed save
    g = MagicMock(); cl = MagicMock(); cl.get_guild = lambda x: g
    H = {"Authorization": "Bearer " + "k"*32}
    async with TestClient(TestServer(api.build_app(cl, 1, "k"*32, [], {"fill_translations": bot.fill_translations}, {}))) as c:
        j = await (await c.get("/api/translate", headers=H)).json(); assert j["key_set"] and j["key_hint"].endswith("abcd")
        r = await c.put("/api/translate", headers=H, json={"key": "bad key!"}); assert r.status == 400
        j = await (await c.put("/api/translate", headers=H, json={"feed": {"channel_id": "900", "sources": ["55", "56"], "target": "en"}})).json()
        assert j["feed"]["sources"] == ["55", "56"]
        r = await c.post("/api/translate/fill", headers=H); j = await r.json(); assert j["filled"] > 0
        j = await (await c.get("/api/translations?lang=tr", headers=H)).json(); assert sum(1 for k in j["keys"] if k["auto"]) == len(texts.KEYS)
    # the languages of the server's channels are switched on once after updating
    store.db.execute("DELETE FROM settings WHERE key='langs_v2'"); store.db.commit(); store.set_cfg("languages", "en\npl")
    store.add_server_languages(); L = store.languages(); assert "ar" in L and "zh-cn" in L and "pt-br" in L and len(L) == 18, L
    assert store.locale_lang("zh-CN") == "zh-cn" and store.locale_lang("pt-BR") == "pt-br" and store.locale_lang("sv-SE") == "sv" and store.locale_lang("es-419") == "es"
    print("translate tests passed")
asyncio.run(main())
