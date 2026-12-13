"""The database layer: transactions and repository queries, on an in-memory SQLite database."""
import unittest
from datetime import date
from decimal import Decimal as D

from cleanlines.database import Database
from cleanlines.database.models import Customer, Expense, Invoice, InvoiceStatus, Job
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
                CustomerRepository(session).get(99)

    def test_year_queries(self):
        with self.database.session() as session:
            customer = CustomerRepository(session).add(Customer(name="Pat", phones=[]))
            for paid_on in (date(2025, 12, 31), date(2026, 6, 1)):
                InvoiceRepository(session).add(Invoice(
                    customer_id=customer.id, issued=paid_on, due=paid_on,
                    status=InvoiceStatus.PAID, paid_on=paid_on))
            job = Job(name="Kitchen", customer_id=customer.id)
            job.expenses.append(Expense(spent_on=date(2026, 1, 1), description="Paint", amount=D("10")))
            job.expenses.append(Expense(spent_on=date(2027, 1, 1), description="Tape", amount=D("5")))
            JobRepository(session).add(job)

        with self.database.session() as session:
            paid = InvoiceRepository(session).list_paid_in_year(2026)
            expenses = JobRepository(session).list_expenses_in_year(2026)
            self.assertEqual([i.paid_on for i in paid], [date(2026, 6, 1)])
            self.assertEqual([e.description for e in expenses], ["Paint"])


if __name__ == "__main__":
    unittest.main()
