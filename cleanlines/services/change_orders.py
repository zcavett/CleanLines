"""Change orders: work added to a job, or taken out, after the estimate was agreed.

    draft -> sent -> approved -> billed on an invoice     (or declined)

The rule contractors learn the hard way: get a yes in writing before doing the work. So each one
records who approved it, how and when, perhaps with a signature, and cannot change after that.
"""
import base64
import binascii
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from uuid import uuid4

from PIL import Image, UnidentifiedImageError

from cleanlines.database.models import ChangeOrder, ChangeOrderStatus, Estimate, EstimateStatus, Job
from cleanlines.errors import Conflict, UnreadableImage

from . import billing, pricing

APPROVED = ChangeOrderStatus.APPROVED
# Larger than any phone's signature box. A tiny file can claim to be a gigantic picture.
MAX_SIGNATURE_SIDE = 4000


def add(job: Job, change_order: ChangeOrder) -> None:
    """Numbers count from 1 on every job: "change order #2" on a job is the second one."""
    change_order.number = max((other.number for other in job.change_orders), default=0) + 1
    change_order.status = ChangeOrderStatus.DRAFT
    job.change_orders.append(change_order)


def check_can_change(change_order: ChangeOrder) -> None:
    if change_order.status == APPROVED:
        raise Conflict("This change order is approved. Reopen it, or write another one for the new change.")


def update(change_order: ChangeOrder, new: ChangeOrder) -> None:
    """Take over everything a person typed. It becomes a draft again, because what the customer
    was sent is no longer what it says."""
    check_can_change(change_order)
    for field_name in ("description", "details", "reason", "days_added", "answer_by", "created"):
        setattr(change_order, field_name, getattr(new, field_name))
    change_order.line_items.clear()
    for line in new.line_items:
        change_order.line_items.append(billing.copy_line_item(line))
    change_order.status = ChangeOrderStatus.DRAFT
    change_order.sent_on = None


def send(change_order: ChangeOrder, today: date) -> None:
    """Record that the customer has it. The app does not send anything itself."""
    check_can_change(change_order)
    _check_has_lines(change_order)
    change_order.status = ChangeOrderStatus.SENT
    change_order.sent_on = today


def approve(job: Job, change_order: ChangeOrder, approved_by: str, approved_on: date) -> None:
    """The customer said yes: the contract grows, and the job finishes later if it takes longer."""
    if change_order.status == APPROVED:
        raise Conflict("This change order is already approved")
    _check_has_lines(change_order)
    change_order.status = APPROVED
    change_order.approved_by = approved_by
    change_order.approved_on = approved_on
    if change_order.days_added and job.end_on is not None:
        job.end_on += timedelta(days=change_order.days_added)
        change_order.new_finish = job.end_on


def decline(change_order: ChangeOrder) -> None:
    check_can_change(change_order)
    change_order.status = ChangeOrderStatus.DECLINED


def reopen(job: Job, change_order: ChangeOrder) -> None:
    """Undo a yes or a no recorded by mistake. Too late once it is invoiced."""
    if change_order.invoice_id is not None:
        raise Conflict("This change order is already on an invoice")
    # new_finish is only set if approving moved the date. Never put the finish before the start:
    # somebody may have changed the dates since.
    if change_order.new_finish is not None and job.end_on is not None:
        job.end_on -= timedelta(days=change_order.days_added)
        if job.start_on is not None:
            job.end_on = max(job.end_on, job.start_on)
    change_order.status = ChangeOrderStatus.DRAFT
    change_order.sent_on = change_order.approved_on = change_order.approved_by = None
    change_order.new_finish = change_order.signature_key = None


def remove(job: Job, change_order: ChangeOrder) -> None:
    """Only drafts. Anything the customer has seen stays on record, even a no."""
    if change_order.status != ChangeOrderStatus.DRAFT:
        raise Conflict("Only a draft change order can be deleted. Mark it as declined instead.")
    job.change_orders.remove(change_order)  # delete-orphan: leaving the list deletes the row


def _check_has_lines(change_order: ChangeOrder) -> None:
    if not change_order.line_items:
        raise Conflict("A change order needs at least one line first")


# ---------------------------------------------------------------------------
# Signatures
# ---------------------------------------------------------------------------


def read_signature(data_url: str) -> bytes:
    """Check a signature drawn in the browser and return it as a PNG file.

    A canvas hands over its picture as a "data URL": the file's bytes written out as text, like
    "data:image/png;base64,iVBORw0...". Saving it again with Pillow proves it is a real picture
    and drops anything else hidden in the file.
    """
    prefix, _, encoded = data_url.partition(",")
    try:
        if prefix != "data:image/png;base64":
            raise ValueError("not a PNG data URL")
        with Image.open(BytesIO(base64.b64decode(encoded, validate=True)), formats=["PNG"]) as image:
            if max(image.size) > MAX_SIGNATURE_SIDE:
                raise ValueError("too large")
            output = BytesIO()
            image.convert("RGBA").save(output, "PNG")
            return output.getvalue()
    except (binascii.Error, UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError) as error:
        raise UnreadableImage("Could not read the signature. Clear it and sign again.") from error


def new_signature_key(job: Job) -> str:
    return f"jobs/{job.id}/signatures/{uuid4()}.png"


# ---------------------------------------------------------------------------
# What it does to the contract
# ---------------------------------------------------------------------------


@dataclass
class ContractChange:
    """The sums a customer needs to see before signing. Before sales tax unless it says so."""
    original_contract: Decimal
    earlier_changes: Decimal
    contract_so_far: Decimal  # the two above together
    this_change: Decimal
    new_contract: Decimal
    tax_rate_pct: Decimal
    this_change_with_tax: Decimal
    finish_before: date | None
    finish_after: date | None


def contract_change(job: Job, change_order: ChangeOrder, estimates: list[Estimate]) -> ContractChange:
    """estimates is every estimate for this job."""
    contracts = [estimate for estimate in estimates if estimate.status == EstimateStatus.APPROVED]
    original = sum((pricing.subtotal(estimate) for estimate in contracts), pricing.ZERO)
    earlier = sum((pricing.subtotal(other) for other in job.change_orders
                   if other is not change_order and _was_agreed_before(other, change_order)), pricing.ZERO)
    this = pricing.subtotal(change_order)
    tax_rate_pct = contracts[-1].tax_rate_pct if contracts else pricing.ZERO

    if change_order.status == APPROVED:
        finish_after = change_order.new_finish  # as agreed then, whatever happened to the job since
    else:
        finish_after = job.end_on and job.end_on + timedelta(days=change_order.days_added)
    return ContractChange(
        original_contract=original,
        earlier_changes=earlier,
        contract_so_far=original + earlier,
        this_change=this,
        new_contract=original + earlier + this,
        tax_rate_pct=tax_rate_pct,
        this_change_with_tax=this + pricing.tax_at(change_order, tax_rate_pct),
        finish_before=finish_after and finish_after - timedelta(days=change_order.days_added),
        finish_after=finish_after,
    )


def _was_agreed_before(other: ChangeOrder, change_order: ChangeOrder) -> bool:
    if other.status != APPROVED:
        return False
    if change_order.status != APPROVED:
        return True  # this one would come after everything agreed so far
    return (other.approved_on, other.number) < (change_order.approved_on, change_order.number)
