"""Other companies we hire for part of a job: the plumber, the electrician, the tile setter."""
from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, utc_now
from .contact import ContactMethod


class Subcontractor(Base):
    __tablename__ = "subcontractors"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str]  # the company, or the person if they work alone
    trade: Mapped[str] = mapped_column(default="")  # "Plumbing"
    contact_name: Mapped[str | None]
    phone: Mapped[str | None]
    email: Mapped[str | None]
    preferred_contact: Mapped[ContactMethod | None]
    license_number: Mapped[str | None]
    # If a sub's insurance has run out, a claim for their work can land on us.
    insurance_expires_on: Mapped[date | None]
    # The tax form with their taxpayer number. The accountant needs it to file a 1099.
    w9_on_file: Mapped[bool] = mapped_column(default=False)
    notes: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
