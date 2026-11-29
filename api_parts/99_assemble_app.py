# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

@web.middleware
async def gzip_mw(request, handler):
    """Bug lists, To do and the log are JSON of 20–200 KB – a phone on mobile data gets them ~5× smaller."""
    resp = await handler(request)
    if (isinstance(resp, web.Response) and not isinstance(resp, web.FileResponse) and resp.content_type == "application/json"
            and resp.body is not None and len(resp.body) > 2048 and "gzip" in request.headers.get("Accept-Encoding", "")):
        resp.enable_compression(web.ContentCoding.gzip)
    return resp

app = web.Application(middlewares=[gzip_mw, cors_mw, error_mw, auth_mw], client_max_size=MAX_TOTAL + 1024 * 1024)
app.add_routes(routes)
