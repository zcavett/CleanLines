from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from cleanlines.errors import NotFound

from ..models import Subcontractor


class SubcontractorRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, subcontractor: Subcontractor) -> Subcontractor:
        self.session.add(subcontractor)
        self.session.flush()
        return subcontractor

    def get(self, subcontractor_id: UUID) -> Subcontractor:
        subcontractor = self.session.get(Subcontractor, subcontractor_id)
        if subcontractor is None:
            raise NotFound(f"Subcontractor {subcontractor_id} not found")
        return subcontractor

    def replace(self, subcontractor_id: UUID, subcontractor: Subcontractor) -> Subcontractor:
        """Overwrite the stored one. See CustomerRepository.replace for how merge() works."""
        stored = self.get(subcontractor_id)
        subcontractor.id = subcontractor_id
        subcontractor.created_at = stored.created_at  # not part of the request, so keep it
        replaced = self.session.merge(subcontractor)
        self.session.flush()
        return replaced

    def list(self, search: str | None = None) -> list[Subcontractor]:
        query = select(Subcontractor).order_by(Subcontractor.name, Subcontractor.created_at)
        if search:
            query = query.where(or_(
                Subcontractor.name.icontains(search, autoescape=True),
                Subcontractor.trade.icontains(search, autoescape=True),
                Subcontractor.contact_name.icontains(search, autoescape=True),
            ))
        return list(self.session.scalars(query))

    def delete(self, subcontractor: Subcontractor) -> None:
        self.session.delete(subcontractor)
