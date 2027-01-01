"""The parts of a review that need judgement, done with fixed rules when no model is configured.

It goes by the names of screens and layers and by English words on them. It never looks at the pictures.
"""

import re

from app.agents.design.schema import (
    STATE_LABELS,
    Conclusion,
    Item,
    Look,
    MissingState,
    ScreenNote,
    ScreenState,
    Section,
    Task,
    UiTest,
)
from app.agents.design.snapshot import Screen

_SIGNS = {
    ScreenState.loading: r"loading|skeleton|spinner|please wait|processing",
    ScreenState.empty: r"empty|no results|nothing (?:here|yet|found)|no \w+ yet",
    ScreenState.error: r"error|failed|failure|something went wrong|invalid|declined|try again",
    ScreenState.offline: r"offline|no (?:internet|connection)|connection lost",
    ScreenState.success: r"success(?:ful(?:ly)?)?|confirmed|done|completed?|sent",
    ScreenState.timeout: r"time(?:d)? ?out|taking longer",
    ScreenState.session_expired: r"session (?:has )?(?:expired|ended)|signed out|log ?in again|sign in again",
    ScreenState.permission_denied: r"permission|access denied|not allowed|no access|unauthori[sz]ed",
}
_ADVICE = {
    ScreenState.loading: ("medium", "Data takes time to arrive, and an unchanged screen looks broken.", "Show a skeleton or progress, and stop a second tap on the main action."),
    ScreenState.empty: ("medium", "Someone new has no data yet, and a filter can match nothing.", "Say why it is empty and offer the next step."),
    ScreenState.error: ("high", "Requests fail and people type wrong values.", "Say what went wrong in plain words, keep what was entered, and offer a way forward."),
    ScreenState.offline: ("low", "Phones lose their connection.", "Say that there is no connection, and what still works."),
    ScreenState.success: ("medium", "People need to know that their action worked.", "Confirm what happened, and offer the next step."),
    ScreenState.timeout: ("low", "A slow service can leave people unsure whether their action went through.", "Say whether it is safe to try again."),
    ScreenState.session_expired: ("low", "People come back to a screen after signing out automatically.", "Ask them to sign in again and bring them back to the same place."),
    ScreenState.permission_denied: ("low", "Not everyone may see or do everything.", "Say what is not allowed and whom to ask."),
}  # fmt: skip


def look(screens: list[tuple[int, Screen]]) -> Look:
    notes = []
    for number, screen in screens:
        words = " ".join([screen.name, *(x.text or x.name for x in screen.layers)])
        states = [s for s, signs in _SIGNS.items() if re.search(rf"\b(?:{signs})\b", words, re.I)]
        notes.append(ScreenNote(screen=number, purpose="", states=states))
    return Look(screens=notes, observations=[])


def conclude(screens: list[tuple[int, Screen]], notes: list[ScreenNote], items: list[Item]) -> Conclusion:
    shown = {s for n in notes for s in n.states}
    missing = [
        MissingState(
            state=state,
            title=f"No {STATE_LABELS[state].lower()} state",
            reason=reason,
            design=design,
            severity=severity,
            screens=[],
        )
        for state, (severity, reason, design) in _ADVICE.items()
        if state not in shown
    ]
    problems = sum(1 for i in items if i.severity)
    return Conclusion(
        summary=f"{len(screens)} screens were checked against fixed rules, which found "
        f"{problems + len(missing)} problems.",
        missing_states=missing,
        missing_parts=[],
        test_cases=[t for number, screen in screens for t in _tests(number, screen)],
        checklist=[
            Task(task=f"Resolve before building: {i.title}", screens=sorted({p.screen for p in i.places}))
            for i in items
            if i.severity == "high" and i.section != Section.missing
        ]
        + [Task(task=f"Build “{s.name}” and compare it with the design", screens=[n]) for n, s in screens],
    )


def _tests(number: int, screen: Screen) -> list[UiTest]:
    opened = [f"“{screen.name}” is open"]
    result = [
        UiTest(
            title=f"“{screen.name}” matches the design",
            category="visual",
            preconditions=[f"The window is {screen.width:g} × {screen.height:g} px"],
            steps=[f"Open “{screen.name}”", "Compare it with the design"],
            expected="Layout, text, colours and spacing are the same.",
            screens=[number],
        )
    ]
    if any(x.control for x in screen.layers):
        result.append(
            UiTest(
                title=f"“{screen.name}” works with a keyboard",
                category="accessibility",
                preconditions=opened,
                steps=["Press Tab until every control has had focus", "Press Enter or Space on each control"],
                expected="Focus is always visible, follows the reading order, and every control works.",
                screens=[number],
            )
        )
    if fields := [x.name for x in screen.layers if x.field]:
        result.append(
            UiTest(
                title=f"“{screen.name}” rejects missing input",
                category="negative",
                preconditions=opened,
                steps=[f"Leave these empty: {', '.join(fields)}", "Use the main action"],
                expected="Nothing is submitted, and each empty field says what is needed.",
                screens=[number],
            )
        )
    return result
