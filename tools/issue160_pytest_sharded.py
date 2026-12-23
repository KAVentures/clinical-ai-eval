"""Run every test file in its own pytest process and merge the event reports.

For Python 3.9 CI only. Python 3.9 forks to launch a subprocess, and the cost grows
with the memory of the test process; in one process the suite exceeds GitHub's
six-hour job limit. The other interpreters still run everything in one process,
so interactions between test files stay covered.

Selection is unchanged: every tests_unit/**/test_*.py runs exactly once. Any failing
process, or one that leaves no event report, fails the run.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from . import issue160_integration_gate as gate
from . import issue160_pytest_event_junit as events

PLUGIN = "tools.issue160_pytest_event_junit"
NO_TESTS_COLLECTED = 5


def test_files(root):
    root = Path(root).resolve(strict=True)
    found = sorted(p.relative_to(root).as_posix() for p in (root / "tests_unit").rglob("test_*.py"))
    gate.require(bool(found), "no test files found")
    return found


def run_file(root, path, report):
    started = time.monotonic()
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", PLUGIN,
                           "--issue160-event-junit=" + str(report), path],
                          cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return done.returncode, done.stdout.decode("utf-8", "replace"), time.monotonic() - started


def merge(reports):
    """One canonical event report; each input must itself be canonical."""
    merged = []
    for report in reports:
        observed = events._canonical_events(Path(report).read_bytes())
        gate.require(observed is not None, "canonical shard event report required")
        merged.extend(observed)
        gate.require(len(merged) <= events.MAX_EVENTS, "merged event budget exceeded")
    return events.render(merged)


def run(root, target, workers):
    root = Path(root).resolve(strict=True)
    target = Path(target).absolute()
    events._check_target(target, root)
    files = test_files(root)
    failed = []
    with tempfile.TemporaryDirectory(prefix="issue160-shards-") as tmp:
        reports = [Path(tmp) / ("%05d.xml" % i) for i in range(len(files))]
        with ThreadPoolExecutor(max_workers=workers) as pool:
            jobs = [pool.submit(run_file, root, *pair) for pair in zip(files, reports)]
            for i, (path, report, job) in enumerate(zip(files, reports, jobs), 1):
                code, output, seconds = job.result()
                ok = code in (0, NO_TESTS_COLLECTED) and report.is_file()
                last = output.strip().splitlines()[-1] if output.strip() else "no output"
                print("[%d/%d] %s %s (%.0fs) %s" % (i, len(files), "ok  " if ok else "FAIL",
                                                   path, seconds, last), flush=True)
                if not ok:
                    failed.append(path)
                    print(output, flush=True)
        # Retain the outcome of a failing run too, but never a partial report.
        if all(report.is_file() for report in reports):
            events._write_private(target, merge(reports))
    print("%d files run, %d failed" % (len(files), len(failed)))
    for path in failed:
        print("FAILED " + path)
    return 1 if failed else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event-junit", required=True)
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("--workers must be positive")
    return run(Path(__file__).resolve().parents[1], args.event_junit, args.workers)


if __name__ == "__main__":
    raise SystemExit(main())
