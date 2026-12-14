"""Errors shared by every layer.

They are plain Python exceptions, so the database and service layers do not depend on Flask.
The API layer (api/errors.py) decides which HTTP status each one becomes.
"""


class NotFound(Exception):
    """A record was asked for by id and does not exist. The API turns this into a 404."""


class Conflict(Exception):
    """The request is well formed, but a business rule forbids it right now, such as paying a
    void invoice. The API turns this into a 409."""


class UnreadableImage(Exception):
    """An uploaded file is not a picture we can open. The API turns this into a 400."""
