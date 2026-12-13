"""Building estimates and invoices, and moving an invoice through its life:
draft -> (change orders) -> sent -> paid."""
from datetime import date, timedelta
from decimal import Decimal

from cleanlines.database.models import CatalogItem, ChangeOrder, Estimate, Invoice, InvoiceStatus, LineItem
from cleanlines.database.repositories import CatalogRepository
from cleanlines.errors import NotFound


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


def create_invoice_from_estimate(estimate: Estimate, issued: date, net_days: int = 30) -> Invoice:
    """An invoice with the estimate's lines, due net_days after it is issued."""
    return Invoice(
        customer_id=estimate.customer_id,
        job_id=estimate.job_id,
        estimate_id=estimate.id,
        issued=issued,
        due=issued + timedelta(days=net_days),
        tax_rate_pct=estimate.tax_rate_pct,
        status=InvoiceStatus.DRAFT,
        line_items=[copy_line_item(line) for line in estimate.line_items],
    )


def find_change_order(invoice: Invoice, change_order_id: int) -> ChangeOrder:
    """Change orders belong to an invoice, so they are looked up through it."""
    for change_order in invoice.change_orders:
        if change_order.id == change_order_id:
            return change_order
    raise NotFound(f"Change order {change_order_id} not found on invoice {invoice.id}")


def approve_change_order(change_order: ChangeOrder) -> None:
    change_order.approved = True


def mark_paid(invoice: Invoice, paid_on: date) -> None:
    invoice.status = InvoiceStatus.PAID
    invoice.paid_on = paid_on


def send_invoice(invoice: Invoice) -> None:
    """Deliver the invoice by the customer's preferred contact method, then mark it SENT."""
    raise NotImplementedError("Sending invoices (email/SMS) is not built yet")
