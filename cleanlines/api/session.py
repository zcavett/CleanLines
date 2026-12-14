"""Logging in and out, mounted at /api/session, and the rule that everything else needs a login.

How a login is remembered: after the password checks out, Flask sends the browser a cookie
holding the user's id, signed with SECRET_KEY. The browser returns it with every request. The
signature means nobody can edit the id without the key. Flask-Login reads the cookie and
gives us current_user.
"""
from uuid import UUID

from flask import Blueprint, Flask, current_app, redirect, request, url_for
from flask.views import MethodView
from flask_login import LoginManager, UserMixin, current_user, login_user, logout_user

from cleanlines.database.models import User
from cleanlines.database.repositories import UserRepository
from cleanlines.schemas import CredentialsSchema, UserSchema
from cleanlines.services import accounts

from .dependencies import get_database

blueprint = Blueprint("session", __name__)

credentials_schema = CredentialsSchema()
user_schema = UserSchema()

# What a visitor may reach without logging in, as "<blueprint>.<view name>".
PUBLIC_ENDPOINTS = {"session.session", "web.login", "web.static"}


class LoggedInUser(UserMixin):
    """What Flask-Login keeps for the current request. A small copy, not the database model, so
    the database layer does not need to know about Flask."""

    def __init__(self, user: User):
        self.id = user.id
        self.name = user.name
        self.email = user.email


def set_up_login(app: Flask) -> None:
    """Called once from create_app()."""
    login_manager = LoginManager(app)

    @login_manager.user_loader
    def load_user(user_id: str) -> LoggedInUser | None:
        try:
            uuid = UUID(user_id)
        except ValueError:
            return None  # a damaged or very old cookie: treat it as not logged in
        with get_database().session() as session:
            user = UserRepository(session).find(uuid)
            return LoggedInUser(user) if user else None

    @app.before_request
    def require_login():
        """Runs before every view. Returning something here skips the view.

        Everything is private unless listed in PUBLIC_ENDPOINTS, so forgetting to protect a new
        endpoint is impossible. request.endpoint is None for unknown URLs, which become a 404.
        """
        if request.endpoint is None or request.endpoint in PUBLIC_ENDPOINTS or current_user.is_authenticated:
            return None
        if request.path.startswith("/api/") and request.endpoint != "docs.swagger_ui":
            return {"error": "Please log in"}, 401
        return redirect(url_for("web.login"))


class SessionAPI(MethodView):
    """The current login: /api/session"""

    def get(self):
        """
        ---
        summary: Who is logged in
        responses:
          200:
            content:
              application/json:
                schema: UserSchema
          401:
            description: Nobody
        """
        if not current_user.is_authenticated:
            return {"error": "Please log in"}, 401
        return user_schema.dump(current_user)

    def post(self):
        """
        ---
        summary: Log in
        requestBody:
          content:
            application/json:
              schema: CredentialsSchema
        responses:
          200:
            content:
              application/json:
                schema: UserSchema
          401:
            description: Wrong email or password
        """
        credentials = credentials_schema.load(request.get_json())
        with get_database().session() as session:
            user = UserRepository(session).find_by_email(credentials.email)
            if not accounts.password_matches(user, credentials.password):
                current_app.logger.warning("Failed login from %s", request.remote_addr)
                return {"error": "Wrong email or password"}, 401  # does not say which one
            login_user(LoggedInUser(user), remember=True)  # stay logged in after the browser closes
            return user_schema.dump(user)

    def delete(self):
        """
        ---
        summary: Log out
        responses:
          204:
            description: Logged out
        """
        logout_user()
        return "", 204


blueprint.add_url_rule("", view_func=SessionAPI.as_view("session"))
