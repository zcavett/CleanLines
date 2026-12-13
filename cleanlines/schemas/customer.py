from marshmallow import Schema, fields, post_load

from cleanlines.database.models import ContactMethod, Customer


class CustomerSchema(Schema):
    id = fields.Integer(dump_only=True)
    name = fields.String(required=True, metadata={"example": "Pat Smith"})

    street = fields.String(allow_none=True, load_default=None)
    city = fields.String(allow_none=True, load_default=None)
    state = fields.String(allow_none=True, load_default=None)
    postal_code = fields.String(allow_none=True, load_default=None)

    phones = fields.List(fields.String(), load_default=list, metadata={"example": ["555-0100"]})
    email = fields.Email(allow_none=True, load_default=None)
    # by_value=True means JSON uses the enum's value ("email") rather than its name ("EMAIL").
    preferred_contact = fields.Enum(ContactMethod, by_value=True, allow_none=True, load_default=None)
    referral = fields.String(allow_none=True, load_default=None, metadata={"example": "Neighbor"})

    @post_load
    def make_customer(self, data: dict, **kwargs) -> Customer:
        """Runs after every field has been checked. data holds only clean, converted values."""
        return Customer(**data)
