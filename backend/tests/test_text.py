import io

import docx
import pytest

from app.agents.requirements import rules
from app.agents.requirements.graph import build_report
from app.agents.requirements.grounding import SourceText
from app.errors import PermanentError
from app.knowledge import split
from app.parsing import extract_text


def test_split_offsets_point_at_the_source_and_cover_all_of_it():
    text = "\n\n".join(f"Paragraph {n}. " + "word " * 90 for n in range(12))
    chunks = split(text, 1200, 200)
    assert all(text[c.start : c.end] == c.text for c in chunks)
    assert all(len(c.text) <= 1200 for c in chunks)
    assert chunks[0].start == 0 and chunks[-1].end == len(text)
    assert all(later.start <= earlier.end for earlier, later in zip(chunks, chunks[1:], strict=False))


@pytest.mark.parametrize("text", ["x" * 5000, "word " * 2000, "a\n\n" * 900])
def test_split_always_finishes_without_gaps(text):
    chunks = split(text, 1200, 200)
    assert chunks[-1].end == len(text)
    assert all(later.start <= earlier.end for earlier, later in zip(chunks, chunks[1:], strict=False))


def test_word_headings_lists_and_tables_keep_their_order():
    document = docx.Document()
    document.add_heading("Limits", 2)
    document.add_paragraph("Transfers are limited.")
    document.add_paragraph("Daily", style="List Bullet")
    table = document.add_table(1, 2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Daily", "5,000"
    buffer = io.BytesIO()
    document.save(buffer)
    assert (
        extract_text(buffer.getvalue(), "docx")
        == "## Limits\n\nTransfers are limited.\n- Daily\nDaily | 5,000"
    )


@pytest.mark.parametrize("kind", ["pdf", "docx"])
def test_damaged_files_give_a_readable_error(kind):
    with pytest.raises(PermanentError, match="could not be read"):
        extract_text(b"not really a file", kind)


def test_text_encodings():
    assert extract_text("caf\u00e9".encode("utf-16"), "txt") == "caf\u00e9"
    assert extract_text("caf\u00e9".encode("cp1252"), "txt") == "caf\u00e9"


def test_quotes_are_found_despite_spacing_and_typography():
    text = "Intro.\nThe  system \u201cmust\u201d\nblock transfers \u2014 always. End"
    start, end = SourceText(text).find('the system "must" block transfers - always.')
    assert text[start:end] == "The  system \u201cmust\u201d\nblock transfers \u2014 always."
    assert SourceText(text).find("the system may allow transfers") is None
    assert SourceText(text).find("") is None


SPEC = """# Transfers
As a customer, I want to send money to a saved payee.

Acceptance criteria:
- Given a saved payee, when I confirm, then the money is sent
- The payee receives a notification

The system must reject transfers above 5,000 EUR per day.
The confirmation page should load quickly.
Customers must enter their password again.
Refund rules: TBD
"""


def test_rules_analysis():
    extraction = rules.extract("Transfers", SPEC)
    review = rules.review(SPEC, extraction)
    report = build_report(SPEC, extraction, review)
    by_section: dict = {}
    for item in report.items:
        by_section.setdefault(item.section, []).append(item)

    assert len(by_section["requirements"]) == 4
    assert len(by_section["requirements"][0].points) == 2
    assert [a.title for a in by_section["actors"]] == ["Customer"]
    assert [r.title for r in by_section["rules"]] == [
        "The system must reject transfers above 5,000 EUR per day."
    ]
    assert [a.title for a in by_section["ambiguities"]] == ["\u201cquickly\u201d is not defined"]
    assert by_section["ambiguities"][0].refs == ["REQ-3"]
    assert {r.title for r in by_section["risks"]} == {
        "Open decision in the text",
        "Sensitive data without protection",
    }
    assert [c.refs for c in by_section["criteria"]] == [["REQ-2"], ["REQ-3"], ["REQ-4"]]
    assert by_section["improvements"][0].suggestion == "The confirmation page must load quickly."
    assert "Accessibility" in {g.title for g in by_section["missing"]}
    assert all(i.start is not None for i in report.items if i.quote)
