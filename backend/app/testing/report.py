"""The report on a test run as one HTML file, to open in a browser, send to someone or print.

It holds everything it shows and loads nothing. What it shows comes from the tested application, so every value is
escaped, and the page forbids scripts in case one gets through.
"""

import json
from base64 import b64encode
from collections.abc import Callable
from datetime import datetime
from html import escape
from typing import Any

from app.models import Outcome, RunStatus, TestResult, TestRun

_MAX_SCREENSHOTS = 25_000_000  # bytes in one report, so that it still opens and fits in an email

# In the order of the report: what needs attention comes first.
_LABELS = {
    Outcome.failed: "Failed",
    Outcome.blocked: "Blocked",
    Outcome.passed: "Passed",
    Outcome.skipped: "Skipped",
    Outcome.running: "Running",
    Outcome.waiting: "Waiting",
}
_STATUS = {
    RunStatus.queued: "Waiting to start",
    RunStatus.running: "Still running",
    RunStatus.done: "Finished",
    RunStatus.cancelled: "Stopped before the end",
    RunStatus.failed: "Broke down",
}

_STYLE = """
:root { color-scheme: light; --ink: #0d1b1f; --soft: #51656b; --line: #dae4e5; --back: #f4f8f8; --code: #eef4f4;
  --failed: #b3261e; --blocked: #845000; --passed: #076a6c; --skipped: #51656b; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--back); color: var(--ink); font: 15px/1.5 system-ui, "Segoe UI", sans-serif; }
main { max-width: 60rem; margin: 0 auto; padding: 2.5rem 1.25rem 4rem; }
h1 { margin: 0; font-size: 1.75rem; line-height: 1.2; }
h2 { margin: 2.25rem 0 .75rem; font-size: 1.2rem; }
h3 { margin: 1.25rem 0 .4rem; font-size: .9rem; }
p { margin: 0; }
a { color: var(--passed); }
.soft { color: var(--soft); }
.box { background: #fff; border: 1px solid var(--line); border-radius: .75rem; }
.summary { margin-top: 1.5rem; padding: 1.25rem; }
.rate { font-size: 2rem; font-weight: 650; line-height: 1.1; }
.bar { display: flex; gap: 2px; height: .6rem; margin: 1rem 0 .75rem; border-radius: 1rem; overflow: hidden; }
.bar i { min-width: 4px; background: var(--tone); }
.counts { display: flex; flex-wrap: wrap; gap: .25rem 1.25rem; margin: 0; padding: 0; list-style: none; }
.counts li::before { content: ""; display: inline-block; width: .55rem; height: .55rem; margin-right: .4rem;
  border-radius: 50%; background: var(--tone); }
.failed { --tone: var(--failed); } .blocked { --tone: var(--blocked); } .passed { --tone: var(--passed); }
.skipped, .running, .waiting { --tone: var(--skipped); }
dl { display: grid; grid-template-columns: max-content 1fr; gap: .3rem 1.25rem; margin: 1.25rem 0 0; }
dt { color: var(--soft); } dd { margin: 0; overflow-wrap: anywhere; }
details.test { margin-top: .5rem; border-left: 4px solid var(--tone); overflow: hidden; }
summary { cursor: pointer; }
.test > summary { padding: .75rem 1rem; overflow-wrap: anywhere; }
.test > summary:hover { background: var(--back); }
.test > div { padding: 0 1rem 1.25rem; }
.label { float: right; margin-left: 1rem; color: var(--tone); font-weight: 650; }
.name { font-weight: 600; }
.message { display: block; margin-top: .25rem; }
.steps { margin: 0; padding-left: 2rem; font: .8rem/1.7 ui-monospace, Consolas, monospace; overflow-wrap: anywhere; }
.steps .failed { color: var(--failed); font-weight: 650; }
.steps .waiting { color: var(--soft); }
pre { max-height: 24rem; margin: .4rem 0 0; padding: .75rem 1rem; overflow: auto; border-radius: .5rem;
  background: var(--code); font: .8rem/1.6 ui-monospace, Consolas, monospace; white-space: pre-wrap;
  overflow-wrap: anywhere; }
.more { margin-top: 1rem; } .more > summary { font-size: .9rem; font-weight: 650; }
img { display: block; max-width: 100%; border: 1px solid var(--line); border-radius: .5rem; }
footer { margin-top: 2.5rem; font-size: .85rem; }
@media print {
  body { background: #fff; } main { max-width: none; padding: 0; }
  * { print-color-adjust: exact; -webkit-print-color-adjust: exact; }
  details::details-content { content-visibility: visible; height: auto; }
  pre { max-height: none; } summary { break-after: avoid; } img { max-height: 16cm; break-inside: avoid; }
}
"""


def to_html(
    run: TestRun, project: str, address: str, screenshot: Callable[[TestResult], bytes | None]
) -> str:
    """`address` is the page of the run in QAMind, and `screenshot` reads the one of a result from the storage."""
    order = list(_LABELS)
    results = sorted(run.results, key=lambda r: order.index(Outcome(r.outcome)))
    counts = {o: n for o in order if (n := sum(r.outcome == o for r in results))}
    judged = sum(counts.get(o, 0) for o in (Outcome.passed, Outcome.failed, Outcome.blocked))
    # Rounded down, so that 100% always means that every test passed.
    rate = f"{100 * counts.get(Outcome.passed, 0) // judged}% passed" if judged else "No test was carried out"
    facts = {
        "Project": project,
        "Result": _STATUS[RunStatus(run.status)] + (f". {run.error}" if run.error else ""),
        "Started": _when(run.started_at or run.created_at),
        "Finished": _when(run.finished_at),
        "Application": run.app_url,
        "API": run.api_url,
        "Pipeline": run.pipeline,
        "Testing time": _took(sum(r.duration_ms or 0 for r in results)),
    }
    tests = []
    room, left_out = _MAX_SCREENSHOTS, 0
    for r in results:
        picture = screenshot(r) if "screenshot.png" in (r.files or []) else None
        if picture and len(picture) > room:
            picture, left_out = None, left_out + 1
        room -= len(picture or b"")
        tests.append(_test(r, picture))
    notes = (
        "Videos are not part of this file. " if any("video.webm" in (r.files or []) for r in results) else ""
    )
    if left_out:
        some = "1 screenshot was" if left_out == 1 else f"{left_out} screenshots were"
        notes += f"{some} left out to keep this file small. "
    title = f"Test report: run {run.number}"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_text(f"{title}, {project}")}</title>
<style>{_STYLE}</style>
</head>
<body>
<main>
<h1>{_text(title)}</h1>
<section class="box summary" aria-label="Result">
<p class="rate">{rate}</p>
<div class="bar" aria-hidden="true">{"".join(f'<i class="{o}" style="flex: {n}"></i>' for o, n in counts.items())}</div>
<ul class="counts">{"".join(f'<li class="{o}">{n} {_LABELS[o].lower()}</li>' for o, n in counts.items())}</ul>
<dl>{"".join(f"<dt>{k}</dt><dd>{_text(v)}</dd>" for k, v in facts.items() if v)}</dl>
</section>
<h2>{len(results)} {"test" if len(results) == 1 else "tests"}</h2>
{"".join(tests)}
<footer class="soft">{notes}<a href="{_text(address)}">Open this run in QAMind</a></footer>
</main>
</body>
</html>
"""


def _test(r: TestResult, picture: bytes | None) -> str:
    outcome, detail = Outcome(r.outcome), r.detail or {}
    facts = [f"TC-{r.number}", "visual regression" if r.category == "visual" else r.category]
    if r.duration_ms is not None:
        facts.append(_took(r.duration_ms))
    if r.attempts > 1:
        passed = outcome == Outcome.passed
        facts.append(f"passed on attempt {r.attempts}" if passed else f"{r.attempts} attempts")
    parts = []
    if steps := detail.get("steps"):
        parts.append(f'<h3>Steps</h3><ol class="steps">{"".join(map(_step, steps))}</ol>')
    if earlier := detail.get("earlier"):
        parts.append(_block("Earlier attempts", "\n".join(earlier)))
    if picture:
        data = b64encode(picture).decode()
        parts.append(
            f'<h3>At the end</h3><img alt="The page when the test ended" src="data:image/png;base64,{data}">'
        )
    if request := detail.get("request"):
        lines = [f"{request['method']} {request['url']}"]
        lines += [f"{k}: {v}" for k, v in request["headers"].items()]
        if request["body"] is not None:
            lines += ["", _pretty(request["body"])]
        parts.append(_block("Request", "\n".join(lines)))
    if response := detail.get("response"):
        title = f"Answer: status {response['status']} in {response['ms']} ms"
        parts.append(_block(title, _pretty(response["body"])))
    if statuses := detail.get("statuses"):
        parts.append(_block("Answers", ", ".join(f"{n} × {status}" for status, n in statuses.items())))
    if console := detail.get("console"):
        parts.append(_block("Console", "\n".join(f"{m['type']}: {m['text']}" for m in console), len(console)))
    if network := detail.get("network"):
        lines = [f"{n.get('error') or n['status']} {n['method']} {n['url']}" for n in network]
        parts.append(_block("Network", "\n".join(lines), len(network)))
    message = f'<span class="message">{_text(r.message)}</span>' if r.message else ""
    return f"""<details class="box test {outcome}"{" open" if outcome in (Outcome.failed, Outcome.blocked) else ""}>
<summary><span class="label">{_LABELS[outcome]}</span><span class="name">{_text(r.title)}</span><br>
<span class="soft">{_text(", ".join(facts))}</span>{message}</summary>
<div>{"".join(parts) or '<p class="soft">Nothing was recorded for this test.</p>'}</div>
</details>
"""


def _step(step: dict[str, Any]) -> str:
    text = _text(step["line"])
    if "ms" in step:
        text += f' <span class="soft">({_took(step["ms"])})</span>'
    if step["status"] == "waiting":
        text += " (not reached)"
    if step.get("error"):
        text += f"<br>{_text(step['error'])}"
    return f'<li class="{_text(step["status"])}">{text}</li>'


def _block(title: str, text: str, count: int | None = None) -> str:
    """A long record, such as the network, has a count and starts closed."""
    if count is None:
        return f"<h3>{_text(title)}</h3><pre>{_text(text)}</pre>"
    return (
        f'<details class="more"><summary>{_text(title)} ({count})</summary><pre>{_text(text)}</pre></details>'
    )


def _text(value: Any) -> str:
    # An application's answer may hold control characters, which HTML does not allow.
    return escape("".join(c for c in str(value) if c in "\n\t" or (c >= " " and not "\x7f" <= c <= "\x9f")))


def _pretty(value: Any) -> str:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return value or "(empty)"
    return json.dumps(value, indent=2, ensure_ascii=False)


def _took(ms: int) -> str:
    return f"{ms} ms" if ms < 100 else f"{ms / 1000:.1f} s"


def _when(moment: datetime | None) -> str:
    return f"{moment.day} {moment:%B %Y, %H:%M} UTC" if moment else ""
