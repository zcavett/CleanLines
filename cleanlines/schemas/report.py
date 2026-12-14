from marshmallow import Schema, fields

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


class DashboardSchema(Schema):
    jobs_by_status = fields.Dict(keys=fields.String(), values=fields.Integer())
    balance_due = Money()
    overdue = Money()
    waiting_on_customer = Money(metadata={"description": "Estimates sent but not answered, before sales tax"})
    unpaid_invoices = fields.List(fields.Nested(InvoiceSchema))
    tasks = fields.List(fields.Nested(TaskSchema))
    photos = fields.List(fields.Nested(PhotoSchema))
