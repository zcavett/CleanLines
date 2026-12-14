"""The database layer: transactions and repository queries, on an in-memory SQLite database."""
import tempfile
import unittest
from datetime import date
from decimal import Decimal as D
from unittest import mock
from uuid import uuid4

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config as AlembicConfig
from alembic.migration import MigrationContext
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError

from cleanlines.database import Database
from cleanlines.database.models import (
    Base, Customer, Estimate, Expense, Invoice, InvoiceStatus, Job, LineItem, Payment, PaymentMethod,
)
from cleanlines.database.repositories import CustomerRepository, InvoiceRepository, JobRepository
from cleanlines.errors import NotFound


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        self.database = Database("sqlite://")
        self.database.create_tables()

    def tearDown(self):
        self.database.dispose()

    def test_session_commits_on_success(self):
        with self.database.session() as session:
            CustomerRepository(session).add(Customer(name="Pat", phones=[]))
        with self.database.session() as session:
            self.assertEqual([c.name for c in CustomerRepository(session).list()], ["Pat"])

    def test_session_rolls_back_on_error(self):
        with self.assertRaises(RuntimeError):
            with self.database.session() as session:
                CustomerRepository(session).add(Customer(name="Pat", phones=[]))
                raise RuntimeError("something failed mid-request")
        with self.database.session() as session:
            self.assertEqual(CustomerRepository(session).list(), [])

    def test_get_missing_raises_not_found(self):
        with self.database.session() as session:
            with self.assertRaises(NotFound):
                CustomerRepository(session).get(uuid4())

    def test_year_queries(self):
        with self.database.session() as session:
            customer = CustomerRepository(session).add(Customer(name="Pat", phones=[]))
            for paid_on in (date(2025, 12, 31), date(2026, 6, 1)):
                InvoiceRepository(session).add(Invoice(
                    customer_id=customer.id, issued=paid_on, due=paid_on,
                    status=InvoiceStatus.SENT,
                    payments=[Payment(paid_on=paid_on, amount=D("1"), method=PaymentMethod.CASH)]))
            job = Job(name="Kitchen", customer_id=customer.id)
            job.expenses.append(Expense(spent_on=date(2026, 1, 1), description="Paint", amount=D("10")))
            job.expenses.append(Expense(spent_on=date(2027, 1, 1), description="Tape", amount=D("5")))
            JobRepository(session).add(job)

        with self.database.session() as session:
            paid = InvoiceRepository(session).list_paid_in_year(2026)
            expenses = JobRepository(session).list_expenses_in_year(2026)
            self.assertEqual([i.issued for i in paid], [date(2026, 6, 1)])
            self.assertEqual([e.description for e in expenses], ["Paint"])

    def test_database_enforces_foreign_keys(self):
        with self.database.session() as session:
            customer = CustomerRepository(session).add(Customer(name="Pat", phones=[]))
            JobRepository(session).add(Job(name="Kitchen", customer_id=customer.id))
        with self.assertRaises(IntegrityError):
            with self.database.session() as session:
                repository = CustomerRepository(session)
                repository.delete(repository.get(customer.id))

    def test_line_item_needs_exactly_one_owner(self):
        line = {"position": 0, "description": "x", "quantity": D("1"), "unit_cost": D("1")}
        with self.assertRaises(IntegrityError):
            with self.database.session() as session:
                session.add(LineItem(**line))  # no owner
        with self.assertRaises(IntegrityError):
            with self.database.session() as session:
                customer = CustomerRepository(session).add(Customer(name="Pat", phones=[]))
                estimate = Estimate(number=1, customer_id=customer.id, created=date(2026, 1, 1))
                invoice = Invoice(number=1, customer_id=customer.id, issued=date(2026, 1, 1), due=date(2026, 1, 1))
                session.add_all([estimate, invoice])
                session.flush()
                session.add(LineItem(**line, estimate_id=estimate.id, invoice_id=invoice.id))

    def test_search_is_literal(self):
        with self.database.session() as session:
            for name in ("Pat Smith", "100% Homes"):
                CustomerRepository(session).add(Customer(name=name, phones=[]))
            self.assertEqual([c.name for c in CustomerRepository(session).list(search="PAT")], ["Pat Smith"])
            self.assertEqual([c.name for c in CustomerRepository(session).list(search="%")], ["100% Homes"])


class MigrationsTest(unittest.TestCase):
    def test_migrations_match_the_models(self):
        """Fails if a model was changed without writing a migration for it."""
        with tempfile.TemporaryDirectory() as folder:
            url = f"sqlite:///{folder}/test.db"
            config = AlembicConfig("alembic.ini")
            with mock.patch("cleanlines.config.Config.DATABASE_URL", url):
                command.upgrade(config, "head")
            engine = create_engine(url)
            with engine.connect() as connection:
                differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
            engine.dispose()
        self.assertEqual(differences, [])


if __name__ == "__main__":
    unittest.main()
