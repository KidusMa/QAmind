"""Administration: `python -m app.cli migrate | create-user | reindex`."""

import argparse
import getpass

from alembic import command
from alembic.config import Config
from langgraph.checkpoint.postgres import PostgresSaver
from sqlalchemy import select

from app import bugs, knowledge
from app.config import get_settings
from app.db import new_session
from app.models import Bug, Document, Issue, JobStatus, User
from app.security import hash_password


def migrate() -> None:
    command.upgrade(Config("alembic.ini"), "head")
    url = get_settings().database_url.replace("postgresql+psycopg://", "postgresql://")
    with PostgresSaver.from_conn_string(url) as saver:
        saver.setup()


def create_user(email: str, name: str) -> None:
    password = getpass.getpass("Password (at least 10 characters): ")
    if len(password) < 10:
        raise SystemExit("The password is too short.")
    with new_session() as db:
        db.add(User(email=email.lower(), name=name, password_hash=hash_password(password)))
        db.commit()


def reindex() -> None:
    """Rebuild the vector index. Needed after changing the embedding model."""
    with new_session() as db:
        for document_id in db.scalars(select(Document.id).where(Document.status == JobStatus.ready)).all():
            document = db.get_one(Document, document_id)
            document.chunk_count = knowledge.index(document.project_id, document.id, document.text or "")
            db.commit()
            print("indexed", document.title)
        bugs.index(db, list(db.scalars(select(Bug))))
        for issue in db.scalars(select(Issue)):
            knowledge.index_issues(issue.project_id, {issue.id: f"{issue.title}\n{issue.body}"})
        print("indexed bugs and issues")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="create or update the database tables")
    commands.add_parser("reindex", help="rebuild the vector index after changing the embedding model")
    new_user = commands.add_parser("create-user", help="add an account when sign-up is turned off")
    new_user.add_argument("email")
    new_user.add_argument("name")
    args = parser.parse_args()
    if args.command == "create-user":
        create_user(args.email, args.name)
    else:
        {"migrate": migrate, "reindex": reindex}[args.command]()
