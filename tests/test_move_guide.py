import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))   # the repository folder
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
"""MOVE-SERVER.html is the current version of MOVE-SERVER.md (rebuild: python3 tools/md2guide.py MOVE-SERVER.md wos-guide-move),
and the commands it tells people to paste are the ones move.sh really has."""
import re, sys
from pathlib import Path
sys.path.insert(0, ROOT + "/tools")
import md2guide

R = Path(ROOT)
assert md2guide.build(R / "MOVE-SERVER.md", "wos-guide-move") == (R / "MOVE-SERVER.html").read_text(encoding="utf-8"), \
    "MOVE-SERVER.html is out of date – run: python3 tools/md2guide.py MOVE-SERVER.md wos-guide-move"
guide, script = (R / "MOVE-SERVER.md").read_text(), (R / "deploy/move.sh").read_text()
for cmd in set(re.findall(r"move\.sh (\w+)", guide)):
    assert re.search(rf"^  {cmd}\)", script, re.M), f"the guide uses 'move.sh {cmd}', which move.sh doesn't have"
for cmd in set(re.findall(r"move\.sh (\w+)", script)) - {"receive", "send", "start", "back", "watch"}:
    raise AssertionError(f"move.sh tells people to run '{cmd}'")
print("move guide ok")
