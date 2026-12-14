from dataclasses import dataclass

from marshmallow import Schema, fields, post_load


@dataclass
class Credentials:
    email: str
    password: str


class CredentialsSchema(Schema):
    """Body for POST /session (log in)."""
    email = fields.String(required=True, metadata={"example": "demo@example.com"})
    # load_only: accepted in requests, never included in a response.
    password = fields.String(required=True, load_only=True)

    @post_load
    def make_credentials(self, data: dict, **kwargs) -> Credentials:
        return Credentials(**data)


class UserSchema(Schema):
    """Response only. There is deliberately no password_hash field."""
    id = fields.UUID(dump_only=True)
    name = fields.String(dump_only=True)
    email = fields.String(dump_only=True)
