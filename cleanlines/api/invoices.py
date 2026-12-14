"""Invoice endpoints, mounted at /api/invoices.

Invoices are created from an approved estimate (POST /api/estimates/<id>/invoice) or from
change orders (POST /api/jobs/<id>/invoice), so there is no POST on the collection here.
"""
from datetime import date
from uuid import UUID

from flask import Blueprint, request
from flask.views import MethodView

from cleanlines.database.repositories import InvoiceRepository
from cleanlines.schemas import InvoiceFilterSchema, InvoiceSchema, PaymentSchema
from cleanlines.services import billing, pricing

from .dependencies import get_database, record_job_event

blueprint = Blueprint("invoices", __name__)

invoice_schema = InvoiceSchema()
invoice_list_schema = InvoiceSchema(many=True)
invoice_filter_schema = InvoiceFilterSchema()
payment_schema = PaymentSchema()


class InvoiceListAPI(MethodView):
    """The invoice collection: /api/invoices"""

    def get(self):
        """
        ---
        summary: List invoices
        parameters:
          - in: query
            schema: InvoiceFilterSchema
        responses:
          200:
            content:
              application/json:
                schema:
                  type: array
                  items: InvoiceSchema
        """
        filters = invoice_filter_schema.load(request.args)
        with get_database().session() as session:
            invoices = InvoiceRepository(session).list(customer_id=filters.customer_id, job_id=filters.job_id)
            # "paid" and "overdue" are calculated, not columns, so the database cannot filter by
            # them. Filtering here is fine for the few hundred invoices a small shop has.
            if filters.status is not None:
                invoices = [i for i in invoices if billing.invoice_state(i, date.today()) == filters.status]
            return invoice_list_schema.dump(invoices)


class InvoiceAPI(MethodView):
    """One invoice: /api/invoices/<invoice_id>"""

    def get(self, invoice_id: UUID):
        """
        ---
        summary: Get an invoice
        responses:
          200:
            content:
              application/json:
                schema: InvoiceSchema
        """
        with get_database().session() as session:
            invoice = InvoiceRepository(session).get(invoice_id)
            return invoice_schema.dump(invoice)

    def delete(self, invoice_id: UUID):
        """
        ---
        summary: Delete a draft invoice
        description: Invoices that have been sent are voided instead, which keeps the record.
        responses:
          204:
            description: Deleted
        """
        with get_database().session() as session:
            repository = InvoiceRepository(session)
            invoice = repository.get(invoice_id)
            billing.check_invoice_can_be_deleted(invoice)
            record_job_event(session, invoice.job_id, f"Draft invoice #{invoice.number} deleted")
            repository.delete(invoice)
        return "", 204


class InvoiceSendAPI(MethodView):
    """/api/invoices/<invoice_id>/send"""

    def post(self, invoice_id: UUID):
        """
        ---
        summary: Mark an invoice as sent to the customer
        description: Does not email it. Print it or save it as a PDF from the web page.
        responses:
          200:
            content:
              application/json:
                schema: InvoiceSchema
        """
        with get_database().session() as session:
            invoice = InvoiceRepository(session).get(invoice_id)
            billing.send_invoice(invoice)
            record_job_event(session, invoice.job_id, f"Invoice #{invoice.number} sent")
            return invoice_schema.dump(invoice)


class InvoiceVoidAPI(MethodView):
    """/api/invoices/<invoice_id>/void"""

    def post(self, invoice_id: UUID):
        """
        ---
        summary: Cancel an invoice but keep the record
        description: What it billed can then be invoiced again. Not possible once it has payments.
        responses:
          200:
            content:
              application/json:
                schema: InvoiceSchema
        """
        with get_database().session() as session:
            invoice = InvoiceRepository(session).get(invoice_id)
            billing.void_invoice(invoice)
            record_job_event(session, invoice.job_id, f"Invoice #{invoice.number} voided")
            return invoice_schema.dump(invoice)


class PaymentListAPI(MethodView):
    """An invoice's payments: /api/invoices/<invoice_id>/payments"""

    def post(self, invoice_id: UUID):
        """
        ---
        summary: Record a payment
        description: Every field is optional. Leave out amount to pay the whole balance.
        requestBody:
          required: false
          content:
            application/json:
              schema: PaymentSchema
        responses:
          201:
            description: The invoice, with its new balance
            content:
              application/json:
                schema: InvoiceSchema
        """
        body = request.get_json() if request.content_length else {}  # optional body, see estimates.py
        payment = payment_schema.load(body)  # an unsaved Payment
        with get_database().session() as session:
            invoice = InvoiceRepository(session).get(invoice_id)
            billing.record_payment(invoice, payment)
            session.flush()  # assigns payment.id
            record_job_event(
                session, invoice.job_id,
                f"Payment of ${pricing.to_money(payment.amount):,.2f} received on invoice #{invoice.number}",
            )
            return invoice_schema.dump(invoice), 201


class PaymentAPI(MethodView):
    """One payment: /api/invoices/<invoice_id>/payments/<payment_id>"""

    def delete(self, invoice_id: UUID, payment_id: UUID):
        """
        ---
        summary: Remove a payment, e.g. a bounced check or a typing mistake
        responses:
          200:
            description: The invoice, with its new balance
            content:
              application/json:
                schema: InvoiceSchema
        """
        with get_database().session() as session:
            invoice = InvoiceRepository(session).get(invoice_id)
            payment = billing.find_payment(invoice, payment_id)
            invoice.payments.remove(payment)  # delete-orphan: leaving the list deletes the row
            record_job_event(
                session, invoice.job_id, f"Payment of ${payment.amount:,.2f} removed from invoice #{invoice.number}"
            )
            return invoice_schema.dump(invoice)


blueprint.add_url_rule("", view_func=InvoiceListAPI.as_view("invoice_list"))
blueprint.add_url_rule("/<uuid:invoice_id>", view_func=InvoiceAPI.as_view("invoice"))
blueprint.add_url_rule("/<uuid:invoice_id>/send", view_func=InvoiceSendAPI.as_view("invoice_send"))
blueprint.add_url_rule("/<uuid:invoice_id>/void", view_func=InvoiceVoidAPI.as_view("invoice_void"))
blueprint.add_url_rule("/<uuid:invoice_id>/payments", view_func=PaymentListAPI.as_view("payment_list"))
blueprint.add_url_rule("/<uuid:invoice_id>/payments/<uuid:payment_id>", view_func=PaymentAPI.as_view("payment"))
