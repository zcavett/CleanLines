from dataclasses import dataclass
from datetime import date
from uuid import UUID

from marshmallow import Schema, fields, post_load
from marshmallow.validate import Length

from cleanlines.database.models import ActivityKind, Expense, Job, JobStatus, Task
from cleanlines.services.workflow import JobCard, Urgency

from .fields import Money, RequiredText, UtcDateTime
from .photo import photo_url
from .receipt import ReceiptSchema


class TaskSchema(Schema):
    id = fields.UUID(dump_only=True)
    job_id = fields.UUID(dump_only=True)
    title = RequiredText(metadata={"example": "Prep walls"})
    assignee = fields.String(allow_none=True, load_default=None, metadata={"example": "Sam"})
    instructions = fields.String(load_default="", metadata={"example": "Tape edges first"})
    due_on = fields.Date(allow_none=True, load_default=None)
    done = fields.Boolean(load_default=False)

    @post_load
    def make_task(self, data: dict, **kwargs) -> Task:
        return Task(**data)


class TaskUpdateSchema(Schema):
    """Body for PATCH /jobs/<id>/tasks/<task_id>: only the fields to change.

    No defaults and no @post_load on purpose. Loading {"done": true} must give back exactly
    {"done": True}, so the update changes that field and leaves the others alone.
    """
    title = fields.String(validate=Length(min=1))
    assignee = fields.String(allow_none=True)
    instructions = fields.String()
    due_on = fields.Date(allow_none=True)
    done = fields.Boolean()


class ExpenseSchema(Schema):
    id = fields.UUID(dump_only=True)
    spent_on = fields.Date(load_default=date.today)
    description = RequiredText(metadata={"example": "Paint"})
    vendor = fields.String(allow_none=True, load_default=None, metadata={"example": "Home Depot"})
    amount = Money(required=True, metadata={"example": "150.00", "description": "Negative for a return"})
    category = fields.String(load_default="materials")
    work_package_id = fields.UUID(dump_only=True, metadata={"description": "Set on payments to subcontractors"})
    receipts = fields.List(fields.Nested(ReceiptSchema), dump_only=True)

    @post_load
    def make_expense(self, data: dict, **kwargs) -> Expense:
        return Expense(**data)


class JobSchema(Schema):
    id = fields.UUID(dump_only=True)
    name = RequiredText(metadata={"example": "Kitchen repaint"})
    description = fields.String(load_default="")
    customer_id = fields.UUID(required=True)
    status = fields.Enum(JobStatus, by_value=True, load_default=JobStatus.LEAD)

    street = fields.String(allow_none=True, load_default=None)
    city = fields.String(allow_none=True, load_default=None)
    state = fields.String(allow_none=True, load_default=None)
    postal_code = fields.String(allow_none=True, load_default=None)

    start_on = fields.Date(allow_none=True, load_default=None)
    end_on = fields.Date(allow_none=True, load_default=None)
    created_at = UtcDateTime(dump_only=True)

    tasks = fields.List(fields.Nested(TaskSchema), dump_only=True)
    expenses = fields.List(fields.Nested(ExpenseSchema), dump_only=True)

    @post_load
    def make_job(self, data: dict, **kwargs) -> Job:
        return Job(**data)


class JobUpdateSchema(Schema):
    """Body for PATCH /jobs/<id>: only the fields to change. Returns a dict, like TaskUpdateSchema."""
    name = fields.String(validate=Length(min=1))
    description = fields.String()
    status = fields.Enum(JobStatus, by_value=True)
    street = fields.String(allow_none=True)
    city = fields.String(allow_none=True)
    state = fields.String(allow_none=True)
    postal_code = fields.String(allow_none=True)
    start_on = fields.Date(allow_none=True)
    end_on = fields.Date(allow_none=True)


@dataclass
class JobFilter:
    customer_id: UUID | None
    status: JobStatus | None
    search: str | None


class JobFilterSchema(Schema):
    """Query string for GET /jobs, e.g. ?customer_id=3&status=in_progress"""
    customer_id = fields.UUID(load_default=None, metadata={"description": "Only this customer's jobs"})
    status = fields.Enum(JobStatus, by_value=True, load_default=None)
    search = fields.String(load_default=None, metadata={"description": "Part of a job, street or customer name"})

    @post_load
    def make_filter(self, data: dict, **kwargs) -> JobFilter:
        return JobFilter(**data)


class NextStepSchema(Schema):
    """Response only: what a job needs. See services/workflow.py."""
    text = fields.String(metadata={"example": "Send the estimate"})
    urgency = fields.Enum(Urgency, by_value=True)
    tab = fields.String(metadata={"description": "The tab of the job page where it gets done"})


class JobCardSchema(Schema):
    """Response only: one job as the board shows it."""
    # attribute="job.id" reads card.job.id. The result is one flat object, easier on the browser.
    id = fields.UUID(attribute="job.id")
    name = fields.String(attribute="job.name")
    status = fields.Enum(JobStatus, by_value=True, attribute="job.status")
    street = fields.String(attribute="job.street")
    city = fields.String(attribute="job.city")
    start_on = fields.Date(attribute="job.start_on")
    end_on = fields.Date(attribute="job.end_on")
    customer_name = fields.String()
    value = Money(metadata={"description": "The contract, or the latest estimate before there is one. No tax"})
    balance_due = Money()
    days_in_status = fields.Integer()
    next_step = fields.Nested(NextStepSchema, allow_none=True)
    cover_url = fields.Method("get_cover_url", metadata={"description": "The chosen photo, or else the latest. Null for none"})
    photo_count = fields.Integer()
    tasks_done = fields.Method("get_tasks_done")
    tasks_total = fields.Method("get_tasks_total")

    def get_cover_url(self, card: JobCard) -> str | None:
        return photo_url(card.cover, "thumb") if card.cover else None

    def get_tasks_done(self, card: JobCard) -> int:
        return sum(1 for task in card.job.tasks if task.done)

    def get_tasks_total(self, card: JobCard) -> int:
        return len(card.job.tasks)


class JobSummarySchema(Schema):
    """Response only: the money side of a job. See JobSummary in services/jobs.py."""
    contract = Money(metadata={"description": "Approved estimates and change orders, before sales tax"})
    changes_waiting = Money(metadata={"description": "Change orders without an answer yet, not in the contract"})
    expected_cost = Money()
    invoiced = Money(metadata={"description": "Before sales tax"})
    left_to_invoice = Money()
    expenses = Money()
    margin_to_date = Money(metadata={"description": "Invoiced minus expenses"})
    collected = Money(metadata={"description": "Including sales tax"})
    balance_due = Money(metadata={"description": "Including sales tax"})
    subs_agreed = Money(metadata={"description": "Prices agreed with subcontractors"})
    subs_left_to_pay = Money()


@dataclass
class Note:
    text: str


class ActivitySchema(Schema):
    """Send only text; the app fills in who and when."""
    id = fields.UUID(dump_only=True)
    kind = fields.Enum(ActivityKind, by_value=True, dump_only=True)
    text = RequiredText(metadata={"example": "Customer picked the grey tile"})
    author = fields.String(dump_only=True)
    created_at = UtcDateTime(dump_only=True)

    @post_load
    def make_note(self, data: dict, **kwargs) -> Note:
        return Note(**data)
