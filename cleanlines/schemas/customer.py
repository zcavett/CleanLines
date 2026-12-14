from dataclasses import dataclass

from marshmallow import Schema, fields, post_load

from cleanlines.database.models import ContactMethod, Customer

from .fields import RequiredText


class CustomerSchema(Schema):
    id = fields.UUID(dump_only=True)
    name = RequiredText(metadata={"example": "Pat Smith"})

    street = fields.String(allow_none=True, load_default=None)
    city = fields.String(allow_none=True, load_default=None)
    state = fields.String(allow_none=True, load_default=None)
    postal_code = fields.String(allow_none=True, load_default=None)

    phones = fields.List(fields.String(), load_default=list, metadata={"example": ["555-0100"]})
    email = fields.Email(allow_none=True, load_default=None)
    # by_value=True means JSON uses the enum's value ("email") rather than its name ("EMAIL").
    preferred_contact = fields.Enum(ContactMethod, by_value=True, allow_none=True, load_default=None)
    referral = fields.String(allow_none=True, load_default=None, metadata={"example": "Neighbor"})
    notes = fields.String(load_default="", metadata={"example": "Gate code 4321"})

    @post_load
    def make_customer(self, data: dict, **kwargs) -> Customer:
        """Runs after every field has been checked. data holds only clean, converted values."""
        return Customer(**data)


@dataclass
class CustomerFilter:
    search: str | None


class CustomerFilterSchema(Schema):
    """Query string for GET /customers, e.g. ?search=pat"""
    search = fields.String(load_default=None, metadata={"description": "Part of a name, email or street"})

    @post_load
    def make_filter(self, data: dict, **kwargs) -> CustomerFilter:
        return CustomerFilter(**data)
