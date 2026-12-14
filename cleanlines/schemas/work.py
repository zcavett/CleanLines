"""Subcontractors, the work packages given to them, and the schedule."""
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from marshmallow import Schema, ValidationError, fields, post_load, validates_schema
from marshmallow.validate import Length, Range

from cleanlines.database.models import ContactMethod, Expense, JobStatus, Subcontractor, WorkPackage, WorkStatus
from cleanlines.services import schedule
from cleanlines.services.schedule import WarningKind

from .fields import Money, RequiredText, UtcDateTime
from .job import ExpenseSchema


class SubcontractorSchema(Schema):
    id = fields.UUID(dump_only=True)
    name = RequiredText(metadata={"example": "Ace Plumbing"})
    trade = fields.String(load_default="", metadata={"example": "Plumbing"})
    contact_name = fields.String(allow_none=True, load_default=None)
    phone = fields.String(allow_none=True, load_default=None, metadata={"example": "555-0140"})
    email = fields.Email(allow_none=True, load_default=None)
    preferred_contact = fields.Enum(ContactMethod, by_value=True, allow_none=True, load_default=None)
    license_number = fields.String(allow_none=True, load_default=None)
    insurance_expires_on = fields.Date(allow_none=True, load_default=None)
    w9_on_file = fields.Boolean(load_default=False)
    notes = fields.String(load_default="")
    created_at = UtcDateTime(dump_only=True)

    @post_load
    def make_subcontractor(self, data: dict, **kwargs) -> Subcontractor:
        return Subcontractor(**data)


@dataclass
class SubcontractorFilter:
    search: str | None


class SubcontractorFilterSchema(Schema):
    """Query string for GET /subcontractors, e.g. ?search=plumb"""
    search = fields.String(load_default=None, metadata={"description": "Part of a name, trade or contact"})

    @post_load
    def make_filter(self, data: dict, **kwargs) -> SubcontractorFilter:
        return SubcontractorFilter(**data)


class WorkPackageSchema(Schema):
    id = fields.UUID(dump_only=True)
    job_id = fields.UUID(dump_only=True)
    title = RequiredText(metadata={"example": "Plumbing rough-in"})
    scope = fields.String(load_default="", metadata={"description": "What is included, and what is not"})
    subcontractor_id = fields.UUID(allow_none=True, load_default=None)
    own_crew = fields.Boolean(load_default=False, metadata={"description": "We do this ourselves"})
    start_on = fields.Date(allow_none=True, load_default=None)
    end_on = fields.Date(allow_none=True, load_default=None, metadata={"description": "Left out: one day's work"})
    agreed_price = Money(allow_none=True, load_default=None, validate=Range(min=0),
                         metadata={"description": "What the subcontractor charges us", "example": "1800.00"})
    status = fields.Enum(WorkStatus, by_value=True, dump_only=True)
    paid = fields.Function(lambda work: str(schedule.amount_paid(work)))
    left_to_pay = fields.Function(lambda work: str(schedule.left_to_pay(work)))
    payments = fields.List(fields.Nested(ExpenseSchema), dump_only=True)

    @post_load
    def make_work(self, data: dict, **kwargs) -> WorkPackage:
        return WorkPackage(status=WorkStatus.PLANNED, **data)


class WorkPackageUpdateSchema(Schema):
    """Body for PATCH: only the fields to change. Returns a dict, like TaskUpdateSchema."""
    title = fields.String(validate=Length(min=1))
    scope = fields.String()
    subcontractor_id = fields.UUID(allow_none=True)
    own_crew = fields.Boolean()
    start_on = fields.Date(allow_none=True)
    end_on = fields.Date(allow_none=True)
    agreed_price = Money(allow_none=True, validate=Range(min=0))
    status = fields.Enum(WorkStatus, by_value=True)


class SubcontractorPaymentSchema(Schema):
    """Everything is optional: by default, the whole amount that is left, today."""
    spent_on = fields.Date(load_default=date.today)
    amount = Money(allow_none=True, load_default=None, validate=Range(min=0, min_inclusive=False))

    @post_load
    def make_expense(self, data: dict, **kwargs) -> Expense:
        return Expense(**data)


class ScheduleWarningSchema(Schema):
    kind = fields.Enum(WarningKind, by_value=True)
    text = fields.String()


class ScheduledWorkSchema(Schema):
    """Response only: one bar on the schedule."""
    work = fields.Nested(WorkPackageSchema)
    job_id = fields.UUID(attribute="job.id")
    job_name = fields.String(attribute="job.name")
    job_status = fields.Enum(JobStatus, by_value=True, attribute="job.status")
    job_street = fields.String(attribute="job.street")
    job_city = fields.String(attribute="job.city")
    subcontractor = fields.Nested(SubcontractorSchema, allow_none=True)
    warnings = fields.List(fields.Nested(ScheduleWarningSchema))


@dataclass
class ScheduleFilter:
    start: date | None
    end: date | None
    job_id: UUID | None
    subcontractor_id: UUID | None


class ScheduleFilterSchema(Schema):
    """Query string for GET /schedule, e.g. ?start=2026-12-14&end=2027-01-10"""
    start = fields.Date(load_default=None)
    end = fields.Date(load_default=None)
    job_id = fields.UUID(load_default=None, metadata={"description": "Only this job, even if it is closed"})
    subcontractor_id = fields.UUID(load_default=None, metadata={"description": "Only this one, closed jobs included"})

    @validates_schema
    def check_order(self, data: dict, **kwargs) -> None:
        if data["start"] and data["end"] and data["end"] < data["start"]:
            raise ValidationError("The end is before the start", "end")

    @post_load
    def make_filter(self, data: dict, **kwargs) -> ScheduleFilter:
        return ScheduleFilter(**data)
