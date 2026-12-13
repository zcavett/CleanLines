"""Table models (the "entities" in domain-driven design).

Aggregates are groups of objects that are always loaded and saved together through one
"root". Code outside an aggregate only holds a reference to the root, never to its parts:

    Customer        root, no parts
    CatalogItem     root, no parts
    Estimate        root -> LineItem
    Invoice         root -> LineItem, ChangeOrder -> LineItem
    Job             root -> Task, Expense

Each root has a repository in database/repositories/. Parts are reached through their root,
for example job.tasks, and are saved or deleted along with it (that is what cascade does).
Aggregates refer to each other by id only (estimate.customer_id), which keeps them independent.
"""
from .base import Base
from .billing import ChangeOrder, Estimate, Invoice, InvoiceStatus, LineItem
from .catalog import CatalogItem, ItemKind
from .customer import ContactMethod, Customer
from .job import Expense, Job, Task

__all__ = [
    "Base", "CatalogItem", "ChangeOrder", "ContactMethod", "Customer", "Estimate", "Expense",
    "Invoice", "InvoiceStatus", "ItemKind", "Job", "LineItem", "Task",
]
