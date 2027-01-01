"""What the measurements of a load test mean. Plain arithmetic, so the same numbers always give the same findings."""

from typing import Any

from app.agents.findings import Finding, in_order
from app.agents.performance.schema import Kind, Limits, Measured, PerformanceReport, Stage, StageResult

_GENERATOR_FULL = 0.8  # share of a processor
_ENOUGH = 20  # answers, below which a percentile says little
NAMES = {
    "load": "Load test",
    "scalability": "Scalability test",
    "stress": "Stress test",
    "endurance": "Endurance test",
}


def stages_for(kind: Kind, users: int, seconds: int, most: int) -> list[Stage]:
    """The course of a test. Every kind starts with one user, to know how fast an idle application is."""
    first = Stage(name="start", users=1, seconds=max(3, min(10, seconds * 0.15)))
    left = max(seconds - first.seconds, 3)
    if kind == "load":
        if users < 4:
            return [first, Stage(name="hold", users=users, seconds=left)]
        ramp = Stage(name="ramp", users=users // 2, seconds=left * 0.25)
        return [first, ramp, Stage(name="hold", users=users, seconds=left * 0.75)]
    if kind == "endurance":
        return [first, Stage(name="hold", users=users, seconds=left)]
    if kind == "scalability":
        levels, n = [], 2
        while n < users:
            levels.append(n)
            n *= 2
        levels.append(users)
        levels = [n for n in levels if n > 1] or [1]
        return [first, *(Stage(name="step", users=n, seconds=left / len(levels)) for n in levels)]
    levels = sorted({min(most, max(1, round(users * share))) for share in (0.5, 1, 1.5, 2, 3, 4)})
    recovery = min(8, left * 0.15)
    each = (left - recovery) / len(levels)
    return [
        first,
        *(Stage(name="step", users=n, seconds=each) for n in levels),
        Stage(name="recovery", users=1, seconds=recovery),
    ]


def ms(value: float) -> str:
    return f"{value / 1000:.1f} s" if value >= 1000 else f"{int(value + 0.5)} ms"


def people(n: int) -> str:
    return "1 user" if n == 1 else f"{n} users"


def within(stage: StageResult, limits: Limits) -> bool:
    return (
        stage.stats.count > 0
        and stage.stats.p95 <= limits.p95_ms
        and stage.stats.error_rate <= limits.error_rate
    )


def report(kind: Kind, measured: Measured, limits: Limits, expected: int) -> PerformanceReport:
    stages = measured.stages
    steady = [s for s in stages if s.name != "recovery"]
    main = _main(kind, stages, expected)
    chosen = stages[main]
    reached = chosen.users >= expected
    good = [s for s in steady if within(s, limits)]
    best = max(good, key=lambda s: (s.users, s.rps), default=None)
    findings = [
        *_limits(chosen, limits),
        *_growth(steady),
        *_requests(chosen, limits),
        *_stability(kind, measured, chosen),
        *_recovery(stages, limits),
        *_resources(measured),
    ]
    if measured.uncompressed:
        names = ", ".join(measured.uncompressed[:5])
        findings.append(
            Finding(
                title="Large answers are sent without compression",
                detail=f"These answers are larger than 10 KB and were not compressed: {names}.",
                severity="low",
                category="resources",
                recommendation="Turn on gzip or Brotli in the web server or framework, for JSON and text.",
            )
        )
    notes = _notes(measured, chosen, limits)
    limited = sum(n for s in steady for status, n in s.statuses.items() if status == "429")
    if limited:
        notes.append(
            f"{limited} requests were refused with status 429, so a rate limit was tested rather than the "
            "application. Raise it for the test, or use fewer users."
        )
    passed = within(chosen, limits) and reached
    s = chosen.stats
    summary = (
        f"With {people(chosen.users)} at once, 95% of the answers came within {ms(s.p95)} and "
        f"{s.error_rate:g}% failed, at {chosen.rps:g} requests a second. "
    )
    if not reached:
        summary += f"The test ended before it reached {people(expected)}. "
    if best and kind in ("stress", "scalability"):
        over = [x for x in steady if x.users > best.users and not within(x, limits)]
        summary += (
            f"It stayed within the limits up to {people(best.users)}."
            if over
            else f"It stayed within the limits at every step, up to {people(best.users)}. Its real limit is higher."
        )
    elif passed:
        summary += "That is within the limits."
    return PerformanceReport(
        kind=kind,
        summary=summary.strip(),
        verdict="passed" if passed else "failed",
        limits=limits,
        capacity={"users": best.users, "rps": best.rps} if best else None,
        main=main,
        measured=measured,
        findings=in_order(findings),
        resources=_used(measured),
        notes=notes,
    )


def _main(kind: Kind, stages: list[StageResult], expected: int) -> int:
    """The stage with the expected number of users. If the test ended early, the last one that was under load."""
    steady = [n for n, s in enumerate(stages) if s.name != "recovery"]
    at = [n for n in steady if stages[n].users == expected and stages[n].name != "start"]
    return at[-1] if at else steady[-1]


def _limits(stage: StageResult, limits: Limits) -> list[Finding]:
    found, s = [], stage.stats
    if s.error_rate > limits.error_rate:
        kinds = ", ".join(
            f"{n} × {status}" for status, n in sorted(stage.statuses.items(), key=lambda x: -x[1])
        )
        server = sum(n for status, n in stage.statuses.items() if status.startswith("5"))
        found.append(
            Finding(
                title="Requests fail under load",
                detail=f"{s.errors} of {s.count} requests failed with {people(stage.users)}. "
                f"The limit is {limits.error_rate:g}%.",
                severity="critical" if s.error_rate >= 10 else "high",
                category="errors",
                evidence=f"Answers: {kinds}",
                recommendation="Read the application's log for the time of the test. Server errors under load often "
                "come from a full connection pool, a lock, or a timeout to another service."
                if server
                else "Look at why the application stopped answering: a full queue of connections, too few workers, or "
                "a timeout in a proxy in front of it.",
            )
        )
    if s.p95 > limits.p95_ms:
        found.append(
            Finding(
                title="Answers are too slow under load",
                detail=f"95% of the answers came within {ms(s.p95)} with {people(stage.users)}, and the limit is "
                f"{ms(limits.p95_ms)}. Half of them came within {ms(s.p50)}.",
                severity="high" if s.p95 > 2 * limits.p95_ms else "medium",
                category="speed",
                recommendation="Start with the slowest requests below. Profile one of them, and look at its database "
                "queries first.",
            )
        )
    return found


def _growth(steady: list[StageResult]) -> list[Finding]:
    """How the application behaves when more people use it."""
    found = []
    first = steady[0]
    # Where our own load generator was the limit, the numbers say nothing about the application.
    busy = [
        s
        for s in steady
        if s.stats.count >= _ENOUGH and s.users > first.users and s.own_cpu < _GENERATOR_FULL
    ]
    if first.stats.p50 and busy:
        last = busy[-1]
        factor = last.stats.p50 / first.stats.p50
        if factor >= 3 and last.stats.p50 - first.stats.p50 > 100:
            found.append(
                Finding(
                    title="Answers get much slower with more users",
                    detail=f"Half of the answers came within {ms(first.stats.p50)} for one user, and within "
                    f"{ms(last.stats.p50)} for {last.users}. That is {factor:.0f} times slower.",
                    severity="high" if factor >= 10 else "medium",
                    category="capacity",
                    evidence="; ".join(f"{people(s.users)}: {ms(s.stats.p50)}" for s in [first, *busy]),
                    recommendation="Requests are waiting for something they share. Check the size of the database "
                    "connection pool and the number of workers, and look for locks and for slow calls that block "
                    "the others.",
                )
            )
    for a, b in zip(busy, busy[1:], strict=False):
        more, gained = b.users / a.users - 1, b.rps / a.rps - 1 if a.rps else 1
        if more >= 0.4 and gained < more * 0.25 and b.stats.p50 > a.stats.p50 * 1.2:
            found.append(
                Finding(
                    title="The application reaches its limit",
                    detail=f"Going from {a.users} to {b.users} users brought {max(gained, 0):.0%} more requests a "
                    f"second. The most it handles in this mix is about {max(a.rps, b.rps):g} a second.",
                    severity="medium",
                    category="capacity",
                    evidence="; ".join(f"{people(s.users)}: {s.rps:g} a second" for s in busy),
                    recommendation="Find what is full at that point: processor, memory, database or a pool. If you "
                    "run one instance, try two, to see whether it scales out.",
                )
            )
            break
    return found


def _requests(stage: StageResult, limits: Limits) -> list[Finding]:
    """Which requests of the mix are behind the slowness and the errors."""
    found = []
    time = {name: s.p50 * s.count for name, s in stage.requests.items()}
    total = sum(time.values()) or 1
    for name, s in sorted(stage.requests.items(), key=lambda r: -r[1].p95):
        if s.count < 5:
            continue
        if s.p95 > limits.p95_ms:
            found.append(
                Finding(
                    title="Slow request",
                    detail=f"95% of its answers came within {ms(s.p95)}, and half within {ms(s.p50)}. It takes "
                    f"{time[name] / total:.0%} of the time of the whole mix.",
                    severity="high" if s.p95 > 2 * limits.p95_ms else "medium",
                    category="speed",
                    place=name,
                    recommendation="Look for missing indexes and for queries that run once per row. Cache what "
                    "rarely changes, and move work that nobody waits for into the background.",
                )
            )
        if s.error_rate > max(limits.error_rate, 1) and s.errors > 1:
            found.append(
                Finding(
                    title="Request that fails under load",
                    detail=f"{s.errors} of {s.count} failed.",
                    severity="high",
                    category="errors",
                    place=name,
                    recommendation="Send it once by hand. If it fails then too, it isn't about the load.",
                )
            )
        if s.kb > 500:
            found.append(
                Finding(
                    title="Very large answer",
                    detail=f"The average answer is {s.kb:,.0f} KB.",
                    severity="medium",
                    category="resources",
                    place=name,
                    recommendation="Return it in pages, and leave out fields that the client doesn't use.",
                )
            )
    return found[:20]


def _stability(kind: Kind, measured: Measured, hold: StageResult) -> list[Finding]:
    """Whether it gets slower or grows while the load stays the same."""
    if kind != "endurance":
        return []
    found = []
    same = [w for w in measured.windows if w["users"] == hold.users and w["p50"]]
    if len(same) >= 10:
        fifth = len(same) // 5
        start = _middle([w["p50"] for w in same[:fifth]])
        end = _middle([w["p50"] for w in same[-fifth:]])
        if end > start * 1.3 and end - start > 20:
            found.append(
                Finding(
                    title="Answers get slower over time",
                    detail=f"Under the same load, half of the answers came within {ms(start)} at the start and "
                    f"{ms(end)} at the end.",
                    severity="high" if end > start * 2 else "medium",
                    category="stability",
                    recommendation="Something fills up. Look for a memory leak, connections that aren't given back, "
                    "a table that grows during the test, or a cache without a limit.",
                )
            )
    for name, title, unit in (("memory", "Memory grows", 1024 * 1024), ("files", "Open files grow", 1)):
        seen = [r[name] for r in measured.resources if name in r and r["users"] == hold.users]
        if len(seen) >= 10:
            fifth = len(seen) // 5
            start, end = _middle(seen[:fifth]), _middle(seen[-fifth:])
            rising = sum(b >= a for a, b in zip(seen, seen[1:], strict=False)) / (len(seen) - 1)
            if (
                start
                and end > start * 1.2
                and rising > 0.6
                and end - start > (20 * unit if name == "memory" else 20)
            ):
                size = " MB" if name == "memory" else ""
                found.append(
                    Finding(
                        title=f"{title} during the test",
                        detail=f"From {start / unit:,.0f}{size} to {end / unit:,.0f}{size} under the same load.",
                        severity="high" if end > start * 1.5 else "medium",
                        category="stability",
                        recommendation="Run a longer test to see whether it levels off. If it doesn't, take two "
                        "snapshots of the heap and compare them."
                        if name == "memory"
                        else "Look for files and connections that are opened for a request and never closed.",
                    )
                )
    return found


def _middle(values: list[float]) -> float:
    return sorted(values)[len(values) // 2]


def _recovery(stages: list[StageResult], limits: Limits) -> list[Finding]:
    first, last = stages[0], stages[-1]
    if last.name != "recovery" or not last.stats.count:
        return []
    slow = last.stats.p50 > 2 * max(first.stats.p50, 25)
    if not slow and last.stats.error_rate <= max(limits.error_rate, first.stats.error_rate):
        return []
    return [
        Finding(
            title="It does not recover after the load is gone",
            detail=f"After the peak, one user got answers within {ms(last.stats.p50)}, and {ms(first.stats.p50)} "
            f"before it. {last.stats.error_rate:g}% of the requests failed.",
            severity="high",
            category="stability",
            recommendation="Look for queues without a limit and for connections that stay open. Refuse requests "
            "early when it is overloaded, so that it can catch up.",
        )
    ]


def _used(measured: Measured) -> dict[str, Any] | None:
    """The highest value of everything that the application says about itself."""
    names = {k for r in measured.resources for k in r} - {"at", "users"}
    peak = {k: max(r[k] for r in measured.resources if k in r) for k in sorted(names)}
    return {"peak": peak, "samples": len(measured.resources)} if peak else None


def _resources(measured: Measured) -> list[Finding]:
    used = _used(measured)
    if not used:
        return []
    peak, found = used["peak"], []
    if peak.get("cpu", 0) >= 0.9:
        found.append(
            Finding(
                title="The processor is a bottleneck",
                detail=f"The process used up to {peak['cpu']:.0%} of one processor core.",
                severity="medium",
                category="resources",
                recommendation="A runtime that works on one core at a time, such as Node.js or one Python worker, is "
                "full at 100%. Start more workers, or profile what takes the time.",
            )
        )
    for name, most, what in (
        ("connections", "max_connections", "database connections"),
        ("files", "max_files", "open files"),
    ):
        if peak.get(most) and peak.get(name, 0) >= 0.9 * peak[most]:
            found.append(
                Finding(
                    title=f"It runs out of {what}",
                    detail=f"Up to {peak[name]:g} of {peak[most]:g} were in use.",
                    severity="high",
                    category="resources",
                    recommendation="Give them back sooner: keep transactions short and close what is done. Raise the "
                    "limit only when that isn't enough.",
                )
            )
    return found


def _notes(measured: Measured, main: StageResult, limits: Limits) -> list[str]:
    notes = []
    if measured.stopped == "errors":
        notes.append("QAMind ended the load early, because more than half of the requests failed.")
    elif measured.stopped == "limit":
        notes.append(
            "QAMind ended the load at the step that was clearly beyond what the application can take."
        )
    if main.stats.count < _ENOUGH:
        notes.append(
            f"Only {main.stats.count} requests were measured at the full load. Run a longer test for numbers to rely on."
        )
    busy = [s for s in measured.stages if s.own_cpu >= _GENERATOR_FULL]
    if busy:
        notes.append(
            f"QAMind's own load generator was at its limit from {people(busy[0].users)} on. The application may be faster "
            "than these numbers say."
        )
    if not measured.resources:
        notes.append(
            "Processor and memory use are not known, because the application gives no metrics address to QAMind."
        )
    return notes
