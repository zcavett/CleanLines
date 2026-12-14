from marshmallow import Schema, fields


class PersonSchema(Schema):
    """Response only."""
    name = fields.String(metadata={"example": "Sam"})
    is_you = fields.Boolean(metadata={"description": "True for whoever is logged in"})
