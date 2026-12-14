from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import JSON
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class ContactMethod(Enum):
    PHONE = "phone"
    EMAIL = "email"


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str]

    # Address, stored as columns on the customer row.
    street: Mapped[str | None]
    city: Mapped[str | None]
    state: Mapped[str | None]
    postal_code: Mapped[str | None]

    # A customer can have several phone numbers. JSON keeps the list in one column;
    # a separate phones table would be the choice if we needed to search or label them.
    phones: Mapped[list[str]] = mapped_column(JSON, default=list)
    email: Mapped[str | None]
    preferred_contact: Mapped[ContactMethod | None]  # Enum columns store the member name, e.g. "EMAIL"
    referral: Mapped[str | None]  # who or what sent them to us
    notes: Mapped[str] = mapped_column(default="")  # gate codes, dogs, how they like to be contacted
