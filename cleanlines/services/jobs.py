"""Job management: the pipeline, tasks, expenses, history and what a job is earning."""
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from cleanlines.database.models import (
    Activity, ActivityKind, ChangeOrder, ChangeOrderStatus, Estimate, EstimateStatus, Expense, Invoice, InvoiceStatus, Job, JobStatus,
    Task, utc_now,
)
from cleanlines.errors import Conflict, NotFound

from . import billing, pricing, schedule


def update_job(job: Job, changes: dict) -> None:
    """Apply only the fields that were sent, e.g. {"status": JobStatus.COMPLETED}."""
    for field_name, value in changes.items():
        if field_name == "status":
            change_status(job, value)
        else:
            setattr(job, field_name, value)
    check_dates(job)


def change_status(job: Job, status: JobStatus) -> None:
    """Always change the status through here, so the "days in this status" count restarts."""
    if status != job.status:
        job.status = status
        job.status_changed_at = utc_now()


def check_dates(job: Job) -> None:
    """Checked here rather than in the schema, because a PATCH may send only one of the two."""
    if job.start_on and job.end_on and job.end_on < job.start_on:
        raise Conflict("The end date is before the start date")


def advance_on_approval(job: Job) -> None:
    """An approved estimate wins the job. Work that is already further along stays where it is."""
    if job.status in (JobStatus.LEAD, JobStatus.ESTIMATING, JobStatus.LOST):
        change_status(job, JobStatus.APPROVED)


def add_note(job: Job, text: str, author: str) -> Activity:
    """Something a person typed: a phone call, a decision, a reminder."""
    activity = Activity(kind=ActivityKind.NOTE, text=text, author=author)
    job.activities.append(activity)
    return activity


def record_event(job: Job, text: str, author: str) -> Activity:
    """Something the app saw happen, such as a payment. Keeps the job's history complete."""
    activity = Activity(kind=ActivityKind.EVENT, text=text, author=author)
    job.activities.append(activity)
    return activity


def assign_task(job: Job, task: Task) -> Task:
    """Add a task to a job."""
    job.tasks.append(task)  # appending to the list sets task.job_id when the session saves
    return task


def find_task(job: Job, task_id: UUID) -> Task:
    """Tasks belong to a job, so they are looked up through it."""
    for task in job.tasks:
        if task.id == task_id:
            return task
    raise NotFound(f"Task {task_id} not found on job {job.id}")


def update_task(task: Task, changes: dict) -> None:
    """Apply only the fields that were sent, e.g. {"done": True}."""
    for field_name, value in changes.items():
        setattr(task, field_name, value)


def add_expense(job: Job, expense: Expense) -> Expense:
    job.expenses.append(expense)
    return expense


def find_expense(job: Job, expense_id: UUID) -> Expense:
    for expense in job.expenses:
        if expense.id == expense_id:
            return expense
    raise NotFound(f"Expense {expense_id} not found on job {job.id}")


def find_change_order(job: Job, change_order_id: UUID) -> ChangeOrder:
    """Change orders belong to a job, so they are looked up through it."""
    for change_order in job.change_orders:
        if change_order.id == change_order_id:
            return change_order
    raise NotFound(f"Change order {change_order_id} not found on job {job.id}")


@dataclass
class JobSummary:
    """The money side of one job. Before sales tax, except for collected and balance_due."""
    contract: Decimal        # approved estimates plus approved change orders
    changes_waiting: Decimal  # change orders without an answer yet. Not part of the contract
    expected_cost: Decimal   # what the lines on those say the work will cost us
    invoiced: Decimal
    left_to_invoice: Decimal
    expenses: Decimal
    margin_to_date: Decimal  # invoiced - expenses
    collected: Decimal       # payments received, including sales tax
    balance_due: Decimal     # sent but not paid yet, including sales tax
    subs_agreed: Decimal       # prices agreed with subcontractors
    subs_left_to_pay: Decimal  # what of that is not among the expenses yet


def summarize(job: Job, estimates: list[Estimate], invoices: list[Invoice]) -> JobSummary:
    """The caller passes in the job's own estimates and invoices."""
    agreed = [estimate for estimate in estimates if estimate.status == EstimateStatus.APPROVED]
    agreed += [change_order for change_order in job.change_orders
               if change_order.status == ChangeOrderStatus.APPROVED]
    waiting = [change_order for change_order in job.change_orders
               if change_order.status in (ChangeOrderStatus.DRAFT, ChangeOrderStatus.SENT)]
    sent = [invoice for invoice in invoices if invoice.status == InvoiceStatus.SENT]

    # A price on work without a subcontractor is only our own guess, so nothing is agreed yet.
    priced = [work for work in job.work_packages if work.subcontractor_id and work.agreed_price is not None]

    contract = sum((pricing.subtotal(document) for document in agreed), pricing.ZERO)
    invoiced = sum((pricing.subtotal(invoice) for invoice in sent), pricing.ZERO)
    spent = sum((expense.amount for expense in job.expenses), pricing.ZERO)
    return JobSummary(
        contract=contract,
        changes_waiting=sum((pricing.subtotal(change_order) for change_order in waiting), pricing.ZERO),
        expected_cost=sum((pricing.cost(document) for document in agreed), pricing.ZERO),
        invoiced=invoiced,
        left_to_invoice=contract - invoiced,
        expenses=spent,
        margin_to_date=invoiced - spent,
        collected=sum((billing.amount_paid(invoice) for invoice in sent), pricing.ZERO),
        balance_due=sum((billing.balance(invoice) for invoice in sent), pricing.ZERO),
        subs_agreed=sum((work.agreed_price for work in priced), pricing.ZERO),
        subs_left_to_pay=sum((schedule.left_to_pay(work) for work in priced), pricing.ZERO),
    )
