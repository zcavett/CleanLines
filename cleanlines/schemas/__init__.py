"""The schema layer: marshalling between HTTP data and Python objects, using marshmallow.

Everything that comes in with a request goes through a schema before a view uses it:
JSON bodies and query strings (?customer_id=3) alike. Path parts such as /customers/<int:id>
are already converted by Flask's URL converters.

A schema lists the fields of one kind of object and does two jobs:

    schema.load(data)    Incoming. Checks types and required fields, fills in defaults,
                         converts "12.50" to Decimal("12.50") and "2026-12-13" to a date,
                         then a @post_load method builds an object from the clean values:
                         a model (Customer, Estimate, ...) or a small request dataclass
                         (InvoiceRequest, EstimateFilter, ...). Bad input raises
                         ValidationError listing every problem; the API turns it into a 400.
    schema.dump(obj)     Outgoing. Reads attributes off an object and returns a JSON-ready
                         dict, converting Decimals, dates and enums to strings.

Field options used throughout:
    required=True       must be sent
    load_default=...    value used when the field is not sent
    dump_only=True      only in responses (ids, calculated totals); sending it is an error
    allow_none=True     null is accepted

Unknown fields are rejected (marshmallow's default), so a typo like "nmae" is an error
instead of being silently dropped.

Schemas never touch the database. A loaded model is unsaved until a repository adds it.
"""
from .billing import (
    ChangeOrderSchema, EstimateFilter, EstimateFilterSchema, EstimateSchema, InvoiceFilter, InvoiceFilterSchema,
    InvoiceRequest, InvoiceRequestSchema, InvoiceSchema, LineItemSchema, Payment, PaymentSchema,
)
from .catalog import CatalogItemSchema
from .customer import CustomerSchema
from .job import ExpenseSchema, JobFilter, JobFilterSchema, JobSchema, TaskSchema, TaskUpdateSchema
from .report import YearEndSummarySchema

__all__ = [
    "CatalogItemSchema", "ChangeOrderSchema", "CustomerSchema", "EstimateFilter", "EstimateFilterSchema",
    "EstimateSchema", "ExpenseSchema", "InvoiceFilter", "InvoiceFilterSchema", "InvoiceRequest",
    "InvoiceRequestSchema", "InvoiceSchema", "JobFilter", "JobFilterSchema", "JobSchema", "LineItemSchema",
    "Payment", "PaymentSchema", "TaskSchema", "TaskUpdateSchema", "YearEndSummarySchema",
]
