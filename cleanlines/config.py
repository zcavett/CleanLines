"""App settings. Flask copies the UPPERCASE attributes of a class into app.config.

Pick a config by passing the class to create_app(). Values that differ between machines
(like the database address) come from environment variables so they never live in code.
"""
import os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTANCE_FOLDER = os.path.join(PROJECT_ROOT, "instance")  # local files that are not code, like the SQLite db


class Config:
    # SQLAlchemy database URL. Examples:
    #   sqlite:////absolute/path/to/file.db
    #   postgresql+psycopg://user:password@localhost/cleanlines
    DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{os.path.join(INSTANCE_FOLDER, 'cleanlines.db')}")

    # Set to True to print every SQL statement SQLAlchemy runs. Useful when learning.
    DATABASE_ECHO = os.environ.get("DATABASE_ECHO", "false").lower() == "true"

    # Signs the login cookie. Anyone who knows it can log in as anybody, so it is never in the
    # code. Left unset, create_app() makes a random one and keeps it in instance/secret_key.
    SECRET_KEY = os.environ.get("SECRET_KEY")

    # Cookie rules. HttpOnly hides the login cookie from JavaScript. SameSite=Lax stops other
    # websites from sending requests with it. Secure means "https only": turn it on in production.
    SESSION_COOKIE_HTTPONLY = REMEMBER_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = REMEMBER_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = REMEMBER_COOKIE_SECURE = os.environ.get("HTTPS_ONLY", "false").lower() == "true"

    # Where photos go. None keeps them in memory, for tests.
    UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER", os.path.join(INSTANCE_FOLDER, "uploads"))
    # The largest request accepted: one big phone photo. Flask answers 413 to anything larger.
    MAX_CONTENT_LENGTH = 40 * 1024 * 1024

    # Printed at the top of estimates and invoices.
    COMPANY_NAME = os.environ.get("COMPANY_NAME", "Your company name")
    COMPANY_DETAILS = os.environ.get("COMPANY_DETAILS", "Set COMPANY_NAME and COMPANY_DETAILS to change this")


class TestConfig(Config):
    # "sqlite://" is an in-memory database: fast, and thrown away when the test ends.
    DATABASE_URL = "sqlite://"
    DATABASE_ECHO = False
    TESTING = True
    SECRET_KEY = "only for tests"
    UPLOAD_FOLDER = None
