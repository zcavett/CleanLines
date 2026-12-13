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


class TestConfig(Config):
    # "sqlite://" is an in-memory database: fast, and thrown away when the test ends.
    DATABASE_URL = "sqlite://"
    DATABASE_ECHO = False
    TESTING = True
