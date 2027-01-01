from app.agents.design.engines import RULES_ENGINE
from app.agents.design.schema import STATE_LABELS, DesignReport, Item, Section

HEADINGS = {
    Section.accessibility: "Accessibility",
    Section.consistency: "Consistency",
    Section.layout: "Layout and content",
    Section.missing: "Missing states and components",
    Section.tests: "UI test cases",
    Section.checklist: "Implementation checklist",
}
VERDICTS = {"ready": "Ready to build", "needs_work": "Needs work", "not_ready": "Not ready"}
_STATUS = {"shown": "shown", "missing": "missing", "not_needed": "not reported as needed"}


def to_markdown(title: str, engine: str, report: DesignReport) -> str:
    source = "fixed rules, no AI model" if engine == RULES_ENGINE else engine
    score = report.score
    out = [
        f"# Design review: {title}",
        f"Produced by QAMind ({source}).",
        f"**Readiness: {score.total} of 100. {VERDICTS[score.verdict]}.**",
        report.summary,
        "| Category | Score |\n| --- | --- |\n"
        + "\n".join(
            f"| {'Completeness' if c.section == Section.missing else HEADINGS[c.section]} | {'not reviewed' if c.score is None else c.score} |"
            for c in score.categories
        ),
        "## Screens",
        "\n".join(
            f"{s.number}. {s.name} ({s.width:g} × {s.height:g} px)" + (f": {s.purpose}" if s.purpose else "")
            for s in report.screens
        ),
        "## States",
        "\n".join(f"- {STATE_LABELS[s.state]}: {_STATUS[s.status]}" for s in report.states),
    ]
    for section, heading in HEADINGS.items():
        items = [i for i in report.items if i.section == section]
        if items:
            out += [f"## {heading}", *map(_entry, items)] if section != Section.checklist else [
                f"## {heading}", "\n".join(f"- [ ] {i.title}{_where(i)}" for i in items)
            ]  # fmt: skip
    if report.notes:
        out += ["## What was not checked", "\n".join(f"- {n}" for n in report.notes)]
    return "\n\n".join(out) + "\n"


def _where(item: Item) -> str:
    numbers = sorted({p.screen for p in item.places})
    if not numbers:
        return ""
    return f" (screen{'s' if len(numbers) > 1 else ''} {', '.join(map(str, numbers))})"


def _entry(item: Item) -> str:
    facts = ", ".join(x for x in (item.severity, item.category.replace("_", " "), item.standard) if x)
    parts = [f"### {item.id}: {item.title}", f"{facts}{_where(item)}".strip()]
    if item.detail:
        parts.append(item.detail)
    if item.suggestion:
        parts.append(f"Suggestion: {item.suggestion}")
    if item.preconditions:
        parts.append("Before you start:\n" + "\n".join(f"- {p}" for p in item.preconditions))
    if item.steps:
        parts.append("\n".join(f"{n}. {s}" for n, s in enumerate(item.steps, 1)))
    if item.expected:
        parts.append(f"Expected: {item.expected}")
    labels = [p.label for p in item.places if p.label]
    if labels:
        more = item.place_count - len(labels)
        parts.append("\n".join(f"- {x}" for x in labels) + (f"\n- and {more} more" if more > 0 else ""))
    return "\n\n".join(p for p in parts if p)
