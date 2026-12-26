#!/usr/bin/env python3
"""Run every test, several at a time: `python3 scripts/run_tests.py [-j N] [name part ...]`.

Most tests wait for `git`, so side by side they take a fraction of the time. Each test runs in a worker process, never two
in one process at once, because the tests change the environment and the standard streams of theirs. The exit code is 1 when
a test fails or none is found.
"""

from __future__ import annotations

import argparse
import io
import os
import sys
import time
import unittest
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"


def names(suite: unittest.TestSuite) -> list[str]:
    return [name for item in suite for name in (names(item) if isinstance(item, unittest.TestSuite) else [item.id()])]


def run_one(name: str) -> tuple[str, bool, int, str]:
    sys.path[:0] = [path for path in (str(TESTS), str(ROOT)) if path not in sys.path]
    out = io.StringIO()
    result = unittest.TextTestRunner(stream=out, verbosity=0).run(unittest.defaultTestLoader.loadTestsFromName(name))
    return name, result.wasSuccessful() and result.testsRun == 1, len(result.skipped), out.getvalue()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("-j", "--jobs", type=int, default=min(8, os.cpu_count() or 1), help="tests at a time (default: %(default)s)")
    parser.add_argument("only", nargs="*", help="run the tests whose name holds one of these")
    args = parser.parse_args()
    started = time.monotonic()
    os.chdir(ROOT)
    found = names(unittest.defaultTestLoader.discover(str(TESTS)))
    chosen = [name for name in found if not args.only or any(part in name for part in args.only)]
    failed = skipped = 0
    with ProcessPoolExecutor(max(1, args.jobs)) as pool:
        for done in as_completed([pool.submit(run_one, name) for name in chosen]):
            name, passed, skips, output = done.result()
            skipped += skips
            if not passed:
                failed += 1
                print(f"FAIL {name}\n{output}", flush=True)
    print(f"Ran {len(chosen)} tests in {time.monotonic() - started:.1f}s: {failed} failed, {skipped} skipped")
    return 1 if failed or not chosen else 0


if __name__ == "__main__":
    sys.exit(main())
