"""Repositories: the only place that queries the database.

A repository wraps a Session and offers named methods for one aggregate (see models/__init__.py),
so the rest of the app asks for "paid invoices in 2026" instead of writing SQL or queries.
Swapping the database, or adding caching, then only touches this folder.

Repositories never commit. The caller decides when a unit of work ends (Database.session()),
so several repositories can share one transaction:

    with database.session() as session:
        customer = CustomerRepository(session).get(customer_id)
        EstimateRepository(session).add(Estimate(customer_id=customer.id, ...))
    # both changes are committed together here
"""
from .catalog import CatalogRepository
from .customer import CustomerRepository
from .estimate import EstimateRepository
from .invoice import InvoiceRepository
from .job import JobRepository
from .subcontractor import SubcontractorRepository
from .user import UserRepository

__all__ = [
    "CatalogRepository", "CustomerRepository", "EstimateRepository", "InvoiceRepository", "JobRepository",
    "SubcontractorRepository", "UserRepository",
]
