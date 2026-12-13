"""Things views need that are created once, when the app starts."""
from flask import current_app

from cleanlines.database import Database


def get_database() -> Database:
    """The app's Database. create_app() stores it in app.extensions["database"].

    current_app is Flask's pointer to the app handling the current request, which lets
    views reach app-wide objects without importing the app (that would be a circular import).
    """
    return current_app.extensions["database"]
