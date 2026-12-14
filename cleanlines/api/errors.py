"""Turning exceptions into JSON error responses.

Views and services just raise; these handlers pick the status code. Every error
response has the same shape: {"error": "...", "details": {...}}.
"""
from flask import Flask
from marshmallow import ValidationError
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException

from cleanlines.errors import Conflict, NotFound, UnreadableImage


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(ValidationError)
    def handle_validation_error(error: ValidationError):
        # error.messages maps each bad field to what was wrong with it,
        # e.g. {"name": ["Missing data for required field."]}
        return {"error": "Invalid request", "details": error.messages}, 400

    @app.errorhandler(NotFound)
    def handle_not_found(error: NotFound):
        return {"error": str(error)}, 404

    @app.errorhandler(Conflict)
    def handle_conflict(error: Conflict):
        return {"error": str(error)}, 409

    @app.errorhandler(UnreadableImage)
    def handle_unreadable_image(error: UnreadableImage):
        return {"error": str(error)}, 400

    @app.errorhandler(IntegrityError)
    def handle_integrity_error(error: IntegrityError):
        # The database refused, nearly always because of a foreign key: deleting a customer who
        # still has jobs, for example. The details go to the log, since they contain SQL.
        app.logger.warning("Database constraint: %s", error.orig)
        return {"error": "Other records still depend on this, so it cannot be changed that way"}, 409

    @app.errorhandler(HTTPException)
    def handle_http_exception(error: HTTPException):
        # Errors Flask raises itself: unknown URL (404), wrong verb (405), body not JSON (415)...
        return {"error": error.description}, error.code
