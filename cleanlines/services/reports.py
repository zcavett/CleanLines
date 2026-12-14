"""Totals for the dashboard and for taxes, and the spreadsheets an accountant asks for.

Everything here is "cash basis": money counts on the day it arrives, not the day it was
invoiced. Most small contractors file income that way, but some states want sales tax by
invoice date, so check with the accountant before filing sales tax from these numbers.
"""
import csv
from collections import Counter
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import StringIO

from cleanlines.database.models import (
    Customer, Estimate, EstimateStatus, Expense, Invoice, InvoiceStatus, Job, Payment, Photo, Subcontractor, Task,
)

from . import billing, pricing


@dataclass
class YearEndSummary:
    """A calculated result, not a table, so it is a plain dataclass rather than a model."""
    year: int
    revenue: Decimal  # payments received, before sales tax
    sales_tax_collected: Decimal  # owed to the state, so not income
    expenses: Decimal
    net: Decimal  # revenue - expenses


@dataclass
class PaymentShare:
    """One payment, split into our income and the sales tax inside it."""
    invoice: Invoice
    payment: Payment
    revenue: Decimal
    sales_tax: Decimal


def split_payments(invoice: Invoice) -> list[PaymentShare]:
    """Work out how much of each payment is sales tax.

    A payment of half the invoice covers half its tax. Rounding each payment on its own could
    lose a cent, so this rounds the running total and takes the difference. Once the invoice is
    fully paid, the shares add up to exactly its sales tax.
    """
    total, tax = pricing.total(invoice), pricing.sales_tax(invoice)
    shares = []
    paid_so_far = tax_so_far = pricing.ZERO
    for payment in sorted(invoice.payments, key=lambda payment: payment.paid_on):
        paid_so_far += payment.amount
        tax_by_now = pricing.to_money(tax * paid_so_far / total)
        sales_tax = tax_by_now - tax_so_far
        shares.append(PaymentShare(invoice, payment, payment.amount - sales_tax, sales_tax))
        tax_so_far = tax_by_now
    return shares


def payments_in_year(year: int, invoices: list[Invoice]) -> list[PaymentShare]:
    """That year's payments, oldest first. An invoice can be paid partly in one year and partly
    in the next, so each payment is checked rather than each invoice."""
    shares = [share for invoice in invoices for share in split_payments(invoice) if share.payment.paid_on.year == year]
    return sorted(shares, key=lambda share: share.payment.paid_on)


def year_end_summary(year: int, invoices: list[Invoice], expenses: list[Expense]) -> YearEndSummary:
    """Totals for one year. The caller passes in the invoices paid into that year, and its
    expenses (see InvoiceRepository.list_paid_in_year and JobRepository.list_expenses_in_year)."""
    shares = payments_in_year(year, invoices)
    revenue = sum((share.revenue for share in shares), pricing.ZERO)
    tax = sum((share.sales_tax for share in shares), pricing.ZERO)
    spent = sum((expense.amount for expense in expenses), pricing.ZERO)
    return YearEndSummary(year=year, revenue=revenue, sales_tax_collected=tax, expenses=spent, net=revenue - spent)


# ---------------------------------------------------------------------------
# CSV files for the accountant
# ---------------------------------------------------------------------------


def payments_csv(year: int, invoices: list[Invoice], customers: list[Customer]) -> str:
    names = {customer.id: customer.name for customer in customers}
    rows = [["Date", "Invoice", "Customer", "Method", "Reference", "Revenue", "Sales tax", "Total"]]
    for share in payments_in_year(year, invoices):
        rows.append([
            share.payment.paid_on, share.invoice.number, names[share.invoice.customer_id], share.payment.method.value,
            share.payment.reference, share.revenue, share.sales_tax, share.payment.amount,
        ])
    return _to_csv(rows)


def expenses_csv(expenses: list[Expense], jobs: list[Job]) -> str:
    names = {job.id: job.name for job in jobs}
    rows = [["Date", "Job", "Vendor", "Description", "Category", "Amount", "Receipt"]]
    for expense in expenses:
        rows.append([
            expense.spent_on, names[expense.job_id], expense.vendor or "", expense.description, expense.category,
            expense.amount, "yes" if expense.receipts else "NO",
        ])
    return _to_csv(rows)


def subcontractors_csv(
    expenses: list[Expense], jobs: list[Job], subcontractors: list[Subcontractor]
) -> str:
    """What each subcontractor was paid that year. The accountant uses it to prepare 1099 forms."""
    company_of_work = {work.id: work.subcontractor_id for job in jobs for work in job.work_packages}
    paid = Counter()  # a Counter starts every total at 0
    for expense in expenses:
        if expense.work_package_id is not None:
            paid[company_of_work[expense.work_package_id]] += expense.amount
    rows = [["Subcontractor", "Trade", "Email", "Phone", "W-9 on file", "Paid"]]
    for company in subcontractors:
        if paid[company.id]:
            rows.append([company.name, company.trade, company.email or "", company.phone or "",
                         "yes" if company.w9_on_file else "NO", paid[company.id]])
    return _to_csv(rows)


def _to_csv(rows: list[list]) -> str:
    output = StringIO()
    csv.writer(output).writerows([_safe_cell(value) for value in row] for row in rows)
    return output.getvalue()


def _safe_cell(value):
    """Excel runs text starting with = + - or @ as a formula, even from a CSV. A leading
    apostrophe makes it plain text. Numbers are left alone so that they still add up."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------


@dataclass
class Dashboard:
    """What needs attention this morning."""
    jobs_by_status: dict[str, int]
    balance_due: Decimal
    overdue: Decimal
    waiting_on_customer: Decimal  # estimates sent but not answered, before tax
    unpaid_invoices: list[Invoice]
    tasks: list[Task]
    photos: list[Photo]


def dashboard(
    today: date, jobs: list[Job], estimates: list[Estimate], invoices: list[Invoice], tasks: list[Task],
    photos: list[Photo],
) -> Dashboard:
    unpaid = [
        invoice for invoice in invoices
        if invoice.status == InvoiceStatus.SENT and billing.balance(invoice) > 0
    ]
    unpaid.sort(key=lambda invoice: invoice.due)
    sent = [estimate for estimate in estimates if estimate.status == EstimateStatus.SENT]
    return Dashboard(
        jobs_by_status=dict(Counter(job.status.value for job in jobs)),
        balance_due=sum((billing.balance(invoice) for invoice in unpaid), pricing.ZERO),
        overdue=sum((billing.balance(invoice) for invoice in unpaid if invoice.due < today), pricing.ZERO),
        waiting_on_customer=sum((pricing.subtotal(estimate) for estimate in sent), pricing.ZERO),
        unpaid_invoices=unpaid,
        tasks=tasks,
        photos=photos,
    )
