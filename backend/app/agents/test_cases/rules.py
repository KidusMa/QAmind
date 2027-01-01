"""Test cases from fixed rules, for when no model is configured. They come from the wording, one by one."""

import re

from app.agents.design.schema import DesignReport, Item
from app.agents.requirements import rules as requirement_rules
from app.agents.requirements.graph import build_report
from app.agents.requirements.schema import Report, Section
from app.agents.test_cases.schema import WrittenCase
from app.testing.cases import Category

_LIMIT = re.compile(
    r"\b(more than|at most|at least|up to|maximum(?: of)?|minimum(?: of)?|no more than|less than|fewer than|longer than|shorter than"
    r"|above|below|over|under|exceeds?|exceeding|within)\s+"
    r"(\d(?:[\d.,]*\d)?(?:\s?(?:%|[A-Z]{3}|seconds?|minutes?|hours?|days?|characters?|MB))?)",
    re.I,
)


def extract(title: str, text: str) -> Report:
    """What the requirements agent's fixed rules find, for a document that was not analyzed yet."""
    extraction = requirement_rules.extract(title, text)
    return build_report(text, extraction, requirement_rules.review(text, extraction))


def from_requirements(report: Report) -> list[WrittenCase]:
    cases = []
    for item in (i for i in report.items if i.section in {Section.requirements, Section.rules}):
        statement = item.detail or item.title
        refs = [item.id]
        cases.append(
            _case(
                f"Works as stated: {item.title}",
                Category.functional,
                "high" if item.section == Section.rules else "medium",
                ["Do what the requirement describes, with valid values"],
                "; ".join(item.points) or statement,
                refs,
                statement,
            )
        )
        for word, value in _LIMIT.findall(statement):
            cases.append(
                _case(
                    f"Limit “{word.lower()} {value.strip()}”: {item.title}",
                    Category.boundary,
                    "high",
                    [
                        f"Try a value just below {value}",
                        f"Try exactly {value}",
                        f"Try a value just above {value}",
                    ],
                    f"Only values that respect this are accepted: {statement}",
                    refs,
                    statement,
                )
            )
        if re.search(r"\b(must|shall) (not|only)|cannot|unless|only\b", statement, re.I):
            cases.append(
                _case(
                    f"Is refused when not allowed: {item.title}",
                    Category.negative,
                    "high",
                    ["Try what the rule forbids"],
                    f"It is refused with a clear message, and nothing changes. The rule: {statement}",
                    refs,
                    statement,
                )
            )
    return cases


def from_design(report: DesignReport) -> list[WrittenCase]:
    known = set(Category)
    return [
        WrittenCase(
            title=i.title,
            description=_screens(report, i),
            category=Category(i.category) if i.category in known else Category.functional,
            priority="medium",
            preconditions=i.preconditions,
            steps=i.steps,
            test_data=[],
            expected=i.expected,
            requirement_ids=[],
            browser=False,
        )
        for i in report.items
        if i.section == "tests"
    ]


def _screens(report: DesignReport, item: Item) -> str:
    numbers = {p.screen for p in item.places}
    names = [f"“{s.name}”" for s in report.screens if s.number in numbers]
    return f"Checks {', '.join(names)} in the design." if names else ""


def _case(title, category, priority, steps, expected, refs, description) -> WrittenCase:
    return WrittenCase(
        title=title,
        description=description,
        category=category,
        priority=priority,
        preconditions=[],
        steps=steps,
        test_data=[],
        expected=expected,
        requirement_ids=refs,
        browser=False,
    )
