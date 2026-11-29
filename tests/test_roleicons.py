import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, json
sys.path.insert(0, (ROOT + ''))
from unittest.mock import MagicMock, AsyncMock
from aiohttp.test_utils import TestServer, TestClient
import store, api, bot
K = {"Authorization": "Bearer " + "k" * 32}
class Role:
    def __init__(s, i, name, pos): s.id, s.name, s.position, s.managed, s.display_icon = i, name, pos, False, None; s.edit = AsyncMock()
    def is_default(s): return False
    def __ge__(s, o): return s.position >= o.position
R = {11: Role(11, "Moderator", 2), 6: Role(6, "Senior Moderator", 3), 7: Role(7, "Admin", 5), 8: Role(8, "Developer", 4), 20: Role(20, "Bot", 9)}
g = MagicMock(); g.id = 1; g.roles = list(R.values()); g.get_role = lambda i: R.get(i); g.features = []
g.me.top_role = R[20]; g.me.guild_permissions.manage_roles = True; g.me.guild_permissions.manage_expressions = True
class Em:
    def __init__(s, n, a): s.name, s.animated = n, a
g.emojis = [Em("x%d" % i, False) for i in range(49)] + [Em("y", True)]
g.emoji_limit = 50; g.create_custom_emoji = AsyncMock()
async def main():
    bot.bot.get_guild = lambda i: g
    # emoji pack: 16 animated + 16 still, files exist, still ones use the still slots
    pack = bot.emoji_pack(); still = [e for e in pack if e.get("static")]
    assert len(still) == 16 and len(pack) == 32
    for e in pack: assert (bot.EMOJI_DIR / f"{e['id']}.{'png' if e.get('static') else 'gif'}").is_file(), e
    st = bot.emoji_status(); assert st["used"] == 1 and st["used_static"] == 49
    r = await bot.install_emojis()
    assert len(r["added"]) == 1 + 16 and len([f for f in r["failed"] if "no free emoji slots" in f]) == 15, r      # 1 still slot, 49 animated slots
    kinds = [c.kwargs["image"][:4] for c in g.create_custom_emoji.call_args_list]
    assert kinds[0] in (b"GIF8",) or b"\x89PNG" in kinds, kinds
    assert sum(1 for k in kinds if k == b"\x89PNG") == 1
    # role icons
    s = bot.role_icon_status(); assert [i["role_id"] for i in s["icons"]] == ["11", "6", "7", "8"] and not s["supported"]
    try: await bot.set_role_icon("moderator", 11); raise SystemExit("needs boost")
    except ValueError as e: assert "Boost level 2" in str(e)
    g.features = ["ROLE_ICONS"]
    cl = MagicMock(); cl.get_guild = lambda i: g
    hooks = {"role_icon_status": bot.role_icon_status, "set_role_icon": bot.set_role_icon}
    app = api.build_app(cl, 1, "k" * 32, [], hooks, {"Moderator role": 6, "Admin role": 7})
    async with TestClient(TestServer(app)) as c:
        j = await (await c.get("/api/roleicons", headers=K)).json(); assert j["supported"] and len(j["icons"]) == 4
        r = await c.get("/api/roleicons/admin.png", headers=K); assert r.status == 200 and (await r.read())[:4] == b"\x89PNG"
        assert (await c.get("/api/roleicons/..%2Fpack.png", headers=K)).status == 404
        r = await c.get("/api/emojis/meat.png", headers=K); assert r.status == 200 and (await r.read())[:4] == b"\x89PNG"
        r = await c.get("/api/emojis/meat.gif", headers=K); assert r.status == 200     # older dashboards ask for .gif
        r = await c.post("/api/roleicons", headers=K, json={"icon": "senior_moderator", "role_id": "6"}); assert r.status == 200, await r.text()
        assert (await r.json())["set"] == "Senior Moderator" and R[6].edit.await_args.kwargs["display_icon"][:4] == b"\x89PNG"
        R[7].position = 10
        r = await c.post("/api/roleicons", headers=K, json={"icon": "admin", "role_id": "7"}); assert r.status == 400 and "above @Admin" in (await r.json())["error"]
        r = await c.post("/api/roleicons", headers=K, json={"icon": "nope", "role_id": "7"}); assert r.status == 400
        assert (await c.get("/api/roleicons")).status in (401, 403)
    print("role icons ok")
asyncio.run(main())
