from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from cleanlines.errors import NotFound

from ..models import Estimate


class EstimateRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, estimate: Estimate) -> Estimate:
        # One more than the highest so far, starting at 1001. If two people save at the same
        # moment, the unique rule on the column refuses the second one instead of repeating it.
        highest = self.session.scalar(select(func.max(Estimate.number)))
        estimate.number = (highest or 1000) + 1
        self.session.add(estimate)  # its line items are added too (cascade)
        self.session.flush()
        return estimate

    def get(self, estimate_id: UUID) -> Estimate:
        estimate = self.session.get(Estimate, estimate_id)
        if estimate is None:
            raise NotFound(f"Estimate {estimate_id} not found")
        return estimate

    def replace(self, estimate_id: UUID, estimate: Estimate) -> Estimate:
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

    def list(self, customer_id: UUID | None = None, job_id: UUID | None = None) -> list[Estimate]:
        # selectinload fetches the lines of every estimate in one extra query. Without it, each
        # estimate's lines would be a separate query (the "N+1 queries" problem).
        query = select(Estimate).options(selectinload(Estimate.line_items)).order_by(Estimate.number)
        if customer_id is not None:
            query = query.where(Estimate.customer_id == customer_id)  # adds a WHERE clause
        if job_id is not None:
            query = query.where(Estimate.job_id == job_id)
        return list(self.session.scalars(query))

    def delete(self, estimate: Estimate) -> None:
        self.session.delete(estimate)  # its line items are deleted too (cascade)
