from datetime import date
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from cleanlines.errors import NotFound

from ..models import ChangeOrder, Invoice, Payment

# Everything needed to total an invoice, loaded in a few queries instead of several per invoice.
WITH_AMOUNTS = (
    selectinload(Invoice.line_items),
    selectinload(Invoice.payments),
    selectinload(Invoice.change_orders).selectinload(ChangeOrder.line_items),
)


class InvoiceRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, invoice: Invoice) -> Invoice:
        # One more than the highest so far, starting at 1001. If two people save at the same
        # moment, the unique rule on the column refuses the second one instead of repeating it.
        highest = self.session.scalar(select(func.max(Invoice.number)))
        invoice.number = (highest or 1000) + 1
        self.session.add(invoice)
        self.session.flush()
        return invoice

    def get(self, invoice_id: UUID) -> Invoice:
        invoice = self.session.get(Invoice, invoice_id)
        if invoice is None:
            raise NotFound(f"Invoice {invoice_id} not found")
        return invoice

    def list(
        self, customer_id: UUID | None = None, job_id: UUID | None = None, estimate_id: UUID | None = None
    ) -> list[Invoice]:
        query = select(Invoice).options(*WITH_AMOUNTS).order_by(Invoice.number)
        if customer_id is not None:
            query = query.where(Invoice.customer_id == customer_id)
        if job_id is not None:
            query = query.where(Invoice.job_id == job_id)
        if estimate_id is not None:
            query = query.where(Invoice.estimate_id == estimate_id)
        return list(self.session.scalars(query))

    def list_paid_in_year(self, year: int) -> list[Invoice]:
        """Invoices with at least one payment dated in the year, for end-of-year taxes.

        Each invoice comes with all its payments, including other years' ones;
        services/reports.py picks out the ones that count.
        """
        query = (
            select(Invoice)
            .options(*WITH_AMOUNTS)
            # any() becomes an EXISTS subquery: "where some payment of this invoice matches".
            .where(Invoice.payments.any(
                (Payment.paid_on >= date(year, 1, 1)) & (Payment.paid_on < date(year + 1, 1, 1))
            ))
            .order_by(Invoice.number)
        )
        return list(self.session.scalars(query))

    def delete(self, invoice: Invoice) -> None:
        self.session.delete(invoice)
