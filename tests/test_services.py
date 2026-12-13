"""Business rules, tested on unsaved models: no database or HTTP needed."""
import unittest
from datetime import date
from decimal import Decimal as D

from cleanlines.database.models import CatalogItem, ChangeOrder, Estimate, Expense, ItemKind, LineItem
from cleanlines.services import billing, pricing, reports


def labor() -> CatalogItem:
    return CatalogItem(id=1, name="Labor", kind=ItemKind.SERVICE, unit="hour", cost=D("40"), markup_pct=D("50"))


class PricingTest(unittest.TestCase):
    def test_catalog_price_adds_markup(self):
        self.assertEqual(pricing.catalog_price(labor()), D("60.00"))

    def test_estimate_totals(self):
        estimate = Estimate(customer_id=1, created=date(2026, 3, 1), tax_rate_pct=D("8"),
                            line_items=[billing.line_from_catalog(labor(), D("10"))])
        totals = pricing.totals(estimate)
        self.assertEqual(totals["subtotal"], D("600.00"))
        self.assertEqual(totals["sales_tax"], D("48.00"))
        self.assertEqual(totals["total"], D("648.00"))
        self.assertEqual(totals["profit"], D("200.00"))

    def test_untaxed_lines_skip_sales_tax(self):
        line = LineItem(description="Permit", quantity=D("1"), unit_cost=D("100"), markup_pct=D("0"), taxable=False)
        estimate = Estimate(customer_id=1, created=date(2026, 3, 1), tax_rate_pct=D("8"), line_items=[line])
        self.assertEqual(pricing.sales_tax(estimate), D("0.00"))


class BillingTest(unittest.TestCase):
    def test_invoice_copies_lines_and_counts_only_approved_change_orders(self):
        estimate = Estimate(id=5, customer_id=1, created=date(2026, 3, 1), tax_rate_pct=D("8"),
                            line_items=[billing.line_from_catalog(labor(), D("10"))])
        invoice = billing.create_invoice_from_estimate(estimate, issued=date(2026, 3, 10))
        self.assertEqual(invoice.due, date(2026, 4, 9))
        self.assertEqual(invoice.estimate_id, 5)
        self.assertIsNot(invoice.line_items[0], estimate.line_items[0])

        trim = LineItem(description="Trim", quantity=D("1"), unit_cost=D("100"), markup_pct=D("0"), taxable=True)
        invoice.change_orders.append(ChangeOrder(description="Extra trim", created=date(2026, 3, 5),
                                                 approved=False, line_items=[trim]))
        self.assertEqual(pricing.subtotal(invoice), D("600.00"))
        billing.approve_change_order(invoice.change_orders[0])
        self.assertEqual(pricing.subtotal(invoice), D("700.00"))


class CatalogPricesTest(unittest.TestCase):
    def test_catalog_lines_get_name_and_prices_copied(self):
        class FakeCatalog:  # stands in for CatalogRepository; only get() is needed
            def get(self, item_id):
                return labor()

        catalog_line = LineItem(catalog_item_id=1, quantity=D("2"), taxable=True)
        typed_line = LineItem(description="Haul away", quantity=D("1"), unit_cost=D("30"), markup_pct=D("0"), taxable=True)
        billing.apply_catalog_prices([catalog_line, typed_line], FakeCatalog())
        self.assertEqual((catalog_line.description, catalog_line.unit_cost, catalog_line.markup_pct),
                         ("Labor", D("40"), D("50")))
        self.assertEqual(typed_line.description, "Haul away")


class ReportsTest(unittest.TestCase):
    def test_year_end_summary(self):
        estimate = Estimate(customer_id=1, created=date(2026, 3, 1), tax_rate_pct=D("8"),
                            line_items=[billing.line_from_catalog(labor(), D("10"))])
        invoice = billing.create_invoice_from_estimate(estimate, issued=date(2026, 3, 10))
        expense = Expense(spent_on=date(2026, 3, 2), description="Paint", amount=D("150"))
        summary = reports.year_end_summary(2026, [invoice], [expense])
        self.assertEqual((summary.revenue, summary.sales_tax_collected, summary.expenses, summary.net),
                         (D("600.00"), D("48.00"), D("150"), D("450.00")))


if __name__ == "__main__":
    unittest.main()
