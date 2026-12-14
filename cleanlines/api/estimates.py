"""Estimate endpoints, mounted at /api/estimates."""
from uuid import UUID

from flask import Blueprint, request
from flask.views import MethodView

from cleanlines.database.repositories import (
    CatalogRepository, CustomerRepository, EstimateRepository, InvoiceRepository, JobRepository,
)
from cleanlines.errors import Conflict
from cleanlines.schemas import (
    ApprovalSchema, EstimateFilterSchema, EstimateSchema, InvoiceRequestSchema, InvoiceSchema,
)
from cleanlines.services import billing, jobs, pricing

from .dependencies import get_database, record_job_event

blueprint = Blueprint("estimates", __name__)

estimate_schema = EstimateSchema()
estimate_list_schema = EstimateSchema(many=True)
estimate_filter_schema = EstimateFilterSchema()
approval_schema = ApprovalSchema()
invoice_request_schema = InvoiceRequestSchema()
invoice_schema = InvoiceSchema()


class EstimateListAPI(MethodView):
    """The estimate collection: /api/estimates"""

    def get(self):
        """
        ---
        summary: List estimates
        parameters:
          - in: query
            schema: EstimateFilterSchema
        responses:
          200:
            content:
              application/json:
                schema:
                  type: array
                  items: EstimateSchema
        """
        # The query string (?customer_id=1) is marshalled like a body: "1" becomes the int 1,
        # and ?customer_id=abc is a 400 instead of being ignored.
        filters = estimate_filter_schema.load(request.args)
        with get_database().session() as session:
            estimates = EstimateRepository(session).list(customer_id=filters.customer_id, job_id=filters.job_id)
            return estimate_list_schema.dump(estimates)

    def post(self):
        """
        ---
        summary: Create an estimate
        requestBody:
          content:
            application/json:
              schema: EstimateSchema
        responses:
          201:
            content:
              application/json:
                schema: EstimateSchema
        """
        estimate = estimate_schema.load(request.get_json())  # an unsaved Estimate with its LineItems
        with get_database().session() as session:
            # Check the records this estimate points to exist. get() raises NotFound -> 404.
            CustomerRepository(session).get(estimate.customer_id)
            if estimate.job_id is not None:
                job = JobRepository(session).get(estimate.job_id)
                billing.check_job_belongs_to_customer(job, estimate.customer_id)

            # Lines that name a catalog item get its name and prices copied in.
            billing.apply_catalog_prices(estimate.line_items, CatalogRepository(session))

            EstimateRepository(session).add(estimate)
            record_job_event(session, estimate.job_id, f"Estimate #{estimate.number} created")
            return estimate_schema.dump(estimate), 201


class EstimateAPI(MethodView):
    """One estimate: /api/estimates/<estimate_id>"""

    def get(self, estimate_id: UUID):
        """
        ---
        summary: Get an estimate
        responses:
          200:
            content:
              application/json:
                schema: EstimateSchema
        """
        with get_database().session() as session:
            estimate = EstimateRepository(session).get(estimate_id)
            return estimate_schema.dump(estimate)

    def put(self, estimate_id: UUID):
        """
        ---
        summary: Replace an estimate
        description: The line items sent replace all existing ones. Not possible once approved.
        requestBody:
          content:
            application/json:
              schema: EstimateSchema
        responses:
          200:
            content:
              application/json:
                schema: EstimateSchema
        """
        new_estimate = estimate_schema.load(request.get_json())
        with get_database().session() as session:
            billing.check_estimate_can_change(EstimateRepository(session).get(estimate_id))
            CustomerRepository(session).get(new_estimate.customer_id)
            if new_estimate.job_id is not None:
                job = JobRepository(session).get(new_estimate.job_id)
                billing.check_job_belongs_to_customer(job, new_estimate.customer_id)
            billing.apply_catalog_prices(new_estimate.line_items, CatalogRepository(session))

            estimate = EstimateRepository(session).replace(estimate_id, new_estimate)
            return estimate_schema.dump(estimate)

    def delete(self, estimate_id: UUID):
        """
        ---
        summary: Delete an estimate
        responses:
          204:
            description: Deleted
        """
        with get_database().session() as session:
            repository = EstimateRepository(session)
            estimate = repository.get(estimate_id)
            billing.check_estimate_can_change(estimate)
            repository.delete(estimate)
        return "", 204


class EstimateSendAPI(MethodView):
    """/api/estimates/<estimate_id>/send"""

    def post(self, estimate_id: UUID):
        """
        ---
        summary: Mark an estimate as sent to the customer
        description: Does not email it. Print it or save it as a PDF from the web page.
        responses:
          200:
            content:
              application/json:
                schema: EstimateSchema
        """
        with get_database().session() as session:
            estimate = EstimateRepository(session).get(estimate_id)
            billing.send_estimate(estimate)
            record_job_event(session, estimate.job_id, f"Estimate #{estimate.number} sent")
            return estimate_schema.dump(estimate)


class EstimateApprovalAPI(MethodView):
    """/api/estimates/<estimate_id>/approve"""

    def post(self, estimate_id: UUID):
        """
        ---
        summary: Record that the customer approved an estimate
        description: 'The estimate can no longer be edited, and its job moves to "approved".'
        requestBody:
          content:
            application/json:
              schema: ApprovalSchema
        responses:
          200:
            content:
              application/json:
                schema: EstimateSchema
        """
        approval = approval_schema.load(request.get_json())
        with get_database().session() as session:
            estimate = EstimateRepository(session).get(estimate_id)
            billing.approve_estimate(estimate, approval.approved_by, approval.approved_on)
            if estimate.job_id is not None:
                jobs.advance_on_approval(JobRepository(session).get(estimate.job_id))
            record_job_event(
                session, estimate.job_id,
                f"Estimate #{estimate.number} approved by {approval.approved_by} (${pricing.total(estimate):,.2f})",
            )
            return estimate_schema.dump(estimate)


class EstimateDeclineAPI(MethodView):
    """/api/estimates/<estimate_id>/decline"""

    def post(self, estimate_id: UUID):
        """
        ---
        summary: Record that the customer said no
        responses:
          200:
            content:
              application/json:
                schema: EstimateSchema
        """
        with get_database().session() as session:
            estimate = EstimateRepository(session).get(estimate_id)
            billing.decline_estimate(estimate)
            record_job_event(session, estimate.job_id, f"Estimate #{estimate.number} declined")
            return estimate_schema.dump(estimate)


class EstimateReopenAPI(MethodView):
    """/api/estimates/<estimate_id>/reopen"""

    def post(self, estimate_id: UUID):
        """
        ---
        summary: Turn an estimate back into a draft
        description: Undoes an approval or decline. Not possible once any of it is invoiced.
        responses:
          200:
            content:
              application/json:
                schema: EstimateSchema
        """
        with get_database().session() as session:
            estimate = EstimateRepository(session).get(estimate_id)
            billing.reopen_estimate(estimate, InvoiceRepository(session).list(estimate_id=estimate_id))
            record_job_event(session, estimate.job_id, f"Estimate #{estimate.number} reopened")
            return estimate_schema.dump(estimate)


class EstimateInvoiceAPI(MethodView):
    """Turn an estimate into an invoice: /api/estimates/<estimate_id>/invoice"""

    def post(self, estimate_id: UUID):
        """
        ---
        summary: Create an invoice from an estimate
        description: >
          The estimate must be approved. Send percent to bill part of it (a deposit or progress
          payment); leave it out to bill whatever is left. change_order_ids adds approved change
          orders from the same job, in full.
        requestBody:
          required: false
          content:
            application/json:
              schema: InvoiceRequestSchema
        responses:
          201:
            content:
              application/json:
                schema: InvoiceSchema
        """
        # The body is optional. With no body, load {} so the schema fills in every default.
        # With a body, get_json() parses it, and malformed JSON is a 400 rather than ignored.
        body = request.get_json() if request.content_length else {}
        invoice_request = invoice_request_schema.load(body)
        with get_database().session() as session:
            estimate = EstimateRepository(session).get(estimate_id)
            change_orders = []
            if invoice_request.change_order_ids:
                if estimate.job_id is None:
                    raise Conflict("This estimate has no job, so it has no change orders")
                job = JobRepository(session).get(estimate.job_id)
                change_orders = [jobs.find_change_order(job, id_) for id_ in invoice_request.change_order_ids]

            invoices = InvoiceRepository(session)
            invoice = billing.create_invoice_from_estimate(
                estimate, invoice_request.issued, invoice_request.net_days, invoice_request.percent,
                previous_invoices=invoices.list(estimate_id=estimate_id), change_orders=change_orders,
            )
            invoices.add(invoice)
            record_job_event(session, invoice.job_id, f"Invoice #{invoice.number} created (${pricing.total(invoice):,.2f})")
            return invoice_schema.dump(invoice), 201


blueprint.add_url_rule("", view_func=EstimateListAPI.as_view("estimate_list"))
blueprint.add_url_rule("/<uuid:estimate_id>", view_func=EstimateAPI.as_view("estimate"))
blueprint.add_url_rule("/<uuid:estimate_id>/send", view_func=EstimateSendAPI.as_view("estimate_send"))
blueprint.add_url_rule("/<uuid:estimate_id>/approve", view_func=EstimateApprovalAPI.as_view("estimate_approval"))
blueprint.add_url_rule("/<uuid:estimate_id>/decline", view_func=EstimateDeclineAPI.as_view("estimate_decline"))
blueprint.add_url_rule("/<uuid:estimate_id>/reopen", view_func=EstimateReopenAPI.as_view("estimate_reopen"))
blueprint.add_url_rule("/<uuid:estimate_id>/invoice", view_func=EstimateInvoiceAPI.as_view("estimate_invoice"))
