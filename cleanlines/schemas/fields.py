"""Field settings reused across schemas."""
from datetime import UTC
from decimal import Decimal

from marshmallow import fields
from marshmallow.validate import Length


def Money(**kwargs) -> fields.Decimal:
    """A money amount: two decimal places, sent and returned as a string ("12.50").

    Strings, not JSON numbers, because many JSON tools read numbers as floats,
    and floats cannot hold amounts like 0.10 exactly.
    """
    return fields.Decimal(places=2, as_string=True, **kwargs)


def Percent(**kwargs) -> fields.Decimal:
    """A percentage such as markup or tax rate, e.g. "8.25" for 8.25%. Defaults to 0."""
    kwargs.setdefault("load_default", Decimal("0"))
    return fields.Decimal(places=2, as_string=True, **kwargs)


def RequiredText(**kwargs) -> fields.String:
    """Text that must be sent and cannot be empty. required=True alone would accept ""."""
    return fields.String(required=True, validate=Length(min=1), **kwargs)


class UtcDateTime(fields.DateTime):
    """A moment stored in UTC. Adds the "+00:00" SQLite cannot store, so that browsers
    convert it to the reader's own time instead of taking it for local time."""

    def _serialize(self, value, attr, obj, **kwargs):
        if value is not None:
            value = value.replace(tzinfo=UTC)
        return super()._serialize(value, attr, obj, **kwargs)
