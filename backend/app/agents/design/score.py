"""The design readiness score.

Each category starts at 100 and loses points for every problem: 20 for high, 7 for medium, 2 for low. One
problem counts once however many places it affects. The total is the weighted average, and a design with an
open high-severity problem is never called ready.
"""

from app.agents.design.schema import CategoryScore, Item, Score, Section

WEIGHTS = {Section.accessibility: 35, Section.missing: 25, Section.consistency: 20, Section.layout: 20}
PENALTIES = {"high": 20, "medium": 7, "low": 2}


def score(items: list[Item], not_reviewed: set[Section]) -> Score:
    categories, points, weight = [], 0.0, 0
    for section, share in WEIGHTS.items():
        found = [i for i in items if i.section == section and i.severity]
        if section in not_reviewed and not found:
            categories.append(CategoryScore(section=section, score=None))
            continue
        value = max(0, 100 - sum(PENALTIES[i.severity] for i in found if i.severity))
        categories.append(CategoryScore(section=section, score=value))
        points, weight = points + value * share, weight + share
    total = round(points / weight) if weight else 0
    blocked = any(i.severity == "high" for i in items)
    if total < 60:
        verdict = "not_ready"
    else:
        verdict = "needs_work" if blocked or total < 85 else "ready"
    return Score(total=total, verdict=verdict, categories=categories)
