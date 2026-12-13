from sqlalchemy import select
from sqlalchemy.orm import Session

from cleanlines.errors import NotFound

from ..models import Estimate


class EstimateRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, estimate: Estimate) -> Estimate:
        self.session.add(estimate)  # its line items are added too (cascade)
        self.session.flush()
        return estimate

    def get(self, estimate_id: int) -> Estimate:
        estimate = self.session.get(Estimate, estimate_id)
        if estimate is None:
            raise NotFound(f"Estimate {estimate_id} not found")
        return estimate

    def replace(self, estimate_id: int, estimate: Estimate) -> Estimate:
        """Overwrite the stored estimate with an unsaved one, e.g. from a PUT request.

        session.merge() copies every value from the unsaved object onto the stored row with
        the same id, and returns the stored object. Its line_items list is
        replaced too: lines missing from the new list are deleted (delete-orphan).
        """
        self.get(estimate_id)  # raises NotFound if there is nothing to replace
        estimate.id = estimate_id
        replaced = self.session.merge(estimate)
        self.session.flush()  # write now so any new child rows get ids
        return replaced

    def list(self, customer_id: int | None = None) -> list[Estimate]:
        query = select(Estimate).order_by(Estimate.id)
        if customer_id is not None:
            query = query.where(Estimate.customer_id == customer_id)  # adds a WHERE clause
        return list(self.session.scalars(query))

    def delete(self, estimate: Estimate) -> None:
        self.session.delete(estimate)  # its line items are deleted too (cascade)
