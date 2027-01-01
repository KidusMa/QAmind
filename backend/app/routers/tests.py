import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, func, select

from app.agents.requirements import engines
from app.models import Agent, Analysis, Design, DocumentKind, JobStatus, Project, TestCase
from app.routers.documents import find_document
from app.routers.jobs import enqueue
from app.schemas import GenerationOut, TestCaseIn, TestCaseOut
from app.security import Access, Db, Editor, Viewer
from app.tasks import generate_tests
from app.testing.export import FORMATS
from app.testing.samples import MAX_SAMPLES, read_table

router = APIRouter(prefix="/projects/{project_id}", tags=["tests"])

_GENERATORS = [Agent.test_cases, Agent.api_tests]


class GenerateFrom(BaseModel):
    document_id: uuid.UUID | None = None
    design_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _one(self):
        if (self.document_id is None) == (self.design_id is None):
            raise ValueError("Choose one document or one design.")
        return self


class Selection(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=2000)


class PastedSamples(BaseModel):
    text: str = Field(min_length=1, max_length=200_000)


class SampleChoice(Selection):
    sample: bool


def _find(db: Db, access: Access, case_id: uuid.UUID) -> TestCase:
    case = db.get(TestCase, case_id)
    if case is None or case.project_id != access.project.id:
        raise HTTPException(404, "Test case not found.")
    return case


@router.get("/tests")
def list_tests(access: Viewer, db: Db) -> list[TestCaseOut]:
    query = select(TestCase).where(TestCase.project_id == access.project.id).order_by(TestCase.number)
    return [TestCaseOut.model_validate(c) for c in db.scalars(query)]


@router.post("/tests", status_code=201)
def create_test(body: TestCaseIn, access: Editor, db: Db) -> TestCaseOut:
    db.execute(select(Project.id).where(Project.id == access.project.id).with_for_update())  # for the number
    last = db.scalar(select(func.max(TestCase.number)).where(TestCase.project_id == access.project.id)) or 0
    case = TestCase(project_id=access.project.id, number=last + 1, refs=[], **body.model_dump(mode="json"))
    db.add(case)
    access.audit(db, "test.added", f"TC-{case.number}: {case.title}")
    db.commit()
    return TestCaseOut.model_validate(case)


@router.put("/tests/{case_id}")
def update_test(case_id: uuid.UUID, body: TestCaseIn, access: Editor, db: Db) -> TestCaseOut:
    case = _find(db, access, case_id)
    for name, value in body.model_dump(mode="json").items():
        setattr(case, name, value)
    access.audit(db, "test.changed", f"TC-{case.number}: {case.title}")
    db.commit()
    return TestCaseOut.model_validate(case)


@router.post("/tests/delete", status_code=204)
def delete_tests(body: Selection, access: Editor, db: Db) -> None:
    gone = db.execute(
        delete(TestCase).where(TestCase.project_id == access.project.id, TestCase.id.in_(body.ids))
    )
    access.audit(db, "test.deleted", f"{gone.rowcount} test cases")
    db.commit()


# --- Samples ----------------------------------------------------------------------------------------------


def _lock_samples(db: Db, access: Access, adding: int) -> None:
    """Room for more samples. A few good ones say more than many that differ."""
    db.execute(select(Project.id).where(Project.id == access.project.id).with_for_update())
    count = select(func.count()).where(TestCase.project_id == access.project.id, TestCase.sample)
    if (db.scalar(count) or 0) + adding > MAX_SAMPLES:
        raise HTTPException(
            409, f"A project can have {MAX_SAMPLES} samples. Choose the ones that show best what you expect."
        )


@router.post("/tests/samples", status_code=201)
def add_samples(body: PastedSamples, access: Editor, db: Db) -> list[TestCaseOut]:
    """Samples from the cells of a spreadsheet. They become tests of the project like any other."""
    try:
        samples = read_table(body.text)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    _lock_samples(db, access, len(samples))
    last = db.scalar(select(func.max(TestCase.number)).where(TestCase.project_id == access.project.id)) or 0
    cases = [
        TestCase(project_id=access.project.id, number=n, refs=[], sample=True, **s.model_dump(mode="json"))
        for n, s in enumerate(samples, last + 1)
    ]
    db.add_all(cases)
    access.audit(db, "samples.added", ", ".join(f"TC-{c.number}" for c in cases))
    db.commit()
    return [TestCaseOut.model_validate(c) for c in cases]


@router.post("/tests/samples/choose", status_code=204)
def choose_samples(body: SampleChoice, access: Editor, db: Db) -> None:
    """Mark tests as samples, or stop using them as samples."""
    query = select(TestCase).where(TestCase.project_id == access.project.id, TestCase.id.in_(body.ids))
    cases = [c for c in db.scalars(query.order_by(TestCase.number)) if c.sample != body.sample]
    if body.sample:
        for c in cases:
            if not c.steps or not c.expected.strip():
                raise HTTPException(
                    409, f"TC-{c.number} needs steps in words and an expected result to be a sample."
                )
        _lock_samples(db, access, len(cases))
    for c in cases:
        c.sample = body.sample
    if cases:
        action = "samples.added" if body.sample else "samples.removed"
        access.audit(db, action, ", ".join(f"TC-{c.number}" for c in cases))
    db.commit()


@router.get("/tests/export/{form}")
def export_tests(
    form: str,
    access: Viewer,
    db: Db,
    numbers: Annotated[str | None, Query(pattern=r"^\d{1,9}(,\d{1,9})*$", max_length=12_000)] = None,
) -> Response:
    if form not in FORMATS:
        raise HTTPException(404, "Unknown format.")
    query = select(TestCase).where(TestCase.project_id == access.project.id).order_by(TestCase.number)
    if numbers:
        query = query.where(TestCase.number.in_([int(n) for n in numbers.split(",")]))
    name, media_type, write = FORMATS[form]
    return Response(
        write(list(db.scalars(query))),
        media_type=f"{media_type}; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


# --- Generation -------------------------------------------------------------------------------------------


@router.post("/tests/generate", status_code=202)
def generate(body: GenerateFrom, access: Editor, db: Db) -> GenerationOut:
    """Test cases from a document or design. An API specification gives API tests."""
    db.execute(select(Project.id).where(Project.id == access.project.id).with_for_update())
    if body.document_id:
        document = find_document(db, access, body.document_id)
        agent = Agent.api_tests if document.kind == DocumentKind.api_spec else Agent.test_cases
        title, ready = document.title, document.status == JobStatus.ready
    else:
        design = db.get(Design, body.design_id)
        if design is None or design.project_id != access.project.id:
            raise HTTPException(404, "Design not found.")
        agent, title, ready = Agent.test_cases, design.title, design.status == JobStatus.ready
    if not ready:
        raise HTTPException(409, f"{title} is still being processed.")
    active = db.scalar(
        select(Analysis.id)
        .where(Analysis.project_id == access.project.id, Analysis.agent.in_(_GENERATORS))
        .where(Analysis.status.in_([JobStatus.queued, JobStatus.running]))
        .limit(1)
    )
    if active:
        raise HTTPException(409, "Tests are already being written in this project. Wait until that is done.")
    generation = Analysis(
        project_id=access.project.id,
        document_id=body.document_id,
        design_id=body.design_id,
        agent=agent,
        engine=engines.current_name(),
        created_by=access.user.id,
    )
    db.add(generation)
    access.audit(db, "tests.generated", title)
    db.commit()
    enqueue(db, generation, generate_tests)
    return GenerationOut.model_validate(generation)


@router.get("/tests/generations/latest")
def latest_generation(access: Viewer, db: Db) -> GenerationOut | None:
    found = db.scalar(
        select(Analysis)
        .where(Analysis.project_id == access.project.id, Analysis.agent.in_(_GENERATORS))
        .order_by(Analysis.created_at.desc())
        .limit(1)
    )
    return GenerationOut.model_validate(found) if found else None
