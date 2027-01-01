"""The load generator. A process of its own: `python -m app.agents.performance.load`.

It reads a plan from standard input and writes one line of JSON a second, then the result. A process of its own keeps
the worker's other jobs from disturbing the measurement, and can be stopped at any moment.
"""

import asyncio
import json
import sys
import time
from array import array
from collections import Counter, defaultdict
from typing import Any

import httpx2

from app.agents.performance.schema import Load, Plan, StageResult, Stats

_TIMEOUT = 15
_MAX_RAMP = 3.0
_WINDOWS = 60
_BIG_TEXT = 10_000  # bytes, from which compression pays off
_GAUGES = {
    "process_resident_memory_bytes": "memory",
    "jvm_memory_used_bytes": "memory",
    "nodejs_heap_size_used_bytes": "heap",
    "process_open_fds": "files",
    "process_files_open_files": "files",
    "process_max_fds": "max_files",
    "process_files_max_files": "max_files",
    "hikaricp_connections_active": "connections",
    "hikaricp_connections_max": "max_connections",
    "process_cpu_usage": "cpu",
    "nodejs_eventloop_lag_seconds": "loop_lag",
}


def percentile(ordered: list[float], share: float) -> float:
    if not ordered:
        return 0
    return round(ordered[min(len(ordered) - 1, int(share * len(ordered)))], 1)


def stats_of(times: list[float], errors: int, size: int = 0) -> Stats:
    ordered, count = sorted(times), len(times)
    return Stats(
        count=count,
        errors=errors,
        error_rate=round(100 * errors / count, 2) if count else 0,
        p50=percentile(ordered, 0.5),
        p95=percentile(ordered, 0.95),
        p99=percentile(ordered, 0.99),
        max=round(ordered[-1], 1) if ordered else 0,
        kb=round(size / count / 1024, 1) if count else 0,
    )


class Tally:
    """What happened to each request in one stage."""

    def __init__(self, count: int):
        self.times = [array("d") for _ in range(count)]
        self.errors = [0] * count
        self.bytes = [0] * count
        self.statuses: Counter[str] = Counter()


class Generator:
    def __init__(self, plan: Plan):
        self.plan = plan
        self.active = 0
        self.stage = 0
        self.tallies: list[Tally] = []
        self.began = time.monotonic()
        total = sum(s.seconds for s in plan.stages)
        self.width = max(1.0, total / _WINDOWS)
        self.windows: dict[int, dict[str, Any]] = defaultdict(lambda: {"times": [], "errors": 0, "users": 0})
        self.recent: list[tuple[float, bool]] = []
        self.resources: list[dict[str, float]] = []
        self.uncompressed: set[str] = set()
        self.over = False

    async def user(self, number: int, http: httpx2.AsyncClient) -> None:
        turn = number  # users start at different places in the mix
        while not self.over:
            if number >= self.active:
                await asyncio.sleep(0.05)
                continue
            index = turn % len(self.plan.requests)
            turn += 1
            await self.send(index, self.plan.requests[index], http)
            await asyncio.sleep(self.plan.pause_ms / 1000)

    async def send(self, index: int, load: Load, http: httpx2.AsyncClient) -> None:
        tally, began, size = self.tallies[self.stage], time.monotonic(), 0
        try:
            reply = await http.request(load.method, load.url, headers=load.headers, content=load.body)
            size = len(reply.content)
            status = str(reply.status_code)
            good = reply.status_code in load.ok if load.ok else reply.status_code < 400
            kind = reply.headers.get("content-type", "")
            if (
                good
                and size > _BIG_TEXT
                and "content-encoding" not in reply.headers
                and any(t in kind for t in ("json", "text", "javascript", "xml"))
            ):
                self.uncompressed.add(load.name)
        except httpx2.TimeoutException:
            status, good = "timeout", False
        except (httpx2.HTTPError, httpx2.InvalidURL, ValueError, OSError):
            status, good = "no answer", False
        if self.over:
            return  # it was cut off by the end of the test
        ended = time.monotonic()
        ms = (ended - began) * 1000
        tally.times[index].append(ms)
        tally.errors[index] += not good
        tally.bytes[index] += size
        tally.statuses[status] += 1
        window = self.windows[int((ended - self.began) / self.width)]
        window["times"].append(ms)
        window["errors"] += not good
        window["users"] = max(window["users"], self.active)
        self.recent.append((ended, good))

    async def watch_resources(self, http: httpx2.AsyncClient) -> None:
        every, last = max(2.0, self.width), None
        while not self.over and self.plan.metrics_url:
            moment = time.monotonic()
            try:
                found = read_metrics((await http.get(self.plan.metrics_url)).text)
            except (httpx2.HTTPError, httpx2.InvalidURL, ValueError, OSError):
                found = {}
            if "cpu_seconds" in found:
                spent = found.pop("cpu_seconds")
                if last and spent >= last[1]:
                    found["cpu"] = round((spent - last[1]) / (moment - last[0]), 3)
                last = (moment, spent)
            if found:
                self.resources.append({"at": round(moment - self.began, 1), "users": self.active} | found)
            await asyncio.sleep(every)

    def collapsing(self) -> bool:
        """Most answers of the last five seconds were errors. Going on would only do harm."""
        since = time.monotonic() - 5
        self.recent = [r for r in self.recent if r[0] >= since]
        return len(self.recent) >= 20 and sum(not good for _, good in self.recent) > len(self.recent) / 2

    async def run(self) -> dict[str, Any]:
        plan, results, stopped = self.plan, [], None
        most = max(s.users for s in plan.stages)
        limits = httpx2.Limits(max_connections=most + 2, max_keepalive_connections=most + 2)
        async with (
            httpx2.AsyncClient(timeout=_TIMEOUT, follow_redirects=False, limits=limits) as http,
            httpx2.AsyncClient(timeout=5, follow_redirects=False) as side,
        ):
            self.tallies.append(Tally(len(plan.requests)))
            tasks = [asyncio.create_task(self.user(n, http)) for n in range(most)]
            tasks.append(asyncio.create_task(self.watch_resources(side)))
            queue = list(plan.stages)
            while queue:
                stage = queue.pop(0)
                self.tallies.append(Tally(len(plan.requests)))
                self.stage = len(self.tallies) - 1
                began, own, before = time.monotonic(), time.process_time(), self.active
                ramp = min(_MAX_RAMP, stage.seconds / 5) if stage.users > before else 0
                told = began
                while (passed := time.monotonic() - began) < stage.seconds:
                    share = min(1.0, passed / ramp) if ramp else 1.0
                    self.active = max(1, round(before + (stage.users - before) * share))
                    await asyncio.sleep(0.1)
                    if time.monotonic() - told >= 1:
                        told = time.monotonic()
                        say({"users": self.active, "requests": self.total(), "stage": len(results) + 1})
                        if stage.name != "recovery" and self.collapsing():
                            stopped = "errors"
                            break
                seconds = time.monotonic() - began
                result = self.result(stage, seconds, (time.process_time() - own) / seconds)
                results.append(result)
                if plan.stop_when_broken and stage.name == "step" and broken(result, plan):
                    stopped = stopped or "limit"
                if stopped:
                    # See whether it recovers, once the load is gone.
                    queue = [s for s in queue if s.name == "recovery"]
                    self.recent = []
            self.over = True
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        return {
            "stages": [r.model_dump() for r in results],
            "windows": self.timeline(),
            "resources": self.resources,
            "uncompressed": sorted(self.uncompressed),
            "stopped": stopped,
        }

    def total(self) -> int:
        return sum(len(times) for tally in self.tallies for times in tally.times)

    def result(self, stage, seconds: float, own_cpu: float) -> StageResult:
        tally = self.tallies[self.stage]
        everything = [ms for times in tally.times for ms in times]
        return StageResult(
            name=stage.name,
            users=stage.users,
            seconds=round(seconds, 1),
            rps=round(len(everything) / seconds, 1),
            stats=stats_of(everything, sum(tally.errors), sum(tally.bytes)),
            statuses=dict(tally.statuses),
            requests={
                r.name: stats_of(list(tally.times[n]), tally.errors[n], tally.bytes[n])
                for n, r in enumerate(self.plan.requests)
                if tally.times[n]
            },
            own_cpu=round(own_cpu, 2),
        )

    def timeline(self) -> list[dict[str, float]]:
        found = []
        for n, w in sorted(self.windows.items()):
            s = stats_of(w["times"], w["errors"])
            found.append(
                {
                    "at": round(n * self.width, 1),
                    "users": w["users"],
                    "rps": round(s.count / self.width, 1),
                    "p50": s.p50,
                    "p95": s.p95,
                    "errors": s.errors,
                }
            )
        return found


def broken(result: StageResult, plan: Plan) -> bool:
    """Clearly beyond what the application can take, not only a little over the limit."""
    s, limits = result.stats, plan.limits
    return s.error_rate > max(10, 2 * limits.error_rate) or s.p95 > 4 * limits.p95_ms


def read_metrics(text: str) -> dict[str, float]:
    """The few numbers from a Prometheus page that say how busy the application is."""
    found: dict[str, float] = {}
    for line in text.splitlines():
        if line.startswith("#"):
            continue
        name, _, rest = line.partition("{") if "{" in line.split(" ")[0] else line.partition(" ")
        value = (rest.rpartition("}")[2] if "}" in rest else rest).split()
        key = "cpu_seconds" if name == "process_cpu_seconds_total" else _GAUGES.get(name)
        if key and value:
            try:
                number = float(value[0])
            except ValueError:
                continue
            if number == number and number >= 0:
                found[key] = found.get(key, 0) + number  # the parts of a JVM's memory add up
    return found


def say(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    plan = Plan.model_validate_json(sys.stdin.read())
    say({"result": asyncio.run(Generator(plan).run())})
