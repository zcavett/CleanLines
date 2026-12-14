"""Estimates, change orders, invoices and payments: how a price becomes money in the bank.

    Estimate      what we offered. Once approved it is the contract and cannot be edited.
    ChangeOrder   work added to (or taken off) the contract later. Belongs to the job.
    Invoice       a request for money: some percentage of an estimate, plus any change orders.
    Payment       money received against an invoice. An invoice can have several.

Prices on line items exclude sales tax; tax is added on top using the document's rate.
Totals and "is it paid?" are not stored. They are calculated by services/pricing.py and
services/billing.py, so they can never drift out of step with the lines and payments.
"""
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint
from sqlalchemy.ext.orderinglist import ordering_list
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, utc_now


class LineItem(Base):
    """One line on an estimate, an invoice or a change order.

    Exactly one of estimate_id, invoice_id or change_order_id is set: the owner of the line.
    The owner fills it in when the line is added to its list (estimate.line_items.append(...)).
    """
    __tablename__ = "line_items"
    # The database itself refuses a line with no owner or two owners, whatever the code does.
    __table_args__ = (
        CheckConstraint(
            "(CASE WHEN estimate_id IS NULL THEN 0 ELSE 1 END"
            " + CASE WHEN invoice_id IS NULL THEN 0 ELSE 1 END"
            " + CASE WHEN change_order_id IS NULL THEN 0 ELSE 1 END) = 1",
            name="ck_line_items_one_owner",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    position: Mapped[int]  # 0, 1, 2... the order of the lines on the page. Filled in by ordering_list
    description: Mapped[str]
    quantity: Mapped[Decimal]
    unit_cost: Mapped[Decimal]
    markup_pct: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    taxable: Mapped[bool] = mapped_column(default=True)

    # Which catalog item this line was copied from, if any. The name and prices are copied
    # onto the line, so later catalog price changes do not rewrite old estimates.
    catalog_item_id: Mapped[UUID | None] = mapped_column(ForeignKey("catalog_items.id"))

    estimate_id: Mapped[UUID | None] = mapped_column(ForeignKey("estimates.id"), index=True)
    invoice_id: Mapped[UUID | None] = mapped_column(ForeignKey("invoices.id"), index=True)
    change_order_id: Mapped[UUID | None] = mapped_column(ForeignKey("change_orders.id"), index=True)


class EstimateStatus(Enum):
    DRAFT = "draft"
    SENT = "sent"
    APPROVED = "approved"
    DECLINED = "declined"


class Estimate(Base):
    __tablename__ = "estimates"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    # The number people use: "Estimate #1001". Given out by the repository when it is saved.
    number: Mapped[int] = mapped_column(unique=True)
    customer_id: Mapped[UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    job_id: Mapped[UUID | None] = mapped_column(ForeignKey("jobs.id"), index=True)
    created: Mapped[date]
    valid_until: Mapped[date | None]
    tax_rate_pct: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    notes: Mapped[str] = mapped_column(default="")  # scope, exclusions, terms: printed for the customer

    status: Mapped[EstimateStatus] = mapped_column(default=EstimateStatus.DRAFT)
    approved_on: Mapped[date | None]
    approved_by: Mapped[str | None]  # who said yes, e.g. "Pat Smith, by text"

    # relationship() is not a column. It loads the related rows as a Python list.
    # cascade="all, delete-orphan" means: saving the estimate saves its lines, deleting the
    # estimate deletes them, and a line removed from this list is deleted from the table.
    # ordering_list("position") numbers the lines as they are added to the list.
    line_items: Mapped[list[LineItem]] = relationship(
        cascade="all, delete-orphan", order_by=LineItem.position, collection_class=ordering_list("position")
    )


class ChangeOrderStatus(Enum):
    DRAFT = "draft"
    SENT = "sent"  # the customer has it and has not answered
    APPROVED = "approved"
    DECLINED = "declined"


class ChangeReason(Enum):
    """Why the job changed. Worth knowing: it settles who pays, and shows what to price next time."""
    CUSTOMER_REQUEST = "customer_request"
    HIDDEN_PROBLEM = "hidden_problem"  # found once the work started, like rot behind a wall
    DESIGN_CHANGE = "design_change"
    CODE_REQUIREMENT = "code_requirement"  # an inspector or the building code asks for it
    OTHER = "other"


class ChangeOrder(Base):
    """Extra or changed work agreed after the estimate. Only approved ones can be billed.
    See services/change_orders.py."""
    __tablename__ = "change_orders"
    __table_args__ = (UniqueConstraint("job_id", "number", name="uq_change_orders_job_number"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id"), index=True)
    # The invoice that billed it, or None while it is not billed yet.
    invoice_id: Mapped[UUID | None] = mapped_column(ForeignKey("invoices.id"), index=True)
    number: Mapped[int]  # 1, 2, 3... on each job
    description: Mapped[str]  # one line: "Replace rotted subfloor"
    details: Mapped[str] = mapped_column(default="")  # what is included and why, printed for the customer
    reason: Mapped[ChangeReason | None]
    days_added: Mapped[int] = mapped_column(default=0)  # how much later the job will finish
    created: Mapped[date]

    status: Mapped[ChangeOrderStatus] = mapped_column(default=ChangeOrderStatus.DRAFT)
    answer_by: Mapped[date | None]  # when we need the customer's answer to stay on schedule
    sent_on: Mapped[date | None]
    approved_on: Mapped[date | None]
    approved_by: Mapped[str | None]  # who said yes and how: "Pat Smith, by text"
    new_finish: Mapped[date | None]  # the job's finish date this moved it to, if it did
    signature_key: Mapped[str | None]  # a PNG in file storage, if they signed on the screen
    created_at: Mapped[datetime] = mapped_column(default=utc_now)

    line_items: Mapped[list[LineItem]] = relationship(
        cascade="all, delete-orphan", order_by=LineItem.position, collection_class=ordering_list("position")
    )


class PaymentMethod(Enum):
    CASH = "cash"
    CHECK = "check"
    CARD = "card"
    BANK_TRANSFER = "bank_transfer"
    OTHER = "other"


class Payment(Base):
    """Money received. A deposit, a progress payment and a final payment are all just rows here."""
    __tablename__ = "payments"
    __table_args__ = (CheckConstraint("amount > 0", name="ck_payments_amount_positive"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    invoice_id: Mapped[UUID] = mapped_column(ForeignKey("invoices.id"), index=True)
    paid_on: Mapped[date] = mapped_column(index=True)
    amount: Mapped[Decimal]
    method: Mapped[PaymentMethod]
    reference: Mapped[str] = mapped_column(default="")  # check number; later, a Stripe payment id
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class InvoiceStatus(Enum):
    """Only what a person decides. "Paid" and "overdue" are worked out from the payments
    and the due date (see billing.invoice_state), so they are not stored here."""
    DRAFT = "draft"
    SENT = "sent"
    VOID = "void"  # cancelled, but kept so the numbering has no unexplained gaps


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("billed_pct > 0 AND billed_pct <= 100", name="ck_invoices_billed_pct"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    # The number people use: "Invoice #1001". Given out by the repository when it is saved.
    number: Mapped[int] = mapped_column(unique=True)
    customer_id: Mapped[UUID] = mapped_column(ForeignKey("customers.id"), index=True)
    job_id: Mapped[UUID | None] = mapped_column(ForeignKey("jobs.id"), index=True)
    estimate_id: Mapped[UUID | None] = mapped_column(ForeignKey("estimates.id"), index=True)  # the estimate it came from
    # Progress billing: how much of the estimate this invoice asks for. A 30% deposit invoice
    # carries a copy of every estimate line with billed_pct=30. Change orders always bill in full.
    billed_pct: Mapped[Decimal] = mapped_column(default=Decimal("100"))
    issued: Mapped[date]
    due: Mapped[date]
    tax_rate_pct: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    status: Mapped[InvoiceStatus] = mapped_column(default=InvoiceStatus.DRAFT)

    line_items: Mapped[list[LineItem]] = relationship(
        cascade="all, delete-orphan", order_by=LineItem.position, collection_class=ordering_list("position")
    )
    payments: Mapped[list[Payment]] = relationship(
        cascade="all, delete-orphan", order_by=(Payment.paid_on, Payment.created_at)
    )
    # No delete cascade: the job owns its change orders. Deleting an invoice, or taking a change
    # order off this list, just sets its invoice_id back to NULL ("not billed yet").
    change_orders: Mapped[list[ChangeOrder]] = relationship(order_by=ChangeOrder.created_at)
