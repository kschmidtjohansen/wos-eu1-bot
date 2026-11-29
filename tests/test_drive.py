import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import sys, asyncio, json, gzip, time
sys.path.insert(0, (ROOT + ''))
from aiohttp import web
import store, drive, bot
files, state = [], {"token_ok": True}
async def token(r):
    d = await r.post()
    if not state["token_ok"]: return web.json_response({"error": "invalid_grant"}, status=400)
    assert d["refresh_token"] == "RT"; return web.json_response({"access_token": "AT"})
async def upload(r):
    assert r.headers["Authorization"] == "Bearer AT"
    body = await r.read(); meta = json.loads(body.split(b"\r\n\r\n", 1)[1].split(b"\r\n", 1)[0])
    assert meta["parents"] == ["F1"] and body.count(b"\x1f\x8b") >= 1
    files.append({"id": str(len(files)), "name": meta["name"], "createdTime": str(time.time())}); return web.json_response({"id": "x"})
async def listing(r): return web.json_response({"files": list(reversed(files))})
async def delete(r):
    files[:] = [f for f in files if f["id"] != r.match_info["id"]]; return web.Response(status=204)
async def main():
    app = web.Application(); app.add_routes([web.post("/token", token), web.post("/upload", upload), web.get("/api/files", listing), web.delete("/api/files/{id}", delete)])
    run = web.AppRunner(app); await run.setup(); await web.TCPSite(run, "127.0.0.1", 8770).start()
    drive.TOKEN_URL = "http://127.0.0.1:8770/token"; drive.UPLOAD = "http://127.0.0.1:8770/upload"; drive.API = "http://127.0.0.1:8770/api"
    assert not drive.status()["configured"] and not drive.due()
    store.DATA_DIR.mkdir(parents=True, exist_ok=True)
    drive.conf_path().write_text(json.dumps({"client_id": "c", "client_secret": "s", "refresh_token": "RT", "folder_id": "F1", "account": "k@x"}))
    assert drive.status()["configured"] and drive.due()
    store.set_cfg("drive_keep", 2)
    for i in range(3):
        d = store.make_backup(); name = await bot.drive_backup(d); time.sleep(1.05)
    assert len(files) == 2 and drive.status()["last_ok"] and not drive.due(), files
    # daily loop: fresh backup exists and Drive copy is recent -> nothing happens
    n = len(files); await bot.run_backup(); assert len(files) == n
    # a week later the daily loop copies the existing backup
    rec = json.loads(store.get_raw("drive_last")); rec["ok_ts"] -= 8 * 86400; store.put_raw("drive_last", json.dumps(rec))
    assert drive.due(); await bot.run_backup(); assert drive.status()["last_ok"] > time.time() - 60
    # expired login: logged, local backup still made, error shown
    state["token_ok"] = False
    d = await bot.run_backup(force=True, force_drive=True); assert d is not None
    st = drive.status(); assert "expired" in st["last_error"], st
    assert "Google Drive" in store.db.execute("SELECT text FROM logs WHERE kind='system' ORDER BY id DESC LIMIT 1").fetchone()[0]
    print("drive tests passed")
asyncio.run(main())
