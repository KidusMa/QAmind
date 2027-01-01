import functools
import logging

from langgraph.runtime import Runtime

from app.db import new_session
from app.models import AgentStep, JobStatus, now

log = logging.getLogger(__name__)


def logged_step(name: str):
    """Record a graph node in the agent log. The node returns (state update, facts to log)."""

    def wrap(node):
        @functools.wraps(node)
        def run(state, runtime: Runtime):
            with new_session() as db:
                step = AgentStep(analysis_id=runtime.context.analysis_id, name=name, status=JobStatus.running)
                db.add(step)
                db.commit()
                try:
                    update, detail = node(state, runtime)
                except Exception as exc:
                    step.status, step.detail = JobStatus.failed, {"error": type(exc).__name__}
                    raise
                else:
                    step.status, step.detail = JobStatus.ready, detail
                    return update
                finally:
                    step.finished_at = now()
                    db.commit()
                    seconds = (step.finished_at - step.started_at).total_seconds()
                    log.info("agent step %s %s in %.2fs", name, step.status, seconds)

        # LangGraph reads the signature to decide what to pass in.
        del run.__wrapped__
        run.__annotations__ = {"runtime": Runtime}
        return run

    return wrap
