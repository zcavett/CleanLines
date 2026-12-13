"""The parent class for every table model.

SQLAlchemy collects each subclass of Base into Base.metadata, the full list of tables.
Database.create_tables() reads that list to build the schema.

How a model reads:

    class Customer(Base):
        __tablename__ = "customers"            # table name
        id: Mapped[int] = mapped_column(primary_key=True)
        name: Mapped[str]                      # NOT NULL text column
        email: Mapped[str | None]              # "| None" makes the column nullable

Mapped[...] gives the Python type; SQLAlchemy picks the matching SQL column type.
mapped_column(...) adds details such as keys, defaults and foreign keys.
Models get a keyword constructor for free: Customer(name="Pat", email="pat@example.com").
"""
from decimal import Decimal

from sqlalchemy import Numeric
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    # Store every Decimal as NUMERIC(12, 2): up to 12 digits, 2 after the decimal point.
    # Money must never be a float, because floats cannot represent 0.10 exactly.
    type_annotation_map = {Decimal: Numeric(12, 2)}
