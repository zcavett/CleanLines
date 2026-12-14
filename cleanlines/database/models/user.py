"""People who can log in. A 1-2 person shop needs no roles or permissions yet."""
from uuid import UUID, uuid4

from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(unique=True)  # always stored lowercase, see services/accounts.py
    name: Mapped[str]

    # Never the password itself: a one-way hash, so a stolen database does not reveal passwords.
    password_hash: Mapped[str]
