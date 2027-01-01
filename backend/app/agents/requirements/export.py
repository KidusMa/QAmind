from app.agents.requirements.engines import RULES_ENGINE
from app.agents.requirements.schema import Item, Report, Section

HEADINGS = {
    Section.ambiguities: "Ambiguities",
    Section.missing: "Missing requirements",
    Section.criteria: "Missing acceptance criteria",
    Section.risks: "Risks",
    Section.improvements: "Suggested improvements",
    Section.requirements: "Requirements",
    Section.rules: "Business rules",
    Section.actors: "Actors",
    Section.checklist: "Implementation checklist",
}


def to_markdown(title: str, engine: str, report: Report) -> str:
    source = "fixed rules, no AI model" if engine == RULES_ENGINE else engine
    out = [f"# Requirement analysis: {title}", f"Produced by QAMind ({source}).", report.summary]
    for section, heading in HEADINGS.items():
        items = [i for i in report.items if i.section == section]
        if items:
            out.append(f"## {heading}")
            out.append("\n".join(_checkbox(i) if section == Section.checklist else _entry(i) for i in items))
    return "\n\n".join(out) + "\n"


def _checkbox(item: Item) -> str:
    return f"- [ ] {item.title}" + (f" ({', '.join(item.refs)})" if item.refs else "")


def _entry(item: Item) -> str:
    facts = [item.severity] if item.severity else []
    facts += item.refs
    lines = [f"- **{item.id}: {item.title}**" + (f" ({', '.join(facts)})" if facts else "")]
    if item.detail and item.detail != item.title:
        lines.append(f"  {item.detail}")
    if item.question:
        lines.append(f"  Question: {item.question}")
    if item.suggestion:
        lines.append(f"  Suggested wording: {item.suggestion}")
    lines += [f"  - {p}" for p in item.points]
    if item.quote:
        note = "" if item.start is not None else " (this quote was not found in the document)"
        lines.append(f"  > {' '.join(item.quote.split())}{note}")
    return "\n\n".join([lines[0], *lines[1:]]) if len(lines) > 1 else lines[0]
