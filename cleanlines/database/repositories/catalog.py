from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from cleanlines.errors import NotFound

from ..models import CatalogItem


class CatalogRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, item: CatalogItem) -> CatalogItem:
        self.session.add(item)
        self.session.flush()  # fills in item.id
        return item

    def get(self, item_id: UUID) -> CatalogItem:
        item = self.session.get(CatalogItem, item_id)
        if item is None:
            raise NotFound(f"Catalog item {item_id} not found")
        return item

    def replace(self, item_id: UUID, item: CatalogItem) -> CatalogItem:
        """Overwrite the stored catalog item with an unsaved one, e.g. from a PUT request.

        session.merge() copies every value from the unsaved object onto the stored row with
        the same id, and returns the stored object.
        """
        self.get(item_id)  # raises NotFound if there is nothing to replace
        item.id = item_id
        replaced = self.session.merge(item)
        self.session.flush()  # write now so any new child rows get ids
        return replaced

    def list(self) -> list[CatalogItem]:
        query = select(CatalogItem).order_by(CatalogItem.kind, CatalogItem.name)
        return list(self.session.scalars(query))

    def delete(self, item: CatalogItem) -> None:
        self.session.delete(item)
