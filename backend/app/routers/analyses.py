import uuid

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import defer

from app.agents.requirements import engines
from app.agents.requirements.export import to_markdown
from app.agents.requirements.schema import Report
from app.models import Agent, Analysis, JobStatus
from app.routers.documents import find_document
from app.routers.jobs import enqueue
from app.schemas import AnalysisOut, AnalysisSummary
from app.security import Access, Db, Editor, Viewer
from app.tasks import analyze_requirements

router = APIRouter(prefix="/projects/{project_id}", tags=["analyses"])


def _find(db: Db, access: Access, analysis_id: uuid.UUID) -> Analysis:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None or analysis.project_id != access.project.id or analysis.agent != Agent.requirements:
        raise HTTPException(404, "Analysis not found.")
    return analysis


@router.get("/analyses")
def list_analyses(access: Viewer, db: Db, document_id: uuid.UUID | None = None) -> list[AnalysisSummary]:
    query = select(Analysis).where(
        Analysis.project_id == access.project.id, Analysis.agent == Agent.requirements
    )
    query = query.options(defer(Analysis.result))
    if document_id:
        query = query.where(Analysis.document_id == document_id)
    return [
        AnalysisSummary.model_validate(a)
        for a in db.scalars(query.order_by(Analysis.created_at.desc()).limit(100))
    ]


@router.post("/documents/{document_id}/analyses", status_code=202)
def start_analysis(document_id: uuid.UUID, access: Editor, db: Db) -> AnalysisOut:
    document = find_document(db, access, document_id)
    db.refresh(document, with_for_update=True)  # two clicks must not start two analyses
    if document.status != JobStatus.ready:
        raise HTTPException(409, "This document is still being processed.")
    active = db.scalar(
        select(Analysis.id).where(
            Analysis.document_id == document.id,
            Analysis.agent == Agent.requirements,
            Analysis.status.in_([JobStatus.queued, JobStatus.running]),
        )
    )
    if active:
        raise HTTPException(409, "An analysis of this document is already running.")
    analysis = Analysis(
        project_id=access.project.id,
        document_id=document.id,
        agent=Agent.requirements,
        engine=engines.current_name(),
        created_by=access.user.id,
    )
    db.add(analysis)
    access.audit(db, "analysis.started", document.title)
    db.commit()
    enqueue(db, analysis, analyze_requirements)
    return AnalysisOut.model_validate(analysis)


@router.get("/analyses/{analysis_id}")
def get_analysis(analysis_id: uuid.UUID, access: Viewer, db: Db) -> AnalysisOut:
    return AnalysisOut.model_validate(_find(db, access, analysis_id))


@router.get("/analyses/{analysis_id}/export.md")
def export(analysis_id: uuid.UUID, access: Viewer, db: Db) -> Response:
    analysis = _find(db, access, analysis_id)
    if analysis.result is None:
        raise HTTPException(409, "This analysis has no result to export.")
    text = to_markdown(analysis.document.title, analysis.engine, Report(**analysis.result))
    return Response(
        text,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="requirement-analysis.md"'},
    )
