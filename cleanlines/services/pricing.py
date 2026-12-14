"""Prices and totals.

Line prices exclude sales tax:
    line cost  = quantity x unit cost                      (what the work costs you)
    line price = quantity x unit cost x (1 + markup %)     (what the customer pays, before tax)
Sales tax is then added on top for lines marked taxable.
"""
from decimal import ROUND_HALF_UP, Decimal

from cleanlines.database.models import CatalogItem, ChangeOrder, Estimate, Invoice, LineItem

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


# Everything below works on any document that has line_items.
Document = Estimate | Invoice | ChangeOrder


def _add_up(document: Document, amount_of, taxable_only: bool = False) -> Decimal:
    """Sum amount_of(line) over a document's lines. amount_of is line_price or line_cost.

    An invoice differs from the others in two ways: it bills only billed_pct of its own lines
    (30 for a 30% deposit), and it adds its change orders in full. A percentage can leave part
    of a cent, so three 33.33 / 33.33 / 33.34 invoices may differ from the estimate by a cent.
    """
    def add_lines(lines: list[LineItem]) -> Decimal:
        return sum((amount_of(line) for line in lines if line.taxable or not taxable_only), ZERO)

    amount = add_lines(document.line_items)
    if isinstance(document, Invoice):
        amount = to_money(amount * document.billed_pct / 100)
        for change_order in document.change_orders:
            amount += add_lines(change_order.line_items)
    return amount


def subtotal(document: Document) -> Decimal:
    return _add_up(document, line_price)


def tax_at(document: Document, tax_rate_pct: Decimal) -> Decimal:
    """For a change order, which has no tax rate of its own: it is billed at its invoice's rate."""
    return to_money(_add_up(document, line_price, taxable_only=True) * tax_rate_pct / 100)


def sales_tax(document: Estimate | Invoice) -> Decimal:
    return tax_at(document, document.tax_rate_pct)


def total(document: Estimate | Invoice) -> Decimal:
    return subtotal(document) + sales_tax(document)


def cost(document: Document) -> Decimal:
    return _add_up(document, line_cost)


def profit(document: Document) -> Decimal:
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
