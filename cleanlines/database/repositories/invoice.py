from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from cleanlines.errors import NotFound

from ..models import Invoice, InvoiceStatus


class InvoiceRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, invoice: Invoice) -> Invoice:
        self.session.add(invoice)
        self.session.flush()
        return invoice

    def get(self, invoice_id: int) -> Invoice:
        invoice = self.session.get(Invoice, invoice_id)
        if invoice is None:
            raise NotFound(f"Invoice {invoice_id} not found")
        return invoice

    def list(self, status: InvoiceStatus | None = None) -> list[Invoice]:
        query = select(Invoice).order_by(Invoice.id)
        if status is not None:
            query = query.where(Invoice.status == status)
        return list(self.session.scalars(query))

    def list_paid_in_year(self, year: int) -> list[Invoice]:
        """Invoices paid between Jan 1 and Dec 31 of the year, for end-of-year taxes."""
        query = (
            select(Invoice)
            .where(Invoice.status == InvoiceStatus.PAID)
            .where(Invoice.paid_on >= date(year, 1, 1))
            .where(Invoice.paid_on < date(year + 1, 1, 1))
            .order_by(Invoice.paid_on)
        )
        return list(self.session.scalars(query))

    def delete(self, invoice: Invoice) -> None:
        self.session.delete(invoice)
