"""The path from a price to money in the bank, and the rules along the way:

    estimate:      draft -> sent -> approved (now a contract, so it can no longer change)
    change order:  added to the job -> approved -> billed on an invoice
    invoice:       draft -> sent -> paid in one or more payments     (or void)
"""
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum
from uuid import UUID

from cleanlines.database.models import (
    CatalogItem, ChangeOrder, Estimate, EstimateStatus, Invoice, InvoiceStatus, Job, LineItem, Payment,
)
from cleanlines.database.repositories import CatalogRepository
from cleanlines.errors import Conflict, NotFound

from . import pricing

HUNDRED = Decimal("100")


# ---------------------------------------------------------------------------
# Line items
# ---------------------------------------------------------------------------


def line_from_catalog(item: CatalogItem, quantity: Decimal) -> LineItem:
    """Copy a catalog item onto a new line, so later catalog changes do not alter it."""
    return LineItem(
        description=item.name,
        quantity=quantity,
        unit_cost=item.cost,
        markup_pct=item.markup_pct,
        taxable=True,
        catalog_item_id=item.id,
    )


def apply_catalog_prices(lines: list[LineItem], catalog: CatalogRepository) -> None:
    """Fill in lines that name a catalog item with that item's name, cost and markup.

    A request can say {"catalog_item_id": 3, "quantity": 2} instead of typing the line out.
    The schema loads that as a LineItem with only those two values; this copies the rest.
    Typed-in lines (no catalog_item_id) are left as they are.
    """
    for line in lines:
        if line.catalog_item_id is not None:
            item = catalog.get(line.catalog_item_id)  # raises NotFound for a bad id
            line.description = item.name
            line.unit_cost = item.cost
            line.markup_pct = item.markup_pct


def copy_line_item(line: LineItem) -> LineItem:
    """A new, unsaved line with the same values. Each document needs its own rows."""
    return LineItem(
        description=line.description,
        quantity=line.quantity,
        unit_cost=line.unit_cost,
        markup_pct=line.markup_pct,
        taxable=line.taxable,
        catalog_item_id=line.catalog_item_id,
    )


# ---------------------------------------------------------------------------
# Estimates
# ---------------------------------------------------------------------------


def check_job_belongs_to_customer(job: Job, customer_id: UUID) -> None:
    if job.customer_id != customer_id:
        raise Conflict("That job belongs to a different customer")


def check_estimate_can_change(estimate: Estimate) -> None:
    """An approved estimate is what the customer agreed to. Later changes are change orders."""
    if estimate.status == EstimateStatus.APPROVED:
        raise Conflict("This estimate is approved. Add a change order to the job instead.")


def send_estimate(estimate: Estimate) -> None:
    """Record that the customer has it. The app does not email it yet: print it or save a PDF."""
    check_estimate_can_change(estimate)
    estimate.status = EstimateStatus.SENT


def approve_estimate(estimate: Estimate, approved_by: str, approved_on: date) -> None:
    if estimate.status == EstimateStatus.APPROVED:
        raise Conflict("This estimate is already approved")
    if not estimate.line_items:
        raise Conflict("An estimate needs at least one line before it can be approved")
    estimate.status = EstimateStatus.APPROVED
    estimate.approved_by = approved_by
    estimate.approved_on = approved_on


def decline_estimate(estimate: Estimate) -> None:
    check_estimate_can_change(estimate)
    estimate.status = EstimateStatus.DECLINED


def reopen_estimate(estimate: Estimate, invoices: list[Invoice]) -> None:
    """Undo an approval or a decline made by mistake. Too late once any of it is invoiced."""
    if any(invoice.status != InvoiceStatus.VOID for invoice in invoices):
        raise Conflict("This estimate has invoices. Add a change order to the job instead.")
    estimate.status = EstimateStatus.DRAFT
    estimate.approved_by = None
    estimate.approved_on = None


# ---------------------------------------------------------------------------
# Change orders
# ---------------------------------------------------------------------------


def approve_change_order(change_order: ChangeOrder, approved_on: date) -> None:
    if change_order.approved:
        raise Conflict("This change order is already approved")
    if not change_order.line_items:
        raise Conflict("A change order needs at least one line before it can be approved")
    change_order.approved = True
    change_order.approved_on = approved_on


def remove_change_order(job: Job, change_order: ChangeOrder) -> None:
    if change_order.invoice_id is not None:
        raise Conflict("This change order is already on an invoice")
    job.change_orders.remove(change_order)  # delete-orphan: leaving the list deletes the row


def _attach_change_orders(invoice: Invoice, change_orders: list[ChangeOrder]) -> None:
    for change_order in change_orders:
        if not change_order.approved:
            raise Conflict(f'"{change_order.description}" is not approved yet')
        if change_order.invoice_id is not None:
            raise Conflict(f'"{change_order.description}" is already on an invoice')
        if change_order in invoice.change_orders:  # the same id twice in one request
            raise Conflict(f'"{change_order.description}" is listed twice')
        invoice.change_orders.append(change_order)


# ---------------------------------------------------------------------------
# Invoices
# ---------------------------------------------------------------------------


def percent_left_to_bill(invoices: list[Invoice]) -> Decimal:
    """How much of an estimate is not billed yet, given every invoice made from it."""
    billed = sum((invoice.billed_pct for invoice in invoices if invoice.status != InvoiceStatus.VOID), Decimal("0"))
    return HUNDRED - billed


def create_invoice_from_estimate(
    estimate: Estimate, issued: date, net_days: int = 30, percent: Decimal | None = None,
    previous_invoices: list[Invoice] = (), change_orders: list[ChangeOrder] = (),
) -> Invoice:
    """Bill some or all of an approved estimate, due net_days after it is issued.

    percent=30 makes a 30% deposit or progress invoice. Leave it out to bill whatever is left.
    previous_invoices is every invoice already made from this estimate, so that together they
    can never bill more than 100% of it.
    """
    if estimate.status != EstimateStatus.APPROVED:
        raise Conflict("Approve the estimate before invoicing it")
    left = percent_left_to_bill(previous_invoices)
    if left <= 0:
        raise Conflict("This estimate is already fully invoiced")
    if percent is None:
        percent = left
    if percent > left:
        raise Conflict(f"Only {left}% of this estimate is left to invoice")

    invoice = Invoice(
        customer_id=estimate.customer_id,
        job_id=estimate.job_id,
        estimate_id=estimate.id,
        billed_pct=percent,
        issued=issued,
        due=issued + timedelta(days=net_days),
        tax_rate_pct=estimate.tax_rate_pct,
        status=InvoiceStatus.DRAFT,
        line_items=[copy_line_item(line) for line in estimate.line_items],
    )
    _attach_change_orders(invoice, change_orders)
    return invoice


def create_invoice_from_change_orders(
    job: Job, change_orders: list[ChangeOrder], tax_rate_pct: Decimal, issued: date, net_days: int = 30
) -> Invoice:
    """Bill change orders on their own, e.g. when the estimate is already fully invoiced."""
    invoice = Invoice(
        customer_id=job.customer_id,
        job_id=job.id,
        billed_pct=HUNDRED,
        issued=issued,
        due=issued + timedelta(days=net_days),
        tax_rate_pct=tax_rate_pct,
        status=InvoiceStatus.DRAFT,
    )
    _attach_change_orders(invoice, change_orders)
    return invoice


def send_invoice(invoice: Invoice) -> None:
    """Record that the customer has it. The app does not email it yet: print it or save a PDF."""
    if invoice.status == InvoiceStatus.VOID:
        raise Conflict("This invoice is void")
    invoice.status = InvoiceStatus.SENT


def void_invoice(invoice: Invoice) -> None:
    """Cancel an invoice but keep the record. Its change orders can then be billed again."""
    if invoice.payments:
        raise Conflict("This invoice has payments. Remove them before voiding it.")
    invoice.status = InvoiceStatus.VOID
    invoice.change_orders.clear()


def check_invoice_can_be_deleted(invoice: Invoice) -> None:
    if invoice.status != InvoiceStatus.DRAFT:
        raise Conflict("Only draft invoices can be deleted. Void this one instead.")


# ---------------------------------------------------------------------------
# Payments
# ---------------------------------------------------------------------------


def amount_paid(invoice: Invoice) -> Decimal:
    return sum((payment.amount for payment in invoice.payments), pricing.ZERO)


def balance(invoice: Invoice) -> Decimal:
    """What the customer still owes."""
    if invoice.status == InvoiceStatus.VOID:
        return pricing.ZERO
    return pricing.total(invoice) - amount_paid(invoice)


def record_payment(invoice: Invoice, payment: Payment) -> Payment:
    """Add a payment. One without an amount pays off whatever is left."""
    if invoice.status == InvoiceStatus.VOID:
        raise Conflict("This invoice is void")
    left = balance(invoice)
    if payment.amount is None:
        payment.amount = left
    if left <= 0:
        raise Conflict("This invoice is already paid")
    if payment.amount > left:
        raise Conflict(f"That is more than the {left} still owed")
    invoice.payments.append(payment)
    invoice.status = InvoiceStatus.SENT  # nobody pays an invoice they have not been given
    return payment


def find_payment(invoice: Invoice, payment_id: UUID) -> Payment:
    for payment in invoice.payments:
        if payment.id == payment_id:
            return payment
    raise NotFound(f"Payment {payment_id} not found on invoice {invoice.id}")


class InvoiceState(Enum):
    """What an invoice's status looks like to a person. Worked out, never stored."""
    DRAFT = "draft"
    SENT = "sent"
    PARTIAL = "partial"
    OVERDUE = "overdue"
    PAID = "paid"
    VOID = "void"


def invoice_state(invoice: Invoice, today: date) -> InvoiceState:
    if invoice.status == InvoiceStatus.VOID:
        return InvoiceState.VOID
    if invoice.status == InvoiceStatus.DRAFT:
        return InvoiceState.DRAFT
    if balance(invoice) <= 0:
        return InvoiceState.PAID
    if invoice.due < today:
        return InvoiceState.OVERDUE
    if invoice.payments:
        return InvoiceState.PARTIAL
    return InvoiceState.SENT
