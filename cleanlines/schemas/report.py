from dataclasses import dataclass

from marshmallow import Schema, fields, post_load

from .billing import InvoiceSchema
from .fields import Money
from .job import TaskSchema
from .photo import PhotoSchema


class YearEndSummarySchema(Schema):
    year = fields.Integer()
    revenue = Money(metadata={"description": "Payments received, before sales tax"})
    sales_tax_collected = Money()
    expenses = Money()
    net = Money(metadata={"description": "Revenue minus expenses"})


@dataclass
class DashboardFilter:
    my_tasks: bool


class DashboardFilterSchema(Schema):
    """Query string for GET /dashboard, e.g. ?my_tasks=true"""
    my_tasks = fields.Boolean(load_default=False, metadata={"description": "Only tasks with your name on them"})

    @post_load
    def make_filter(self, data: dict, **kwargs) -> DashboardFilter:
        return DashboardFilter(**data)


class DashboardSchema(Schema):
    jobs_by_status = fields.Dict(keys=fields.String(), values=fields.Integer())
    balance_due = Money()
    overdue = Money()
    waiting_on_customer = Money(metadata={"description": "Estimates sent but not answered, before sales tax"})
    unpaid_invoices = fields.List(fields.Nested(InvoiceSchema))
    tasks = fields.List(fields.Nested(TaskSchema))
    photos = fields.List(fields.Nested(PhotoSchema))
