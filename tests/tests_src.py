"""For tests that check the source text: bot.py and api.py live partly in bot_parts/ and api_parts/."""
from pathlib import Path


def _join(root, main, parts):
    r = Path(root)
    return "\n".join([(r / main).read_text(encoding="utf-8")] + [p.read_text(encoding="utf-8") for p in sorted((r / parts).glob("[0-9][0-9]_*.py"))])


def bot_source(root) -> str:
    return _join(root, "bot.py", "bot_parts")


def api_source(root) -> str:
    return _join(root, "api.py", "api_parts")
