"""The catalog: work (services) and materials you sell, with your cost and markup."""
from decimal import Decimal
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class ItemKind(Enum):
    SERVICE = "service"
    MATERIAL = "material"


class CatalogItem(Base):
    __tablename__ = "catalog_items"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str]
    kind: Mapped[ItemKind]
    unit: Mapped[str]  # e.g. "hour", "each", "sq ft"
    cost: Mapped[Decimal]  # what one unit costs you
    markup_pct: Mapped[Decimal] = mapped_column(default=Decimal("0"))
