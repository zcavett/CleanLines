"""Estimates, invoices and change orders.

Prices on line items exclude sales tax; tax is added on top using the document's rate.
Totals are not stored. They are calculated from the line items by services/pricing.py,
so they can never drift out of step with the lines.
"""
from datetime import date
from decimal import Decimal
from enum import Enum

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class LineItem(Base):
    """One line on an estimate, an invoice or a change order.

    Exactly one of estimate_id, invoice_id or change_order_id is set: the owner of the line.
    The owner fills it in when the line is added to its list (estimate.line_items.append(...)).
    """
    __tablename__ = "line_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    description: Mapped[str]
    quantity: Mapped[Decimal]
    unit_cost: Mapped[Decimal]
    markup_pct: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    taxable: Mapped[bool] = mapped_column(default=True)

    # Which catalog item this line was copied from, if any. The name and prices are copied
    # onto the line, so later catalog price changes do not rewrite old estimates.
    catalog_item_id: Mapped[int | None] = mapped_column(ForeignKey("catalog_items.id"))

    estimate_id: Mapped[int | None] = mapped_column(ForeignKey("estimates.id"))
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id"))
    change_order_id: Mapped[int | None] = mapped_column(ForeignKey("change_orders.id"))


class Estimate(Base):
    __tablename__ = "estimates"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))
    created: Mapped[date]
    tax_rate_pct: Mapped[Decimal] = mapped_column(default=Decimal("0"))

    # relationship() is not a column. It loads the related rows as a Python list.
    # cascade="all, delete-orphan" means: saving the estimate saves its lines, deleting the
    # estimate deletes them, and a line removed from this list is deleted from the table.
    line_items: Mapped[list[LineItem]] = relationship(
        cascade="all, delete-orphan", order_by=LineItem.id
    )


class ChangeOrder(Base):
    """Extra or changed work agreed after the estimate. Only approved ones are billed."""
    __tablename__ = "change_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id"))
    description: Mapped[str]
    created: Mapped[date]
    approved: Mapped[bool] = mapped_column(default=False)

    line_items: Mapped[list[LineItem]] = relationship(
        cascade="all, delete-orphan", order_by=LineItem.id
    )


class InvoiceStatus(Enum):
    DRAFT = "draft"
    SENT = "sent"
    PAID = "paid"


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))
    estimate_id: Mapped[int | None] = mapped_column(ForeignKey("estimates.id"))  # the estimate it came from
    issued: Mapped[date]
    due: Mapped[date]
    tax_rate_pct: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    status: Mapped[InvoiceStatus] = mapped_column(default=InvoiceStatus.DRAFT)
    paid_on: Mapped[date | None]

    line_items: Mapped[list[LineItem]] = relationship(
        cascade="all, delete-orphan", order_by=LineItem.id
    )
    change_orders: Mapped[list[ChangeOrder]] = relationship(
        cascade="all, delete-orphan", order_by=ChangeOrder.id
    )
