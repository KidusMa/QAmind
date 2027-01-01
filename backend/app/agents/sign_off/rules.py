"""From evidence to a recommendation. Fixed rules on purpose: the same evidence always gives the same answer, and every
answer names its reasons. No model has a say in it."""

from app.agents.sign_off.schema import Condition, Evidence, Gate, Gates, SignOffReport, Verdict

VERDICTS: dict[Verdict, str] = {"go": "GO", "conditions": "GO WITH CONDITIONS", "no_go": "NO-GO"}


def judge(e: Evidence, required: bool) -> Gate:
    """What one area means for the release.

    A required area blocks when it failed or when nobody looked. Any other problem or gap is a condition.
    """
    if e.state == "passed":
        effect, reason = "none", e.detail
    elif required and (e.state == "failed" or (e.state == "missing" and e.blocks_when_missing)):
        effect, reason = "blocks", e.detail
    else:
        effect, reason = "condition", e.detail
    return Gate(area=e.area, title=e.title, required=required, state=e.state, effect=effect, reason=reason)  # type: ignore[arg-type]


def decide(
    evidence: list[Evidence],
    settings: Gates,
    pass_rate: int,
    bug_severity: str,
    accepted: list[str],
    change: str | None,
) -> SignOffReport:
    gates = [judge(e, e.area in settings.required) for e in evidence]
    by_area = {e.area: e for e in evidence}

    def listed(effect: str) -> list[Condition]:
        return [
            Condition(title=f"{g.title}: {g.reason}", action=by_area[g.area].action, area=g.area)
            for g in gates
            if g.effect == effect
        ]

    blockers, conditions = listed("blocks"), listed("condition")
    verdict: Verdict = "no_go" if blockers else "conditions" if conditions else "go"
    known = sum(e.state != "missing" for e in evidence)
    return SignOffReport(
        verdict=verdict,
        summary=_summary(verdict, gates, known),
        gates=gates,
        evidence=evidence,
        blockers=blockers,
        conditions=conditions,
        known=known,
        settings=settings,
        pass_rate=pass_rate,
        bug_severity=bug_severity,
        accepted=accepted,
        change=change,
    )


def _names(gates: list[Gate]) -> str:
    names = [g.title[0].lower() + g.title[1:] if not g.title.startswith("API") else g.title for g in gates]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _summary(verdict: Verdict, gates: list[Gate], known: int) -> str:
    failed = [g for g in gates if g.effect == "blocks" and g.state == "failed"]
    unseen = [g for g in gates if g.effect == "blocks" and g.state == "missing"]
    open_ = [g for g in gates if g.effect == "condition"]
    parts = []
    if failed:
        parts.append(f"Don't release this yet. Required and not met: {_names(failed)}.")
    if unseen:
        start = "" if failed else "Don't release this yet. "
        parts.append(f"{start}Required, but nobody looked at it: {_names(unseen)}.")
    if verdict == "conditions":
        parts.append(f"Everything required is met. Agree on what is open first: {_names(open_)}.")
    if verdict == "go":
        parts.append("Everything that this project asks for is met, and nothing is open.")
    parts.append(f"There is evidence for {known} of {len(gates)} areas.")
    return " ".join(parts)
