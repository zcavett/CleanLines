"""Prices and totals.

Line prices exclude sales tax:
    line cost  = quantity x unit cost                      (what the work costs you)
    line price = quantity x unit cost x (1 + markup %)     (what the customer pays, before tax)
Sales tax is then added on top for lines marked taxable.
"""
from decimal import ROUND_HALF_UP, Decimal

from cleanlines.database.models import CatalogItem, Estimate, Invoice, LineItem

CENT = Decimal("0.01")
ZERO = Decimal("0")


def to_money(value: Decimal) -> Decimal:
    """Round to whole cents, with halves rounding up (2.345 -> 2.35)."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def with_markup(amount: Decimal, markup_pct: Decimal) -> Decimal:
    return amount * (1 + markup_pct / 100)


def catalog_price(item: CatalogItem) -> Decimal:
    return to_money(with_markup(item.cost, item.markup_pct))


def line_cost(line: LineItem) -> Decimal:
    return to_money(line.quantity * line.unit_cost)


def line_price(line: LineItem) -> Decimal:
    return to_money(with_markup(line.quantity * line.unit_cost, line.markup_pct))


def billable_lines(document: Estimate | Invoice) -> list[LineItem]:
    """The lines a customer is charged for: the document's own lines, plus, on an
    invoice, the lines of every approved change order."""
    lines = list(document.line_items)
    if isinstance(document, Invoice):
        for change_order in document.change_orders:
            if change_order.approved:
                lines.extend(change_order.line_items)
    return lines


def subtotal(document: Estimate | Invoice) -> Decimal:
    return sum((line_price(line) for line in billable_lines(document)), ZERO)


def sales_tax(document: Estimate | Invoice) -> Decimal:
    taxable = sum((line_price(line) for line in billable_lines(document) if line.taxable), ZERO)
    return to_money(taxable * document.tax_rate_pct / 100)


def total(document: Estimate | Invoice) -> Decimal:
    return subtotal(document) + sales_tax(document)


def cost(document: Estimate | Invoice) -> Decimal:
    return sum((line_cost(line) for line in billable_lines(document)), ZERO)


def profit(document: Estimate | Invoice) -> Decimal:
    return subtotal(document) - cost(document)


def totals(document: Estimate | Invoice) -> dict[str, Decimal]:
    """Every total at once, as shown in API responses."""
    return {
        "subtotal": subtotal(document),
        "sales_tax": sales_tax(document),
        "total": total(document),
        "cost": cost(document),
        "profit": profit(document),
    }
