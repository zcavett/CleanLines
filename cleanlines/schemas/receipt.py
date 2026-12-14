from dataclasses import dataclass

from marshmallow import Schema, fields, post_load
from werkzeug.datastructures import FileStorage

from cleanlines.database.models import Receipt

from .fields import UtcDateTime
from .photo import check_is_file


class ReceiptSchema(Schema):
    """Response only: receipts are created from an upload (see ReceiptUploadSchema)."""
    id = fields.UUID(dump_only=True)
    original_filename = fields.String(dump_only=True)
    content_type = fields.String(dump_only=True, metadata={"example": "application/pdf"})
    size_bytes = fields.Integer(dump_only=True)
    uploaded_by = fields.String(dump_only=True)
    uploaded_at = UtcDateTime(dump_only=True)
    urls = fields.Method("get_urls", dump_only=True, metadata={
        "description": "Where to fetch each size. A PDF only has the original; its thumb and display are null."})

    def get_urls(self, receipt: Receipt) -> dict[str, str | None]:
        expense = receipt.expense
        base = f"/api/jobs/{expense.job_id}/expenses/{expense.id}/receipts/{receipt.id}"
        return {
            "thumb": f"{base}/thumb" if receipt.thumb_key else None,
            "display": f"{base}/display" if receipt.display_key else None,
            "original": f"{base}/original",
        }


@dataclass
class ReceiptUpload:
    receipt: FileStorage


class ReceiptUploadSchema(Schema):
    """Form for POST .../receipts, sent as multipart/form-data like PhotoUploadSchema."""
    receipt = fields.Raw(
        required=True, metadata={"type": "string", "format": "binary", "description": "A photo or a PDF"},
        validate=check_is_file,
    )

    @post_load
    def make_upload(self, data: dict, **kwargs) -> ReceiptUpload:
        return ReceiptUpload(**data)
