"""Table models (the "entities" in domain-driven design).

Aggregates are groups of objects that are always loaded and saved together through one
"root". Code outside an aggregate only holds a reference to the root, never to its parts:

    User            root, no parts
    Customer        root, no parts
    CatalogItem     root, no parts
    Subcontractor   root, no parts
    Job             root -> Task, Expense -> Receipt, WorkPackage, Photo, Activity, ChangeOrder -> LineItem
    Estimate        root -> LineItem
    Invoice         root -> LineItem, Payment

Each root has a repository in database/repositories/. Parts are reached through their root,
for example job.tasks, and are saved or deleted along with it (that is what cascade does).
Aggregates refer to each other by id only (estimate.customer_id), which keeps them independent.

The one exception is invoice.change_orders: the job owns a change order, but an invoice needs
to read the ones it bills to work out its total.
"""
from .base import Base, utc_now
from .billing import (
    ChangeOrder, ChangeOrderStatus, ChangeReason, Estimate, EstimateStatus, Invoice, InvoiceStatus, LineItem, Payment, PaymentMethod,
)
from .catalog import CatalogItem, ItemKind
from .contact import ContactMethod
from .customer import Customer
from .job import Activity, ActivityKind, Expense, Job, JobStatus, Photo, PhotoPhase, Receipt, Task, WorkPackage, WorkStatus
from .subcontractor import Subcontractor
from .user import User

__all__ = [
    "Activity", "ActivityKind", "Base", "CatalogItem", "ChangeOrder", "ChangeOrderStatus", "ChangeReason", "ContactMethod", "Customer",
    "Estimate", "EstimateStatus", "Expense", "Invoice", "InvoiceStatus", "ItemKind", "Job", "JobStatus",
    "LineItem", "Payment", "PaymentMethod", "Photo", "PhotoPhase", "Receipt", "Subcontractor", "Task", "User",
    "WorkPackage", "WorkStatus", "utc_now",
]
