"""Receipt endpoints, mounted at /api/jobs. Files are saved before the row, as in photos.py."""
from uuid import UUID

from flask import Blueprint, Response, request
from flask.views import MethodView
from flask_login import current_user

from cleanlines.database.repositories import JobRepository
from cleanlines.errors import NotFound
from cleanlines.schemas import ReceiptSchema, ReceiptUploadSchema
from cleanlines.services import jobs, receipts

from .dependencies import get_database, get_storage

blueprint = Blueprint("receipts", __name__)

receipt_schema = ReceiptSchema()
receipt_upload_schema = ReceiptUploadSchema()


class ReceiptListAPI(MethodView):
    """/api/jobs/<job_id>/expenses/<expense_id>/receipts. To list them, read the expense."""

    def post(self, job_id: UUID, expense_id: UUID):
        """
        ---
        summary: Attach a receipt to an expense
        description: A photo or a PDF. Uploading the same file again returns the one already there, with a 200.
        requestBody:
          content:
            multipart/form-data:
              schema: ReceiptUploadSchema
        responses:
          201:
            content:
              application/json:
                schema: ReceiptSchema
          200:
            description: This expense already has that file
            content:
              application/json:
                schema: ReceiptSchema
        """
        upload = receipt_upload_schema.load({**request.form, **request.files})
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            jobs.find_expense(job, expense_id)  # 404 before doing any slow work

        # Outside a session, because resizing a picture takes a second or so.
        processed = receipts.process_receipt(upload.receipt.read())
        storage = get_storage()
        saved_keys = []
        try:
            with get_database().session() as session:
                job = JobRepository(session).get(job_id)
                expense = jobs.find_expense(job, expense_id)
                existing = receipts.find_same_file(expense, processed.sha256)
                if existing is not None:
                    return receipt_schema.dump(existing), 200

                receipt = receipts.build_receipt(
                    expense, processed, upload.receipt.filename or "receipt", current_user.name)
                saved_keys = receipts.storage_keys(receipt)
                storage.save(receipt.original_key, processed.original)
                if receipt.display_key and receipt.thumb_key:  # a picture, not a PDF
                    storage.save(receipt.display_key, processed.display)
                    storage.save(receipt.thumb_key, processed.thumb)
                expense.receipts.append(receipt)
                session.flush()  # assigns receipt.id
                result = receipt_schema.dump(receipt)
        except Exception:
            for key in saved_keys:  # the row was not saved, so do not keep the files
                storage.delete(key)
            raise
        return result, 201


class ReceiptAPI(MethodView):
    """One receipt: /api/jobs/<job_id>/expenses/<expense_id>/receipts/<receipt_id>"""

    def delete(self, job_id: UUID, expense_id: UUID, receipt_id: UUID):
        """
        ---
        summary: Delete a receipt for good
        responses:
          204:
            description: Deleted
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            expense = jobs.find_expense(job, expense_id)
            receipt = receipts.find_receipt(expense, receipt_id)
            keys = receipts.storage_keys(receipt)
            expense.receipts.remove(receipt)  # delete-orphan: leaving the list deletes the row
        # Only after the commit above. If it had failed, the files would still be needed.
        for key in keys:
            get_storage().delete(key)
        return "", 204


class ReceiptFileAPI(MethodView):
    """The file itself: /api/jobs/<job_id>/expenses/<expense_id>/receipts/<receipt_id>/<size>"""

    def get(self, job_id: UUID, expense_id: UUID, receipt_id: UUID, size: str):
        """
        ---
        summary: Fetch a receipt's file
        responses:
          200:
            description: The image or PDF
            content:
              image/*: {}
              application/pdf: {}
          404:
            description: Also for the thumb or display size of a PDF, which has neither
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            receipt = receipts.find_receipt(jobs.find_expense(job, expense_id), receipt_id)
            if size == "original":
                key, content_type = receipt.original_key, receipt.content_type
            elif size == "display":
                key, content_type = receipt.display_key, "image/jpeg"
            else:
                key, content_type = receipt.thumb_key, "image/jpeg"
        if key is None:
            raise NotFound("A PDF has no smaller copies. Fetch the original")

        response = Response(get_storage().read(key), content_type=content_type)
        # See PhotoFileAPI in photos.py for what these two do.
        response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response


RECEIPTS = "/<uuid:job_id>/expenses/<uuid:expense_id>/receipts"
blueprint.add_url_rule(RECEIPTS, view_func=ReceiptListAPI.as_view("receipt_list"))
blueprint.add_url_rule(f"{RECEIPTS}/<uuid:receipt_id>", view_func=ReceiptAPI.as_view("receipt"))
blueprint.add_url_rule(
    f"{RECEIPTS}/<uuid:receipt_id>/<any(thumb, display, original):size>",
    view_func=ReceiptFileAPI.as_view("receipt_file"),
)
