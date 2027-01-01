"""Sample test cases: reading them from a spreadsheet, and writing new cases in their style."""

from pathlib import Path

import pytest

from app.agents.requirements.schema import Report
from app.agents.test_cases import adapt, more, rules
from app.agents.test_cases.style import Style, title_key
from app.testing.samples import MAX_SAMPLES, Sample, read_table
from tests.test_model import model  # noqa: F401  (a fixture)
from tests.test_testing import written
from tests.test_text import SPEC

SAMPLES = Path(__file__).parents[2] / "samples"
BANK = (SAMPLES / "sample-test-cases.csv").read_text(encoding="utf-8")
TRANSFERS = (SAMPLES / "instant-transfers.md").read_text(encoding="utf-8")


def cases_from(text: str, samples: list[Sample]):
    report: Report = rules.extract("Spec", text)
    return adapt.write(report, Style(samples))


def test_reads_what_people_paste():
    first, second = read_table(BANK)
    assert first.title.startswith("Verify that a customer can sign in") and first.priority == "high"
    assert first.steps[0] == "Open the QAMind Bank website." and len(first.steps) == 5
    assert [(d.name, d.value) for d in second.test_data] == [("Payee", "Oak Street Dental")]
    assert len(first.preconditions) == 2 and first.expected.count("\n") == 1

    row = 'High\tLogin\tWhy\tSigned out\t"1. Open ""Home""\n2. Sign in"\tIt works\t'
    (alone,) = read_table(row)
    assert alone.steps == ['Open "Home"', "Sign in"] and alone.expected == "It works", "no column names"

    per_row = (
        "Test Case ID;Test Case;Steps;Expected Results;Priority;Type\n"
        "TC1;Login;Open the page;;P1;Security\n;;Type 1,000;It works;;\n;;Press Enter;;;"
    )
    (merged,) = read_table(per_row)
    assert merged.steps == ["Open the page", "Type 1,000", "Press Enter"], "a row per step"
    assert (merged.priority, merged.category, merged.expected) == ("high", "security", "It works")

    (single,) = read_table("Title,Steps,Expected\nPay,1. Open 2. Pay 2 EUR 3. Close,Paid")
    assert single.steps == ["Open", "Pay 2 EUR", "Close"]


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("  \n", "at least one"),
        ("Test Scenario\tTest Steps\tExpected Result", "only column names"),
        ("a\tb", "columns are not clear"),
        ("Title\tSteps\tExpected\nLogin\t\tIt works", "has no Test Steps"),
        ("Title\tSteps\tExpected\nLogin\tOpen\t", "has no Expected Result"),
    ],
)
def test_says_what_is_wrong_with_a_table(text, problem):
    with pytest.raises(ValueError, match=problem):
        read_table(text)


def test_rules_follow_the_samples():
    cases = cases_from(TRANSFERS, read_table(BANK))
    assert all(c.title.startswith("Verify that ") and not c.title.endswith(".") for c in cases)
    assert all(c.description.startswith("This test verifies that ") for c in cases)
    assert all(s.endswith((".", "]")) for c in cases for s in [*c.steps, *c.preconditions])
    assert all(c.steps[0] == "Open the QAMind Bank website." for c in cases)
    assert all(" should " in c.expected for c in cases)
    assert not any("sign in" in s.lower() or "Oak Street" in s for c in cases for s in c.steps), (
        "what a sample is about must not leak into the others"
    )
    first = cases[0]
    assert first.preconditions == [
        "The customer is signed in.", "The customer has a saved payee.", "The customer has enough balance.",
    ]  # fmt: skip
    assert first.steps[1:] == ["Send an instant transfer to a saved payee.", "Confirm the transfer."]
    assert (
        "The support agent is signed in."
        in next(c for c in cases if "support agent" in c.title).preconditions
    )
    inside, outside = (c for c in cases if c.category == "boundary")
    assert inside.test_data[0].value == "5,000 EUR" and "accepted" in inside.expected
    assert outside.test_data[0].value == "5,000.01 EUR" and "refused" in outside.expected
    assert inside.requirement_ids == ["REQ-4", "RULE-1"], (
        "a rule that repeats a requirement gives no second case"
    )
    assert len({title_key(c.title) for c in cases}) == len(cases)


def test_rules_follow_a_different_house_style():
    sample = "Title\tSteps\tExpected\nTC_LOGIN_007 - Login with valid data\t1. User opens the form 2. User clicks Login\tHome is shown"
    style = Style(read_table(sample))
    cases = adapt.write(rules.extract("Payments", TRANSFERS), style)
    assert cases[0].title == "Send an instant transfer to a saved payee"
    assert cases[0].steps == ["User sends an instant transfer to a saved payee", "User confirms the transfer"]
    assert not any(c.description or c.test_data for c in cases), "the sample has neither"
    named = style.number(cases, [], "Payments")
    assert [c.title.split(" - ")[0] for c in named[:2]] == ["TC_PAYMENTS_001", "TC_PAYMENTS_002"]
    more = style.number(cases[:1], ["TC_PAYMENTS_041 - Old"], "Payments")
    assert more[0].title.startswith("TC_PAYMENTS_042 - ")
    same = style.number(cases[:1], [], "Login")
    assert same[0].title.startswith("TC_LOGIN_008 - "), "the same feature goes on counting"


@pytest.mark.parametrize(
    ("rule", "good", "bad"),
    [
        ("A user must not enter more than 20 items.", "20 items", "21 items"),
        ("The system must reject transfers above 5,000 EUR.", "5,000 EUR", "5,000.01 EUR"),
        ("The password must be at least 10 characters.", "10 characters", "9 characters"),
        ("The amount must be less than 1.000,50 EUR.", "1.000,49 EUR", "1.000,50 EUR"),
        ("The discount must be more than 5%.", "6%", "5%"),
        ("An order must contain up to 1000 items.", "1000 items", "1001 items"),
    ],
)
def test_limits(rule, good, bad):
    inside, outside = cases_from(rule, read_table(BANK))
    assert (inside.test_data[0].value, outside.test_data[0].value) == (good, bad)
    assert "accepted" in inside.expected and "refused" in outside.expected


def test_only_and_exceptions():
    allowed, refused = cases_from("Only managers should be able to delete a payee.", read_table(BANK))
    assert allowed.title == "Verify that managers can delete a payee"
    assert (
        refused.category == "security" and "anyone other than managers can’t delete a payee" in refused.title
    )
    fee, free = cases_from("The system must charge a fee unless the customer is new.", read_table(BANK))
    assert "The customer is not new." in fee.preconditions and "The customer is new." in free.preconditions
    assert "The customer is new." not in fee.preconditions


SHOP = """# Online shop
## Login
- Users can log in with email and password.
- The account is locked after 5 failed attempts.
## Catalog
The system allows customers to search products by name.
| F1 | Customers can add up to 10 items to the cart |
A new payee can receive at most 500 EUR.
The daily limit is 3,000 EUR for a personal account and 20,000 EUR for a business account.
Users upload documents every day.
- Upload a profile picture
- Detect inconsistent components
## Out of scope
- Send gift cards
"""


@pytest.mark.parametrize("samples", [None, BANK])
def test_more_cases_from_plain_sentences(samples):
    report = rules.extract("Shop", SHOP)
    assert not [i for i in report.items if i.section in ("requirements", "rules")], "nothing says “must”"
    style = Style(read_table(samples)) if samples else None
    cases, common = more.write(report, "Shop", SHOP, style)
    titles = [c.title.removeprefix("Verify that ").lower() for c in cases]
    for wanted in (
        "users can log in with email and password",
        "customers can search products by name",
        "customers can’t add 11 items to the cart",
        "500.01 eur is refused where the limit is “at most 500 eur”",
        "20,000.01 eur for a business account is refused, just above the limit",
        "users can upload documents every day",
        "users can upload a profile picture",
        "the application detects inconsistent components",
        "a user can’t log in with email and password with a wrong password",
        "a user can’t upload a profile picture with an empty file",
        "a double click doesn’t add items to the cart twice",
    ):
        assert wanted in titles, (wanted, titles)
    assert any("not after 4" in t for t in titles)
    assert not any("gift card" in t for t in titles), "it is out of scope"
    assert len({title_key(c.title) for c in cases}) == len(cases)
    assert all(c.steps and c.expected for c in cases)
    known = {title_key(c.title) for c in cases if "log in with email and password" in c.title.lower()}
    assert known & common and known - common, "what the document says is told apart from what it doesn’t"
    assert {"security", "accessibility", "responsive", "compatibility", "localization", "performance"} <= {
        c.category for c in cases
    }


def test_each_criterion_and_condition_gets_a_case():
    report = rules.extract("Transfers", TRANSFERS)
    cases, common = more.write(report, "Transfers", TRANSFERS, None)
    stated = {c.title: c for c in cases if title_key(c.title) not in common}
    refused = stated["A customer can’t confirm the transfer without enough balance"]
    assert refused.category == "negative" and refused.requirement_ids == ["REQ-1"]
    assert refused.preconditions == ["The customer has a saved payee", "There is not enough balance"]
    assert "The confirmation screen shows the amount, the fee and the payee name" in stated
    assert any(c.category == "performance" and "within 10 seconds" in c.expected for c in stated.values())
    assert more.write(rules.extract("Empty", "Hello"), "Empty", "Hello", None) == ([], set())


def test_samples_from_start_to_finish(person, run_jobs):
    ana, vi = person("Ana"), person("Vi")
    project = ana.project()
    ana.post(f"{project}/members", json={"email": vi.email, "role": "viewer"})
    assert vi.post(f"{project}/tests/samples", json={"text": BANK}).status_code == 403
    bad = ana.post(f"{project}/tests/samples", json={"text": "hello"})
    assert bad.status_code == 422 and "columns are not clear" in bad.json()["detail"]
    added = ana.post(f"{project}/tests/samples", json={"text": BANK}).json()
    assert [(c["number"], c["sample"], c["engine"]) for c in added] == [(1, True, None), (2, True, None)]

    document = ana.document(project, TRANSFERS, "Instant transfers").split("/")[-1]
    run_jobs()
    for again in (False, True):
        ana.post(f"{project}/tests/generate", json={"document_id": document})
        run_jobs()
        done = ana.get(f"{project}/tests/generations/latest").json()
        assert done["status"] == "ready" and done["result"]["samples"] == 2, done
        assert (done["result"]["created"] == 0) is again
        assert any("common checks" in n for n in done["result"]["notes"]) is not again
    cases = ana.get(f"{project}/tests").json()
    new = [c for c in cases if c["engine"]]
    assert (
        new and not any(c["sample"] for c in new) and all(c["title"].startswith("Verify that") for c in new)
    )

    choose = f"{project}/tests/samples/choose"
    assert ana.post(choose, json={"ids": [added[0]["id"]], "sample": False}).status_code == 204
    assert ana.post(choose, json={"ids": [new[0]["id"]], "sample": True}).status_code == 204
    edit = {k: new[0][k] for k in ("category", "priority", "steps", "expected")} | {"title": "Edited"}
    assert ana.put(f"{project}/tests/{new[0]['id']}", json=edit).json()["sample"], "editing keeps the mark"
    empty = ana.post(f"{project}/tests", json={"title": "E", "category": "visual", "priority": "low"}).json()
    refused = ana.post(choose, json={"ids": [empty["id"]], "sample": True})
    assert refused.status_code == 409 and f"TC-{empty['number']} needs steps" in refused.json()["detail"]
    many = "Title\tSteps\tExpected\n" + "\n".join(f"T{n}\tDo\tDone" for n in range(MAX_SAMPLES))
    assert ana.post(f"{project}/tests/samples", json={"text": many}).status_code == 409


def test_the_model_gets_the_samples(model, person, run_jobs):  # noqa: F811
    ana = person("Ana")
    project = ana.project()
    sample = "Title\tSteps\tExpected\nTC-005: Login works\tOpen the form\tHome is shown."
    ana.post(f"{project}/tests/samples", json={"text": sample})
    document = ana.document(project, SPEC).split("/")[-1]
    run_jobs()
    messy = written("TC-900: Pays.", False) | {"steps": ["1. Open it.", "2) Pay"], "expected": "Paid"}
    model.replies = [
        ({"cases": [messy, written("TC-901: login works", False)]}, "end_turn"),
        ({"cases": [written("Second", False)]}, "end_turn"),
        ({"cases": []}, "end_turn"),
    ]
    ana.post(f"{project}/tests/generate", json={"document_id": document})
    run_jobs()
    done = ana.get(f"{project}/tests/generations/latest").json()
    assert done["status"] == "ready", done
    assert (done["result"]["created"], done["result"]["known"]) == (2, 1), "the sample isn't written again"
    body = model.requests[0]["body"]
    asked = body["messages"][0]["content"]
    assert "<samples>" in asked and '"steps": [\n  "Open the form"\n ]' in asked
    assert "form, not facts" in str(body["system"])
    cases = {c["title"]: c for c in ana.get(f"{project}/tests").json()}
    assert {"TC-006: Pays", "TC-007: Second"} <= cases.keys(), cases.keys()
    assert (
        cases["TC-006: Pays"]["steps"] == ["Open it", "Pay"] and cases["TC-006: Pays"]["expected"] == "Paid."
    )
