"""Invoice endpoints, mounted at /api/invoices.

Invoices are created from an estimate (POST /api/estimates/<id>/invoice), so there is no
POST on the collection here. Changes after that go through change orders.
"""
from flask import Blueprint, request
from flask.views import MethodView

from cleanlines.database.repositories import CatalogRepository, InvoiceRepository
from cleanlines.schemas import ChangeOrderSchema, InvoiceFilterSchema, InvoiceSchema, PaymentSchema
from cleanlines.services import billing

from .dependencies import get_database

blueprint = Blueprint("invoices", __name__)

invoice_schema = InvoiceSchema()
invoice_list_schema = InvoiceSchema(many=True)
invoice_filter_schema = InvoiceFilterSchema()
change_order_schema = ChangeOrderSchema()
change_order_list_schema = ChangeOrderSchema(many=True)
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
        filters = invoice_filter_schema.load(request.args)  # ?status=paid -> InvoiceStatus.PAID
        with get_database().session() as session:
            invoices = InvoiceRepository(session).list(status=filters.status)
            return invoice_list_schema.dump(invoices)


class InvoiceAPI(MethodView):
    """One invoice: /api/invoices/<invoice_id>"""

    def get(self, invoice_id: int):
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

    def delete(self, invoice_id: int):
        """
        ---
        summary: Delete an invoice
        responses:
          204:
            description: Deleted
        """
        with get_database().session() as session:
            repository = InvoiceRepository(session)
            repository.delete(repository.get(invoice_id))
        return "", 204


class ChangeOrderListAPI(MethodView):
    """An invoice's change orders: /api/invoices/<invoice_id>/change-orders"""

    def get(self, invoice_id: int):
        """
        ---
        summary: List an invoice's change orders
        responses:
          200:
            content:
              application/json:
                schema:
                  type: array
                  items: ChangeOrderSchema
        """
        with get_database().session() as session:
            invoice = InvoiceRepository(session).get(invoice_id)
            return change_order_list_schema.dump(invoice.change_orders)

    def post(self, invoice_id: int):
        """
        ---
        summary: Add a change order
        description: Only approved change orders count toward the invoice total.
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
            invoice = InvoiceRepository(session).get(invoice_id)
            billing.apply_catalog_prices(change_order.line_items, CatalogRepository(session))
            # Added through the invoice (the aggregate root), not saved on its own.
            invoice.change_orders.append(change_order)
            session.flush()  # assigns change_order.id
            return change_order_schema.dump(change_order), 201


class ChangeOrderApprovalAPI(MethodView):
    """/api/invoices/<invoice_id>/change-orders/<change_order_id>/approve"""

    def post(self, invoice_id: int, change_order_id: int):
        """
        ---
        summary: Approve a change order
        responses:
          200:
            description: The invoice, with totals that now include the change order
            content:
              application/json:
                schema: InvoiceSchema
        """
        with get_database().session() as session:
            invoice = InvoiceRepository(session).get(invoice_id)
            change_order = billing.find_change_order(invoice, change_order_id)
            billing.approve_change_order(change_order)
            return invoice_schema.dump(invoice)


class InvoicePaymentAPI(MethodView):
    """/api/invoices/<invoice_id>/payment"""

    def post(self, invoice_id: int):
        """
        ---
        summary: Mark an invoice paid
        requestBody:
          required: false
          content:
            application/json:
              schema: PaymentSchema
        responses:
          200:
            content:
              application/json:
                schema: InvoiceSchema
        """
        body = request.get_json() if request.content_length else {}  # optional body, see estimates.py
        payment = payment_schema.load(body)
        with get_database().session() as session:
            invoice = InvoiceRepository(session).get(invoice_id)
            billing.mark_paid(invoice, payment.paid_on)
            return invoice_schema.dump(invoice)


class InvoiceSendAPI(MethodView):
    """/api/invoices/<invoice_id>/send"""

    def post(self, invoice_id: int):
        """
        ---
        summary: Send an invoice to the customer
        description: Not built yet; returns 501.
        responses:
          501:
            description: Not implemented
        """
        with get_database().session() as session:
            invoice = InvoiceRepository(session).get(invoice_id)
            billing.send_invoice(invoice)  # raises NotImplementedError -> 501
            return invoice_schema.dump(invoice)


blueprint.add_url_rule("", view_func=InvoiceListAPI.as_view("invoice_list"))
blueprint.add_url_rule("/<int:invoice_id>", view_func=InvoiceAPI.as_view("invoice"))
blueprint.add_url_rule("/<int:invoice_id>/change-orders", view_func=ChangeOrderListAPI.as_view("change_order_list"))
blueprint.add_url_rule(
    "/<int:invoice_id>/change-orders/<int:change_order_id>/approve",
    view_func=ChangeOrderApprovalAPI.as_view("change_order_approval"),
)
blueprint.add_url_rule("/<int:invoice_id>/payment", view_func=InvoicePaymentAPI.as_view("invoice_payment"))
blueprint.add_url_rule("/<int:invoice_id>/send", view_func=InvoiceSendAPI.as_view("invoice_send"))
