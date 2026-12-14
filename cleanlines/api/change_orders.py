"""Change order endpoints, mounted at /api/jobs.

A change order is work agreed after the estimate. It belongs to the job from the moment it is
agreed, and goes onto an invoice later.
"""
from datetime import date
from uuid import UUID

from flask import Blueprint, request
from flask.views import MethodView

from cleanlines.database.repositories import CatalogRepository, InvoiceRepository, JobRepository
from cleanlines.schemas import ChangeOrderInvoiceRequestSchema, ChangeOrderSchema, InvoiceSchema
from cleanlines.services import billing, jobs, pricing

from .dependencies import get_database, record_job_event

blueprint = Blueprint("change_orders", __name__)

change_order_schema = ChangeOrderSchema()
change_order_list_schema = ChangeOrderSchema(many=True)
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
            job.change_orders.append(change_order)
            session.flush()  # assigns change_order.id and fills in defaults such as approved=False
            return change_order_schema.dump(change_order), 201


class ChangeOrderAPI(MethodView):
    """One change order: /api/jobs/<job_id>/change-orders/<change_order_id>"""

    def delete(self, job_id: UUID, change_order_id: UUID):
        """
        ---
        summary: Delete a change order that is not billed yet
        responses:
          204:
            description: Deleted
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            change_order = jobs.find_change_order(job, change_order_id)
            billing.remove_change_order(job, change_order)
            record_job_event(session, job_id, f"Change order deleted: {change_order.description}")
        return "", 204


class ChangeOrderApprovalAPI(MethodView):
    """/api/jobs/<job_id>/change-orders/<change_order_id>/approve"""

    def post(self, job_id: UUID, change_order_id: UUID):
        """
        ---
        summary: Approve a change order
        responses:
          200:
            content:
              application/json:
                schema: ChangeOrderSchema
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            change_order = jobs.find_change_order(job, change_order_id)
            billing.approve_change_order(change_order, date.today())
            record_job_event(
                session, job_id,
                f"Change order approved: {change_order.description} "
                f"(${pricing.subtotal(change_order):,.2f})",
            )
            return change_order_schema.dump(change_order)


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
            change_orders = [
                jobs.find_change_order(job, change_order_id) for change_order_id in invoice_request.change_order_ids
            ]
            invoice = billing.create_invoice_from_change_orders(
                job, change_orders, invoice_request.tax_rate_pct, invoice_request.issued, invoice_request.net_days
            )
            InvoiceRepository(session).add(invoice)
            record_job_event(session, job_id, f"Invoice #{invoice.number} created (${pricing.total(invoice):,.2f})")
            return invoice_schema.dump(invoice), 201


blueprint.add_url_rule("/<uuid:job_id>/change-orders", view_func=ChangeOrderListAPI.as_view("change_order_list"))
blueprint.add_url_rule(
    "/<uuid:job_id>/change-orders/<uuid:change_order_id>", view_func=ChangeOrderAPI.as_view("change_order")
)
blueprint.add_url_rule(
    "/<uuid:job_id>/change-orders/<uuid:change_order_id>/approve",
    view_func=ChangeOrderApprovalAPI.as_view("change_order_approval"),
)
blueprint.add_url_rule("/<uuid:job_id>/invoice", view_func=ChangeOrderInvoiceAPI.as_view("change_order_invoice"))
