from dataclasses import dataclass
from datetime import date

from marshmallow import Schema, fields, post_load

from cleanlines.database.models import Expense, Job, Task

from .fields import Money


class TaskSchema(Schema):
    id = fields.Integer(dump_only=True)
    title = fields.String(required=True, metadata={"example": "Prep walls"})
    assignee = fields.String(required=True, metadata={"example": "Sam"})
    instructions = fields.String(load_default="", metadata={"example": "Tape edges first"})
    done = fields.Boolean(load_default=False)

    @post_load
    def make_task(self, data: dict, **kwargs) -> Task:
        return Task(**data)


class TaskUpdateSchema(Schema):
    """Body for PATCH /jobs/<id>/tasks/<task_id>: only the fields to change.

    No defaults and no @post_load on purpose. Loading {"done": true} must give back exactly
    {"done": True}, so the update changes that field and leaves the others alone.
    """
    title = fields.String()
    assignee = fields.String()
    instructions = fields.String()
    done = fields.Boolean()


class ExpenseSchema(Schema):
    id = fields.Integer(dump_only=True)
    spent_on = fields.Date(load_default=date.today)
    description = fields.String(required=True, metadata={"example": "Paint"})
    amount = Money(required=True, metadata={"example": "150.00"})
    category = fields.String(load_default="materials")

    @post_load
    def make_expense(self, data: dict, **kwargs) -> Expense:
        return Expense(**data)


class JobSchema(Schema):
    id = fields.Integer(dump_only=True)
    name = fields.String(required=True, metadata={"example": "Kitchen repaint"})
    customer_id = fields.Integer(required=True, metadata={"example": 1})
    tasks = fields.List(fields.Nested(TaskSchema), dump_only=True)
    expenses = fields.List(fields.Nested(ExpenseSchema), dump_only=True)

    @post_load
    def make_job(self, data: dict, **kwargs) -> Job:
        return Job(**data)


@dataclass
class JobFilter:
    customer_id: int | None


class JobFilterSchema(Schema):
    """Query string for GET /jobs, e.g. ?customer_id=3"""
    customer_id = fields.Integer(load_default=None, metadata={"description": "Only this customer's jobs"})

    @post_load
    def make_filter(self, data: dict, **kwargs) -> JobFilter:
        return JobFilter(**data)
