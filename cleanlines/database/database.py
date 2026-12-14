"""Connecting to the database and running work inside transactions.

Three SQLAlchemy ideas to know:

  Engine          Knows how to reach the database and keeps a pool of open connections.
                  Create one per app and share it.
  Session         A short-lived "unit of work". You load, add and change objects through it,
                  then commit to save everything in one transaction, or roll back to undo it.
                  Use one session per request (or per job) and close it when done.
  sessionmaker    A factory that builds sessions already pointed at our engine.

Typical use:

    database = Database("sqlite:///cleanlines.db")

    with database.session() as session:
        session.add(Customer(name="Pat"))
    # leaving the block commits; an exception inside it rolls back instead
"""
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from .models import Base


def _enforce_foreign_keys(connection, _record) -> None:
    """SQLite ignores foreign keys unless each new connection asks for them.

    With them on, deleting a customer who still has jobs is an error instead of leaving jobs
    that point at nobody. PostgreSQL always enforces them.
    """
    connection.execute("PRAGMA foreign_keys=ON")


class Database:
    def __init__(self, url: str, echo: bool = False):
        self.url = url
        self.engine: Engine = self._create_engine(url, echo)

        # expire_on_commit=False keeps loaded values readable after commit. Without it,
        # touching customer.name after the commit would run another query to reload it.
        self.session_factory: sessionmaker[Session] = sessionmaker(bind=self.engine, expire_on_commit=False)

    @staticmethod
    def _create_engine(url: str, echo: bool) -> Engine:
        if url in ("sqlite://", "sqlite:///:memory:"):
            # An in-memory SQLite database lives inside a single connection. StaticPool makes
            # every session reuse that one connection, so they all see the same data.
            engine = create_engine(
                url, echo=echo, poolclass=StaticPool, connect_args={"check_same_thread": False}
            )
        else:
            engine = create_engine(url, echo=echo)
        if engine.dialect.name == "sqlite":
            event.listen(engine, "connect", _enforce_foreign_keys)
        return engine

    def create_tables(self) -> None:
        """Create every table straight from the models. For tests, which start from nothing.

        Real databases are built and changed with Alembic ("alembic upgrade head"), because
        create_all() never changes a table that already exists.
        """
        Base.metadata.create_all(self.engine)

    def drop_tables(self) -> None:
        """Delete every table and its data. For tests and local resets only."""
        Base.metadata.drop_all(self.engine)

    @contextmanager
    def session(self) -> Iterator[Session]:
        """Open a session for one unit of work and close it afterwards.

        Commits if the block finishes normally. Rolls back if anything raises, so a failed
        request never leaves half its changes saved.
        """
        session = self.session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def dispose(self) -> None:
        """Close every pooled connection. Call when shutting down (or at the end of a test)."""
        self.engine.dispose()
