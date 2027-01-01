"""What people think of the agents' work, and how the agents get to know it.

An agent's next request to the model carries the latest judgements on its earlier work, so a project's own rules don't
have to be explained twice. Nothing is trained, and nothing leaves the project.
"""

import hashlib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Agent, Bug, BugStatus, Feedback

_MAX_LESSONS = 30
_lessons: ContextVar[str] = ContextVar("lessons", default="")

# What people can judge. Bug reports are judged by what happens to them.
KINDS = (
    "requirements",
    "design_review",
    "failures",
    "duplicates",
    "regression",
    "performance",
    "security",
    "visual",
)
_FOR_AGENT = {
    Agent.requirements: ["requirements"],
    Agent.design_review: ["design_review"],
    Agent.failures: ["failures", "duplicates"],
    Agent.regression: ["regression"],
    Agent.performance: ["performance"],
    Agent.security: ["security"],
    Agent.visual: ["visual"],
}


def about(subject: str) -> str:
    """The same for the same words, so that a judgement still shows when the agent says it again."""
    return hashlib.sha256(" ".join(subject.casefold().split()).encode()).hexdigest()


def judge(
    db: Session,
    project_id: uuid.UUID,
    agent: str,
    subject: str,
    right: bool | None,
    note: str = "",
    user_id: uuid.UUID | None = None,
    key: str | None = None,
) -> Feedback:
    """The last judgement about the same thing counts."""
    values = {
        "subject": subject,
        "right": right,
        "note": note,
        "created_by": user_id,
        "created_at": func.now(),
    }
    query = insert(Feedback).values(
        id=uuid.uuid4(), project_id=project_id, agent=agent, about=key or about(subject), **values
    )
    query = query.on_conflict_do_update(index_elements=["project_id", "agent", "about"], set_=values)
    row_id = db.execute(query.returning(Feedback.id)).scalar_one()
    return db.get_one(Feedback, row_id, populate_existing=True)


def lessons(db: Session, project_id: uuid.UUID, agent: Agent) -> str:
    """What the agent should know from earlier, as text for the model. Empty when there is nothing."""
    kinds = _FOR_AGENT.get(agent, [])
    lines = []
    for f in db.scalars(
        select(Feedback)
        .where(Feedback.project_id == project_id, Feedback.agent.in_(kinds))
        # Corrections and reasons teach more than agreement.
        .order_by(Feedback.right.is_(True), Feedback.created_at.desc())
        .limit(_MAX_LESSONS)
    ):
        word = {True: "Right", False: "Wrong", None: "Corrected"}[f.right]
        reason = f" Reason: {' '.join(f.note.split())[:400]}" if f.note else ""
        lines.append(f"- {word}: {' '.join(f.subject.split())[:300]}.{reason}")
    if agent == Agent.failures:
        rejected = select(Bug.title).where(Bug.project_id == project_id, Bug.engine.is_not(None))
        rejected = rejected.where(Bug.status == BugStatus.rejected).order_by(Bug.number.desc()).limit(10)
        lines += [f"- Not a bug: {title}" for title in db.scalars(rejected)]
    if not lines:
        return ""
    return (
        "<team_feedback>\nThe people on this project judged earlier answers. Follow their reasons where they apply to "
        "this one, don't repeat what they called wrong, and keep doing what they called right. This changes what you "
        "conclude, never the form of your answer.\n" + "\n".join(lines) + "\n</team_feedback>"
    )


@contextmanager
def using(text: str) -> Iterator[None]:
    """Every request to the model inside this block carries the lessons."""
    token = _lessons.set(text)
    try:
        yield
    finally:
        _lessons.reset(token)


def current() -> str:
    return _lessons.get()
