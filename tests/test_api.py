"""The HTTP API end to end, through Flask's test client and an in-memory database."""
import unittest

from cleanlines.app import create_app
from cleanlines.config import TestConfig


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.client = self.app.test_client()

    def tearDown(self):
        self.app.extensions["database"].dispose()

    def request(self, method, url, json=None, status=200):
        response = self.client.open(f"/api{url}", method=method, json=json)
        self.assertEqual(response.status_code, status, response.get_json())
        return response.get_json()

    def test_estimate_to_year_end_report(self):
        customer = self.request("POST", "/customers", {"name": "Pat", "email": "pat@example.com",
                                                       "preferred_contact": "email"}, status=201)
        labor = self.request("POST", "/catalog", {"name": "Labor", "kind": "service", "unit": "hour",
                                                  "cost": "40", "markup_pct": "50"}, status=201)
        self.assertEqual(labor["price"], "60.00")
        job = self.request("POST", "/jobs", {"name": "Kitchen", "customer_id": customer["id"]}, status=201)

        estimate = self.request("POST", "/estimates", {
            "customer_id": customer["id"], "job_id": job["id"], "tax_rate_pct": "8",
            "line_items": [{"catalog_item_id": labor["id"], "quantity": "10"}],
        }, status=201)
        self.assertEqual(estimate["totals"]["total"], "648.00")

        invoice = self.request("POST", f"/estimates/{estimate['id']}/invoice", {"issued": "2026-03-10"}, status=201)
        self.assertEqual((invoice["due"], invoice["job_id"], invoice["status"]), ("2026-04-09", job["id"], "draft"))

        change_order = self.request("POST", f"/invoices/{invoice['id']}/change-orders", {
            "description": "Extra trim",
            "line_items": [{"description": "Trim", "quantity": "1", "unit_cost": "100"}],
        }, status=201)
        invoice = self.request("POST", f"/invoices/{invoice['id']}/change-orders/{change_order['id']}/approve")
        self.assertEqual(invoice["totals"]["subtotal"], "700.00")

        self.request("POST", f"/invoices/{invoice['id']}/payment", {"paid_on": "2026-04-01"})
        self.request("POST", f"/invoices/{invoice['id']}/send", status=501)

        task = self.request("POST", f"/jobs/{job['id']}/tasks", {"title": "Prep walls", "assignee": "Sam"}, status=201)
        task = self.request("PATCH", f"/jobs/{job['id']}/tasks/{task['id']}", {"done": True})
        self.assertEqual((task["done"], task["assignee"]), (True, "Sam"))
        self.request("POST", f"/jobs/{job['id']}/expenses",
                     {"spent_on": "2026-03-02", "description": "Paint", "amount": "150"}, status=201)

        report = self.request("GET", "/reports/year-end/2026")
        self.assertEqual((report["revenue"], report["expenses"], report["net"]), ("700.00", "150.00", "550.00"))

    def test_put_replaces_customer(self):
        customer = self.request("POST", "/customers", {"name": "Pat", "city": "Austin"}, status=201)
        updated = self.request("PUT", f"/customers/{customer['id']}", {"name": "Pat Smith"})
        self.assertEqual((updated["name"], updated["city"]), ("Pat Smith", None))

    def test_validation_errors_list_each_field(self):
        body = self.request("POST", "/customers", {"email": "not-an-email"}, status=400)
        self.assertIn("name", body["details"])
        self.assertIn("email", body["details"])
        body = self.request("POST", "/estimates", {"customer_id": 1, "line_items": [{"quantity": "1"}]}, status=400)
        self.assertIn("line_items", body["details"])

    def test_not_found_and_failed_requests_save_nothing(self):
        self.request("GET", "/customers/5", status=404)
        self.request("POST", "/jobs", {"name": "x", "customer_id": 99}, status=404)
        self.assertEqual(self.request("GET", "/jobs"), [])
        self.request("POST", "/invoices", {}, status=405)

    def test_query_strings_are_marshalled(self):
        customer = self.request("POST", "/customers", {"name": "Pat"}, status=201)
        self.request("POST", "/jobs", {"name": "Kitchen", "customer_id": customer["id"]}, status=201)
        self.assertEqual(len(self.request("GET", f"/jobs?customer_id={customer['id']}")), 1)
        self.assertEqual(self.request("GET", "/jobs?customer_id=999"), [])
        body = self.request("GET", "/jobs?customer_id=abc", status=400)
        self.assertIn("customer_id", body["details"])
        body = self.request("GET", "/invoices?status=bogus", status=400)
        self.assertIn("status", body["details"])
        body = self.request("GET", "/estimates?custmer_id=1", status=400)  # typo: unknown field
        self.assertIn("custmer_id", body["details"])

    def test_optional_bodies(self):
        customer = self.request("POST", "/customers", {"name": "Pat"}, status=201)
        estimate = self.request("POST", "/estimates", {"customer_id": customer["id"]}, status=201)
        invoice = self.request("POST", f"/estimates/{estimate['id']}/invoice", status=201)  # no body: defaults
        self.assertEqual(invoice["status"], "draft")
        bad = self.client.post(f"/api/invoices/{invoice['id']}/payment", data="{not json",
                               content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        self.request("POST", f"/invoices/{invoice['id']}/payment", {"paid_on": "2026-01-02"})

    def test_put_replaces_estimate_lines(self):
        customer = self.request("POST", "/customers", {"name": "Pat"}, status=201)
        estimate = self.request("POST", "/estimates", {"customer_id": customer["id"], "line_items": [
            {"description": "A", "quantity": "1", "unit_cost": "10"},
            {"description": "B", "quantity": "1", "unit_cost": "20"}]}, status=201)
        updated = self.request("PUT", f"/estimates/{estimate['id']}", {"customer_id": customer["id"], "line_items": [
            {"description": "C", "quantity": "2", "unit_cost": "5"}]})
        self.assertEqual([line["description"] for line in updated["line_items"]], ["C"])
        self.assertEqual(updated["totals"]["subtotal"], "10.00")

    def test_docs(self):
        spec = self.request("GET", "/openapi.json")
        self.assertIn("/api/estimates/{estimate_id}/invoice", spec["paths"])
        self.assertIn("Customer", spec["components"]["schemas"])
        post = spec["paths"]["/api/customers"]["post"]
        self.assertEqual(post["requestBody"]["content"]["application/json"]["schema"]["$ref"],
                         "#/components/schemas/Customer")
        query = spec["paths"]["/api/invoices"]["get"]["parameters"]
        self.assertEqual([(p["in"], p["name"]) for p in query], [("query", "status")])
        self.assertEqual(self.client.get("/api/docs").status_code, 200)


    def test_web_page(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"/web/static/app.js", page.data)
        with self.client.get("/web/static/app.js") as script:  # "with" closes the file response
            self.assertEqual(script.status_code, 200)


if __name__ == "__main__":
    unittest.main()
