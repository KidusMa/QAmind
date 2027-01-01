import io

import docx
import pytest

from app import llm, tasks
from app.agents.requirements.schema import Extraction, Review, Summary
from app.agents.test_cases.schema import Automated, Written
from app.config import get_settings
from app.parsing import _large_print, extract_text
from app.splitting import LIMIT, Outline, content, split_document
from tests.test_testing import written


def words(n, topic="transfer"):
    return " ".join(f"The {topic} must be stored within {i} seconds." for i in range(n))


def check(text, parts, limit=LIMIT):
    assert "".join(text[p.start : p.end] for p in parts) == text, "nothing may be lost, repeated or moved"
    assert all(p.character_count == len(content(p, text)) < limit * 0.97 for p in parts)
    assert [p.sequence for p in parts] == [f"{n} of {len(parts)}" for n in range(1, len(parts) + 1)]


def headings(text, **kind):
    return [h.title for h in Outline(text, "Spec", **kind).headings]


def test_a_short_document_is_not_split():
    assert split_document("# A\n\n" + "x" * 30_000, "Spec") == []


def test_whole_sections_stay_together_and_long_ones_split_at_their_subsections():
    text = f"# Bank\n\nAll about it.\n\n## Accounts\n\n{words(300)}\n\n## Cards\n\n{words(300)}\n\n## Payments\n\n{words(20)}"
    text += (
        "".join(f"\n\n### Kind {n}\n\n{words(250)}" for n in range(1, 6)) + f"\n\n## Reports\n\n{words(500)}"
    )
    parts = split_document(text, "bank.md", document_id="doc")
    check(text, parts)
    assert [(p.section_title, p.subsection_title) for p in parts] == [
        ("Accounts \u2013 Cards", None),
        ("Payments", "Kind 1 \u2013 Kind 3"),
        ("Payments", "Kind 4 \u2013 Kind 5"),
        ("Reports", None),
    ]
    first = parts[1]
    assert first.chunk_id == "doc-002" and first.document_name == "bank.md" and first.main_title == "Bank"
    assert first.headings == ["Payments", "Kind 1", "Kind 2", "Kind 3"]
    assert first.context == (
        "Part 2 of 4 of the document \u201cbank.md\u201d.\nTitle: Bank\nSection: Payments > Kind 1 \u2013 Kind 3"
    )


def test_without_subsections_paragraphs_then_sentences():
    paragraphs = "\n\n".join(words(40, f"topic {n}") for n in range(60))
    text = f"1. Scope\n{paragraphs}\n2. Rules\n{words(2000)}"
    parts = split_document(text, "Spec")
    check(text, parts)
    scope = [p for p in parts if p.section_title == "1. Scope"]
    rules = [p for p in parts if p.section_title == "2. Rules"]
    assert len(scope) > 1 and len(rules) > 1 and len(scope) + len(rules) == len(parts)
    assert all(text[p.end - 2 : p.end] == "\n\n" for p in scope[:-1])
    assert all(text[p.start : p.end].startswith("The transfer") for p in rules[1:])
    assert "It continues this section from the part before it." in rules[1].context


def test_structured_content_is_kept_whole_or_cut_between_rows():
    table = "| Field | Rule |\n| --- | --- |\n" + "\n".join(f"| f{n} | {words(1)} |" for n in range(250))
    code = "```\n# not a heading\n\n1. not one either\n" + "x = 1\n\n" * 1500 + "```"
    items = "\n".join(f"- {words(2)}" for _ in range(150))
    text = f"# Spec\n\n{words(300)}\n\nThe fields are:\n\n{table}\n\n{code}\n\nThe rules are:\n\n{items}"
    parts = split_document(text, "Spec")
    check(text, parts)
    for whole in ("The fields are:\n\n" + table, code, "The rules are:\n\n" + items):
        assert any(whole in text[p.start : p.end] for p in parts), whole[:30]
    assert headings(text) == ["Spec"]

    long_table = "| Field | Rule |\n| --- | --- |\n" + "\n".join(
        f"| f{n} | {words(1)} |" for n in range(2000)
    )
    parts = split_document(long_table, "Spec")
    check(long_table, parts)
    assert all(long_table[p.start : p.end].startswith("| f") for p in parts[1:])
    assert all("with this header: | Field | Rule |" in p.context for p in parts[1:])


def test_plain_text_headings():
    text = f"""Core Banking

1. Introduction ........ 1
1.1 Purpose ............ 2
2. Payments ............ 3

1. Introduction
{words(2)}
1.1 Purpose
{words(2)}
Do this:
1. Open the page
2. Press the button
3. Read the result
Chapter 2
Payments
{words(2)}
As described in
Section 1.1 and others.
2.1 Limits
{words(2)}
APPENDIX A - Fees
{words(2)}"""
    assert headings(text) == [
        "1. Introduction", "1.1 Purpose", "Chapter 2: Payments", "2.1 Limits", "APPENDIX A - Fees",
    ]  # fmt: skip
    assert Outline(text, "file").main_title[0] == "Core Banking"


def test_a_list_of_contents_without_dots_and_other_scripts():
    text = (
        f"1. Aims 1\n2. Rules 4\n3. Fees 9\n\n1. Aims\n{words(1)}\n2. Rules\n{words(1)}\n3. Fees\n{words(1)}"
    )
    assert headings(text) == ["1. Aims", "2. Rules", "3. Fees"]
    amharic = "1. መግቢያ\n" + "ገንዘብ ይላካል። " * 6000
    parts = split_document(amharic, "Spec")
    check(amharic, parts)
    assert parts[0].section_title == "1. መግቢያ"
    assert all(amharic[: p.end].rstrip().endswith("።") for p in parts)


def test_data_files_are_cut_between_entries():
    text = "# A comment\npaths:\n" + "".join(
        f"  /a{n}:\n    get:\n      summary: {words(2)}\n" for n in range(600)
    )
    parts = split_document(text, "api", file_type="yaml")
    check(text, parts)
    assert parts[0].headings == [] and len(parts) > 1


@pytest.mark.parametrize("limit", [2_000, 5_000, LIMIT])
@pytest.mark.parametrize(
    "text", ["x" * 100_000, "word " * 20_000, "# A\n" * 25_000, "- a\n\n" * 20_000, "```\n" * 25_001]
)
def test_any_text_can_be_split(text, limit):
    text = text.strip()
    check(text, split_document(text, "T" * 300, limit=limit), limit)


def test_word_titles_become_headings():
    document = docx.Document()
    document.add_heading("Bank", 0)
    document.add_paragraph("Requirements", style="Subtitle")
    document.add_heading("Scope", 1)
    document.add_paragraph("All of it.")
    buffer = io.BytesIO()
    document.save(buffer)
    text = extract_text(buffer.getvalue(), "docx")
    assert text == "# Bank\n\nRequirements\n\n# Scope\n\nAll of it."
    assert Outline(text, "file").main_title == ("Bank", 0)


def test_large_print_in_a_pdf_is_a_heading():
    page = [
        "My bank",
        "Scope",
        "Some text of the page, and more",
        "Details",
        "Text again, as before",
        "x",
        "y",
        "z",
    ]
    sizes = [[9.0, 18.0, 11.0, 14.0, 11.0, 11.0, 11.0, 11.0]] * 1
    assert _large_print([page], sizes) == {(0, 1): 1, (0, 3): 2}
    assert _large_print([page], [[11.0] * 8]) == {}


# --- Agents that read a long document ---------------------------------------------------------------------

LONG = "# Bank\n\n" + "\n\n".join(
    f"## Topic {n}\n\nTopic {n} must be safe.\n\n{words(500)}" for n in range(1, 5)
)


@pytest.fixture
def model(monkeypatch):
    """A model that finds one requirement in each part, and finds long parts too long if `most` says so."""

    class Fake:
        most = 10**9
        asked: list = []

    fake = Fake()
    fake.asked = []

    def ask(schema, system, user, pictures=None):
        body = user.split("<document" if "<document" in user else "<source")[-1]
        if len(body) > fake.most:
            raise llm.TooLong("too long")
        fake.asked.append((schema, user))
        topics = [n for n in range(1, 5) if f"## Topic {n}\n" in body]
        if schema is Extraction:
            found = [{"title": f"Topic {n}", "statement": f"Topic {n} must be safe.", "acceptance_criteria": [],
                      "quote": f"Topic {n} must be safe."} for n in topics]  # fmt: skip
            actor = {"name": "Customer", "role": "", "quote": ""}
            answer = {
                "summary": f"About {topics}.",
                "actors": [actor],
                "business_rules": [],
                "requirements": found,
            }
        elif schema is Summary:
            answer = {"summary": "A bank."}
        elif schema is Review:
            gap = {"title": "No audit", "detail": "", "severity": "low", "requirement_ids": []}
            tasks_ = [{"task": f"Build {n}", "requirement_ids": [f"REQ-{n}"]} for n in topics]
            answer = {k: [] for k in Review.model_fields} | {
                "missing_requirements": [gap],
                "checklist": tasks_,
            }
        elif schema is Written:
            first = "functional" in user.split("Categories to write now:")[1]
            answer = {"cases": [written(f"Check {n}", True, [f"REQ-{n}"]) for n in topics] if first else []}
        else:
            answer = {"automations": []}
        return schema(**answer), {"input_tokens": 10, "output_tokens": 1}

    monkeypatch.setenv("QAMIND_LLM_PROVIDER", "google")
    monkeypatch.setenv("GOOGLE_API_KEY", "a-key")
    monkeypatch.setenv("QAMIND_MAX_ANALYSIS_CHARS", str(LIMIT))
    get_settings.cache_clear()
    monkeypatch.setattr(llm, "ask", ask)
    yield fake
    monkeypatch.undo()
    get_settings.cache_clear()


def test_a_long_upload_is_split_and_read_part_by_part(model, person, run_jobs):
    ana = person("Ana")
    project = ana.project()
    document = ana.document(project, LONG, title="Bank")
    short = ana.document(project, "Short.")
    run_jobs()
    assert ana.get(document).json()["part_count"] == 4 and ana.get(short).json()["part_count"] == 0
    assert ana.get(f"{short}/chunks").json() == []
    chunks = ana.get(f"{document}/chunks", params={"text": True}).json()
    assert [c["section_title"] for c in chunks] == ["Topic 1", "Topic 2", "Topic 3", "Topic 4"]
    assert all(len(c["text"]) == c["character_count"] < LIMIT for c in chunks)
    assert chunks[2]["chunk_id"] == document.split("/")[-1] + "-003" and chunks[2]["sequence"] == "3 of 4"
    assert person("Eve").get(f"{document}/chunks").status_code == 404

    analysis = ana.post(f"{document}/analyses").json()["id"]
    run_jobs()
    done = ana.get(f"{project}/analyses/{analysis}").json()
    assert done["status"] == "ready", done["error"]
    names = [s["name"] for s in done["steps"]]
    assert names == ["extract"] * 4 + ["gather_context"] + ["review"] * 4 + ["assemble"]
    assert done["steps"][2]["detail"]["part"] == 3 and done["steps"][2]["detail"]["parts"] == 4
    items = {i["id"]: i for i in done["result"]["items"]}
    assert done["result"]["summary"] == "A bank."
    assert [k for k in items if k.startswith(("ACTOR", "GAP"))] == ["ACTOR-1", "GAP-1"], "no repeats"
    for n in range(1, 5):
        assert LONG[items[f"REQ-{n}"]["start"] :].startswith(f"Topic {n} must be safe.")
        assert items[f"TASK-{n}"]["refs"] == [f"REQ-{n}"]
    assert all(len(user) < LIMIT + 5_000 for _, user in model.asked)
    third = [user for schema, user in model.asked if schema is Review][2]
    assert "Part 3 of 4" in third and "REQ-3: Topic 3 must be safe." in third
    assert "- REQ-1: Topic 1\n- REQ-2: Topic 2\n- REQ-4: Topic 4" in third and "- No audit" in third

    ana.post(f"{project}/tests/generate", json={"document_id": document.split("/")[-1]})
    run_jobs()
    cases = ana.get(f"{project}/tests").json()
    assert sorted((c["title"], c["refs"]) for c in cases) == [
        (f"Check {n}", [f"REQ-{n}"]) for n in range(1, 5)
    ]
    automated = [user for schema, user in model.asked if schema is Automated]
    assert (
        len(automated) == 4
        and "One part of the document" in automated[1]
        and "Section: Topic 2" in automated[1]
    )


def test_a_part_with_too_much_in_it_is_cut_again(model, person, run_jobs):
    ana = person("Ana")
    project = ana.project()
    document = ana.document(project, LONG)
    run_jobs()
    model.most = 20_000
    analysis = ana.post(f"{document}/analyses").json()["id"]
    run_jobs()
    done = ana.get(f"{project}/analyses/{analysis}").json()
    assert done["status"] == "ready", done["error"]
    assert [i["id"] for i in done["result"]["items"] if i["section"] == "requirements"] == [
        "REQ-1",
        "REQ-2",
        "REQ-3",
        "REQ-4",
    ]
    assert sum(schema is Extraction for schema, _ in model.asked) == 8
    model.most = 100
    analysis = ana.post(f"{document}/analyses").json()["id"]
    run_jobs()
    assert ana.get(f"{project}/analyses/{analysis}").json()["error"] == "too long"


def test_long_work_continues_in_another_job(model, person, run_jobs, monkeypatch):
    ana = person("Ana")
    project = ana.project()
    document = ana.document(project, LONG)
    run_jobs()
    run_graph, runs = tasks._run_graph, []

    def paused(build, context, pause_after=None):
        runs.append(1)
        return run_graph(build, context, pause_after=1)

    monkeypatch.setattr(tasks, "_run_graph", paused)
    analysis = ana.post(f"{document}/analyses").json()["id"]
    run_jobs()
    done = ana.get(f"{project}/analyses/{analysis}").json()
    assert done["status"] == "ready" and len(runs) > 3
    assert len([s for s in done["steps"] if s["name"] == "extract"]) == 4, "no part may be read twice"


def test_documents_from_before_are_split_when_needed(model, person, run_jobs, monkeypatch):
    ana = person("Ana")
    document = ana.document(ana.project(), LONG)
    with monkeypatch.context() as earlier:
        earlier.setattr(tasks, "_split", lambda *_: [])
        run_jobs()
    assert ana.get(document).json()["part_count"] == 0
    assert len(ana.get(f"{document}/chunks").json()) == 4
