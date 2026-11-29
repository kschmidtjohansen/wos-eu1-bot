# Part of the dashboard/website API (api.build_app loads this file into the app's namespace, in file-name order).
# client, guild_id, api_key, origins, hooks and roles – and everything defined in earlier parts – are available here.

allow_all = not origins or "*" in origins
failures = defaultdict(list)

def get_guild() -> discord.Guild:
    g = client.get_guild(guild_id)
    if g is None:
        raise ApiError(503, "The bot is not connected to the server yet. Try again in a moment.")
    return g
