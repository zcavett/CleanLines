"""Estimate endpoints, mounted at /api/estimates."""
from flask import Blueprint, request
from flask.views import MethodView

from cleanlines.database.repositories import (
    CatalogRepository, CustomerRepository, EstimateRepository, InvoiceRepository, JobRepository,
)
from cleanlines.schemas import EstimateFilterSchema, EstimateSchema, InvoiceRequestSchema, InvoiceSchema
from cleanlines.services import billing

from .dependencies import get_database

blueprint = Blueprint("estimates", __name__)

estimate_schema = EstimateSchema()
estimate_list_schema = EstimateSchema(many=True)
estimate_filter_schema = EstimateFilterSchema()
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
            estimates = EstimateRepository(session).list(customer_id=filters.customer_id)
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
                JobRepository(session).get(estimate.job_id)

            # Lines that name a catalog item get its name and prices copied in.
            billing.apply_catalog_prices(estimate.line_items, CatalogRepository(session))

            EstimateRepository(session).add(estimate)
            return estimate_schema.dump(estimate), 201


class EstimateAPI(MethodView):
    """One estimate: /api/estimates/<estimate_id>"""

    def get(self, estimate_id: int):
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

    def put(self, estimate_id: int):
        """
        ---
        summary: Replace an estimate
        description: The line items sent replace all existing ones.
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
            CustomerRepository(session).get(new_estimate.customer_id)
            if new_estimate.job_id is not None:
                JobRepository(session).get(new_estimate.job_id)
            billing.apply_catalog_prices(new_estimate.line_items, CatalogRepository(session))

            estimate = EstimateRepository(session).replace(estimate_id, new_estimate)
            return estimate_schema.dump(estimate)

    def delete(self, estimate_id: int):
        """
        ---
        summary: Delete an estimate
        responses:
          204:
            description: Deleted
        """
        with get_database().session() as session:
            repository = EstimateRepository(session)
            repository.delete(repository.get(estimate_id))
        return "", 204


class EstimateInvoiceAPI(MethodView):
    """Turn an estimate into an invoice: /api/estimates/<estimate_id>/invoice"""

    def post(self, estimate_id: int):
        """
        ---
        summary: Create an invoice from an estimate
        description: Copies the estimate's lines. The invoice is due net_days after it is issued.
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
            invoice = billing.create_invoice_from_estimate(estimate, invoice_request.issued, invoice_request.net_days)
            InvoiceRepository(session).add(invoice)
            return invoice_schema.dump(invoice), 201


blueprint.add_url_rule("", view_func=EstimateListAPI.as_view("estimate_list"))
blueprint.add_url_rule("/<int:estimate_id>", view_func=EstimateAPI.as_view("estimate"))
blueprint.add_url_rule("/<int:estimate_id>/invoice", view_func=EstimateInvoiceAPI.as_view("estimate_invoice"))
