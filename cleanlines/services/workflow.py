"""What a job needs next. This is what makes the job board useful: not just where each job is,
but what somebody has to do about it."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum

from cleanlines.database.models import (
    ChangeOrderStatus, Estimate, EstimateStatus, Invoice, InvoiceStatus, Job, JobStatus, Photo, utc_now,
)

from . import billing, jobs, pricing, schedule


class Urgency(Enum):
    LATE = "late"        # a date has passed
    TO_DO = "to_do"      # the next move is ours
    WAITING = "waiting"  # the next move is the customer's, or the calendar's


@dataclass
class NextStep:
    text: str
    urgency: Urgency
    tab: str  # the tab of the job page where it gets done


@dataclass
class JobCard:
    """One job as the board shows it."""
    job: Job
    customer_name: str
    value: Decimal  # the contract, or the latest estimate while there is no contract yet
    balance_due: Decimal
    days_in_status: int
    next_step: NextStep | None
    cover: Photo | None
    photo_count: int


def days_in_status(job: Job) -> int:
    return (utc_now() - job.status_changed_at).days


def next_step(job: Job, estimates: list[Estimate], invoices: list[Invoice], today: date) -> NextStep | None:
    """The one thing most worth doing. The order of the checks is the order of importance:
    money that is late, then a bill not sent, then whatever the job's stage calls for."""
    if job.status == JobStatus.LOST:
        return None
    for invoice in invoices:
        if billing.invoice_state(invoice, today) == billing.InvoiceState.OVERDUE:
            return NextStep(f"{_dollars(billing.balance(invoice))} overdue", Urgency.LATE, "money")
    for invoice in invoices:
        if invoice.status == InvoiceStatus.DRAFT:
            return NextStep(f"Send invoice #{invoice.number}", Urgency.TO_DO, "money")

    if job.status in (JobStatus.LEAD, JobStatus.ESTIMATING):
        return _next_step_before_approval(estimates, today)
    if job.status != JobStatus.CLOSED:
        step = _next_step_for_change_orders(job, today)
        if step is not None:
            return step
    if job.status in (JobStatus.APPROVED, JobStatus.IN_PROGRESS):
        step = _next_step_for_subs(job, today)
        if step is not None:
            return step
    if job.status == JobStatus.APPROVED:
        if job.start_on is None:
            return NextStep("Schedule the work", Urgency.TO_DO, "overview")
        if job.start_on < today:
            return NextStep(f"Was due to start {_day(job.start_on)}", Urgency.LATE, "overview")
        return NextStep(f"Starts {_day(job.start_on)}", Urgency.WAITING, "overview")
    if job.status == JobStatus.IN_PROGRESS:
        return _next_step_during_work(job, today)
    if job.status == JobStatus.COMPLETED:
        summary = jobs.summarize(job, estimates, invoices)
        if summary.left_to_invoice > 0:
            return NextStep(f"Invoice the last {_dollars(summary.left_to_invoice)}", Urgency.TO_DO, "money")
        if summary.balance_due > 0:
            return NextStep(f"Waiting for {_dollars(summary.balance_due)}", Urgency.WAITING, "money")
        for change_order in job.change_orders:
            if change_order.status == ChangeOrderStatus.SENT:
                return NextStep(f"Waiting on change order #{change_order.number}", Urgency.WAITING, "money")
        return NextStep("Paid up. Close the job", Urgency.TO_DO, "overview")
    return None  # closed, and nothing is owed


def _next_step_before_approval(estimates: list[Estimate], today: date) -> NextStep:
    live = [estimate for estimate in estimates if estimate.status != EstimateStatus.DECLINED]
    if not live:
        return NextStep("Write the estimate", Urgency.TO_DO, "money")
    latest = live[-1]
    if latest.status == EstimateStatus.DRAFT:
        return NextStep("Send the estimate", Urgency.TO_DO, "money")
    if latest.status == EstimateStatus.APPROVED:  # somebody moved the job back by hand
        return NextStep("Schedule the work", Urgency.TO_DO, "overview")
    if latest.valid_until is not None and latest.valid_until < today:
        return NextStep("Estimate expired. Follow up", Urgency.LATE, "money")
    return NextStep("Waiting for an answer", Urgency.WAITING, "money")


def _next_step_for_change_orders(job: Job, today: date) -> NextStep | None:
    """Extra work without a yes is work that may never be paid for, so it comes before the rest."""
    for change_order in job.change_orders:
        if (change_order.status == ChangeOrderStatus.SENT and change_order.answer_by is not None
                and change_order.answer_by < today):
            return NextStep(f"No answer on change order #{change_order.number}", Urgency.LATE, "money")
    for change_order in job.change_orders:
        if change_order.status == ChangeOrderStatus.DRAFT:
            return NextStep(f"Send change order #{change_order.number}", Urgency.TO_DO, "money")
    return None


def _next_step_for_subs(job: Job, today: date) -> NextStep | None:
    """The first work package that needs a push: late, or starting soon without a firm yes."""
    for work in sorted(job.work_packages, key=lambda work: work.start_on or date.max):
        for warning in schedule.own_warnings(work, today):
            if warning.kind == schedule.WarningKind.LATE:
                return NextStep(f"{work.title}: was due {_day(work.end_on)}", Urgency.LATE, "schedule")
            if warning.kind == schedule.WarningKind.UNASSIGNED:
                return NextStep(f"Find a sub for {work.title}", Urgency.TO_DO, "schedule")
            if warning.kind == schedule.WarningKind.UNCONFIRMED:
                return NextStep(f"Confirm {work.title} for {_day(work.start_on)}", Urgency.TO_DO, "schedule")
    return None


def _next_step_during_work(job: Job, today: date) -> NextStep:
    open_tasks = [task for task in job.tasks if not task.done]
    overdue = [task for task in open_tasks if task.due_on is not None and task.due_on < today]
    if overdue:
        text = f"Overdue: {overdue[0].title}" if len(overdue) == 1 else f"{len(overdue)} tasks overdue"
        return NextStep(text, Urgency.LATE, "tasks")
    if job.end_on is not None and job.end_on < today:
        return NextStep(f"Was due to finish {_day(job.end_on)}", Urgency.LATE, "overview")
    if open_tasks:
        # Dated tasks first, soonest first. date.max puts the undated ones at the end.
        upcoming = min(open_tasks, key=lambda task: task.due_on or date.max)
        return NextStep(upcoming.title, Urgency.TO_DO, "tasks")
    if job.end_on is not None:
        return NextStep(f"Finishes {_day(job.end_on)}", Urgency.WAITING, "overview")
    return NextStep("Set a finish date", Urgency.TO_DO, "overview")


def job_value(job: Job, estimates: list[Estimate], invoices: list[Invoice]) -> Decimal:
    """Before sales tax. Only the latest open estimate counts, since a second one usually
    replaces the first rather than adding to it."""
    contract = jobs.summarize(job, estimates, invoices).contract
    if contract:
        return contract
    live = [estimate for estimate in estimates if estimate.status != EstimateStatus.DECLINED]
    return pricing.subtotal(live[-1]) if live else pricing.ZERO


def make_card(
    job: Job, customer_name: str, estimates: list[Estimate], invoices: list[Invoice], cover: Photo | None,
    photo_count: int, today: date,
) -> JobCard:
    """The caller passes in the job's own estimates and invoices."""
    return JobCard(
        job=job,
        customer_name=customer_name,
        value=job_value(job, estimates, invoices),
        balance_due=jobs.summarize(job, estimates, invoices).balance_due,
        days_in_status=days_in_status(job),
        next_step=next_step(job, estimates, invoices, today),
        cover=None if job.hide_cover else cover,
        photo_count=photo_count,
    )


def _dollars(amount: Decimal) -> str:
    return f"${amount:,.0f}"


def _day(day: date) -> str:
    return f"{day:%b} {day.day}"  # "Dec 5"; %d alone would give "Dec 05"
