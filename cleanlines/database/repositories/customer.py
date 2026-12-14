from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from cleanlines.errors import NotFound

from ..models import Customer


class CustomerRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, customer: Customer) -> Customer:
        self.session.add(customer)
        # flush() sends the INSERT now (still inside the transaction) so customer.id is filled in.
        # Nothing is permanent until the session commits.
        self.session.flush()
        return customer

    def get(self, customer_id: UUID) -> Customer:
        customer = self.session.get(Customer, customer_id)  # looks up by primary key
        if customer is None:
            raise NotFound(f"Customer {customer_id} not found")
        return customer

    def replace(self, customer_id: UUID, customer: Customer) -> Customer:
        """Overwrite the stored customer with an unsaved one, e.g. from a PUT request.

        session.merge() copies every value from the unsaved object onto the stored row with
        the same id, and returns the stored object.
        """
        self.get(customer_id)  # raises NotFound if there is nothing to replace
        customer.id = customer_id
        replaced = self.session.merge(customer)
        self.session.flush()  # write now so any new child rows get ids
        return replaced

    def list(self, search: str | None = None) -> list[Customer]:
        # select(Customer) builds the query; session.scalars() runs it and returns Customer objects.
        query = select(Customer).order_by(Customer.name, Customer.id)
        if search:
            # icontains is a case-insensitive "contains". autoescape makes % and _ in the search
            # text match literally instead of acting as SQL wildcards.
            query = query.where(or_(
                Customer.name.icontains(search, autoescape=True),
                Customer.email.icontains(search, autoescape=True),
                Customer.street.icontains(search, autoescape=True),
            ))
        return list(self.session.scalars(query))

    def delete(self, customer: Customer) -> None:
        self.session.delete(customer)
