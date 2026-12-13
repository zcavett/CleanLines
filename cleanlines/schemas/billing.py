from dataclasses import dataclass
from datetime import date

from marshmallow import Schema, ValidationError, fields, post_load, validates_schema

from cleanlines.database.models import ChangeOrder, Estimate, InvoiceStatus, LineItem
from cleanlines.services import pricing

from .fields import Money, Percent

# ---------------------------------------------------------------------------
# Line items, estimates and change orders: loaded into models
# ---------------------------------------------------------------------------


class LineItemSchema(Schema):
    """Send either catalog_item_id, or description + unit_cost for a typed-in line.

    A catalog line loads with only its catalog_item_id and quantity. The description and
    prices are copied from the catalog by services.billing.apply_catalog_prices(), because
    looking up the catalog needs the database and schemas never touch it.
    """
    id = fields.Integer(dump_only=True)
    catalog_item_id = fields.Integer(allow_none=True, load_default=None)
    description = fields.String(load_default=None)
    quantity = fields.Decimal(places=2, as_string=True, required=True, metadata={"example": "10"})
    unit_cost = Money(load_default=None)
    markup_pct = Percent()
    taxable = fields.Boolean(load_default=True)
    price = fields.Method("get_price", dump_only=True)

    @validates_schema
    def check_line_source(self, data: dict, **kwargs):
        """Runs on load after the single-field checks. Use it for rules involving several fields."""
        if data.get("catalog_item_id") is None and (data.get("description") is None or data.get("unit_cost") is None):
            raise ValidationError("Give catalog_item_id, or both description and unit_cost.")

    def get_price(self, line: LineItem) -> str:
        return str(pricing.line_price(line))

    @post_load
    def make_line_item(self, data: dict, **kwargs) -> LineItem:
        return LineItem(**data)


class TotalsMixin:
    """Adds a calculated "totals" object to estimate and invoice responses."""
    totals = fields.Method("get_totals", dump_only=True)

    def get_totals(self, document) -> dict[str, str]:
        return {name: str(amount) for name, amount in pricing.totals(document).items()}


class EstimateSchema(TotalsMixin, Schema):
    id = fields.Integer(dump_only=True)
    customer_id = fields.Integer(required=True, metadata={"example": 1})
    job_id = fields.Integer(allow_none=True, load_default=None)
    created = fields.Date(load_default=date.today)  # a callable default is run at load time
    tax_rate_pct = Percent(metadata={"example": "8"})
    # Nested runs LineItemSchema on each item, so this loads as a list of LineItem models.
    line_items = fields.List(fields.Nested(LineItemSchema), load_default=list)

    @post_load
    def make_estimate(self, data: dict, **kwargs) -> Estimate:
        return Estimate(**data)


class ChangeOrderSchema(Schema):
    id = fields.Integer(dump_only=True)
    description = fields.String(required=True, metadata={"example": "Extra trim"})
    created = fields.Date(load_default=date.today)
    approved = fields.Boolean(load_default=False)
    line_items = fields.List(fields.Nested(LineItemSchema), load_default=list)

    @post_load
    def make_change_order(self, data: dict, **kwargs) -> ChangeOrder:
        return ChangeOrder(**data)


class InvoiceSchema(TotalsMixin, Schema):
    """Response only: invoices are created from an estimate (see InvoiceRequestSchema)."""
    id = fields.Integer(dump_only=True)
    customer_id = fields.Integer(dump_only=True)
    job_id = fields.Integer(dump_only=True)
    estimate_id = fields.Integer(dump_only=True)
    issued = fields.Date(dump_only=True)
    due = fields.Date(dump_only=True)
    tax_rate_pct = Percent(dump_only=True)
    status = fields.Enum(InvoiceStatus, by_value=True, dump_only=True)
    paid_on = fields.Date(dump_only=True)
    line_items = fields.List(fields.Nested(LineItemSchema), dump_only=True)
    change_orders = fields.List(fields.Nested(ChangeOrderSchema), dump_only=True)


# ---------------------------------------------------------------------------
# Requests that are not records: loaded into small dataclasses
#
# Some requests ask for an action ("invoice this estimate, due in 15 days") or filter a
# list. They are not rows in a table, so they load into plain dataclasses instead of models.
# The view then reads typed attributes (request.net_days) instead of dict keys.
# ---------------------------------------------------------------------------


@dataclass
class InvoiceRequest:
    issued: date
    net_days: int


class InvoiceRequestSchema(Schema):
    """Body for POST /estimates/<id>/invoice. Every field is optional."""
    issued = fields.Date(load_default=date.today)
    net_days = fields.Integer(load_default=30, metadata={"description": "Days until payment is due"})

    @post_load
    def make_request(self, data: dict, **kwargs) -> InvoiceRequest:
        return InvoiceRequest(**data)


@dataclass
class Payment:
    paid_on: date


class PaymentSchema(Schema):
    paid_on = fields.Date(load_default=date.today)

    @post_load
    def make_payment(self, data: dict, **kwargs) -> Payment:
        return Payment(**data)


@dataclass
class EstimateFilter:
    customer_id: int | None


class EstimateFilterSchema(Schema):
    """Query string for GET /estimates, e.g. ?customer_id=3"""
    customer_id = fields.Integer(load_default=None, metadata={"description": "Only this customer's estimates"})

    @post_load
    def make_filter(self, data: dict, **kwargs) -> EstimateFilter:
        return EstimateFilter(**data)


@dataclass
class InvoiceFilter:
    status: InvoiceStatus | None


class InvoiceFilterSchema(Schema):
    """Query string for GET /invoices, e.g. ?status=paid"""
    status = fields.Enum(InvoiceStatus, by_value=True, load_default=None)

    @post_load
    def make_filter(self, data: dict, **kwargs) -> InvoiceFilter:
        return InvoiceFilter(**data)
