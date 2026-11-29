# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

# ------------------------------------------------------------ helpers
def channel_name(cid):
    g = client.get_guild(guild_id)
    ch = g.get_channel(cid) if (g and cid) else None
    return f"#{ch.name}" if ch else "(not set)"

def settings_payload() -> dict:
    out = {}
    for key, spec in store.SCHEMA.items():
        v = store.cfg(key)
        out[key] = (str(v) if v else None) if spec["type"] == "channel" else v
    try:
        out["honeypot_count"] = int(json.loads(store.get_raw("honeypot_stats") or "{}").get("count", 0))
    except (ValueError, TypeError):
        out["honeypot_count"] = 0
    return {
        "settings": out,
        "panel": {"message_id": store.get_raw("panel_msg_id"),
                  "channel_id": store.get_raw("panel_channel_id")},
    }

def health_payload() -> dict:
    g = get_guild()
    chans = []
    for key, (label, needs) in CHANNEL_NEEDS.items():
        cid = store.cfg(key)
        ch = g.get_channel(cid) if cid else None
        missing = []
        if ch is not None:
            perms = ch.permissions_for(g.me)
            missing = [PERM_LABELS[p] for p in needs if not getattr(perms, p, False)]
        optional = key in OPTIONAL_CHANNELS
        enabled = {"welcome_channel_id": bool(store.cfg("welcome_enabled")),
                   "patchnotes_channel_id": bool(cid), "backup_channel_id": bool(cid),
                   "digest_channel_id": bool(cid), "devlist_channel_id": bool(cid), "alerts_channel_id": bool(cid), "announce_channel_id": bool(cid)}.get(key, True)
        chans.append({"key": key, "label": label, "optional": optional,
                      "enabled": enabled,
                      "configured": bool(cid), "found": ch is not None,
                      "name": ch.name if ch else None, "missing": missing,
                      "ok": ch is not None and not missing})
    role_items = []
    for label, rid in roles.items():
        r = g.get_role(rid)
        role_items.append({"label": label, "found": r is not None, "name": r.name if r else None})
    panel_ch = store.get_raw("panel_channel_id")
    pch = g.get_channel(int(panel_ch)) if panel_ch else None
    return {"channels": chans, "roles": role_items,
            "panel": {"published": bool(store.get_raw("panel_msg_id")),
                      "channel_name": pch.name if pch else None}}
