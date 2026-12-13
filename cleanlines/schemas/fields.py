"""Field settings reused across schemas."""
from decimal import Decimal

from marshmallow import fields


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
