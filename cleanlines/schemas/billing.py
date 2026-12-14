from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from marshmallow import Schema, ValidationError, fields, post_load, validates_schema
from marshmallow.validate import Length, Range

from cleanlines.database.models import (
    ChangeOrder, ChangeOrderStatus, ChangeReason, Estimate, EstimateStatus, Invoice, LineItem, Payment, PaymentMethod,
)
from cleanlines.services import billing, pricing
from cleanlines.services.billing import InvoiceState

from .fields import Money, Percent, RequiredText

TAX_RATE = Range(min=0, max=100)

# ---------------------------------------------------------------------------
# Line items, estimates and change orders: loaded into models
# ---------------------------------------------------------------------------


class LineItemSchema(Schema):
    """Send either catalog_item_id, or description + unit_cost for a typed-in line.

    A catalog line loads with only its catalog_item_id and quantity. The description and
    prices are copied from the catalog by services.billing.apply_catalog_prices(), because
    looking up the catalog needs the database and schemas never touch it.
    """
    id = fields.UUID(dump_only=True)
    catalog_item_id = fields.UUID(allow_none=True, load_default=None)
    description = fields.String(load_default=None)
    quantity = fields.Decimal(
        places=2, as_string=True, required=True, validate=Range(min=0, min_inclusive=False), metadata={"example": "10"}
    )
    unit_cost = Money(load_default=None, metadata={"description": "Negative for a credit or discount"})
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
    id = fields.UUID(dump_only=True)
    number = fields.Integer(dump_only=True, metadata={"description": "The number people use", "example": 1001})
    customer_id = fields.UUID(required=True)
    job_id = fields.UUID(allow_none=True, load_default=None)
    created = fields.Date(load_default=date.today)  # a callable default is run at load time
    valid_until = fields.Date(allow_none=True, load_default=None)
    tax_rate_pct = Percent(validate=TAX_RATE, metadata={"example": "8"})
    notes = fields.String(load_default="", metadata={"description": "Scope and terms, printed for the customer"})
    # Changed by its own endpoints (/send, /approve, /decline), each of which checks the rules.
    status = fields.Enum(EstimateStatus, by_value=True, dump_only=True)
    approved_on = fields.Date(dump_only=True)
    approved_by = fields.String(dump_only=True)
    # Nested runs LineItemSchema on each item, so this loads as a list of LineItem models.
    line_items = fields.List(fields.Nested(LineItemSchema), load_default=list)

    @post_load
    def make_estimate(self, data: dict, **kwargs) -> Estimate:
        return Estimate(**data)


class ChangeOrderSchema(Schema):
    id = fields.UUID(dump_only=True)
    job_id = fields.UUID(dump_only=True)
    invoice_id = fields.UUID(dump_only=True, metadata={"description": "The invoice that billed it, if any"})
    number = fields.Integer(dump_only=True, metadata={"description": "1, 2, 3... on each job"})
    description = RequiredText(metadata={"example": "Replace rotted subfloor"})
    details = fields.String(load_default="", metadata={"description": "What is included and why, printed for the customer"})
    reason = fields.Enum(ChangeReason, by_value=True, allow_none=True, load_default=None)
    days_added = fields.Integer(load_default=0, validate=Range(min=0, max=365), metadata={
        "description": "Approving it moves the job's finish date by this much"})
    created = fields.Date(load_default=date.today)
    answer_by = fields.Date(allow_none=True, load_default=None)
    # Changed by its own endpoints (/send, /approve, /decline, /reopen), as for estimates.
    status = fields.Enum(ChangeOrderStatus, by_value=True, dump_only=True)
    sent_on = fields.Date(dump_only=True)
    approved_on = fields.Date(dump_only=True)
    approved_by = fields.String(dump_only=True)
    signature_url = fields.Method("get_signature_url", dump_only=True)
    line_items = fields.List(fields.Nested(LineItemSchema), load_default=list)
    subtotal = fields.Method("get_subtotal", dump_only=True, metadata={"description": "Before sales tax"})

    def get_subtotal(self, change_order: ChangeOrder) -> str:
        return str(pricing.to_money(pricing.subtotal(change_order)))

    def get_signature_url(self, change_order: ChangeOrder) -> str | None:
        if change_order.signature_key is None:
            return None
        return f"/api/jobs/{change_order.job_id}/change-orders/{change_order.id}/signature"

    @post_load
    def make_change_order(self, data: dict, **kwargs) -> ChangeOrder:
        return ChangeOrder(**data)


class ContractChangeSchema(Schema):
    """Response only: what a change order does to the job. See services/change_orders.py."""
    original_contract = Money(metadata={"description": "Approved estimates, before sales tax"})
    earlier_changes = Money()
    contract_so_far = Money()
    this_change = Money()
    new_contract = Money()
    tax_rate_pct = Percent()
    this_change_with_tax = Money()
    finish_before = fields.Date()
    finish_after = fields.Date()


class PaymentSchema(Schema):
    id = fields.UUID(dump_only=True)
    paid_on = fields.Date(load_default=date.today)
    # Left out means "the whole balance". services.billing.record_payment() works it out.
    amount = Money(load_default=None, validate=Range(min=0, min_inclusive=False))
    method = fields.Enum(PaymentMethod, by_value=True, load_default=PaymentMethod.OTHER)
    reference = fields.String(load_default="", metadata={"example": "Check 1042"})

    @post_load
    def make_payment(self, data: dict, **kwargs) -> Payment:
        return Payment(**data)


class InvoiceSchema(TotalsMixin, Schema):
    """Response only: invoices are created from an estimate or change orders (see InvoiceRequestSchema)."""
    id = fields.UUID(dump_only=True)
    number = fields.Integer(dump_only=True, metadata={"description": "The number people use", "example": 1001})
    customer_id = fields.UUID(dump_only=True)
    job_id = fields.UUID(dump_only=True)
    estimate_id = fields.UUID(dump_only=True)
    billed_pct = Percent(dump_only=True, metadata={"description": "How much of line_items this invoice bills"})
    issued = fields.Date(dump_only=True)
    due = fields.Date(dump_only=True)
    tax_rate_pct = Percent(dump_only=True)
    status = fields.Method("get_status", dump_only=True)
    amount_paid = fields.Method("get_amount_paid", dump_only=True)
    balance = fields.Method("get_balance", dump_only=True)
    line_items = fields.List(fields.Nested(LineItemSchema), dump_only=True)
    change_orders = fields.List(fields.Nested(ChangeOrderSchema), dump_only=True)
    payments = fields.List(fields.Nested(PaymentSchema), dump_only=True)

    def get_status(self, invoice: Invoice) -> str:
        return billing.invoice_state(invoice, date.today()).value

    def get_amount_paid(self, invoice: Invoice) -> str:
        return str(pricing.to_money(billing.amount_paid(invoice)))

    def get_balance(self, invoice: Invoice) -> str:
        return str(pricing.to_money(billing.balance(invoice)))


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
    percent: Decimal | None
    change_order_ids: list[UUID]


class InvoiceRequestSchema(Schema):
    """Body for POST /estimates/<id>/invoice. Every field is optional."""
    issued = fields.Date(load_default=date.today)
    net_days = fields.Integer(
        load_default=30, validate=Range(min=0, max=365), metadata={"description": "Days until payment is due"}
    )
    percent = fields.Decimal(
        places=2, as_string=True, load_default=None, validate=Range(min=0, max=100, min_inclusive=False),
        metadata={"description": "How much of the estimate to bill. Default: whatever is left", "example": "30"},
    )
    change_order_ids = fields.List(
        fields.UUID(), load_default=list, metadata={"description": "Approved change orders to bill as well"}
    )

    @post_load
    def make_request(self, data: dict, **kwargs) -> InvoiceRequest:
        return InvoiceRequest(**data)


@dataclass
class ChangeOrderInvoiceRequest:
    change_order_ids: list[UUID]
    tax_rate_pct: Decimal
    issued: date
    net_days: int


class ChangeOrderInvoiceRequestSchema(Schema):
    """Body for POST /jobs/<id>/invoice: bill change orders without an estimate."""
    change_order_ids = fields.List(fields.UUID(), required=True, validate=Length(min=1))
    # Required: there is no estimate to copy it from, and quietly using 0% would cost real money.
    tax_rate_pct = fields.Decimal(places=2, as_string=True, required=True, validate=TAX_RATE)
    issued = fields.Date(load_default=date.today)
    net_days = fields.Integer(load_default=30, validate=Range(min=0, max=365))

    @post_load
    def make_request(self, data: dict, **kwargs) -> ChangeOrderInvoiceRequest:
        return ChangeOrderInvoiceRequest(**data)


@dataclass
class Approval:
    approved_by: str
    approved_on: date


class ApprovalSchema(Schema):
    """Body for POST /estimates/<id>/approve."""
    approved_by = RequiredText(metadata={"example": "Pat Smith, by text"})
    approved_on = fields.Date(load_default=date.today)

    @post_load
    def make_approval(self, data: dict, **kwargs) -> Approval:
        return Approval(**data)


@dataclass
class ChangeOrderApproval:
    approved_by: str
    approved_on: date
    signature: str | None


class ChangeOrderApprovalSchema(Schema):
    """Body for POST /jobs/<id>/change-orders/<id>/approve."""
    approved_by = RequiredText(metadata={"example": "Pat Smith, by text"})
    approved_on = fields.Date(load_default=date.today)
    # About 750 KB of picture. A signature is nearer 20.
    signature = fields.String(allow_none=True, load_default=None, validate=Length(max=1_000_000), metadata={
        "description": "Optional PNG as a data URL, as canvas.toDataURL() makes it", "example": None})

    @post_load
    def make_approval(self, data: dict, **kwargs) -> ChangeOrderApproval:
        return ChangeOrderApproval(**data)


@dataclass
class EstimateFilter:
    customer_id: UUID | None
    job_id: UUID | None


class EstimateFilterSchema(Schema):
    """Query string for GET /estimates, e.g. ?customer_id=3"""
    customer_id = fields.UUID(load_default=None, metadata={"description": "Only this customer's estimates"})
    job_id = fields.UUID(load_default=None, metadata={"description": "Only this job's estimates"})

    @post_load
    def make_filter(self, data: dict, **kwargs) -> EstimateFilter:
        return EstimateFilter(**data)


@dataclass
class InvoiceFilter:
    status: InvoiceState | None
    customer_id: UUID | None
    job_id: UUID | None


class InvoiceFilterSchema(Schema):
    """Query string for GET /invoices, e.g. ?status=overdue"""
    status = fields.Enum(InvoiceState, by_value=True, load_default=None)
    customer_id = fields.UUID(load_default=None, metadata={"description": "Only this customer's invoices"})
    job_id = fields.UUID(load_default=None, metadata={"description": "Only this job's invoices"})

    @post_load
    def make_filter(self, data: dict, **kwargs) -> InvoiceFilter:
        return InvoiceFilter(**data)
