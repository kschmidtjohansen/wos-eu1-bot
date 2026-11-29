import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, types
from unittest.mock import MagicMock
sys.path.insert(0, (ROOT + ''))
import store, api
from aiohttp.test_utils import TestClient, TestServer
g = MagicMock(); g.member_count = 42
client = MagicMock(); client.get_guild = lambda i: g; client.latency = 0.05; client.is_closed = lambda: False
KEY = "k" * 32; H = {"Authorization": "Bearer " + KEY}
async def main():
    store.log_event("system", "Could not post the weekly digest: x")
    app = api.build_app(client, 1, KEY, [], {"version_info": lambda: {"version": "abc1234 (2026-11-07)", "changes": "x"}}, {})
    async with TestClient(TestServer(app)) as c:
        r = await c.get("/api/status", headers=H); j = await r.json(); assert r.status == 200, j
        assert j["bot"]["online"] and j["bot"]["latency_ms"] == 50 and j["bot"]["version"].startswith("abc1234") and j["bot"]["members"] == 42
        assert j["system"]["memory"]["total"] > 0 and j["system"]["disk"]["total"] > 0 and len(j["errors"]) == 1
        print("services:", j["services"], "website_ok:", j["website_ok"])
    print("status tests passed")
asyncio.run(main())
