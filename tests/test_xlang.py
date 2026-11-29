import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, time
sys.path.insert(0, (ROOT + ''))
from unittest.mock import AsyncMock
import bot, store, translate
TR = {"Bank sojuszu": "Alliance bank", "Банк альянса": "Alliance bank", "Allianzbank": "Alliance bank"}
SRC = {"Bank sojuszu": "pl", "Банк альянса": "ru", "Allianzbank": "de"}
CALLS = []
async def fake_text(t, target):
    CALLS.append(t)
    for k, v in TR.items():
        if t.startswith(k):
            return v + " loses my resources after I deposit them", SRC[k]
    return t, "pl"
def add(text, summary, status="new", reporter=1, area="City", ago=0):
    c = store.db.execute("INSERT INTO bug_reports (reporter_id,text,created_at,summary,status,area) VALUES (?,?,?,?,?,?)",
                         (reporter, text, int(time.time()) - ago, summary, status, area)); store.db.commit(); return c.lastrowid
async def main():
    assert store.looks_english("The alliance bank loses my resources when I deposit them")
    assert not store.looks_english("Bank sojuszu traci moje surowce po wpłacie")
    assert not store.looks_english("Банк альянса теряет мои ресурсы")
    bot.chan = lambda k: None
    bot.apply_bug_status = AsyncMock(side_effect=lambda r, new, *a, **k: store.set_bug(r["id"], status=new, duplicate_of=k.get("duplicate_of")))
    orig = add("Банк альянса теряет мои ресурсы после вклада", "Банк альянса", ago=9000)   # Russian, before any key
    # no key: nothing translated, nothing spent
    assert await bot.translate_for_match(store.get_bug(orig)) is False and not CALLS
    translate.text = fake_text; store.put_raw("translate_key", "k")
    # the scan fills in the English version of older reports
    await bot.scan_duplicates()
    assert store.get_bug(orig)["match_en"].startswith("Alliance bank"), store.get_bug(orig)["match_en"]
    # a Polish report of the same bug is closed automatically
    pl = add("Bank sojuszu traci moje surowce po wpłacie", "Bank sojuszu", reporter=2)
    assert await bot.safe_check_duplicate(pl) == "auto" and store.get_bug(pl)["duplicate_of"] == orig
    # an English report: no translation used, still matched
    n = len(CALLS)
    en = add("The alliance bank loses my resources after I deposit them", "Alliance bank loses resources", reporter=3)
    assert await bot.safe_check_duplicate(en) == "auto" and store.get_bug(en)["match_en"] == "-" and len(CALLS) == n
    # before sending (German): "is it one of these?" finds the Russian original
    e, lg = await bot.english_for_match("Allianzbank", "Allianzbank verliert meine Ressourcen nach dem Einzahlen")
    m = store.match_draft("Allianzbank", "Allianzbank verliert meine Ressourcen nach dem Einzahlen", "City", 9, english=e)
    assert m and m[0][0]["id"] == orig and m[0][1] >= 50, [(r["id"], p) for r, p in m]
    # unrelated report in another language isn't matched
    other = add("Bohater nie może ulepszyć umiejętności", "Bohater umiejętność", reporter=4, area="Heroes")
    assert await bot.safe_check_duplicate(other) is None
    # allowance nearly used: matching stops translating (staff keep 100k for 🌐 Translate)
    store.put_raw("translate_usage", '{"month": "%s", "chars": %d}' % (translate.month(), store.cfg("translate_monthly_limit") - 50_000))
    assert (await bot.english_for_match("Bank sojuszu", "Bank sojuszu znowu traci surowce"))[0] is None
    D = store.detect_language
    cases = {"ar": "البنك لا يعمل ولا أستطيع إيداع الموارد", "hi": "मेरे संसाधन गायब हो गए जब मैंने बैंक में जमा किया",
             "id": "saya tidak bisa masuk ke bank aliansi dan sumber daya hilang", "tl": "hindi ko po ma open yung bank ng alliance",
             "tr": "bu bank çok kötü ve benim kaynaklarım yok", "ru": "Банк альянса теряет мои ресурсы", "uk": "Банк альянсу втрачає мої ресурси і їжу",
             "th": "ธนาคารพันธมิตรทำให้ทรัพยากรหายไป", "ko": "연맹 은행에서 자원이 사라졌어요", "zh": "联盟银行的资源消失了",
             "pl": "nie mogę wpłacić surowców do banku, to jest błąd", "en": "the bank is broken and I can't deposit my resources",
             "es": "no puedo depositar mis recursos en el banco y se pierden", "vi": "tôi không thể gửi tài nguyên vào ngân hàng"}
    for code, t in cases.items():
        assert D(t) == code, (code, D(t), t)
    st = store.language_stats(); names = {x["name"] for x in st["languages"]}
    assert st["total"] >= 4 and {"Russian", "Polish"} <= names, st
    assert store.get_bug(pl)["match_lang"] == "pl"   # Google's detected language is kept
    print("cross-language ok")
asyncio.run(main())
