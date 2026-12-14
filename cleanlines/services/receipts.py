"""Receipts for expenses: a photo of the paper one, or the PDF a store sent by email."""
import hashlib
from dataclasses import dataclass
from uuid import UUID, uuid4

from cleanlines.database.models import Expense, Receipt
from cleanlines.errors import NotFound, UnreadableImage

from . import photos

PDF = "application/pdf"


@dataclass
class ProcessedReceipt:
    """What we store for an uploaded file. A PDF has no smaller copies, so those are None."""
    original: bytes
    display: bytes | None
    thumb: bytes | None
    extension: str
    content_type: str
    sha256: str


def process_receipt(data: bytes) -> ProcessedReceipt:
    """Read an uploaded file. Raises UnreadableImage if it is neither a picture nor a PDF."""
    # Every PDF starts with these bytes. The file's name is no proof: anyone can rename a file.
    if data.startswith(b"%PDF-"):
        return ProcessedReceipt(original=data, display=None, thumb=None, extension="pdf", content_type=PDF,
                                sha256=hashlib.sha256(data).hexdigest())
    try:
        picture = photos.process_photo(data)
    except UnreadableImage as error:
        raise UnreadableImage("Could not read that file. Use a photo (JPEG, PNG, WebP or HEIC) or a PDF.") from error
    return ProcessedReceipt(
        original=data, display=picture.display, thumb=picture.thumb, extension=picture.extension,
        content_type=picture.content_type, sha256=picture.sha256)


def build_receipt(expense: Expense, processed: ProcessedReceipt, filename: str, uploaded_by: str) -> Receipt:
    """The database row for a processed file, with new storage keys. Not added to the expense yet."""
    folder = f"jobs/{expense.job_id}/receipts/{uuid4()}"
    return Receipt(
        original_key=f"{folder}/original.{processed.extension}",
        display_key=f"{folder}/display.jpg" if processed.display else None,
        thumb_key=f"{folder}/thumb.jpg" if processed.thumb else None,
        original_filename=filename,
        content_type=processed.content_type,
        size_bytes=len(processed.original),
        sha256=processed.sha256,
        uploaded_by=uploaded_by,
    )


def storage_keys(receipt: Receipt) -> list[str]:
    return [key for key in (receipt.original_key, receipt.display_key, receipt.thumb_key) if key is not None]


def find_receipt(expense: Expense, receipt_id: UUID) -> Receipt:
    for receipt in expense.receipts:
        if receipt.id == receipt_id:
            return receipt
    raise NotFound(f"Receipt {receipt_id} not found on expense {expense.id}")


def find_same_file(expense: Expense, sha256: str) -> Receipt | None:
    for receipt in expense.receipts:
        if receipt.sha256 == sha256:
            return receipt
    return None
