import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio
sys.path.insert(0, (ROOT + ''))
import store, translate, texts, bot
calls = []
async def fake_call(q, target, fmt="text", source=None):
    calls.append(len(q))
    return [{"translatedText": "broken text"} for _ in q]      # loses every {placeholder}
async def main():
    store.put_raw("translate_key", "AIzaTESTKEY0123456789abcd"); translate._call = fake_call
    n1 = await translate.fill_language("da"); first = sum(calls)
    n2 = await translate.fill_language("da")
    assert sum(calls) == first, "texts that failed were paid for again"
    assert n1 > 0 and n2 == 0
    calls.clear(); await bot.fill_translations("de"); assert sum(calls) == len(texts.KEYS), "only the chosen language"
    assert not store.cfg("translate_feed_on")
    src = __import__('tests_src').bot_source(ROOT)
    loop = src[src.index("async def schedule_loop"):src.index("async def schedule_loop") + 600]
    assert "fill_translations" not in loop, "no automatic translating"
    print("manual translation tests passed")
asyncio.run(main())
