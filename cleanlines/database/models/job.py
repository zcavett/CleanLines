"""Jobs: the work for one customer, and the hub everything else connects to.

A job exists from the first phone call (status "lead") until it is closed or lost. Tasks,
expenses, work packages, photos, change orders and the activity log are parts of the job. Estimates and
invoices are aggregates of their own that point at a job through their job_id column.

index=True on a foreign key makes "all photos for job 7" fast. Databases index primary keys
automatically, but not foreign keys.
"""
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import JSON, CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, utc_now
from .billing import ChangeOrder


class JobStatus(Enum):
    """The sales and work pipeline, in order. The job board shows one column per status."""
    LEAD = "lead"                # someone called; nothing priced yet
    ESTIMATING = "estimating"    # working on, or waiting on, an estimate
    APPROVED = "approved"        # customer said yes; not started
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"      # work done; money may still be owed
    CLOSED = "closed"            # work done and paid
    LOST = "lost"                # customer said no


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id"), index=True)
    title: Mapped[str]
    instructions: Mapped[str] = mapped_column(default="")
    assignee: Mapped[str | None]  # a plain name: helpers do not need a login
    due_on: Mapped[date | None]
    done: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class Receipt(Base):
    """Proof of an expense: a photo of the paper receipt, or a PDF. Like Photo, this row holds
    storage keys and the file itself is in file storage."""
    __tablename__ = "receipts"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    expense_id: Mapped[UUID] = mapped_column(ForeignKey("expenses.id"), index=True)

    original_key: Mapped[str]
    # The smaller JPEGs for the screen. A PDF has none.
    display_key: Mapped[str | None]
    thumb_key: Mapped[str | None]

    original_filename: Mapped[str]
    content_type: Mapped[str]  # of the original, e.g. "application/pdf"
    size_bytes: Mapped[int]
    sha256: Mapped[str]  # fingerprint, see Photo.sha256
    uploaded_by: Mapped[str]
    uploaded_at: Mapped[datetime] = mapped_column(default=utc_now)

    expense: Mapped[Expense] = relationship(back_populates="receipts")


class Expense(Base):
    __tablename__ = "expenses"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id"), index=True)
    spent_on: Mapped[date]
    description: Mapped[str]
    vendor: Mapped[str | None]
    amount: Mapped[Decimal]
    category: Mapped[str] = mapped_column(default="materials")
    # Set when this is a payment to a subcontractor: the work it paid for.
    work_package_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("work_packages.id", name="fk_expenses_work_package_id"), index=True)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)

    # back_populates links the two sides: adding to this list also sets receipt.expense.
    # lazy="selectin": loading many expenses fetches all their receipts in one more query, not one
    # query per expense. Every screen that shows expenses shows their receipts too.
    receipts: Mapped[list[Receipt]] = relationship(
        back_populates="expense", cascade="all, delete-orphan", order_by=Receipt.uploaded_at, lazy="selectin")


class WorkStatus(Enum):
    """Where we are with the people doing it. See services/schedule.py."""
    PLANNED = "planned"      # on the schedule, nobody asked yet
    ASKED = "asked"          # waiting for the subcontractor to answer
    CONFIRMED = "confirmed"  # they said yes to these dates
    DONE = "done"


class WorkPackage(Base):
    """One part of a job done by one company, or by our own crew: "Plumbing rough-in".

    Contractors call the description of what is included the "scope of work". Writing it down,
    with the price, is what settles arguments later about what a subcontractor agreed to do.
    """
    __tablename__ = "work_packages"
    __table_args__ = (
        CheckConstraint("NOT (own_crew AND subcontractor_id IS NOT NULL)", name="ck_work_packages_one_doer"),
        CheckConstraint("(start_on IS NULL) = (end_on IS NULL)", name="ck_work_packages_both_dates"),
        CheckConstraint("end_on >= start_on", name="ck_work_packages_dates_in_order"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id"), index=True)
    title: Mapped[str]
    scope: Mapped[str] = mapped_column(default="")
    # Either one of these, or neither while we are still looking for somebody.
    subcontractor_id: Mapped[UUID | None] = mapped_column(ForeignKey("subcontractors.id"), index=True)
    own_crew: Mapped[bool] = mapped_column(default=False)
    start_on: Mapped[date | None]
    end_on: Mapped[date | None]  # the last day of work, not the day after
    agreed_price: Mapped[Decimal | None]  # what they charge us; the customer never sees it
    status: Mapped[WorkStatus] = mapped_column(default=WorkStatus.PLANNED)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)

    # No cascade: the expenses belong to the job, and this list only points at some of them.
    payments: Mapped[list[Expense]] = relationship(order_by=Expense.spent_on)


class PhotoPhase(Enum):
    BEFORE = "before"
    DURING = "during"
    AFTER = "after"
    ISSUE = "issue"


class Photo(Base):
    """One jobsite photo. The image files live in file storage (see cleanlines/storage.py),
    never in the database; this row holds their storage keys and what we know about them.
    """
    __tablename__ = "photos"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id"), index=True)

    # Three sizes of the same picture. The original is kept untouched as evidence;
    # screens use the two smaller JPEGs.
    original_key: Mapped[str]
    display_key: Mapped[str]
    thumb_key: Mapped[str]

    original_filename: Mapped[str]
    content_type: Mapped[str]  # of the original, e.g. "image/heic"
    size_bytes: Mapped[int]
    width: Mapped[int]
    height: Mapped[int]
    # Fingerprint of the original's bytes. Uploading the same file twice gives the same value,
    # so a retry on bad jobsite signal does not create a duplicate.
    sha256: Mapped[str]

    # Clock time where the photo was taken, from EXIF. Cameras record local time, usually with
    # no timezone, so this is NOT UTC like uploaded_at.
    taken_at: Mapped[datetime]
    latitude: Mapped[float | None]  # float is fine here: coordinates are measurements, not money
    longitude: Mapped[float | None]

    phase: Mapped[PhotoPhase | None]
    # Chosen as the job's picture. At most one per job; with none chosen, the latest photo is used.
    is_cover: Mapped[bool] = mapped_column(default=False)
    caption: Mapped[str] = mapped_column(default="")
    exif: Mapped[dict] = mapped_column(JSON, default=dict)  # everything else the camera wrote

    uploaded_by: Mapped[str]
    uploaded_at: Mapped[datetime] = mapped_column(default=utc_now)
    # Soft delete: set this instead of deleting the row, so a mistake can be undone.
    # "flask purge-photos" removes the files and the row later.
    deleted_at: Mapped[datetime | None]


class ActivityKind(Enum):
    NOTE = "note"    # typed by a person
    EVENT = "event"  # recorded by the app, e.g. "Estimate #3 approved"


class Activity(Base):
    """One entry in a job's history: who said or did what, and when."""
    __tablename__ = "activities"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id"), index=True)
    kind: Mapped[ActivityKind]
    text: Mapped[str]
    author: Mapped[str]  # the name at the time, so history survives a user being renamed or removed
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("end_on IS NULL OR start_on IS NULL OR end_on >= start_on", name="ck_jobs_dates_in_order"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str]
    description: Mapped[str] = mapped_column(default="")
    customer_id: Mapped[UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    status: Mapped[JobStatus] = mapped_column(default=JobStatus.LEAD, index=True)
    # When it last moved, so that the board can point out jobs that are stuck.
    status_changed_at: Mapped[datetime] = mapped_column(default=utc_now)

    # Where the work happens. Often not the customer's own address (rentals, flips).
    street: Mapped[str | None]
    city: Mapped[str | None]
    state: Mapped[str | None]
    postal_code: Mapped[str | None]

    start_on: Mapped[date | None]
    end_on: Mapped[date | None]
    hide_cover: Mapped[bool] = mapped_column(default=False)  # show no picture, even if there are photos
    created_at: Mapped[datetime] = mapped_column(default=utc_now)

    tasks: Mapped[list[Task]] = relationship(cascade="all, delete-orphan", order_by=Task.created_at)
    expenses: Mapped[list[Expense]] = relationship(cascade="all, delete-orphan", order_by=Expense.created_at)
    work_packages: Mapped[list[WorkPackage]] = relationship(
        cascade="all, delete-orphan", order_by=WorkPackage.created_at
    )
    photos: Mapped[list[Photo]] = relationship(cascade="all, delete-orphan", order_by=Photo.taken_at)
    activities: Mapped[list[Activity]] = relationship(cascade="all, delete-orphan", order_by=Activity.created_at)
    change_orders: Mapped[list[ChangeOrder]] = relationship(cascade="all, delete-orphan", order_by=ChangeOrder.created_at)
