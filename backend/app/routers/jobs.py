import logging

import dramatiq
from fastapi import HTTPException

from app.models import Analysis, Design, Document, JobStatus, TestRun
from app.security import Db

log = logging.getLogger(__name__)


def enqueue(db: Db, row: Document | Design | Analysis | TestRun, actor: dramatiq.Actor) -> None:
    """Hand a saved row to the worker. If the queue is down, say so on the row instead of leaving it stuck."""
    try:
        actor.send(str(row.id))
    except Exception:
        log.exception("could not queue %s", actor.actor_name)
        row.status, row.error = JobStatus.failed, "The job queue is not available. Try again in a moment."
        db.commit()
        raise HTTPException(503, row.error) from None
