"""The HTTP API end to end, through Flask's test client and an in-memory database."""
import base64
import unittest
from io import BytesIO
from uuid import UUID, uuid4

from cleanlines.app import create_app
from cleanlines.config import TestConfig
from cleanlines.database.repositories import UserRepository
from cleanlines.services import accounts
from tests.pictures import make_picture

EMAIL, PASSWORD = "sam@example.com", "correct horse"


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        database = self.app.extensions["database"]
        database.create_tables()
        with database.session() as session:
            UserRepository(session).add(accounts.create_user(EMAIL, "Sam", PASSWORD))
        self.client = self.app.test_client()  # remembers cookies, like a browser
        self.request("POST", "/session", {"email": EMAIL, "password": PASSWORD})

    def tearDown(self):
        self.app.extensions["database"].dispose()

    def request(self, method, url, json=None, status=200):
        response = self.client.open(f"/api{url}", method=method, json=json)
        self.assertEqual(response.status_code, status, response.get_json())
        return response.get_json()

    def make_job(self, **extra):
        customer = self.request("POST", "/customers", {"name": "Pat"}, status=201)
        return self.request("POST", "/jobs", {"name": "Kitchen", "customer_id": customer["id"], **extra}, status=201)

    def make_estimate(self, job, approve=True):
        """One line of 600.00 plus 8% tax = 648.00"""
        estimate = self.request("POST", "/estimates", {
            "customer_id": job["customer_id"], "job_id": job["id"], "tax_rate_pct": "8",
            "line_items": [{"description": "Work", "quantity": "10", "unit_cost": "40", "markup_pct": "50"}],
        }, status=201)
        if approve:
            estimate = self.request("POST", f"/estimates/{estimate['id']}/approve", {"approved_by": "Pat"})
        return estimate

    def make_change_order(self, job, approve=True):
        change_order = self.request("POST", f"/jobs/{job['id']}/change-orders", {
            "description": "Extra trim", "line_items": [{"description": "Trim", "quantity": "1", "unit_cost": "100"}],
        }, status=201)
        if approve:
            self.request("POST", f"/jobs/{job['id']}/change-orders/{change_order['id']}/approve", {"approved_by": "Pat"})
        return change_order

    def upload(self, job, data=None, status=201, **form):
        response = self.client.post(
            f"/api/jobs/{job['id']}/photos", data={"photo": (BytesIO(data or make_picture()), "IMG_1.jpg"), **form})
        self.assertEqual(response.status_code, status, response.get_json())
        return response.get_json()

    def test_lead_to_year_end_report(self):
        customer = self.request("POST", "/customers", {"name": "Pat", "email": "pat@example.com",
                                                       "preferred_contact": "email"}, status=201)
        labor = self.request("POST", "/catalog", {"name": "Labor", "kind": "service", "unit": "hour",
                                                  "cost": "40", "markup_pct": "50"}, status=201)
        self.assertEqual(labor["price"], "60.00")
        job = self.request("POST", "/jobs", {"name": "Kitchen", "customer_id": customer["id"]}, status=201)
        self.assertEqual(job["status"], "lead")

        estimate = self.request("POST", "/estimates", {
            "customer_id": customer["id"], "job_id": job["id"], "tax_rate_pct": "8",
            "line_items": [{"catalog_item_id": labor["id"], "quantity": "10"}],
        }, status=201)
        self.assertEqual((estimate["totals"]["total"], estimate["status"]), ("648.00", "draft"))
        self.request("POST", f"/estimates/{estimate['id']}/invoice", status=409)  # not approved yet
        self.request("POST", f"/estimates/{estimate['id']}/send")
        self.request("POST", f"/estimates/{estimate['id']}/approve", {"approved_by": "Pat"})
        self.assertEqual(self.request("GET", f"/jobs/{job['id']}")["status"], "approved")

        # A 30% deposit, then the rest together with a change order.
        deposit = self.request("POST", f"/estimates/{estimate['id']}/invoice",
                               {"issued": "2026-03-10", "percent": "30"}, status=201)
        self.assertEqual((deposit["due"], deposit["status"], deposit["totals"]["total"]),
                         ("2026-04-09", "draft", "194.40"))
        deposit = self.request("POST", f"/invoices/{deposit['id']}/payments", {"paid_on": "2026-03-12"}, status=201)
        self.assertEqual((deposit["status"], deposit["balance"]), ("paid", "0.00"))

        change_order = self.make_change_order(job)
        final = self.request("POST", f"/estimates/{estimate['id']}/invoice",
                             {"change_order_ids": [change_order["id"]]}, status=201)
        self.assertEqual((final["billed_pct"], final["totals"]["subtotal"]), ("70.00", "520.00"))
        self.request("POST", f"/invoices/{final['id']}/send")
        self.request("POST", f"/invoices/{final['id']}/payments",
                     {"paid_on": "2026-04-01", "amount": "61.60", "method": "check", "reference": "1042"}, status=201)

        self.request("POST", f"/jobs/{job['id']}/expenses",
                     {"spent_on": "2026-03-02", "description": "Paint", "amount": "150"}, status=201)
        summary = self.request("GET", f"/jobs/{job['id']}/summary")
        self.assertEqual((summary["contract"], summary["left_to_invoice"], summary["balance_due"]),
                         ("700.00", "0.00", "500.00"))

        report = self.request("GET", "/reports/year-end/2026")
        # Deposit 180.00 + 14.40 tax, then 61.60 of 561.60, which is 57.04 + 4.56 tax.
        self.assertEqual((report["revenue"], report["sales_tax_collected"], report["net"]), ("237.04", "18.96", "87.04"))
        export = self.client.get("/api/reports/payments/2026.csv")
        self.assertEqual(export.mimetype, "text/csv")
        self.assertIn("2026-04-01,1002,Pat,check,1042,57.04,4.56,61.60", export.text)
        self.assertIn("Paint", self.client.get("/api/reports/expenses/2026.csv").text)

        history = [entry["text"] for entry in self.request("GET", f"/jobs/{job['id']}/activities")]
        self.assertEqual(history[0], "Job created")
        self.assertIn("Payment of $194.40 received on invoice #1001", history)

    def test_everything_needs_a_login(self):
        visitor = self.app.test_client()
        public = {"/", "/login", "/api/docs", "/api/session"}
        for rule in self.app.url_map.iter_rules():
            if rule.rule in public or rule.endpoint == "web.static":
                continue
            url = rule.build({**{name: uuid4() for name in rule.arguments}, "size": "thumb", "kind": "invoice", "year": 2026})[1]
            for method in rule.methods - {"OPTIONS", "HEAD"}:
                with self.subTest(url=url, method=method):
                    response = visitor.open(url, method=method)
                    self.assertEqual(response.status_code, 401 if url.startswith("/api/") else 302)
        self.assertEqual(visitor.get("/").headers["Location"], "/login")
        self.assertEqual(visitor.get("/api/docs").status_code, 302)
        self.assertEqual(visitor.get("/login").status_code, 200)

    def test_login_and_logout(self):
        visitor = self.app.test_client()
        for email, password in ((EMAIL, "wrong"), ("nobody@example.com", PASSWORD)):
            response = visitor.post("/api/session", json={"email": email, "password": password})
            self.assertEqual((response.status_code, response.json["error"]), (401, "Wrong email or password"))
        self.assertEqual(self.request("GET", "/session")["name"], "Sam")
        self.assertEqual(self.client.delete("/api/session").status_code, 204)
        self.request("GET", "/session", status=401)
        self.request("GET", "/customers", status=401)

    def test_who_does_a_task(self):
        """The person logged in is Sam."""
        tasks = f"/jobs/{self.make_job()['id']}/tasks"
        # Ten earlier tasks for Bo: "mine" must look past the ten that the page shows.
        for day in range(1, 11):
            self.request("POST", tasks, {"title": "Sand", "assignee": "Bo", "due_on": f"2026-03-{day:02}"}, status=201)
        self.request("POST", tasks, {"title": "Prime", "assignee": "sam"}, status=201)
        self.request("POST", tasks, {"title": "Sweep"}, status=201)
        self.assertEqual(self.request("GET", "/people"), [{"name": "Sam", "is_you": True}, {"name": "Bo", "is_you": False}])
        self.assertEqual({t["title"] for t in self.request("GET", "/dashboard")["tasks"]}, {"Sand"})
        self.assertEqual([t["title"] for t in self.request("GET", "/dashboard?my_tasks=true")["tasks"]], ["Prime"])
        self.request("GET", "/dashboard?my_tasks=perhaps", status=400)

    def test_job_details_tasks_and_notes(self):
        job = self.make_job(street="12 Oak Lane", start_on="2026-03-01")
        self.request("PATCH", f"/jobs/{job['id']}", {"end_on": "2026-02-01"}, status=409)
        job = self.request("PATCH", f"/jobs/{job['id']}", {"status": "in_progress", "end_on": "2026-03-20"})
        self.assertEqual((job["status"], job["street"], job["end_on"]), ("in_progress", "12 Oak Lane", "2026-03-20"))
        self.assertEqual(len(self.request("GET", "/jobs?status=in_progress&search=oak")), 1)
        self.assertEqual(len(self.request("GET", "/jobs?search=pat")), 1)  # by customer name
        self.assertEqual(self.request("GET", "/jobs?status=lead"), [])

        tasks = f"/jobs/{job['id']}/tasks"
        task = self.request("POST", tasks, {"title": "Prep walls", "assignee": "Sam", "due_on": "2026-03-02"}, status=201)
        self.assertEqual([t["title"] for t in self.request("GET", "/dashboard")["tasks"]], ["Prep walls"])
        task = self.request("PATCH", f"{tasks}/{task['id']}", {"done": True})
        self.assertEqual((task["done"], task["assignee"]), (True, "Sam"))
        self.assertEqual(self.request("GET", "/dashboard")["tasks"], [])
        self.assertEqual(self.client.delete(f"/api{tasks}/{task['id']}").status_code, 204)
        self.assertEqual(self.request("GET", tasks), [])

        note = self.request("POST", f"/jobs/{job['id']}/activities", {"text": "Wants grey tile"}, status=201)
        self.assertEqual((note["kind"], note["author"]), ("note", "Sam"))
        self.assertTrue(note["created_at"].endswith("+00:00"))

    def test_board(self):
        job, quiet = self.make_job(street="12 Oak Lane"), self.make_job()
        self.make_estimate(job)
        self.make_change_order(job)
        self.request("POST", f"/jobs/{job['id']}/tasks", {"title": "Prep", "done": True}, status=201)
        self.upload(job, make_picture(taken_at="2026:03:01 10:00:00"))
        latest = self.upload(job, make_picture(color="red", taken_at="2026:03:05 10:00:00"))
        hidden = self.upload(job, make_picture(color="green", taken_at="2026:03:09 10:00:00"))
        self.client.delete(f"/api/jobs/{job['id']}/photos/{hidden['id']}")

        card, quiet_card = self.request("GET", "/jobs/board")
        self.assertEqual((card["customer_name"], card["status"], card["value"]), ("Pat", "approved", "700.00"))
        self.assertEqual((card["cover_url"], card["photo_count"]), (latest["urls"]["thumb"], 2))
        self.assertEqual((card["tasks_done"], card["tasks_total"], card["days_in_status"]), (1, 1, 0))
        self.assertEqual(card["next_step"], {"text": "Schedule the work", "urgency": "to_do", "tab": "overview"})
        self.assertEqual((quiet_card["value"], quiet_card["cover_url"]), ("0.00", None))
        self.assertEqual(len(self.request("GET", "/jobs/board?search=oak")), 1)

        self.assertEqual(self.request("GET", f"/jobs/{quiet['id']}/next-step")["text"], "Write the estimate")
        self.request("PATCH", f"/jobs/{quiet['id']}", {"status": "lost"})
        self.assertEqual(self.request("GET", f"/jobs/{quiet['id']}/next-step"), {})

    def test_subcontractor_work(self):
        job = self.make_job(status="in_progress")
        sub = self.request("POST", "/subcontractors", {"name": "Ace", "trade": "Plumbing"}, status=201)
        url = f"/jobs/{job['id']}/work-packages"
        self.request("POST", url, {"title": "x", "subcontractor_id": str(uuid4())}, status=404)
        self.request("POST", url, {"title": "x", "agreed_price": "-1"}, status=400)
        work = self.request("POST", url, {"title": "Rough-in", "subcontractor_id": sub["id"], "start_on": "2026-03-02",
                                          "agreed_price": "1000"}, status=201)
        self.assertEqual((work["status"], work["end_on"], work["left_to_pay"]), ("planned", "2026-03-02", "1000.00"))
        one = f"{url}/{work['id']}"
        self.request("PATCH", one, {"status": "confirmed"})
        self.assertEqual(self.request("PATCH", one, {"end_on": "2026-03-04"})["status"], "planned")

        # A no puts the work back up for grabs.
        declined = self.request("POST", f"{one}/decline")
        self.assertEqual((declined["subcontractor_id"], declined["end_on"]), (None, "2026-03-04"))
        self.request("POST", f"{one}/decline", status=409)
        self.request("POST", f"{one}/payments", status=409)
        self.request("PATCH", one, {"subcontractor_id": sub["id"]})

        # Payments are job expenses, and protect the record they belong to.
        paid = self.request("POST", f"{one}/payments", {"amount": "400", "spent_on": "2026-03-05"}, status=201)
        self.assertEqual((paid["paid"], paid["left_to_pay"]), ("400.00", "600.00"))
        self.request("POST", f"{one}/payments", {"amount": "600.01"}, status=409)
        for change in ({"agreed_price": "399"}, {"agreed_price": None}, {"subcontractor_id": None}):
            self.request("PATCH", one, change, status=409)
        self.request("DELETE", one, status=409)
        self.request("DELETE", f"/subcontractors/{sub['id']}", status=409)
        self.assertEqual(self.request("POST", f"{one}/payments", {"spent_on": "2025-12-30"}, status=201)["left_to_pay"], "0.00")
        self.request("POST", f"{one}/payments", status=409)
        summary = self.request("GET", f"/jobs/{job['id']}/summary")
        self.assertEqual((summary["expenses"], summary["subs_agreed"], summary["subs_left_to_pay"]),
                         ("1000.00", "1000.00", "0.00"))
        export = self.client.get("/api/reports/subcontractors/2026.csv").text
        self.assertIn("Ace,Plumbing,,,NO,400.00", export)
        history = [entry["text"] for entry in self.request("GET", f"/jobs/{job['id']}/activities")]
        self.assertIn("Ace said no to Rough-in", history)
        self.assertIn("Paid Ace $400.00 for Rough-in", history)
        # Deleting the expense undoes the payment, and the whole job can still be deleted.
        expense = self.request("GET", f"/jobs/{job['id']}")["expenses"][0]
        self.assertEqual(self.client.delete(f"/api/jobs/{job['id']}/expenses/{expense['id']}").status_code, 204)
        self.assertEqual(self.request("GET", url)[0]["left_to_pay"], "400.00")
        self.assertEqual(self.client.delete(f"/api/jobs/{job['id']}").status_code, 204)

    def test_subcontractors(self):
        sub = self.request("POST", "/subcontractors", {"name": "Ace", "trade": "Plumbing"}, status=201)
        self.assertEqual(len(self.request("GET", "/subcontractors?search=plumb")), 1)
        self.assertIsNone(sub["preferred_contact"])
        changed = self.request("PUT", f"/subcontractors/{sub['id']}",
                               {"name": "Ace Pipes", "w9_on_file": True, "preferred_contact": "text"})
        self.assertEqual(changed["preferred_contact"], "text")
        self.request("POST", "/subcontractors", {"name": "x", "preferred_contact": "fax"}, status=400)
        self.request("POST", "/customers", {"name": "x", "preferred_contact": "text"}, status=201)
        self.assertEqual((changed["name"], changed["trade"], changed["created_at"]), ("Ace Pipes", "", sub["created_at"]))
        self.assertEqual(self.client.delete(f"/api/subcontractors/{sub['id']}").status_code, 204)
        self.request("GET", f"/subcontractors/{sub['id']}", status=404)

    def test_schedule(self):
        bath, kitchen = self.make_job(status="approved"), self.make_job(status="approved")
        sub = self.request("POST", "/subcontractors", {"name": "Ace", "insurance_expires_on": "2099-12-31"}, status=201)
        def add(job, start, end, **extra):
            return self.request("POST", f"/jobs/{job['id']}/work-packages",
                                {"title": "Tile", "start_on": start, "end_on": end, **extra}, status=201)
        add(bath, "2099-03-02", "2099-03-04", subcontractor_id=sub["id"])
        add(kitchen, "2099-03-04", "2099-03-06", subcontractor_id=sub["id"])
        add(kitchen, None, None)
        everything = self.request("GET", "/schedule")
        self.assertEqual([item["job_id"] for item in everything], [bath["id"], kitchen["id"], kitchen["id"]])
        # One job at a time still shows the clash with the other.
        (item,) = self.request("GET", f"/schedule?job_id={bath['id']}")
        self.assertEqual([warning["kind"] for warning in item["warnings"]], ["double_booked"])
        self.assertEqual(len(self.request("GET", f"/schedule?subcontractor_id={sub['id']}")), 2)
        # Both ends of the window count, and undated work is always there.
        self.assertEqual(len(self.request("GET", "/schedule?start=2099-03-06&end=2099-03-31")), 2)
        self.assertEqual(len(self.request("GET", "/schedule?start=2099-02-01&end=2099-03-01")), 1)
        self.request("GET", "/schedule?start=2099-03-02&end=2099-03-01", status=400)
        self.request("PATCH", f"/jobs/{bath['id']}", {"status": "lost"})
        self.assertEqual(len(self.request("GET", "/schedule")), 2)

    def test_billing_rules(self):
        job = self.make_job()
        other_customer = self.request("POST", "/customers", {"name": "Lee"}, status=201)
        self.request("POST", "/estimates", {"customer_id": other_customer["id"], "job_id": job["id"]}, status=409)

        estimate = self.make_estimate(job)
        url = f"/estimates/{estimate['id']}"
        self.request("PUT", url, {"customer_id": job["customer_id"]}, status=409)
        self.request("DELETE", url, status=409)
        for percent in ("0", "101", "-5"):
            self.request("POST", f"{url}/invoice", {"percent": percent}, status=400)

        invoice = self.request("POST", f"{url}/invoice", status=201)
        self.request("POST", f"{url}/invoice", status=409)  # fully billed
        self.request("POST", f"{url}/reopen", status=409)
        for amount in ("0", "-1"):
            self.request("POST", f"/invoices/{invoice['id']}/payments", {"amount": amount}, status=400)
        self.request("POST", f"/invoices/{invoice['id']}/payments", {"amount": "648.01"}, status=409)
        paid = self.request("POST", f"/invoices/{invoice['id']}/payments", status=201)
        self.request("POST", f"/invoices/{invoice['id']}/void", status=409)
        self.request("DELETE", f"/invoices/{invoice['id']}", status=409)
        undone = self.request("DELETE", f"/invoices/{invoice['id']}/payments/{paid['payments'][0]['id']}")
        self.assertEqual(undone["balance"], "648.00")
        self.assertEqual(self.request("POST", f"/invoices/{invoice['id']}/void")["status"], "void")
        self.request("POST", f"{url}/invoice", status=201)  # voiding made it billable again

    def test_change_orders_on_their_own_invoice(self):
        job = self.make_job()
        pending, approved = self.make_change_order(job, approve=False), self.make_change_order(job)
        url = f"/jobs/{job['id']}/invoice"
        self.request("POST", url, {"change_order_ids": [pending["id"]], "tax_rate_pct": "8"}, status=409)
        self.request("POST", url, {"change_order_ids": [approved["id"]]}, status=400)  # tax rate is required
        body = {"change_order_ids": [approved["id"]], "tax_rate_pct": "8"}
        self.request("POST", url, {**body, "change_order_ids": [approved["id"]] * 2}, status=409)
        invoice = self.request("POST", url, body, status=201)
        self.assertEqual(invoice["totals"]["total"], "108.00")
        self.request("POST", url, body, status=409)  # already billed
        self.request("DELETE", f"/jobs/{job['id']}/change-orders/{approved['id']}", status=409)
        # Deleting the draft invoice leaves the change order on the job, ready to bill again.
        self.assertEqual(self.client.delete(f"/api/invoices/{invoice['id']}").status_code, 204)
        self.assertIsNone(self.request("GET", f"/jobs/{job['id']}/change-orders")[1]["invoice_id"])

    def test_records_in_use_cannot_be_deleted(self):
        job = self.make_job()
        self.request("DELETE", f"/customers/{job['customer_id']}", status=409)
        self.make_estimate(job)
        self.request("DELETE", f"/jobs/{job['id']}", status=409)

    def test_photos(self):
        job, other_job = self.make_job(), self.make_job()
        storage = self.app.extensions["storage"]
        later = self.upload(job, make_picture(taken_at="2026:03:05 10:00:00", location=(30.25, -97.75)),
                            phase="after", caption="Done")
        earlier = self.upload(job, make_picture(color="red", taken_at="2026:03:01 10:00:00"), phase="before")
        self.assertEqual((later["taken_at"], later["latitude"], later["uploaded_by"]),
                         ("2026-03-05T10:00:00", 30.25, "Sam"))
        undated = self.upload(other_job, taken_at="2026-01-02T03:04:05")
        self.assertEqual(undated["taken_at"], "2026-01-02T03:04:05")

        url = f"/jobs/{job['id']}/photos"
        self.assertEqual([p["id"] for p in self.request("GET", url)], [later["id"], earlier["id"]])
        self.assertEqual([p["id"] for p in self.request("GET", f"{url}?phase=before")], [earlier["id"]])
        for size in ("thumb", "display", "original"):
            response = self.client.get(later["urls"][size])
            self.assertEqual((response.status_code, response.mimetype), (200, "image/jpeg"))
        self.request("GET", f"{url}/{later['id']}/huge", status=404)
        self.request("GET", f"{url}/{undated['id']}", status=404)  # another job's photo

        # The same file again returns the first photo and stores nothing new.
        self.assertEqual(len(storage.files), 9)
        again = self.upload(job, make_picture(color="red", taken_at="2026:03:01 10:00:00"), status=200)
        self.assertEqual((again["id"], len(storage.files)), (earlier["id"], 9))

        changed = self.request("PATCH", f"{url}/{later['id']}", {"phase": None})
        self.assertEqual((changed["phase"], changed["caption"]), (None, "Done"))

        # Deleting hides it at once; purge-photos removes the files.
        self.assertEqual(self.client.delete(f"/api{url}/{later['id']}").status_code, 204)
        self.assertEqual(self.client.get(later["urls"]["thumb"]).status_code, 404)
        runner = self.app.test_cli_runner()
        self.assertIn("Removed 0", runner.invoke(args=["purge-photos"]).output)
        self.assertEqual(len(storage.files), 9)
        self.assertIn("Removed 1", runner.invoke(args=["purge-photos", "--days", "-1"]).output)
        self.assertEqual(len(storage.files), 6)

        self.assertEqual(self.client.delete(f"/api/jobs/{job['id']}").status_code, 204)
        self.assertEqual(len(storage.files), 3)  # only the other job's photo is left

    def test_receipts(self):
        job = self.make_job()
        files = self.app.extensions["storage"].files
        expenses = f"/jobs/{job['id']}/expenses"
        tile = self.request("POST", expenses, {"description": "Tile", "amount": "90", "spent_on": "2026-03-02"}, status=201)
        self.request("POST", expenses, {"description": "Screws", "amount": "5", "spent_on": "2026-03-03"}, status=201)
        self.assertEqual(tile["receipts"], [])
        url = f"/api{expenses}/{tile['id']}/receipts"

        def attach(data, name, status):
            response = self.client.post(url, data={"receipt": (BytesIO(data), name)})
            self.assertEqual(response.status_code, status, response.get_json())
            return response.get_json()

        picture = attach(make_picture(format="HEIF"), "IMG_2.heic", 201)
        self.assertEqual(attach(make_picture(format="HEIF"), "IMG_2.heic", 200)["id"], picture["id"])  # a retry
        pdf = attach(b"%PDF-1.7 a store's email", "order.pdf", 201)
        self.assertEqual((len(files), pdf["urls"]["thumb"], pdf["uploaded_by"]), (4, None, "Sam"))
        attach(b"<script>alert(1)</script>", "fake.pdf", 400)  # the name does not make it a PDF
        self.assertEqual(len(files), 4)

        thumb = self.client.get(picture["urls"]["thumb"])
        original = self.client.get(pdf["urls"]["original"])
        self.assertEqual((thumb.content_type, original.content_type), ("image/jpeg", "application/pdf"))
        self.assertEqual(original.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(self.client.get(f"{url}/{pdf['id']}/thumb").status_code, 404)

        listed = self.request("GET", expenses)
        self.assertEqual([r["original_filename"] for r in listed[0]["receipts"]], ["IMG_2.heic", "order.pdf"])
        self.assertEqual(self.request("GET", f"/jobs/{job['id']}/photos"), [])  # not a jobsite photo
        export = self.client.get("/api/reports/expenses/2026.csv").get_data(as_text=True).splitlines()
        self.assertTrue(export[1].endswith("90.00,yes") and export[2].endswith("5.00,NO"), export)

        # Files go when the receipt, the expense or the whole job is deleted.
        self.assertEqual(self.client.delete(f"{url}/{picture['id']}").status_code, 204)
        self.assertEqual(len(files), 1)
        self.assertEqual(self.client.delete(f"/api{expenses}/{tile['id']}").status_code, 204)
        self.assertEqual(files, {})
        attach(make_picture(), "late.jpg", 404)
        tile = self.request("POST", expenses, {"description": "Tile", "amount": "90"}, status=201)
        url = f"/api{expenses}/{tile['id']}/receipts"
        attach(make_picture(), "a.jpg", 201)
        self.assertEqual(self.client.delete(f"/api/jobs/{job['id']}").status_code, 204)
        self.assertEqual(files, {})

    def test_change_order_from_draft_to_signed(self):
        job = self.make_job(status="in_progress", start_on="2026-03-01", end_on="2026-03-20")
        self.make_estimate(job)  # 600.00 plus 8% tax
        files = self.app.extensions["storage"].files
        order = self.make_change_order(job, approve=False)
        self.assertEqual((order["number"], order["status"], order["reason"]), (1, "draft", None))
        url = f"/jobs/{job['id']}/change-orders/{order['id']}"
        body = {"description": "Extra trim", "reason": "customer_request", "days_added": 2, "answer_by": "2026-03-12",
                "line_items": [{"description": "Trim", "quantity": "1", "unit_cost": "150"},
                               {"description": "Credit: old trim", "quantity": "1", "unit_cost": "-50"}]}
        order = self.request("PUT", url, body)
        self.assertEqual((order["subtotal"], len(order["line_items"]), order["number"]), ("100.00", 2, 1))
        self.assertEqual(self.request("POST", f"{url}/send")["status"], "sent")
        change = self.request("GET", f"{url}/contract")
        self.assertEqual((change["original_contract"], change["new_contract"], change["this_change_with_tax"],
                          change["finish_after"]), ("600.00", "700.00", "108.00", "2026-03-22"))

        picture = "data:image/png;base64," + base64.b64encode(make_picture(format="PNG")).decode()
        self.request("POST", f"{url}/approve", status=415)
        self.request("POST", f"{url}/approve", {"signature": picture}, status=400)  # a name is required
        for bad in ("hello", "data:image/png;base64,AAAA", "data:image/svg+xml;base64,PHN2Zz4="):
            self.request("POST", f"{url}/approve", {"approved_by": "Pat", "signature": bad}, status=400)
        self.assertEqual(files, {})
        signed = self.request("POST", f"{url}/approve", {"approved_by": "Pat", "signature": picture})
        self.assertEqual((signed["status"], len(files)), ("approved", 1))
        self.assertEqual(self.client.get(signed["signature_url"]).content_type, "image/png")
        self.assertEqual(self.request("GET", f"/jobs/{job['id']}")["end_on"], "2026-03-22")
        self.request("PUT", url, body, status=409)
        self.request("POST", f"{url}/approve", {"approved_by": "Pat", "signature": picture}, status=409)
        self.assertEqual(len(files), 1)  # the refused one left nothing behind

        reopened = self.request("POST", f"{url}/reopen")
        self.assertEqual((reopened["status"], reopened["signature_url"], files), ("draft", None, {}))
        self.assertEqual(self.client.get(f"/api{url}/signature").status_code, 404)
        self.assertEqual(self.request("POST", f"{url}/decline")["status"], "declined")
        self.request("DELETE", url, status=409)
        self.request("POST", f"{url}/reopen")
        self.assertEqual(self.client.delete(f"/api{url}").status_code, 204)
        history = " ".join(entry["text"] for entry in self.request("GET", f"/jobs/{job['id']}/activities"))
        self.assertIn("Change order #1 signed by Pat: Extra trim ($100.00)", history)

    def test_putting_a_wrong_work_status_right(self):
        job = self.make_job(status="in_progress")
        sub = self.request("POST", "/subcontractors", {"name": "Ace"}, status=201)
        work = self.request("POST", f"/jobs/{job['id']}/work-packages", {
            "title": "Outlets", "subcontractor_id": sub["id"], "start_on": "2026-03-02"}, status=201)
        url = f"/jobs/{job['id']}/work-packages/{work['id']}"
        for status in ("confirmed", "asked", "done", "confirmed", "planned"):
            changed = self.request("PATCH", url, {"status": status})
            self.assertEqual((changed["status"], changed["subcontractor_id"]), (status, sub["id"]))
        history = [event["text"] for event in self.request("GET", f"/jobs/{job['id']}/activities")]
        for text in ("Outlets set back to asked", "Outlets set back to confirmed", "Outlets set back to planned"):
            self.assertIn(text, history)
        self.assertFalse([text for text in history if "asked again" in text])

    def test_choosing_the_job_picture(self):
        job, other = self.make_job(), self.make_job()
        url = f"/jobs/{job['id']}/cover"
        self.assertEqual(self.request("GET", url), {"choice": "latest", "photo_id": None, "url": None})
        old = self.upload(job, make_picture(taken_at="2026:03:01 10:00:00"))
        new = self.upload(job, make_picture(color="red", taken_at="2026:03:05 10:00:00"))
        elsewhere = self.upload(other, make_picture(color="green"))
        on_board = lambda: self.request("GET", "/jobs/board")[0]["cover_url"]
        self.assertEqual(on_board(), new["urls"]["thumb"])

        chosen = self.request("PUT", url, {"choice": "photo", "photo_id": old["id"]})
        self.assertEqual(chosen, {"choice": "photo", "photo_id": old["id"], "url": old["urls"]["thumb"]})
        self.assertEqual(on_board(), old["urls"]["thumb"])
        self.request("PUT", url, {"choice": "photo", "photo_id": elsewhere["id"]}, status=404)
        self.request("PUT", url, {"choice": "photo"}, status=400)
        self.request("PUT", url, {"choice": "none", "photo_id": old["id"]}, status=400)

        self.assertIsNone(self.request("PUT", url, {"choice": "none"})["url"])
        card = self.request("GET", "/jobs/board")[0]
        self.assertEqual((card["cover_url"], card["photo_count"]), (None, 2))  # the photos are still there
        # Choosing again after "none", then deleting that photo, goes back to the latest.
        self.request("PUT", url, {"choice": "photo", "photo_id": old["id"]})
        self.client.delete(f"/api/jobs/{job['id']}/photos/{old['id']}")
        self.assertEqual(self.request("GET", url)["choice"], "latest")
        self.assertEqual(on_board(), new["urls"]["thumb"])

    def test_bad_uploads_store_nothing(self):
        job = self.make_job()
        self.upload(job, b"not a picture", status=400)
        self.upload(job, phase="bogus", status=400)
        self.upload({"id": uuid4()}, status=404)
        for form in ({}, {"photo": "text, not a file"}):
            self.assertEqual(self.client.post(f"/api/jobs/{job['id']}/photos", data=form).status_code, 400)
        self.assertEqual(self.app.extensions["storage"].files, {})

    def test_demo_data_and_dashboard(self):
        runner = self.app.test_cli_runner()
        self.assertIn("Done", runner.invoke(args=["seed-demo"]).output)
        self.assertNotEqual(runner.invoke(args=["seed-demo"]).exit_code, 0)  # never adds to existing data
        dashboard = self.request("GET", "/dashboard")
        self.assertEqual(dashboard["jobs_by_status"], {"in_progress": 2, "estimating": 1, "approved": 1, "completed": 1, "lead": 1})
        self.assertEqual(dashboard["overdue"], dashboard["balance_due"])
        self.assertEqual((len(dashboard["photos"]), len(dashboard["unpaid_invoices"])), (7, 1))

    def test_put_replaces_customer(self):
        customer = self.request("POST", "/customers", {"name": "Pat", "city": "Austin"}, status=201)
        updated = self.request("PUT", f"/customers/{customer['id']}", {"name": "Pat Smith"})
        self.assertEqual((updated["name"], updated["city"]), ("Pat Smith", None))

    def test_validation_errors_list_each_field(self):
        body = self.request("POST", "/customers", {"email": "not-an-email"}, status=400)
        self.assertIn("name", body["details"])
        self.assertIn("email", body["details"])
        body = self.request("POST", "/estimates", {"customer_id": str(uuid4()), "line_items": [{"quantity": "1"}]}, status=400)
        self.assertIn("line_items", body["details"])

    def test_not_found_and_failed_requests_save_nothing(self):
        self.request("GET", f"/customers/{uuid4()}", status=404)
        self.request("POST", "/jobs", {"name": "x", "customer_id": str(uuid4())}, status=404)
        self.assertEqual(self.request("GET", "/jobs"), [])
        self.request("POST", "/invoices", {}, status=405)

    def test_ids_are_random_and_numbers_count_up(self):
        job = self.make_job()
        estimates = [self.make_estimate(job) for _ in range(5)]
        for record in (job, *estimates, estimates[0]["line_items"][0]):
            self.assertEqual(UUID(record["id"]).version, 4)
        self.assertEqual([estimate["number"] for estimate in self.request("GET", "/estimates")],
                         [1001, 1002, 1003, 1004, 1005])
        self.request("GET", "/jobs/1", status=404)

    def test_lines_keep_their_order(self):
        job = self.make_job()
        names = ["Demo", "Framing", "Drywall", "Paint", "Trim", "Cleanup"]
        body = {"customer_id": job["customer_id"], "job_id": job["id"]}
        lines = [{"description": name, "quantity": "1", "unit_cost": "1"} for name in names]
        estimate = self.request("POST", "/estimates", {**body, "line_items": lines}, status=201)
        url = f"/estimates/{estimate['id']}"
        self.assertEqual([line["description"] for line in self.request("GET", url)["line_items"]], names)
        self.request("PUT", url, {**body, "line_items": lines[::-1]})
        self.assertEqual([line["description"] for line in self.request("GET", url)["line_items"]], names[::-1])
        self.request("POST", f"{url}/approve", {"approved_by": "Pat"})
        invoice = self.request("POST", f"{url}/invoice", status=201)
        saved = self.request("GET", f"/invoices/{invoice['id']}")
        self.assertEqual([line["description"] for line in saved["line_items"]], names[::-1])

    def test_query_strings_are_marshalled(self):
        customer = self.request("POST", "/customers", {"name": "Pat"}, status=201)
        self.request("POST", "/jobs", {"name": "Kitchen", "customer_id": customer["id"]}, status=201)
        self.assertEqual(len(self.request("GET", f"/jobs?customer_id={customer['id']}")), 1)
        self.assertEqual(self.request("GET", f"/jobs?customer_id={uuid4()}"), [])
        body = self.request("GET", "/jobs?customer_id=abc", status=400)
        self.assertIn("customer_id", body["details"])
        body = self.request("GET", "/invoices?status=bogus", status=400)
        self.assertIn("status", body["details"])
        body = self.request("GET", "/estimates?custmer_id=x", status=400)  # typo: unknown field
        self.assertIn("custmer_id", body["details"])

    def test_optional_bodies(self):
        estimate = self.make_estimate(self.make_job())
        invoice = self.request("POST", f"/estimates/{estimate['id']}/invoice", status=201)  # no body: defaults
        self.assertEqual(invoice["status"], "draft")
        bad = self.client.post(f"/api/invoices/{invoice['id']}/payments", data="{not json",
                               content_type="application/json")
        self.assertEqual(bad.status_code, 400)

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
        self.assertEqual([(p["in"], p["name"]) for p in query], [("query", "status"), ("query", "customer_id"), ("query", "job_id")])
        self.assertIn("/api/jobs/{job_id}/photos/{photo_id}/{size}", spec["paths"])
        self.assertIn("/api/reports/payments/{year}.csv", spec["paths"])
        self.assertEqual(self.client.get("/api/docs").status_code, 200)

    def test_web_page(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"/web/static/js/main.js", page.data)
        with self.client.get("/web/static/js/main.js") as script:  # "with" closes the file response
            self.assertEqual(script.status_code, 200)
        invoice_id = uuid4()
        self.assertIn(f'data-kind="invoice" data-record-id="{invoice_id}"'.encode(), self.client.get(f"/print/invoice/{invoice_id}").data)


if __name__ == "__main__":
    unittest.main()
