"""End-of-year totals for doing taxes yourself (no tax-software integration)."""
from dataclasses import dataclass
from decimal import Decimal

from cleanlines.database.models import Expense, Invoice

from . import pricing


@dataclass
class YearEndSummary:
    """A calculated result, not a table, so it is a plain dataclass rather than a model."""
    year: int
    revenue: Decimal  # paid invoices, before sales tax
    sales_tax_collected: Decimal  # owed to the state, so not income
    expenses: Decimal
    net: Decimal  # revenue - expenses


def year_end_summary(year: int, paid_invoices: list[Invoice], expenses: list[Expense]) -> YearEndSummary:
    """Totals for one year. The caller passes in that year's paid invoices and expenses
    (see InvoiceRepository.list_paid_in_year and JobRepository.list_expenses_in_year)."""
    revenue = sum((pricing.subtotal(invoice) for invoice in paid_invoices), pricing.ZERO)
    tax = sum((pricing.sales_tax(invoice) for invoice in paid_invoices), pricing.ZERO)
    spent = sum((expense.amount for expense in expenses), pricing.ZERO)
    return YearEndSummary(year=year, revenue=revenue, sales_tax_collected=tax, expenses=spent, net=revenue - spent)
