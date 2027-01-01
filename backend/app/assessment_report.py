"""The report on a performance test, a security scan, a visual comparison or a release as one HTML file.

Like the report on a test run, it holds everything it shows, loads nothing, and escapes every value.
"""

from base64 import b64encode
from datetime import datetime
from typing import Any

from app import storage
from app.agents.performance.rules import NAMES as KINDS
from app.agents.performance.rules import ms
from app.agents.sign_off.rules import VERDICTS
from app.models import Agent, Assessment
from app.testing.report import _STYLE, _block, _text, _when

_MORE_STYLE = """
.go, .ok, .passed { --tone: var(--passed); } .no_go, .critical, .high, .problem, .failed { --tone: var(--failed); }
.conditions, .medium, .warning { --tone: var(--blocked); }
.low, .info, .not_checked, .missing, .none { --tone: var(--soft); }
.verdict { color: var(--tone); font-size: 2rem; font-weight: 700; line-height: 1.1; }
.summary p + p { margin-top: .75rem; }
.item { margin-top: .5rem; padding: .9rem 1rem; border-left: 4px solid var(--tone); break-inside: avoid; }
.item p { margin-top: .35rem; overflow-wrap: anywhere; } .item ul { margin: .35rem 0 0; padding-left: 1.2rem; }
.scroll { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; background: #fff; font-variant-numeric: tabular-nums; }
th, td { padding: .5rem .75rem; border: 1px solid var(--line); text-align: left; vertical-align: top; }
th { background: var(--code); font-size: .85rem; } td.n, th.n { text-align: right; }
.pair { display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; align-items: start; }
figure { margin: 0; } figcaption { margin-bottom: .35rem; color: var(--soft); }
.shot { position: relative; border: 1px solid var(--line); } .shot img { display: block; width: 100%; }
.shot i { position: absolute; outline: 2px solid var(--tone); outline-offset: 2px; }
.shot b { position: absolute; left: 100%; top: -.6rem; margin-left: 3px; padding: 0 .3rem; border-radius: .3rem;
  background: var(--tone); color: #fff; font: 700 .7rem/1.2rem system-ui, sans-serif; }
ul.notes { margin: 0; padding-left: 1.2rem; }
"""
_STATES = {
    "passed": "Met", "warning": "Gaps", "failed": "Not met", "missing": "No evidence",
    "ok": "Nothing found", "problem": "Problems", "not_checked": "Not checked",
}  # fmt: skip


def to_html(row: Assessment, project: str, address: str) -> str:
    """`address` is the page of this report in QAMind."""
    result = row.analysis.result or {}
    title, body = {
        Agent.performance: _performance,
        Agent.security: _security,
        Agent.sign_off: _sign_off,
        Agent.visual: _visual,
    }[Agent(row.agent)](row, result)
    facts = {
        "Project": project,
        "Started": _when(row.created_at),
        "Finished": _when(row.analysis.finished_at),
    }
    if notes := result.get("notes"):
        body += (
            f'<h2>Good to know</h2><ul class="notes">{"".join(f"<li>{_text(n)}</li>" for n in notes)}</ul>'
        )
    listed = "".join(f"<dt>{k}</dt><dd>{_text(v)}</dd>" for k, v in facts.items() if v)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_text(f"{title}, {project}")}</title>
<style>{_STYLE}{_MORE_STYLE}</style>
</head>
<body>
<main>
<h1>{_text(title)}</h1>
{body.replace("<!--facts-->", f"<dl>{listed}</dl>", 1)}
<footer class="soft"><a href="{_text(address)}">Open this in QAMind</a></footer>
</main>
</body>
</html>
"""


def _head(verdict: str, tone: str, summary: str) -> str:
    return (
        f'<section class="box summary" aria-label="Result"><p class="verdict {tone}">{_text(verdict)}</p>'
        f"<p>{_text(summary)}</p><!--facts--></section>"
    )


def _table(head: list[str], rows: list[list[Any]], numbers_from: int = 1) -> str:
    def cells(tag: str, values: list[Any]) -> str:
        return "".join(
            f"<{tag}{' class="n"' if n >= numbers_from else ''}>{_text(v)}</{tag}>"
            for n, v in enumerate(values)
        )

    lines = "".join(f"<tr>{cells('td', r)}</tr>" for r in rows)
    return f'<div class="scroll"><table><thead><tr>{cells("th", head)}</tr></thead><tbody>{lines}</tbody></table></div>'


def _findings(findings: list[dict[str, Any]]) -> str:
    if not findings:
        return "<h2>Findings</h2><p>None.</p>"
    items = []
    for f in findings:
        facts = ", ".join(filter(None, (f["place"], f["category"], f["weakness"])))
        items.append(
            f'<div class="box item {_text(f["severity"])}"><span class="label">{_text(f["severity"].capitalize())}'
            f'</span><span class="name">{_text(f["title"])}</span><p class="soft">{_text(facts)}</p>'
            f"<p>{_text(f['detail'])}</p>"
            + (_block("Evidence", f["evidence"]) if f["evidence"] else "")
            + (f"<p><b>What to do:</b> {_text(f['recommendation'])}</p>" if f["recommendation"] else "")
            + "</div>"
        )
    return f"<h2>{len(findings)} {'finding' if len(findings) == 1 else 'findings'}</h2>{''.join(items)}"


def _performance(row: Assessment, r: dict[str, Any]) -> tuple[str, str]:
    good = r["verdict"] == "passed"
    body = _head("Within the limits" if good else "Outside the limits", r["verdict"], r["summary"])
    stages = r["measured"]["stages"]
    head = ["Stage", "Users", "Seconds", "Requests/s", "Half within", "95% within", "99% within", "Errors"]
    body += "<h2>Measurements</h2>" + _table(
        head,
        [
            [
                s["name"].capitalize(), s["users"], round(s["seconds"]), f"{s['rps']:g}",
                *(ms(s["stats"][p]) for p in ("p50", "p95", "p99")), f"{s['stats']['error_rate']:g}%",
            ]
            for s in stages
        ],
    )  # fmt: skip
    main = stages[r["main"]]
    if main["requests"]:
        body += "<h2>Requests</h2>" + _table(
            ["Request", "Sent", "Half within", "95% within", "Errors"],
            [
                [name, s["count"], ms(s["p50"]), ms(s["p95"]), f"{s['error_rate']:g}%"]
                for name, s in sorted(main["requests"].items(), key=lambda i: -i[1]["p95"])
            ],
        )
    limits = r["limits"]
    body += f'<p class="soft">Limits: 95% of the answers within {ms(limits["p95_ms"])}, and at most '
    body += f"{limits['error_rate']:g}% errors.</p>"
    return f"{KINDS[r['kind']]} {row.number}", body + _findings(r["findings"])


def _security(row: Assessment, r: dict[str, Any]) -> tuple[str, str]:
    total = sum(r["counts"].values())
    worst = next((s for s in ("critical", "high", "medium", "low", "info") if r["counts"].get(s)), "ok")
    body = _head(f"{total} {'finding' if total == 1 else 'findings'}", worst, r["summary"])
    body += "<h2>OWASP Top 10 (2025)</h2>"
    for c in r["owasp"]:
        checks = "".join(f"<li>{_text(x['title'])}: {_text(_STATES[x['state']].lower())}. {_text(x['detail'])}</li>"
                         for x in c["checks"])  # fmt: skip
        body += (
            f'<div class="box item {c["state"]}"><span class="label">{_STATES[c["state"]]}</span>'
            f'<span class="name">{c["code"]} {_text(c["name"])}</span><ul>{checks}</ul></div>'
        )
    return f"Security scan {row.number}", body + _findings(r["findings"])


def _visual(row: Assessment, r: dict[str, Any]) -> tuple[str, str]:
    good = r["verdict"] == "passed"
    body = _head("Matches the design" if good else "Differs from the design", r["verdict"], r["summary"])
    numbered = [f | {"title": f"{n}. {f['title']}"} for n, f in enumerate(r["findings"], 1)]
    for at, s in enumerate(r["screens"]):
        body += f"<h2>{_text(s['name'])}</h2><div class='pair'>"
        design = f"{row.project_id}/designs/{row.settings['design_id']}/{s['image']}" if s["image"] else None
        for side, name, key, height in (
            ("design", "Design", design, s["height"]),
            ("page", "Application", f"{row.folder}{s['number']}.png", s["page_height"]),
        ):
            body += f"<figure><figcaption>{name}</figcaption>{_shot(key, r['findings'], at, side, s['width'], height)}</figure>"
        body += "</div>"
    return f"Visual comparison {row.number}", body + _findings(numbered)


def _shot(
    key: str | None, findings: list[dict[str, Any]], at: int, side: str, width: float, height: float
) -> str:
    try:
        data = storage.get(key) if key else b""
    except storage.NotFound:
        data = b""
    if not data:
        return '<p class="soft">There is no picture.</p>'
    kind = "png" if data.startswith(b"\x89PNG") else "webp" if data[8:12] == b"WEBP" else "jpeg"
    marks = "".join(
        f'<i class="{f["severity"]}" style="left:{x / width:.3%};top:{y / height:.3%};width:{w / width:.3%};'
        f'height:{h / height:.3%}"><b>{n}</b></i>'
        for n, f in enumerate(findings, 1)
        for spot in f["spots"]
        if spot["screen"] == at and spot[side]
        for x, y, w, h in (spot[side],)
    )
    return f'<div class="shot"><img alt="" src="data:image/{kind};base64,{b64encode(data).decode()}">{marks}</div>'


def _sign_off(row: Assessment, r: dict[str, Any]) -> tuple[str, str]:
    body = _head(VERDICTS[r["verdict"]], r["verdict"], r["summary"])
    if d := row.decision:
        body += (
            f'<h2>Decision</h2><div class="box item {"go" if d["approved"] else "no_go"}"><span class="name">'
            f"{'Approved' if d['approved'] else 'Not approved'}</span> by {_text(d['by'])}, "
            f"{_when(datetime.fromisoformat(d['at']))}<p>{_text(d['note'])}</p></div>"
        )
    else:
        body += '<h2>Decision</h2><p>Nobody has decided yet. This is a recommendation.</p>'  # fmt: skip
    for title, listed, tone in (
        ("What blocks the release", r["blockers"], "no_go"),
        ("Conditions", r["conditions"], "conditions"),
    ):
        if listed:
            body += f"<h2>{title}</h2>" + "".join(
                f'<div class="box item {tone}"><span class="name">{_text(c["title"])}</span>'
                + (f"<p><b>What to do:</b> {_text(c['action'])}</p>" if c["action"] else "")
                + "</div>"
                for c in listed
            )
    gates = {g["area"]: g for g in r["gates"]}
    body += "<h2>Evidence</h2>"
    for e in r["evidence"]:
        facts = [*e["facts"], *e["problems"]]
        required = "Required" if gates[e["area"]]["required"] else "Not required"
        source = f". From: {', '.join(e['agents'])}" if e["agents"] else ""
        when = f", {_when(datetime.fromisoformat(e['at']))}" if e["at"] else ""
        body += (
            f'<div class="box item {e["state"]}"><span class="label">{_STATES[e["state"]]}</span>'
            f'<span class="name">{_text(e["title"])}</span><p class="soft">{required}{_text(source)}{when}</p>'
            f"<p>{_text(e['detail'])}</p>"
            + (f"<ul>{''.join(f'<li>{_text(f)}</li>' for f in facts)}</ul>" if facts else "")
            + "</div>"
        )
    if r["accepted"]:
        listed = "".join(f"<li>{_text(a)}</li>" for a in r["accepted"])
        body += f'<h2>Findings that a person called wrong</h2><ul class="notes">{listed}</ul>'
    s = r["settings"]
    body += "<h2>What this project asks for</h2>" + _table(
        ["Quality gate", "Value"],
        [
            ["Tests passed", f"at least {r['pass_rate']}%"],
            ["No open bug from this severity up", r["bug_severity"]],
            ["95% of the answers under load", f"within {ms(s['p95_ms'])}"],
            ["Errors under load", f"at most {s['error_rate']:g}%"],
            ["No security finding from this severity up", s["security_severity"]],
            ["Accessibility of the designs", f"at least {s['accessibility']} of 100"],
            ["Requirements with a test", f"at least {s['coverage']}%"],
            ["Age of the evidence", f"at most {s['max_age_days']} days"],
        ],
    )
    return f"Release sign-off: {row.title}", body
