"""Errors shared by every layer.

They are plain Python exceptions, so the database and service layers do not depend on Flask.
The API layer (api/errors.py) decides which HTTP status each one becomes.
"""


class NotFound(Exception):
    """A record was asked for by id and does not exist. The API turns this into a 404."""
