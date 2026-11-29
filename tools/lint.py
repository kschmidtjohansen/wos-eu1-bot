#!/usr/bin/env python3
"""Check the Python code for mistakes (undefined names, unused imports, …):  python3 tools/lint.py

bot.py and api.py are split into bot_parts/ and api_parts/, which only make sense together, so the parts are put back
in place before checking and every message points at the real file and line. Needs pyflakes (pip install pyflakes)."""
import io
import sys
import tokenize
from pathlib import Path

try:
    from pyflakes import api as flakes
    from pyflakes import reporter as flakes_reporter
except ImportError:
    sys.exit("pyflakes is missing: pip install pyflakes")

ROOT = Path(__file__).resolve().parents[1]
IGNORE = ("unable to detect undefined names",)
BROKEN: list = []


class Collect(flakes_reporter.Reporter):
    def __init__(self):
        self.found = []

    def unexpectedError(self, filename, msg):  # noqa: N802
        self.found.append((0, f"error: {msg}"))

    def syntaxError(self, filename, msg, lineno, offset, text):  # noqa: N802
        self.found.append((lineno, f"syntax error: {msg}"))

    def flake(self, message):
        self.found.append((message.lineno, message.message % message.message_args))


def check(text: str, mapping):
    """mapping: list of (first virtual line, file, first line in that file) in order."""
    rep = Collect()
    flakes.check(text, "virtual", rep)
    out = []
    for line, msg in rep.found:
        if any(i in msg for i in IGNORE):
            continue
        start, f, first = max((m for m in mapping if m[0] <= max(line, 1)), key=lambda m: m[0])
        out.append(f"{f}:{first + line - start}: {msg}")
    return out


def bot_virtual():
    main = (ROOT / "bot.py").read_text(encoding="utf-8").splitlines(keepends=True)
    cut = next(i for i, ln in enumerate(main) if ln.startswith("for _part in sorted("))
    end = next(i for i in range(cut, len(main)) if main[i].startswith("del _part")) + 1
    text, mapping = "".join(main[:cut]), [(1, "bot.py", 1)]
    for p in sorted((ROOT / "bot_parts").glob("[0-9][0-9]_*.py")):
        mapping.append((text.count("\n") + 1, str(p.relative_to(ROOT)), 1))
        text += p.read_text(encoding="utf-8").rstrip("\n") + "\n"
    mapping.append((text.count("\n") + 1, "bot.py", end + 1))
    return text + "".join(main[end:]), mapping


def api_virtual():
    main = (ROOT / "api.py").read_text(encoding="utf-8").splitlines(keepends=True)
    d0 = next(i for i, ln in enumerate(main) if ln.startswith("def build_app("))
    b0 = next(i for i in range(d0, d0 + 5) if main[i].rstrip().endswith(":")) + 1
    end = next(i for i, ln in enumerate(main) if ln.startswith("async def start_api"))
    sig = main[d0:b0]
    text, mapping = "".join(main[:main.index(next(ln for ln in main if ln.startswith("API_PARTS")))]), [(1, "api.py", 1)]
    mapping.append((text.count("\n") + 1, "api.py", d0 + 1))
    text += "".join(sig)
    for p in sorted((ROOT / "api_parts").glob("[0-9][0-9]_*.py")):
        src = p.read_text(encoding="utf-8").rstrip("\n") + "\n"
        keep = set()                                   # lines inside multi-line strings keep their text
        try:
            for t in tokenize.generate_tokens(io.StringIO(src).readline):
                if t.type == tokenize.STRING and t.end[0] > t.start[0]:
                    keep.update(range(t.start[0] + 1, t.end[0] + 1))
        except (SyntaxError, tokenize.TokenError) as exc:
            BROKEN.append(f"{p.relative_to(ROOT)}:{getattr(exc, 'lineno', '?')}: syntax error: {getattr(exc, 'msg', exc)}")
        mapping.append((text.count("\n") + 1, str(p.relative_to(ROOT)), 1))
        text += "".join(ln if (k + 1) in keep or not ln.strip() else "    " + ln for k, ln in enumerate(src.splitlines(keepends=True)))
    text += "    return app\n\n\n"
    mapping.append((text.count("\n") + 1, "api.py", end + 1))
    return text + "".join(main[end:]), mapping


def main():
    problems = check(*bot_virtual()) + check(*api_virtual())
    problems = BROKEN + problems
    for f in sorted(ROOT.glob("*.py")):
        if f.name not in ("bot.py", "api.py"):
            problems += check(f.read_text(encoding="utf-8"), [(1, f.name, 1)])
    for p in problems:
        print(p)
    print(f"{len(problems)} problem(s)" if problems else "No problems found.")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
