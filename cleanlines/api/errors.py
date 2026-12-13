"""Turning exceptions into JSON error responses.

Views and services just raise; these handlers pick the status code. Every error
response has the same shape: {"error": "...", "details": {...}}.
"""
from flask import Flask
from marshmallow import ValidationError
from werkzeug.exceptions import HTTPException

from cleanlines.errors import NotFound


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(ValidationError)
    def handle_validation_error(error: ValidationError):
        # error.messages maps each bad field to what was wrong with it,
        # e.g. {"name": ["Missing data for required field."]}
        return {"error": "Invalid request", "details": error.messages}, 400

    @app.errorhandler(NotFound)
    def handle_not_found(error: NotFound):
        return {"error": str(error)}, 404

    @app.errorhandler(NotImplementedError)
    def handle_not_implemented(error: NotImplementedError):
        return {"error": str(error)}, 501

    @app.errorhandler(HTTPException)
    def handle_http_exception(error: HTTPException):
        # Errors Flask raises itself: unknown URL (404), wrong verb (405), body not JSON (415)...
        return {"error": error.description}, error.code
