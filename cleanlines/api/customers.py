"""Customer endpoints, mounted at /api/customers (see app.py)."""
from uuid import UUID

from flask import Blueprint, request
from flask.views import MethodView

from cleanlines.database.repositories import CustomerRepository
from cleanlines.schemas import CustomerFilterSchema, CustomerSchema

from .dependencies import get_database

blueprint = Blueprint("customers", __name__)

# Schemas hold no per-request state, so one instance can be shared.
# many=True makes the schema load and dump lists.
customer_schema = CustomerSchema()
customer_list_schema = CustomerSchema(many=True)
customer_filter_schema = CustomerFilterSchema()


class CustomerListAPI(MethodView):
    """The customer collection: /api/customers"""

    def get(self):
        """
        ---
        summary: List customers
        parameters:
          - in: query
            schema: CustomerFilterSchema
        responses:
          200:
            content:
              application/json:
                schema:
                  type: array
                  items: CustomerSchema
        """
        filters = customer_filter_schema.load(request.args)
        with get_database().session() as session:
            customers = CustomerRepository(session).list(search=filters.search)
            return customer_list_schema.dump(customers)

    def post(self):
        """
        ---
        summary: Create a customer
        requestBody:
          content:
            application/json:
              schema: CustomerSchema
        responses:
          201:
            content:
              application/json:
                schema: CustomerSchema
        """
        # 1. Marshal the JSON body into an unsaved Customer. Raises ValidationError (-> 400)
        #    if anything is wrong, so nothing below runs on bad input.
        customer = customer_schema.load(request.get_json())

        # 2. Save it. Leaving the "with" block commits the transaction.
        with get_database().session() as session:
            CustomerRepository(session).add(customer)

            # 3. Send back the saved customer, now with its id. 201 means "created".
            return customer_schema.dump(customer), 201


class CustomerAPI(MethodView):
    """One customer: /api/customers/<customer_id>"""

    def get(self, customer_id: UUID):
        """
        ---
        summary: Get a customer
        responses:
          200:
            content:
              application/json:
                schema: CustomerSchema
        """
        with get_database().session() as session:
            customer = CustomerRepository(session).get(customer_id)  # NotFound -> 404
            return customer_schema.dump(customer)

    def put(self, customer_id: UUID):
        """
        ---
        summary: Replace a customer
        description: Fields left out are reset to their defaults.
        requestBody:
          content:
            application/json:
              schema: CustomerSchema
        responses:
          200:
            content:
              application/json:
                schema: CustomerSchema
        """
        new_customer = customer_schema.load(request.get_json())
        with get_database().session() as session:
            customer = CustomerRepository(session).replace(customer_id, new_customer)
            return customer_schema.dump(customer)

    def delete(self, customer_id: UUID):
        """
        ---
        summary: Delete a customer
        description: Only possible while they have no jobs, estimates or invoices.
        responses:
          204:
            description: Deleted
        """
        with get_database().session() as session:
            repository = CustomerRepository(session)
            repository.delete(repository.get(customer_id))
        return "", 204  # 204 means success with no response body


# Attach each view class to a URL on this blueprint. The paths are relative to the
# url_prefix given in app.py, so "" is /api/customers itself.
blueprint.add_url_rule("", view_func=CustomerListAPI.as_view("customer_list"))
blueprint.add_url_rule("/<uuid:customer_id>", view_func=CustomerAPI.as_view("customer"))
