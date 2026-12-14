"""Change order endpoints, mounted at /api/jobs.

A change order is work agreed after the estimate. It belongs to the job from the moment it is
agreed, and goes onto an invoice later.
"""
from datetime import date
from uuid import UUID

from flask import Blueprint, Response, request
from flask.views import MethodView

from cleanlines.database.repositories import CatalogRepository, EstimateRepository, InvoiceRepository, JobRepository
from cleanlines.errors import NotFound
from cleanlines.schemas import (
    ChangeOrderApprovalSchema, ChangeOrderInvoiceRequestSchema, ChangeOrderSchema, ContractChangeSchema, InvoiceSchema,
)
from cleanlines.services import billing, change_orders, jobs, pricing

from .dependencies import get_database, get_storage, record_job_event

blueprint = Blueprint("change_orders", __name__)

change_order_schema = ChangeOrderSchema()
change_order_list_schema = ChangeOrderSchema(many=True)
approval_schema = ChangeOrderApprovalSchema()
contract_change_schema = ContractChangeSchema()
invoice_request_schema = ChangeOrderInvoiceRequestSchema()
invoice_schema = InvoiceSchema()


class ChangeOrderListAPI(MethodView):
    """A job's change orders: /api/jobs/<job_id>/change-orders"""

    def get(self, job_id: UUID):
        """
        ---
        summary: List a job's change orders
        responses:
          200:
            content:
              application/json:
                schema:
                  type: array
                  items: ChangeOrderSchema
        """
        with get_database().session() as session:
            return change_order_list_schema.dump(JobRepository(session).get(job_id).change_orders)

    def post(self, job_id: UUID):
        """
        ---
        summary: Add a change order
        requestBody:
          content:
            application/json:
              schema: ChangeOrderSchema
        responses:
          201:
            content:
              application/json:
                schema: ChangeOrderSchema
        """
        change_order = change_order_schema.load(request.get_json())  # an unsaved ChangeOrder
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            billing.apply_catalog_prices(change_order.line_items, CatalogRepository(session))
            # Added through the job (the aggregate root), not saved on its own.
            change_orders.add(job, change_order)
            session.flush()  # assigns change_order.id
            record_job_event(session, job_id, f"Change order #{change_order.number} written: {change_order.description}")
            return change_order_schema.dump(change_order), 201


class ChangeOrderAPI(MethodView):
    """One change order: /api/jobs/<job_id>/change-orders/<change_order_id>"""

    def get(self, job_id: UUID, change_order_id: UUID):
        """
        ---
        summary: Get a change order
        responses:
          200:
            content:
              application/json:
                schema: ChangeOrderSchema
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            return change_order_schema.dump(jobs.find_change_order(job, change_order_id))

    def put(self, job_id: UUID, change_order_id: UUID):
        """
        ---
        summary: Replace a change order
        description: The line items sent replace all existing ones. Not possible once approved. It becomes a draft again.
        requestBody:
          content:
            application/json:
              schema: ChangeOrderSchema
        responses:
          200:
            content:
              application/json:
                schema: ChangeOrderSchema
        """
        new = change_order_schema.load(request.get_json())
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            change_order = jobs.find_change_order(job, change_order_id)
            billing.apply_catalog_prices(new.line_items, CatalogRepository(session))
            change_orders.update(change_order, new)
            session.flush()  # assigns ids to the new lines
            return change_order_schema.dump(change_order)

    def delete(self, job_id: UUID, change_order_id: UUID):
        """
        ---
        summary: Delete a draft change order
        responses:
          204:
            description: Deleted
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            change_order = jobs.find_change_order(job, change_order_id)
            change_orders.remove(job, change_order)
            record_job_event(session, job_id, f"Change order #{change_order.number} deleted: {change_order.description}")
        return "", 204


class ContractChangeAPI(MethodView):
    """/api/jobs/<job_id>/change-orders/<change_order_id>/contract"""

    def get(self, job_id: UUID, change_order_id: UUID):
        """
        ---
        summary: What a change order does to the contract and the finish date
        responses:
          200:
            content:
              application/json:
                schema: ContractChangeSchema
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            change_order = jobs.find_change_order(job, change_order_id)
            estimates = EstimateRepository(session).list(job_id=job_id)
            return contract_change_schema.dump(change_orders.contract_change(job, change_order, estimates))


class ChangeOrderSendAPI(MethodView):
    """/api/jobs/<job_id>/change-orders/<change_order_id>/send"""

    def post(self, job_id: UUID, change_order_id: UUID):
        """
        ---
        summary: Mark a change order as sent to the customer
        description: Does not send it. Print it, or save it as a PDF, from the web page.
        responses:
          200:
            content:
              application/json:
                schema: ChangeOrderSchema
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            change_order = jobs.find_change_order(job, change_order_id)
            change_orders.send(change_order, date.today())
            record_job_event(session, job_id, f"Change order #{change_order.number} sent")
            return change_order_schema.dump(change_order)


class ChangeOrderApprovalAPI(MethodView):
    """/api/jobs/<job_id>/change-orders/<change_order_id>/approve"""

    def post(self, job_id: UUID, change_order_id: UUID):
        """
        ---
        summary: Approve a change order
        description: Moves the job's finish date by days_added. The signature is optional.
        requestBody:
          content:
            application/json:
              schema: ChangeOrderApprovalSchema
        responses:
          200:
            content:
              application/json:
                schema: ChangeOrderSchema
        """
        approval = approval_schema.load(request.get_json())
        signature = change_orders.read_signature(approval.signature) if approval.signature else None
        storage = get_storage()
        key = None
        try:
            with get_database().session() as session:
                job = JobRepository(session).get(job_id)
                change_order = jobs.find_change_order(job, change_order_id)
                change_orders.approve(job, change_order, approval.approved_by, approval.approved_on)
                if signature:  # the file first and the row second, as in photos.py
                    key = change_orders.new_signature_key(job)
                    storage.save(key, signature)
                    change_order.signature_key = key
                record_job_event(
                    session, job_id,
                    f"Change order #{change_order.number} {'signed' if signature else 'approved'} by "
                    f"{change_order.approved_by}: {change_order.description} (${pricing.subtotal(change_order):,.2f})",
                )
                result = change_order_schema.dump(change_order)
        except Exception:
            if key is not None:
                storage.delete(key)
            raise
        return result


class ChangeOrderDeclineAPI(MethodView):
    """/api/jobs/<job_id>/change-orders/<change_order_id>/decline"""

    def post(self, job_id: UUID, change_order_id: UUID):
        """
        ---
        summary: Record that the customer said no
        description: It stays on record, and can be edited and sent again.
        responses:
          200:
            content:
              application/json:
                schema: ChangeOrderSchema
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            change_order = jobs.find_change_order(job, change_order_id)
            change_orders.decline(change_order)
            record_job_event(session, job_id, f"Change order #{change_order.number} declined")
            return change_order_schema.dump(change_order)


class ChangeOrderReopenAPI(MethodView):
    """/api/jobs/<job_id>/change-orders/<change_order_id>/reopen"""

    def post(self, job_id: UUID, change_order_id: UUID):
        """
        ---
        summary: Undo an approval or a decline
        description: Deletes the signature and moves the finish date back. Not possible once it is invoiced.
        responses:
          200:
            content:
              application/json:
                schema: ChangeOrderSchema
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            change_order = jobs.find_change_order(job, change_order_id)
            old_signature = change_order.signature_key
            change_orders.reopen(job, change_order)
            record_job_event(session, job_id, f"Change order #{change_order.number} reopened")
            result = change_order_schema.dump(change_order)
        if old_signature is not None:  # after the commit
            get_storage().delete(old_signature)
        return result


class ChangeOrderSignatureAPI(MethodView):
    """/api/jobs/<job_id>/change-orders/<change_order_id>/signature"""

    def get(self, job_id: UUID, change_order_id: UUID):
        """
        ---
        summary: Fetch the customer's signature
        responses:
          200:
            description: The picture
            content:
              image/png: {}
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            key = jobs.find_change_order(job, change_order_id).signature_key
        if key is None:
            raise NotFound("Nobody signed this change order")
        response = Response(get_storage().read(key), content_type="image/png")
        # Not kept by the browser: after reopening, the same address may hold another signature.
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response


class ChangeOrderInvoiceAPI(MethodView):
    """Bill change orders on their own invoice: /api/jobs/<job_id>/invoice"""

    def post(self, job_id: UUID):
        """
        ---
        summary: Create an invoice from change orders
        description: To bill them together with part of an estimate, use /api/estimates/<id>/invoice instead.
        requestBody:
          content:
            application/json:
              schema: ChangeOrderInvoiceRequestSchema
        responses:
          201:
            content:
              application/json:
                schema: InvoiceSchema
        """
        invoice_request = invoice_request_schema.load(request.get_json())
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            chosen = [
                jobs.find_change_order(job, change_order_id) for change_order_id in invoice_request.change_order_ids
            ]
            invoice = billing.create_invoice_from_change_orders(
                job, chosen, invoice_request.tax_rate_pct, invoice_request.issued, invoice_request.net_days
            )
            InvoiceRepository(session).add(invoice)
            record_job_event(session, job_id, f"Invoice #{invoice.number} created (${pricing.total(invoice):,.2f})")
            return invoice_schema.dump(invoice), 201


blueprint.add_url_rule("/<uuid:job_id>/change-orders", view_func=ChangeOrderListAPI.as_view("change_order_list"))
ONE = "/<uuid:job_id>/change-orders/<uuid:change_order_id>"
blueprint.add_url_rule(ONE, view_func=ChangeOrderAPI.as_view("change_order"))
blueprint.add_url_rule(f"{ONE}/contract", view_func=ContractChangeAPI.as_view("change_order_contract"))
blueprint.add_url_rule(f"{ONE}/send", view_func=ChangeOrderSendAPI.as_view("change_order_send"))
blueprint.add_url_rule(f"{ONE}/approve", view_func=ChangeOrderApprovalAPI.as_view("change_order_approval"))
blueprint.add_url_rule(f"{ONE}/decline", view_func=ChangeOrderDeclineAPI.as_view("change_order_decline"))
blueprint.add_url_rule(f"{ONE}/reopen", view_func=ChangeOrderReopenAPI.as_view("change_order_reopen"))
blueprint.add_url_rule(f"{ONE}/signature", view_func=ChangeOrderSignatureAPI.as_view("change_order_signature"))
blueprint.add_url_rule("/<uuid:job_id>/invoice", view_func=ChangeOrderInvoiceAPI.as_view("change_order_invoice"))
