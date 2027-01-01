#!/usr/bin/env python3
"""Run QAMind's tests from a build pipeline.

    export QAMIND_URL=https://qamind.example.com QAMIND_KEY=qam_...
    python3 qamind.py --base origin/main            # the tests that matter for this change
    python3 qamind.py --tests all                   # every test

Ends with 0 when the project's bar is met, 1 when it is not, and 2 when the tests could not be run.
It needs git (with --base) and Python 3.9 or later, and installs nothing.
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

ENDED = {"done", "cancelled", "failed"}


class Problem(Exception):
    pass


def call(options, method, path, body=None):
    request = urllib.request.Request(
        f"{options.url.rstrip('/')}/api/ci{path}",
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {options.key}", "Content-Type": "application/json"},
    )
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=60) as reply:
                return reply.read()
        except urllib.error.HTTPError as exc:
            text = exc.read().decode(errors="replace")
            try:
                detail = json.loads(text)["detail"]
            except (ValueError, KeyError, TypeError):
                detail = text[:300]
            # Asking again is only safe when it changes nothing.
            if exc.code < 500 or method != "GET" or attempt == 4:
                raise Problem(f"QAMind answered {exc.code}: {detail}") from None
        except OSError as exc:
            if method != "GET" or attempt == 4:
                raise Problem(f"QAMind could not be reached at {options.url}: {exc}") from None
        time.sleep(2**attempt)


def wait(options, path, done, what):
    deadline = time.monotonic() + options.timeout * 60
    pause = 1.0
    while True:
        state = json.loads(call(options, "GET", path))
        if done(state):
            return state
        if time.monotonic() > deadline:
            raise Problem(f"{what} took longer than {options.timeout} minutes. See {state['address']}")
        time.sleep(pause)
        pause = min(pause * 1.5, 10)


def git(*command):
    try:
        done = subprocess.run(["git", *command], capture_output=True, check=True)
    except FileNotFoundError:
        raise Problem("git is not installed here.") from None
    except subprocess.CalledProcessError as exc:
        error = exc.stderr.decode(errors="replace").strip()
        raise Problem(f"git {command[0]} failed: {error}. Does the checkout have the full history?") from None
    return done.stdout.decode(errors="replace")


def summary(lines):
    """GitHub shows this on the page of the build."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as file:
            file.write("\n\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--url", default=os.environ.get("QAMIND_URL"), help="where QAMind runs (QAMIND_URL)")
    parser.add_argument(
        "--base", help="what to compare with, such as origin/main, to choose tests for the change"
    )
    parser.add_argument(
        "--tests", choices=["must", "should", "all"], default="should", help="how many to run"
    )
    parser.add_argument("--include-changes", action="store_true", help="also run tests that change data")
    parser.add_argument("--retries", type=int, default=1, choices=[0, 1, 2])
    parser.add_argument("--parallel", type=int, default=2, choices=[1, 2, 3, 4])
    parser.add_argument(
        "--investigate", action="store_true", help="look for causes and draft bugs on failure"
    )
    parser.add_argument("--junit", metavar="FILE", help="write a JUnit report here")
    parser.add_argument("--title", help="name of the change (default: the last commit)")
    parser.add_argument("--link", help="address of the pull request or commit")
    parser.add_argument("--timeout", type=int, default=60, metavar="MINUTES")
    options = parser.parse_args()
    # Not an option, because the arguments of a command are visible to others on the machine.
    options.key = os.environ.get("QAMIND_KEY")
    if not options.url or not options.key:
        raise Problem("Set QAMIND_URL and QAMIND_KEY.")

    lines, change = [], None
    if options.base:
        text = git("diff", "--no-color", "--no-ext-diff", f"{options.base}...HEAD")
        if text.strip():
            title = options.title or git("log", "-1", "--format=%s").strip()
            body = {"title": title, "diff": text, "url": options.link}
            change = json.loads(call(options, "POST", "/changes", body))
            print(f"Planning tests for change {change['number']}: {change['address']}", flush=True)
            path = f"/changes/{change['id']}"
            change = wait(options, path, lambda s: s["status"] in {"ready", "failed"}, "Planning")
            if change["status"] == "ready":
                lines.append(
                    f"Risk {change['risk']} of 100 ({change['level']}). "
                    f"{change['must']} tests must run, {change['should']} should."
                )
            else:
                lines.append(f"The change could not be planned, so every test runs. {change['error']}")
            print(lines[-1], flush=True)
        else:
            print(f"Nothing changed since {options.base}, so every test runs.", flush=True)
    body = {
        "change_id": change and change["id"],
        "tests": options.tests,
        "include_changes": options.include_changes,
        "retries": options.retries,
        "parallel": options.parallel,
    }
    run = json.loads(call(options, "POST", "/runs", body))
    if run["note"]:
        print(run["note"])
    print(f"Run {run['number']}, {sum(run['counts'].values())} tests: {run['address']}", flush=True)
    run = wait(options, f"/runs/{run['id']}", lambda s: s["status"] in ENDED, "The run")
    if options.junit:
        with open(options.junit, "wb") as file:
            file.write(call(options, "GET", f"/runs/{run['id']}/junit.xml"))
    for f in run["failed"]:
        print(f"  {f['outcome']}  {f['test']}\n          {f['message'] or ''}")
    verdict = f"{'Passed' if run['passed'] else 'Not passed'}. {run['error'] or run['reason']}"
    print(verdict, flush=True)
    failed = [f"- {f['test']}: {f['message'] or f['outcome']}" for f in run["failed"]]
    summary([f"### QAMind: {verdict}", *lines, "\n".join(failed), f"[Run {run['number']}]({run['address']})"])
    if options.investigate and run["failed"]:
        try:
            call(options, "POST", f"/runs/{run['id']}/investigations")
            print(f"Looking for the causes. They will be on {run['address']}")
        except Problem as exc:
            print(exc)  # the outcome of the tests stands
    return 0 if run["passed"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Problem as problem:
        print(problem, file=sys.stderr)
        sys.exit(2)
