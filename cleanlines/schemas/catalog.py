from marshmallow import Schema, fields, post_load

from cleanlines.database.models import CatalogItem, ItemKind
from cleanlines.services import pricing

from .fields import Money, Percent


class CatalogItemSchema(Schema):
    id = fields.Integer(dump_only=True)
    name = fields.String(required=True, metadata={"example": "Labor"})
    kind = fields.Enum(ItemKind, by_value=True, required=True)
    unit = fields.String(required=True, metadata={"example": "hour"})
    cost = Money(required=True, metadata={"description": "Your cost per unit", "example": "40.00"})
    markup_pct = Percent(metadata={"example": "50"})

    # fields.Method calls the named method below when dumping. Used for values that are
    # calculated rather than stored.
    price = fields.Method("get_price", dump_only=True, metadata={"description": "Cost plus markup"})

    def get_price(self, item: CatalogItem) -> str:
        return str(pricing.catalog_price(item))

    @post_load
    def make_catalog_item(self, data: dict, **kwargs) -> CatalogItem:
        return CatalogItem(**data)
