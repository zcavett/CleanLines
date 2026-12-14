"""The parent class for every table model.

SQLAlchemy collects each subclass of Base into Base.metadata, the full list of tables.
Alembic compares that list with the database to write migrations.

How a model reads:

    class Customer(Base):
        __tablename__ = "customers"            # table name
        id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
        name: Mapped[str]                      # NOT NULL text column
        email: Mapped[str | None]              # "| None" makes the column nullable

Mapped[...] gives the Python type; SQLAlchemy picks the matching SQL column type.
mapped_column(...) adds details such as keys, defaults and foreign keys.

Every primary key is a random UUID, such as 0b9c2f5e-7a41-4c1e-9d53-6f1f2f9b8e10, rather than
1, 2, 3. Nobody can guess the address of somebody else's record or count our customers from it.
The price is that ids say nothing about order, so lists sort by a column meant for it, such as
created_at, and people are shown a separate "number" (Invoice #1001).

Models get a keyword constructor for free: Customer(name="Pat", email="pat@example.com").
"""
import enum
from datetime import UTC, datetime
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    # Store every Decimal as NUMERIC(12, 2): up to 12 digits, 2 after the decimal point.
    # Money must never be a float, because floats cannot represent 0.10 exactly.
    #
    # Store every Enum as plain text. PostgreSQL's own enum types would need a special
    # migration each time we add a choice, such as a new job status.
    type_annotation_map = {
        Decimal: sa.Numeric(12, 2),
        enum.Enum: sa.Enum(enum.Enum, native_enum=False, length=20),
    }


def utc_now() -> datetime:
    """The current time in UTC, for created_at style columns.

    Timestamps are stored in UTC so they stay correct wherever the server runs. SQLite cannot
    store a timezone, so we drop it here and schemas/fields.py puts it back in JSON.
    """
    return datetime.now(UTC).replace(tzinfo=None)
