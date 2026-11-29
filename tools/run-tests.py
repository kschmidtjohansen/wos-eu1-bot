#!/usr/bin/env python3
"""Run the bot's tests:  python3 tools/run-tests.py [name-filter …] [-j N]

Each test runs on its own, in an empty temporary folder with a fresh database and made-up Discord ids, so nothing
touches the real bot or its data. Tests that drive a browser are skipped when Google Chrome + Playwright are missing.
Exit code 0 = everything passed."""
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP = 77           # a test exits with this when it can't run here (no browser)
ENV = dict(os.environ, DISCORD_TOKEN="x", GUILD_ID="1", MOD_ROLE_ID="6", ADMIN_ROLE_ID="7", PYTHONDONTWRITEBYTECODE="1")


def run(test: Path):
    with tempfile.TemporaryDirectory(prefix="wos-test-") as work:
        start = time.time()
        try:
            p = subprocess.run([sys.executable, "-I", str(test)], cwd=work, env=ENV, capture_output=True, text=True, timeout=600)
            code, out = p.returncode, (p.stdout + p.stderr)
        except subprocess.TimeoutExpired:
            code, out = 1, "timed out after 10 minutes"
        return test.name, code, out, time.time() - start


def main():
    args = sys.argv[1:]
    jobs = 1
    if "-j" in args:
        i = args.index("-j"); jobs = int(args[i + 1]); del args[i:i + 2]
    tests = sorted((ROOT / "tests").glob("test_*.py"))
    if args:
        tests = [t for t in tests if any(a in t.name for a in args)]
    os.makedirs("/tmp/shots", exist_ok=True)          # some browser tests save screenshots there
    failed, skipped, t0 = [], [], time.time()
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for name, code, out, secs in pool.map(run, tests):
            if code == 0:
                print(f"  ok    {name}  ({secs:.1f} s)")
            elif code == SKIP:
                skipped.append(name); print(f"  skip  {name}  – {out.strip().splitlines()[-1] if out.strip() else ''}")
            else:
                failed.append(name)
                tail = "\n".join(line for line in out.strip().splitlines() if "[dashboard api]" not in line)[-1500:]
                print(f"  FAIL  {name}\n" + "\n".join("        " + line for line in tail.splitlines()))
    print(f"\n{len(tests) - len(failed) - len(skipped)} passed, {len(failed)} failed, {len(skipped)} skipped in {time.time() - t0:.0f} s")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
