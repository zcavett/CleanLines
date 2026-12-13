from marshmallow import Schema, fields

from .fields import Money


class YearEndSummarySchema(Schema):
    year = fields.Integer()
    revenue = Money(metadata={"description": "Paid invoices, before sales tax"})
    sales_tax_collected = Money()
    expenses = Money()
    net = Money(metadata={"description": "Revenue minus expenses"})
