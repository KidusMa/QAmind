"""The visual comparison: a design with a desktop and a phone screen, and the demo bank's page that was built from it."""

import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.agents.design.snapshot import from_figma
from app.agents.visual.compare import Compared, compare
from app.agents.visual.units import PageCapture, of_design
from app.db import new_session
from app.demo_pay import MISTAKES
from app.models import Analysis, JobStatus
from app.runner import compare_visually
from app.testing.capture import capture
from app.testing.execute import Target
from tests.test_design import SAMPLE, frame, node
from tests.test_testing import demo  # noqa: F401  (a fixture)

DESIGN = Path(__file__).parents[2] / "samples" / "northbank-design"
FILE = json.loads((DESIGN / "northbank.json").read_text(encoding="utf-8"))
DESKTOP, PHONE = "Send money, desktop", "Send money, phone"


@pytest.fixture(scope="module")
def look(demo, tmp_path_factory):  # noqa: F811
    screens = from_figma([FILE["document"]], {}, {}).screens
    folder = tmp_path_factory.mktemp("pages")

    def visit(mistakes):
        path, target = f"/pay?mistakes={mistakes}", Target(demo, None, {})
        return [
            Compared(
                n, s, capture(path, [], target, int(s.width), int(s.height), folder / f"{uuid.uuid4()}.png")
            )
            for n, s in enumerate(screens, 1)
        ]

    names = ["none", *MISTAKES, ",".join(MISTAKES)]
    with ThreadPoolExecutor(4) as pool:
        pages = dict(zip(names, pool.map(visit, names), strict=True))
    return pages.__getitem__


def test_a_page_as_designed_has_no_findings(look):
    report = compare(look("none"))
    assert report.findings == [] and report.verdict == "passed" and report.notes == []
    assert [(s.found, s.things) for s in report.screens] == [(19, 19), (17, 17)]


@pytest.mark.parametrize(
    ("mistake", "expected"),
    [
        ("button colour", [("color", "#076a6c", "#0b7f82")]),
        ("button corners", [("shape", "a radius of 10 px", "a radius of 4 px")]),
        ("title size", [("typography", "28 px", "25 px")]),
        ("subtitle line height", [("typography", "24 px", "20 px")]),
        ("label font", [("typography", "Inter", "DejaVu Sans")]),
        ("space above the first field", [("spacing", "24 px", "12 px")]),
        ("field height", [("size", "48 px", "40 px")]),
        ("fee weight", [("typography", "600", "400")]),
        ("button width on phones", [("size", "318 px", "200 px")]),
        ("missing link", [("missing", "“Cancel”", "nothing")]),
        ("other words", [("text", "“Arrives in seconds, any day.”", "“Arrives in minutes, any day.”")]),
    ],
)
def test_one_mistake_is_one_finding(look, mistake, expected):
    """Also when it moves everything below it."""
    assert mistake in MISTAKES
    findings = compare(look(mistake)).findings
    if mistake == "label font" and findings and findings[0].actual != "DejaVu Sans":
        expected = [("typography", "Inter", findings[0].actual)]  # this computer has other fonts
    assert [(f.category, f.expected, f.actual) for f in findings] == expected
    both = f"{DESKTOP} and {PHONE}"
    assert findings[0].place == (PHONE if "phones" in mistake else both)
    assert findings[0].recommendation and findings[0].spots


def test_mistakes_with_more_than_one_effect(look):
    found = {f.category: f for f in compare(look("field out of line")).findings}
    assert set(found) == {"alignment", "size"}, "8 px is much on a phone, and little on a desktop"
    found = {f.category: f for f in compare(look("late notice")).findings}
    assert set(found) == {"layout", "extra"} and "jumps" in found["layout"].title
    assert "scrolls sideways" in compare(look("wide header on phones")).findings[0].title
    assert compare(look("page background")).findings[0].title == "The page has another background colour"


def test_everything_wrong_at_once(look):
    findings = compare(look(",".join(MISTAKES))).findings
    assert len({f.key for f in findings}) == len(findings), "each can be judged and reported by itself"
    order = ["high", "medium", "low"]
    assert [f.severity for f in findings] == sorted((f.severity for f in findings), key=order.index)
    for start in ("“Cancel” is missing", "“Send money” has another text size", "“$0.50” has another weight"):
        assert any(f.title.startswith(start) for f in findings), start


def test_sample_data_on_the_page(look):
    report = compare(look("other words"), check_words=False)
    assert report.findings == [] and "sample data" in report.notes[0]


def test_an_older_import_says_what_it_lacks(look):
    old = [c.design.model_copy(deep=True) for c in look("subtitle line height")]
    for screen in old:
        for layer in screen.layers:
            layer.line = layer.tracking = None
    report = compare(
        [Compared(c.number, s, c.page) for c, s in zip(look("subtitle line height"), old, strict=True)]
    )
    assert report.findings == [] and "Import it again" in report.notes[0]


# --- Without a browser ------------------------------------------------------------------------------------


def words(value, x, y, w=100, h=24, **style):
    look = {"fontSize": 16, "fontFamily": "Inter", "fontWeight": 400, "lineHeightPx": 24} | style
    return node("TEXT", value, x, y, w, h, "#000000", characters=value, style=look)


def read(value, x, y, w=100, h=24, **more):
    return {"kind": "text", "text": value, "x": x, "y": y, "w": w, "h": h, "fill": "#000000", "font": "Inter",
            "wanted": "Inter", "size": 16, "line": 24, "tracking": 0} | more  # fmt: skip


def box(x, y, w, h, fill="#ffffff", **more):
    return {"kind": "box", "x": x, "y": y, "w": w, "h": h, "fill": fill} | more


def check(design, page, **options):
    screen = from_figma([design], {}, {}).screens[0]
    seen = PageCapture(url="/", width=390, height=800, wide=390, fill="#ffffff", units=page)
    return [f.title for f in compare([Compared(1, screen, seen)], **options).findings]


def test_what_a_design_holds():
    icon = node("FRAME", "Icon", 0, 0, 24, 24, children=[node("VECTOR", "Path", 4, 4, 16, 16, "#111111")])
    card = node("FRAME", "Card", 20, 100, 350, 200, "#eeeeee", children=[words("Hi", 40, 120)])
    same = node("FRAME", "Wrapper", 10, 90, 370, 300, "#ffffff", children=[card])
    line = node("RECTANGLE", "Divider", 0, 400, 390, 1, "#cccccc")
    bar = node("FRAME", "Status Bar", 0, 0, 390, 44, "#ffffff", children=[words("9:41", 20, 10)])
    side = of_design(from_figma([frame(bar, icon, same, line)], {}, {}).screens[0])
    assert [(u.kind, u.name) for u in side.units] == [("picture", "Icon"), ("box", "Card"), ("text", "Hi")]
    assert side.top == 44 and side.units[0].outer == (24, 24) and side.units[2].home is side.units[1]


def test_differences_that_are_none():
    # A design draws a text in a wide box. Only the edge that it is aligned to says something.
    assert check(frame(words("Hello", 20, 40, w=350)), [read("Hello", 20, 40, w=38)]) == []
    middle = words("Hello", 20, 40, w=350, textAlignHorizontal="CENTER")
    assert check(frame(middle), [read("Hello", 176, 40, w=38)]) == []
    assert check(frame(middle), [read("Hello", 20, 40, w=38)]) == ["“Hello” is out of line"]
    # One text in the design and two on the page, or the other way around.
    two = frame(words("New here?", 20, 40, w=80), words("Sign up", 104, 40, w=60))
    assert check(two, [read("New here? Sign up", 20, 40, w=144)]) == []
    # The page's own box in the same colour is nothing that anyone sees.
    assert check(frame(words("Hello", 20, 40)), [box(10, 30, 370, 60), read("Hello", 20, 40)]) == []
    # A button at the bottom of the screen stays there, whatever is above it.
    button = node("FRAME", "Button", 20, 732, 350, 48, "#076a6c", children=[words("Go", 180, 744, w=30)])
    page = [
        read("Hello", 20, 40),
        read("More", 20, 64),
        box(20, 732, 350, 48, "#076a6c"),
        read("Go", 180, 744, w=30),
    ]
    assert check(frame(words("Hello", 20, 40), button), page) == ["“More” is not in the design"]


def test_other_data_at_the_same_place():
    field = node("FRAME", "Field", 20, 40, 350, 48, "#eeeeee", children=[words("Ana Pereira", 36, 52)])
    page = [box(20, 40, 350, 48, "#eeeeee"), read("Kofi Mensah", 36, 52)]
    assert check(frame(field), page) == ["“Ana Pereira” says something else"]
    assert check(frame(field), page, check_words=False) == []
    amount = [read("Total 99.10", 20, 40)]
    assert check(frame(words("Total 12.50", 20, 40)), amount) == ["“Total 12.50” shows another number"]


def test_the_same_difference_is_said_once():
    lines = [words(f"Line {c}", 20, 40 + 40 * n) for n, c in enumerate("abcd")]
    page = [read(f"Line {c}", 20, 40 + 40 * n, weight=700) for n, c in enumerate("abcd")]
    assert check(frame(*lines), page) == ["“Line a” and 3 more has another weight"]


# --- In QAMind --------------------------------------------------------------------------------------------


def with_design(person, demo, folder=DESIGN):  # noqa: F811
    ana = person("Ana")
    project = ana.project()
    ana.put(f"{project}/test-environment", json={"app_url": demo, "api_url": ""})
    ana.put(f"{project}/test-environment/variables/email", json={"value": "ana@example.com"})
    files = [
        ("files", (p.name, p.read_bytes()))
        for p in sorted(folder.iterdir())
        if p.name != "design-tokens.json"
    ]
    reply = ana.post(f"{project}/designs", data={"title": "Northbank"}, files=files)
    assert reply.status_code == 201, reply.text
    return ana, project, reply.json()["id"]


def begin(who, project, design, **body):
    return who.post(
        f"{project}/visual-comparisons", json={"design_id": design, "screens": [1, 2], "path": "/pay"} | body
    )


def test_compare_a_page(person, run_jobs, demo):  # noqa: F811
    ana, project, design = with_design(person, demo)
    started = begin(ana, project, design)
    assert started.status_code == 202, started.text
    path = f"{project}/assessments/{started.json()['id']}"
    run_jobs()
    done = ana.get(path).json()
    assert (done["status"], done["engine"], done["verdict"]) == ("ready", "rules", "failed"), done["error"]
    assert [s["name"] for s in done["steps"]] == ["capture", "capture", "compare"]
    assert {f["category"] for f in done["result"]["findings"]} == {
        "missing", "color", "typography", "spacing", "alignment", "size",
    }  # fmt: skip
    assert [a["verdict"] for a in ana.get(f"{project}/assessments?agent=visual").json()] == ["failed"]

    for number, width in ((1, 2560), (2, 780)):
        picture = ana.get(f"{path}/screens/{number}")
        assert picture.headers["content-type"] == "image/png"
        assert int.from_bytes(picture.content[16:20]) == width, "twice the size of the design"
    assert ana.get(f"{path}/screens/3").status_code == 404

    report = ana.get(f"{path}/report.html").text
    assert report.count('src="data:image/png;base64,') == 4 and "Differs from the design" in report
    finding = done["result"]["findings"][0]
    bug = ana.post(f"{path}/findings/{finding['key']}/bug").json()
    assert bug["title"].startswith("“Cancel” is missing")
    judged = {"agent": "visual", "subject": finding["subject"], "right": False}
    assert ana.put(f"{project}/feedback", json=judged).status_code == 200

    ben = person("Ben")
    for address in (path, f"{path}/screens/1", f"{path}/report.html"):
        assert ben.get(address).status_code == 404
    assert begin(ben, project, design).status_code == 404
    assert ana.delete(path).status_code == 204 and ana.get(f"{path}/screens/1").status_code == 404


def work(assessment_id):
    """What the runner does with the message."""
    with new_session() as db:
        from app.models import Assessment

        analysis_id = str(db.get_one(Assessment, assessment_id).analysis.id)
    compare_visually(analysis_id)
    return analysis_id


def test_get_to_a_screen_with_steps(person, demo):  # noqa: F811
    ana, project, design = with_design(person, demo)
    steps = ['fill field "Email" with "{{email}}"', "", 'open "/pay?mistakes=none"']
    first = begin(ana, project, design, screens=[2], path="/", steps=steps)
    work(first.json()["id"])
    done = ana.get(f"{project}/assessments/{first.json()['id']}").json()
    assert done["verdict"] == "passed", done["error"]
    assert done["result"]["screens"][0]["url"].endswith("/pay?mistakes=none")

    broken = begin(ana, project, design, steps=['click button "Nowhere {{email}}"'], screens=[2])
    work(broken.json()["id"])
    done = ana.get(f"{project}/assessments/{broken.json()['id']}").json()
    assert (
        done["status"] == "failed"
        and "didn't work" in done["error"]
        and "ana@example.com" not in done["error"]
    )
    unknown = begin(ana, project, design, steps=['click button "{{nobody}}"'], screens=[2])
    work(unknown.json()["id"])
    assert "nobody" in ana.get(f"{project}/assessments/{unknown.json()['id']}").json()["error"]


def test_what_can_not_start(person, demo):  # noqa: F811
    ana, project, design = with_design(person, demo)
    assert begin(ana, project, design, screens=[3]).status_code == 409
    assert begin(ana, project, design, screens=[]).status_code == 422
    assert begin(ana, project, design, path="https://example.com").status_code == 422
    assert begin(ana, project, design, steps=["dance"]).status_code == 422
    assert begin(ana, project, design, steps=['size "390x844"']).status_code == 422
    pictures = [("files", (p.name, p.read_bytes())) for p in sorted(SAMPLE.glob("*.png"))[:1]]
    flat = ana.post(f"{project}/designs", data={"title": "Flat"}, files=pictures).json()["id"]
    reply = begin(ana, project, flat, screens=[1])
    assert reply.status_code == 409 and "added as pictures" in reply.json()["detail"]

    ben = person("Ben")
    other = ben.project()
    ben.put(f"{other}/test-environment", json={"app_url": demo, "api_url": ""})
    assert begin(ben, other, design).status_code == 409, "a design of another project"
    ana.put(f"{project}/test-environment", json={"app_url": "", "api_url": ""})
    assert "address" in begin(ana, project, design).json()["detail"]


def test_stop_a_comparison(person, demo):  # noqa: F811
    ana, project, design = with_design(person, demo)
    started = begin(ana, project, design).json()["id"]
    assert begin(ana, project, design).status_code == 409, "one at a time"
    assert ana.post(f"{project}/assessments/{started}/cancel").status_code == 204
    key = work(started)
    with new_session() as db:
        assert db.get_one(Analysis, key).status == JobStatus.failed
    assert ana.get(f"{project}/assessments/{started}").json()["steps"] == []
