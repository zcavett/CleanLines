"""Who does which part of a job, and when: work packages and the schedule they add up to.

The usual path of a package given to a subcontractor:

    planned  ->  asked  ->  confirmed  ->  done

If they say no, the package loses its subcontractor and is planned again. Work our own crew
does needs nobody's confirmation, so it goes straight from planned to done.
Any status can also be set by hand, to put a wrong click right.
"""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum
from uuid import UUID

from cleanlines.database.models import (
    Expense, Job, JobStatus, Subcontractor, WorkPackage, WorkStatus,
)
from cleanlines.errors import Conflict, NotFound

from . import pricing

# How long before the start we begin to worry.
FIND_A_SUB_DAYS = 14
CONFIRM_DAYS = 7

NOT_WON = (JobStatus.LEAD, JobStatus.ESTIMATING)
OVER = (JobStatus.CLOSED, JobStatus.LOST)


# ---------------------------------------------------------------------------
# Changing a work package
# ---------------------------------------------------------------------------


def add_work(job: Job, work: WorkPackage) -> WorkPackage:
    if work.start_on is not None and work.end_on is None:
        work.end_on = work.start_on  # one day's work
    _check(work)
    job.work_packages.append(work)
    return work


def find_work(job: Job, work_id: UUID) -> WorkPackage:
    """Work packages belong to a job, so they are looked up through it."""
    for work in job.work_packages:
        if work.id == work_id:
            return work
    raise NotFound(f"Work package {work_id} not found on job {job.id}")


def update_work(work: WorkPackage, changes: dict) -> None:
    """Apply only the fields that were sent.

    A yes is only good for the days and the company it was given for. Changing either one puts
    the package back to planned, so nobody relies on a confirmation that no longer holds.
    """
    agreed_before = (work.subcontractor_id, work.start_on, work.end_on)
    for field_name, value in changes.items():
        setattr(work, field_name, value)
    if work.payments and work.subcontractor_id != agreed_before[0]:
        raise Conflict("This subcontractor has been paid for this work. Add a new work package for somebody else")
    if work.start_on is not None and work.end_on is None:
        work.end_on = work.start_on  # one day's work
    agreed_after = (work.subcontractor_id, work.start_on, work.end_on)
    if agreed_after != agreed_before and "status" not in changes:
        if work.status in (WorkStatus.ASKED, WorkStatus.CONFIRMED):
            work.status = WorkStatus.PLANNED
    _check(work)


def is_step_back(old: WorkStatus, new: WorkStatus) -> bool:
    """True for e.g. confirmed -> asked. An enum keeps its members in the order they are written."""
    steps = list(WorkStatus)
    return steps.index(new) < steps.index(old)


def _check(work: WorkPackage) -> None:
    """The rules that involve more than one field, so a schema cannot check them."""
    if work.start_on is None and work.end_on is not None:
        raise Conflict("Give a start date as well")
    if work.start_on is not None and work.end_on < work.start_on:
        raise Conflict("The end date is before the start date")
    if work.own_crew and work.subcontractor_id is not None:
        raise Conflict("Choose either our own crew or a subcontractor, not both")
    if (work.agreed_price or pricing.ZERO) < amount_paid(work):
        raise Conflict(f"${amount_paid(work):,.2f} has already been paid, so the price cannot be lower")
    if work.status in (WorkStatus.ASKED, WorkStatus.CONFIRMED) and work.subcontractor_id is None:
        raise Conflict("Choose a subcontractor first")
    if work.status == WorkStatus.CONFIRMED and work.start_on is None:
        raise Conflict("Set the dates first, so it is clear what is being confirmed")


def decline(work: WorkPackage) -> None:
    """The subcontractor said no. The scope and dates stay, ready for the next one."""
    if work.subcontractor_id is None:
        raise Conflict("Nobody has been asked")
    update_work(work, {"subcontractor_id": None, "status": WorkStatus.PLANNED})


def remove_work(job: Job, work: WorkPackage) -> None:
    if work.payments:
        raise Conflict("Payments have been recorded for this work, so it has to stay")
    job.work_packages.remove(work)  # delete-orphan: leaving the list deletes the row


# ---------------------------------------------------------------------------
# Paying a subcontractor
# ---------------------------------------------------------------------------


def amount_paid(work: WorkPackage) -> Decimal:
    return sum((payment.amount for payment in work.payments), pricing.ZERO)


def left_to_pay(work: WorkPackage) -> Decimal:
    return (work.agreed_price or pricing.ZERO) - amount_paid(work)


def record_payment(job: Job, work: WorkPackage, subcontractor: Subcontractor | None, expense: Expense) -> Expense:
    """A payment to a subcontractor is an ordinary job expense with a link to the work it paid
    for. That way it counts in the job's costs and the year-end report without extra code."""
    if subcontractor is None:
        raise Conflict("No subcontractor is doing this work")
    if work.agreed_price is None:
        raise Conflict("Agree a price with the subcontractor first")
    if expense.amount is None:
        expense.amount = left_to_pay(work)
    if expense.amount <= 0 or expense.amount > left_to_pay(work):
        raise Conflict(
            f"${left_to_pay(work):,.2f} is left to pay on this work. If the price went up, change the price first")
    expense.vendor = subcontractor.name
    expense.description = work.title
    expense.category = "subcontractor"
    job.expenses.append(expense)
    work.payments.append(expense)
    return expense


# ---------------------------------------------------------------------------
# The schedule across all jobs
# ---------------------------------------------------------------------------


class WarningKind(Enum):
    LATE = "late"
    DOUBLE_BOOKED = "double_booked"
    UNASSIGNED = "unassigned"
    UNCONFIRMED = "unconfirmed"
    INSURANCE = "insurance"


@dataclass
class ScheduleWarning:
    kind: WarningKind
    text: str


@dataclass
class ScheduledWork:
    """One bar on the schedule: the package with the names around it and what is wrong with it."""
    work: WorkPackage
    job: Job
    subcontractor: Subcontractor | None
    warnings: list[ScheduleWarning]


def build_schedule(jobs: list[Job], subcontractors: list[Subcontractor], today: date) -> list[ScheduledWork]:
    """Every work package, in date order with undated ones last.

    Pass in ALL jobs, even to show only one. A double booking is by definition about two jobs.
    """
    companies = {subcontractor.id: subcontractor for subcontractor in subcontractors}
    everything = [(job, work) for job in jobs for work in job.work_packages]
    result = []
    for job, work in everything:
        subcontractor = companies.get(work.subcontractor_id)
        warnings = []
        if is_live(job, work):
            warnings = own_warnings(work, today)
            clashes = [
                other_job.name for other_job, other in everything
                if other_job is not job and is_live(other_job, other) and _same_people(work, other)
                and _overlap(work, other)
            ]
            if clashes:
                # dict.fromkeys drops repeats but, unlike set(), keeps the order.
                names = ", ".join(dict.fromkeys(clashes))
                warnings.append(ScheduleWarning(WarningKind.DOUBLE_BOOKED, f"Also booked on {names} those days"))
            if subcontractor is not None:
                warnings += _insurance_warnings(work, subcontractor, today)
        result.append(ScheduledWork(work, job, subcontractor, warnings))
    return sorted(result, key=lambda item: (item.work.start_on or date.max, item.work.created_at))


def filter_schedule(
    items: list[ScheduledWork], start: date | None, end: date | None, job_id: UUID | None,
    subcontractor_id: UUID | None,
) -> list[ScheduledWork]:
    if job_id is not None:
        items = [item for item in items if item.job.id == job_id]
    if subcontractor_id is not None:
        items = [item for item in items if item.work.subcontractor_id == subcontractor_id]
    if job_id is None and subcontractor_id is None:
        items = [item for item in items if item.job.status not in OVER]
    # Work without dates always stays: it is still waiting to be scheduled.
    if start is not None:
        items = [item for item in items if item.work.end_on is None or item.work.end_on >= start]
    if end is not None:
        items = [item for item in items if item.work.start_on is None or item.work.start_on <= end]
    return items


def is_live(job: Job, work: WorkPackage) -> bool:
    """Work that is really going to happen. Plans for a job we have not won are only plans."""
    return work.status != WorkStatus.DONE and job.status not in NOT_WON + OVER


def own_warnings(work: WorkPackage, today: date) -> list[ScheduleWarning]:
    """What can be seen from the package alone. Also used for the job's next step."""
    if work.status == WorkStatus.DONE or work.start_on is None:
        return []
    if work.end_on < today:
        return [ScheduleWarning(WarningKind.LATE, f"Was due to finish {_day(work.end_on)}")]
    if work.own_crew:
        return []
    if work.subcontractor_id is None:
        if work.start_on <= today + timedelta(days=FIND_A_SUB_DAYS):
            return [ScheduleWarning(WarningKind.UNASSIGNED, f"Starts {_day(work.start_on)} and nobody is on it")]
        return []
    if work.status != WorkStatus.CONFIRMED and work.start_on <= today + timedelta(days=CONFIRM_DAYS):
        return [ScheduleWarning(WarningKind.UNCONFIRMED, f"Starts {_day(work.start_on)} and is not confirmed")]
    return []


def _insurance_warnings(work: WorkPackage, subcontractor: Subcontractor, today: date) -> list[ScheduleWarning]:
    expires = subcontractor.insurance_expires_on
    if expires is None:
        return [ScheduleWarning(WarningKind.INSURANCE, "No insurance date on file")]
    if expires < today:
        return [ScheduleWarning(WarningKind.INSURANCE, f"Insurance ran out {_day(expires)}")]
    if work.end_on is not None and expires < work.end_on:
        return [ScheduleWarning(WarningKind.INSURANCE, f"Insurance runs out {_day(expires)}, before this is finished")]
    return []


def _same_people(one: WorkPackage, other: WorkPackage) -> bool:
    if one.own_crew:
        return other.own_crew
    return one.subcontractor_id is not None and one.subcontractor_id == other.subcontractor_id


def _overlap(one: WorkPackage, other: WorkPackage) -> bool:
    if one.start_on is None or other.start_on is None:
        return False
    return one.start_on <= other.end_on and other.start_on <= one.end_on


def _day(day: date) -> str:
    return f"{day:%b} {day.day}"
