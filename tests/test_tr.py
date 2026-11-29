import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
import bot, store, api, texts
from aiohttp.test_utils import TestClient, TestServer
H = {"Authorization": "Bearer " + "k"*32}
async def main():
    # every built-in Polish text keeps the same placeholders as English
    for k, v in texts.DEFAULTS["pl"].items():
        assert texts.check_translation(k, v) is None, (k, texts.check_translation(k, v))
    missing = [k for k in texts.KEYS if k not in texts.DEFAULTS["pl"]]; assert not missing, missing
    assert store.T("dm.passed", "pl", id=5).startswith("✅ Twoje zgłoszenie **#5**")
    assert store.T("dm.passed", "xx", id=5).startswith("✅ Your bug report **#5**")      # unknown -> English
    assert store.T("dm.fixed", "en", wrong=1) .count("{id}") == 1                       # missing value never crashes
    # locale handling
    store.remember_locale(1, "pl"); assert store.lang_for(1) == "pl"
    store.remember_locale(2, "ja"); assert store.lang_for(2) == "en"                  # not switched on -> default
    store.set_user_language(1, "en"); store.remember_locale(1, "pl"); assert store.lang_for(1) == "en"   # own choice wins
    store.set_cfg("languages", "en\npl\nda"); store.remember_locale(3, "da"); assert store.lang_for(3) == "da"
    assert store.T("dm.passed", "da", id=1).startswith("✅ Your")                        # Danish not translated -> English
    # API
    g = MagicMock(); cl = MagicMock(); cl.get_guild = lambda i: g
    app = api.build_app(cl, 1, "k"*32, [], {}, {})
    async with TestClient(TestServer(app)) as c:
        j = await (await c.get("/api/translations?lang=da", headers=H)).json()
        assert j["lang"] == "da" and len(j["keys"]) == len(texts.KEYS) and j["languages"][2]["players"] == 1
        r = await c.put("/api/translations", headers=H, json={"lang": "da", "items": {"dm.passed": "Din fejl #{nr} er godkendt"}})
        assert r.status == 400 and "placeholder" in (await r.json())["error"]
        r = await c.put("/api/translations", headers=H, json={"lang": "da", "items": {"dm.passed": "✅ Din fejlrapport **#{id}** er godkendt. Tak!"}})
        assert r.status == 200
        assert store.T("dm.passed", "da", id=9) == "✅ Din fejlrapport **#9** er godkendt. Tak!"
        r = await c.put("/api/translations", headers=H, json={"lang": "da", "items": {"dm.passed": ""}}); assert r.status == 200
        assert store.T("dm.passed", "da", id=9).startswith("✅ Your")                    # cleared -> English again
        r = await c.put("/api/translations", headers=H, json={"lang": "en", "items": {"gift.none": "No codes right now!"}}); assert r.status == 200
        assert store.T("gift.none", "en") == "No codes right now!" and store.T("gift.none", "pl") == "Obecnie nie ma aktywnych kodów prezentowych."
        r = await c.put("/api/translations", headers=H, json={"lang": "fr", "items": {}}); assert r.status == 400
    # bot texts in Polish
    e = bot.questions_embed(kind="bug", lang="pl"); assert e.title == "🐛 Zgłoszenie błędu" and "Krok 1" in e.description
    e = bot.questions_embed(edit=True, kind="suggestion", lang="pl"); assert "Popraw" in e.title and "1800" in e.description
    pv = bot.PreviewView("pl"); assert [x.label for x in pv.children] == ["Wyślij", "Popraw", "Usuń"]
    dv = bot.DetailsView("pl"); labels = [getattr(x, "label", None) or getattr(x, "placeholder", None) for x in dv.children]
    assert "Dodaj szczegóły" in labels and any("Język" in (l or "") for l in labels), labels
    m = bot.DetailsModal({"title": None, "chief_name": None, "player_uid": None, "game_version": None}, "pl")
    assert m.title == "Szczegóły błędu" and "UID gracza (opcjonalnie)" in [c.text for c in m.children]
    sent = []
    async def fake_dm(uid, text, *a, **k): sent.append(text)
    bot.dm = fake_dm
    store.set_user_language(77, "pl")
    await bot.dm_t(77, "dm.sug_accepted", id=4); assert "Twoja sugestia **#4**" in sent[-1]
    # the language menu switches the ticket
    store.db.execute("INSERT INTO tickets (thread_id, user_id, kind) VALUES (500, 77, 'suggestion')"); store.db.commit()
    sel = bot.LangSelect("pl"); sel._values = ["en"] if hasattr(sel, "_values") else None
    inter = MagicMock(); inter.channel_id = 500; inter.user.id = 77; inter.locale = "pl"
    inter.response.edit_message = AsyncMock(); inter.response.send_message = AsyncMock(); inter.followup.send = AsyncMock()
    type(sel).values = property(lambda s: ["en"])
    await sel.callback(inter)
    emb = inter.response.edit_message.call_args.kwargs["embed"]; assert emb.title == "💡 Suggest an idea", emb.title
    assert store.lang_for(77) == "en" and "English" in inter.followup.send.call_args.args[0]
    print("translation tests passed")
asyncio.run(main())
