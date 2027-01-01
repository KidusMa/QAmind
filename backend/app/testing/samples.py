"""Sample test cases: what they hold, and how to read them from a spreadsheet.

A sample is a test of the project that somebody marked. The Test Case Generator writes new cases in its style.
"""

import csv
import io
import re

from pydantic import BaseModel

from app.testing.cases import Category, Datum, Priority

MAX_SAMPLES = 10

_NUMBER = re.compile(r"^\s*(?:step\s*)?\d{1,3}\s*[.):]\s+", re.I)
_BULLET = re.compile(r"^\s*[-*•●]\s+")
_DATA_HEADING = re.compile(r"^\s*test data\s*:?\s*$", re.I)

_COLUMNS = {
    "priority": ("priority", "severity"),
    "title": ("testscenario", "scenario", "title", "testcase", "testcasetitle", "testcasename", "testtitle", "name"),
    "description": ("description", "descriptions", "testdescription", "objective", "summary"),
    "preconditions": ("precondition", "preconditions", "prerequisite", "prerequisites"),
    "steps": ("teststeps", "teststep", "steps", "step", "stepstoreproduce", "procedure"),
    "test_data": ("testdata", "data", "input", "inputdata"),
    "expected": ("expectedresult", "expectedresults", "expected", "expectedoutcome"),
    "category": ("category", "type", "testtype"),
    # Not part of a sample, but a table that has it is still understood.
    "ignored": ("actualresult", "actualresults", "actual", "status", "comments", "remarks", "testcaseid", "id", "tcid", "no"),
}  # fmt: skip
_AGREED = ["priority", "title", "description", "preconditions", "steps", "expected", "ignored"]
_PRIORITIES: dict[str, Priority] = {
    "critical": "high", "highest": "high", "high": "high", "p0": "high", "p1": "high", "major": "high",
    "medium": "medium", "normal": "medium", "p2": "medium",
    "low": "low", "lowest": "low", "minor": "low", "p3": "low", "p4": "low",
}  # fmt: skip


class Sample(BaseModel):
    title: str
    description: str = ""
    category: Category = Category.functional
    priority: Priority = "medium"
    preconditions: list[str] = []
    steps: list[str] = []
    test_data: list[Datum] = []
    expected: str = ""


def unnumbered(line: str) -> str:
    """Without its number, because the page and the exports number the steps themselves."""
    return _NUMBER.sub("", line).strip()


def read_table(text: str) -> list[Sample]:
    """Samples from cells copied out of a spreadsheet, or from a CSV file. Raises ValueError with what to change."""
    rows = _rows(text)
    if not rows:
        raise ValueError("Paste at least one test case.")
    columns = [_column(cell) for cell in rows[0]]
    if "title" in columns and "steps" in columns:
        rows = rows[1:]
        if not rows:
            raise ValueError("There are only column names here. Copy the rows below them too.")
    elif len(rows[0]) in (6, 7):
        columns = _AGREED  # the rows alone, without the column names
    else:
        raise ValueError(
            "The columns are not clear. Copy the row with the column names too. It needs at least "
            "Test Scenario and Test Steps."
        )
    merged: list[dict[str, str]] = []
    for row in rows:
        cells = {name: "" for name in _COLUMNS}
        for name, cell in zip(columns, row, strict=False):
            if name and name != "ignored" and cell.strip():
                cells[name] = f"{cells[name]}\n{cell.strip()}".strip()
        if not any(cells.values()):
            continue
        if cells["title"]:
            merged.append(cells)
        elif merged:  # some templates give each step its own row
            for name in ("description", "preconditions", "steps", "test_data", "expected"):
                merged[-1][name] = f"{merged[-1][name]}\n{cells[name]}".strip()
        else:
            raise ValueError("The first row has no Test Scenario.")
    samples = [_sample(cells) for cells in merged]
    for s in samples:
        if not s.steps or not s.expected:
            missing = "Test Steps" if not s.steps else "Expected Result"
            raise ValueError(f"“{s.title[:80]}” has no {missing}. A sample needs both.")
    return samples


def _rows(text: str) -> list[list[str]]:
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    first = text.split("\n", 1)[0]
    delimiter = "\t" if "\t" in text else ";" if first.count(";") > first.count(",") else ","
    try:
        rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    except csv.Error as exc:
        raise ValueError(
            "This could not be read as a table. Copy the cells from your spreadsheet again."
        ) from exc
    return [r for r in rows if any(c.strip() for c in r)]


def _column(cell: str) -> str:
    key = re.sub(r"[^a-z]", "", cell.lower())
    return next((name for name, keys in _COLUMNS.items() if key in keys), "")


def _lines(text: str) -> list[str]:
    """The entries of a cell: its lines, or “1. One 2. Two” on a single line."""
    if "\n" not in text and re.match(r"\s*1[.)]\s", text):
        found = [text]
        for n in range(2, 100):
            parts = re.split(rf"\s+(?={n}[.)]\s)", found[-1], maxsplit=1)
            if len(parts) == 1:
                break
            found[-1:] = parts
        return [t for f in found if (t := unnumbered(f))]
    return [t for line in text.split("\n") if (t := _BULLET.sub("", unnumbered(line)).strip())]


def _sample(cells: dict[str, str]) -> Sample:
    steps, data = _lines(cells["steps"]), _lines(cells["test_data"])
    for n, line in enumerate(steps):
        if _DATA_HEADING.match(line):  # as in our own spreadsheet
            steps, data = steps[:n], steps[n + 1 :] + data
            break
    pairs = []
    for line in data:
        name, separator, value = re.sub(r"\s=\s", ": ", line, count=1).partition(":")
        pairs.append(
            Datum(name=name.strip(), value=value.strip()) if separator else Datum(name="Value", value=line)
        )
    category = re.sub(r"[^a-z]", "", cells["category"].lower())
    return Sample(
        title=" ".join(cells["title"].split())[:300],
        description=cells["description"],
        category=Category(category) if category in set(Category) else Category.functional,
        priority=_PRIORITIES.get(cells["priority"].strip().lower(), "medium"),
        preconditions=_lines(cells["preconditions"]),
        steps=steps,
        test_data=pairs,
        expected=cells["expected"],
    )
