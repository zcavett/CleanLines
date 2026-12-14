"""Things many views need."""
from uuid import UUID

from flask import current_app
from flask_login import current_user
from sqlalchemy.orm import Session

from cleanlines.database import Database
from cleanlines.database.repositories import JobRepository
from cleanlines.services import jobs
from cleanlines.storage import Storage


def get_database() -> Database:
    """The app's Database. create_app() stores it in app.extensions["database"].

    current_app is Flask's pointer to the app handling the current request, which lets
    views reach app-wide objects without importing the app (that would be a circular import).
    """
    return current_app.extensions["database"]


def get_storage() -> Storage:
    """Where uploaded files are kept. Also set up by create_app()."""
    return current_app.extensions["storage"]


def record_job_event(session: Session, job_id: UUID | None, text: str) -> None:
    """Add a line to a job's history, signed by whoever is logged in.

    An estimate or invoice may have no job, and then there is no history to write to.
    """
    if job_id is not None:
        jobs.record_event(JobRepository(session).get(job_id), text, current_user.name)
