"""Business rules, tested on unsaved models: no database or HTTP needed."""
import tempfile
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal as D

from cleanlines.database.models import (
    CatalogItem, ChangeOrder, ChangeOrderStatus, Estimate, EstimateStatus, Expense, ItemKind, Job, JobStatus,
    LineItem, Payment, PaymentMethod, Subcontractor, Task, WorkPackage, WorkStatus,
)
from cleanlines.errors import Conflict, UnreadableImage
from cleanlines.services import accounts, billing, change_orders, jobs, people, photos, pricing, reports, schedule, workflow
from cleanlines.services.billing import InvoiceState
from cleanlines.storage import LocalStorage
from tests.pictures import make_picture


def labor() -> CatalogItem:
    return CatalogItem(id=1, name="Labor", kind=ItemKind.SERVICE, unit="hour", cost=D("40"), markup_pct=D("50"))


def approved_estimate() -> Estimate:
    """10 hours of labor: 600.00 plus 8% tax = 648.00"""
    return Estimate(id=5, customer_id=1, job_id=1, created=date(2026, 3, 1), tax_rate_pct=D("8"),
                    status=EstimateStatus.APPROVED, line_items=[billing.line_from_catalog(labor(), D("10"))])


def trim(approved: bool = True) -> ChangeOrder:
    line = LineItem(description="Trim", quantity=D("1"), unit_cost=D("100"), markup_pct=D("0"), taxable=True)
    status = ChangeOrderStatus.APPROVED if approved else ChangeOrderStatus.DRAFT
    return ChangeOrder(id=9, number=1, description="Extra trim", created=date(2026, 3, 5), status=status, days_added=0,
                       approved_on=date(2026, 3, 6) if approved else None, line_items=[line])


def payment(amount: str | None, paid_on: date = date(2026, 4, 1)) -> Payment:
    return Payment(amount=None if amount is None else D(amount), paid_on=paid_on, method=PaymentMethod.CHECK)


class PeopleTest(unittest.TestCase):
    def test_you_come_first_and_nobody_is_listed_twice(self):
        found = people.list_people("Zach", ["Ana", "Zach"], ["zach", "Sam", "ana", "", "Bo"])
        self.assertEqual([person.name for person in found], ["Zach", "Ana", "Bo", "Sam"])
        self.assertEqual([person.is_you for person in found], [True, False, False, False])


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
    def test_invoice_copies_lines(self):
        estimate = approved_estimate()
        invoice = billing.create_invoice_from_estimate(estimate, issued=date(2026, 3, 10))
        self.assertEqual((invoice.due, invoice.estimate_id), (date(2026, 4, 9), 5))
        self.assertIsNot(invoice.line_items[0], estimate.line_items[0])
        self.assertEqual(pricing.total(invoice), D("648.00"))

    def test_only_approved_estimates_can_be_invoiced(self):
        for status in (EstimateStatus.DRAFT, EstimateStatus.SENT, EstimateStatus.DECLINED):
            estimate = approved_estimate()
            estimate.status = status
            with self.assertRaises(Conflict):
                billing.create_invoice_from_estimate(estimate, date(2026, 3, 10))

    def test_progress_billing_never_exceeds_the_estimate(self):
        estimate, issued = approved_estimate(), date(2026, 3, 10)
        deposit = billing.create_invoice_from_estimate(estimate, issued, percent=D("30"))
        self.assertEqual((pricing.subtotal(deposit), pricing.total(deposit)), (D("180.00"), D("194.40")))
        with self.assertRaises(Conflict):
            billing.create_invoice_from_estimate(estimate, issued, percent=D("71"), previous_invoices=[deposit])
        final = billing.create_invoice_from_estimate(estimate, issued, previous_invoices=[deposit])  # the rest
        self.assertEqual(final.billed_pct, D("70"))
        self.assertEqual(pricing.total(deposit) + pricing.total(final), pricing.total(estimate))
        with self.assertRaises(Conflict):
            billing.create_invoice_from_estimate(estimate, issued, previous_invoices=[deposit, final])
        billing.void_invoice(final)  # a void invoice frees up what it billed
        self.assertEqual(billing.percent_left_to_bill([deposit, final]), D("70"))

    def test_change_orders_bill_in_full_on_a_progress_invoice(self):
        invoice = billing.create_invoice_from_estimate(
            approved_estimate(), date(2026, 3, 10), percent=D("50"), change_orders=[trim()])
        self.assertEqual(pricing.subtotal(invoice), D("400.00"))  # half of 600, plus all of 100
        with self.assertRaises(Conflict):
            billing.create_invoice_from_estimate(approved_estimate(), date(2026, 3, 10), change_orders=[trim(False)])
        billed = trim()
        billed.invoice_id = 3
        with self.assertRaises(Conflict):
            billing.create_invoice_from_estimate(approved_estimate(), date(2026, 3, 10), change_orders=[billed])

    def test_payments_and_invoice_state(self):
        invoice = billing.create_invoice_from_estimate(approved_estimate(), date(2026, 3, 10))  # due April 9
        before, after = date(2026, 4, 1), date(2026, 4, 10)
        self.assertEqual(billing.invoice_state(invoice, after), InvoiceState.DRAFT)
        billing.send_invoice(invoice)
        self.assertEqual(billing.invoice_state(invoice, before), InvoiceState.SENT)
        self.assertEqual(billing.invoice_state(invoice, after), InvoiceState.OVERDUE)
        billing.record_payment(invoice, payment("48"))
        self.assertEqual(billing.invoice_state(invoice, before), InvoiceState.PARTIAL)
        with self.assertRaises(Conflict):
            billing.record_payment(invoice, payment("600.01"))
        with self.assertRaises(Conflict):
            billing.void_invoice(invoice)
        self.assertEqual(billing.record_payment(invoice, payment(None)).amount, D("600.00"))
        self.assertEqual(billing.invoice_state(invoice, after), InvoiceState.PAID)
        with self.assertRaises(Conflict):
            billing.record_payment(invoice, payment(None))

    def test_approved_estimates_are_locked(self):
        estimate = approved_estimate()
        for change in (billing.check_estimate_can_change, billing.decline_estimate, billing.send_estimate):
            with self.assertRaises(Conflict):
                change(estimate)
        billing.reopen_estimate(estimate, [])
        self.assertEqual(estimate.status, EstimateStatus.DRAFT)


class JobsTest(unittest.TestCase):
    def test_summary(self):
        job = Job(id=1, name="Kitchen", customer_id=1, status=JobStatus.IN_PROGRESS)
        job.change_orders = [trim(), trim(approved=False)]
        job.expenses = [Expense(spent_on=date(2026, 3, 2), description="Paint", amount=D("150"))]
        declined = approved_estimate()
        declined.status = EstimateStatus.DECLINED
        deposit = billing.create_invoice_from_estimate(approved_estimate(), date(2026, 3, 10), percent=D("50"))
        billing.record_payment(deposit, payment("100"))
        draft = billing.create_invoice_from_estimate(approved_estimate(), date(2026, 3, 10), percent=D("10"))

        summary = jobs.summarize(job, [approved_estimate(), declined], [deposit, draft])
        self.assertEqual((summary.contract, summary.expected_cost), (D("700.00"), D("500.00")))
        self.assertEqual((summary.invoiced, summary.left_to_invoice), (D("300.00"), D("400.00")))
        self.assertEqual((summary.expenses, summary.margin_to_date), (D("150"), D("150.00")))
        self.assertEqual((summary.collected, summary.balance_due), (D("100"), D("224.00")))

    def test_approval_never_moves_a_job_backwards(self):
        job = Job(status=JobStatus.LEAD)
        jobs.advance_on_approval(job)
        self.assertEqual(job.status, JobStatus.APPROVED)
        job.status = JobStatus.COMPLETED
        jobs.advance_on_approval(job)
        self.assertEqual(job.status, JobStatus.COMPLETED)


class WorkflowTest(unittest.TestCase):
    TODAY = date(2026, 4, 1)

    def step(self, status, estimates=(), invoices=(), **job):
        found = workflow.next_step(Job(id=1, status=status, **job), list(estimates), list(invoices), self.TODAY)
        return (found.text, found.urgency.value) if found else None

    def test_before_approval(self):
        def estimate(status, valid_until=None):
            result = approved_estimate()
            result.status, result.valid_until = status, valid_until
            return result
        lead, sent = JobStatus.LEAD, EstimateStatus.SENT
        self.assertEqual(self.step(lead), ("Write the estimate", "to_do"))
        self.assertEqual(self.step(lead, [estimate(EstimateStatus.DECLINED)]), ("Write the estimate", "to_do"))
        self.assertEqual(self.step(lead, [estimate(EstimateStatus.DRAFT)]), ("Send the estimate", "to_do"))
        self.assertEqual(self.step(lead, [estimate(sent, date(2026, 4, 1))]), ("Waiting for an answer", "waiting"))
        self.assertEqual(self.step(lead, [estimate(sent, date(2026, 3, 31))])[1], "late")

    def test_scheduling_and_work(self):
        approved, working = JobStatus.APPROVED, JobStatus.IN_PROGRESS
        self.assertEqual(self.step(approved), ("Schedule the work", "to_do"))
        self.assertEqual(self.step(approved, start_on=date(2026, 4, 5)), ("Starts Apr 5", "waiting"))
        self.assertEqual(self.step(approved, start_on=date(2026, 3, 5)), ("Was due to start Mar 5", "late"))
        late, soon = Task(title="Prime", due_on=date(2026, 3, 30), done=False), Task(title="Paint", done=False)
        self.assertEqual(self.step(working, tasks=[late, soon]), ("Overdue: Prime", "late"))
        late.done = True
        self.assertEqual(self.step(working, tasks=[late, soon]), ("Paint", "to_do"))
        self.assertEqual(self.step(working, end_on=date(2026, 3, 1)), ("Was due to finish Mar 1", "late"))

    def test_getting_paid_comes_first(self):
        estimate, done = approved_estimate(), JobStatus.COMPLETED
        self.assertEqual(self.step(done, [estimate]), ("Invoice the last $600", "to_do"))
        invoice = billing.create_invoice_from_estimate(estimate, date(2026, 3, 20))  # due April 19
        invoice.number = 7
        self.assertEqual(self.step(done, [estimate], [invoice]), ("Send invoice #7", "to_do"))
        billing.send_invoice(invoice)
        self.assertEqual(self.step(done, [estimate], [invoice]), ("Waiting for $648", "waiting"))
        invoice.due = date(2026, 3, 31)
        for status in (JobStatus.IN_PROGRESS, done, JobStatus.CLOSED):
            self.assertEqual(self.step(status, [estimate], [invoice]), ("$648 overdue", "late"))
        billing.record_payment(invoice, payment(None))
        self.assertEqual(self.step(done, [estimate], [invoice])[0], "Paid up. Close the job")
        self.assertIsNone(self.step(JobStatus.CLOSED, [estimate], [invoice]))


class ScheduleTest(unittest.TestCase):
    TODAY = date(2026, 4, 1)

    def work(self, start=None, days=1, **values):
        values = {"title": "Tile", "status": WorkStatus.PLANNED, "own_crew": False,
                  "created_at": datetime(2026, 1, 1), **values}
        if start is not None:
            values["start_on"] = self.TODAY + timedelta(days=start)
            values["end_on"] = values["start_on"] + timedelta(days=days - 1)
        return WorkPackage(**values)

    def job(self, *work, name="Bath", status=JobStatus.IN_PROGRESS):
        return Job(id=name, name=name, status=status, work_packages=list(work))

    def warnings(self, jobs, insured=date(2027, 1, 1)):
        sub = Subcontractor(id=7, name="Ace", insurance_expires_on=insured)
        items = schedule.build_schedule(jobs, [sub], self.TODAY)
        return [[warning.kind.value for warning in item.warnings] for item in items]

    def test_a_yes_holds_only_for_the_dates_it_was_given_for(self):
        for change in ({"start_on": date(2026, 4, 8)}, {"subcontractor_id": 8}, {"end_on": date(2026, 4, 30)}):
            work = self.work(9, 3, subcontractor_id=7, status=WorkStatus.CONFIRMED)
            schedule.update_work(work, change)
            self.assertEqual(work.status, WorkStatus.PLANNED, change)
        work = self.work(9, 3, subcontractor_id=7, status=WorkStatus.CONFIRMED)
        schedule.update_work(work, {"scope": "More detail", "start_on": work.start_on})
        self.assertEqual(work.status, WorkStatus.CONFIRMED)

    def test_impossible_changes_are_refused(self):
        work = self.work()
        for change in ({"status": WorkStatus.ASKED}, {"end_on": date(2026, 4, 3)},
                       {"own_crew": True, "subcontractor_id": 7},
                       {"subcontractor_id": 7, "status": WorkStatus.CONFIRMED},
                       {"start_on": date(2026, 4, 9), "end_on": date(2026, 4, 8)}):
            with self.assertRaises(Conflict, msg=change):
                schedule.update_work(self.work(), change)
        schedule.update_work(work, {"start_on": date(2026, 4, 9)})
        self.assertEqual(work.end_on, date(2026, 4, 9))  # no end given: one day

    def test_double_booking_needs_two_won_jobs_and_shared_days(self):
        one = self.job(self.work(10, 3, subcontractor_id=7))
        def other(start, name="Kitchen", status=JobStatus.APPROVED, **work):
            return self.job(self.work(start, 3, **{"subcontractor_id": 7, **work}), name=name, status=status)
        self.assertEqual(self.warnings([one, other(12)]), [["double_booked"], ["double_booked"]])
        self.assertEqual(self.warnings([one, other(13)]), [[], []])  # the day after is fine
        self.assertEqual(self.warnings([one, other(12, status=JobStatus.ESTIMATING)]), [[], []])
        self.assertEqual(self.warnings([one, other(12, status=JobStatus.LOST)]), [[], []])
        self.assertEqual(self.warnings([one, other(12, subcontractor_id=8)]), [[], []])
        self.assertEqual(self.warnings([one, other(12, status=JobStatus.APPROVED) , ]), [["double_booked"]] * 2)
        same_job = self.job(self.work(10, subcontractor_id=7), self.work(10, subcontractor_id=7))
        self.assertEqual(self.warnings([same_job]), [[], []])
        nobody = [self.job(self.work(20)), self.job(self.work(20), name="Kitchen")]
        self.assertEqual(self.warnings(nobody), [[], []])  # "no sub yet" twice is not a clash

    def test_warnings(self):
        def found(work, **kwargs):
            return self.warnings([self.job(work)], **kwargs)[0]
        self.assertEqual(found(self.work(-3, 2, subcontractor_id=7, status=WorkStatus.CONFIRMED)), ["late"])
        self.assertEqual(found(self.work(-3, 2, status=WorkStatus.DONE)), [])
        self.assertEqual((found(self.work(14)), found(self.work(15))), (["unassigned"], []))
        self.assertEqual(found(self.work(7, subcontractor_id=7, status=WorkStatus.ASKED)), ["unconfirmed"])
        self.assertEqual(found(self.work(7, subcontractor_id=7, status=WorkStatus.CONFIRMED)), [])
        self.assertEqual(found(self.work(1, own_crew=True)), [])
        confirmed = self.work(5, 3, subcontractor_id=7, status=WorkStatus.CONFIRMED)  # April 6 to 8
        self.assertEqual(found(confirmed, insured=date(2026, 4, 8)), [])
        for insured in (None, date(2026, 3, 1), date(2026, 4, 7)):
            self.assertEqual(found(confirmed, insured=insured), ["insurance"])

    def test_next_step_mentions_subs(self):
        def step(*work):
            return workflow.next_step(self.job(*work), [], [], self.TODAY).text
        self.assertEqual(step(self.work(3)), "Find a sub for Tile")
        self.assertEqual(step(self.work(3, subcontractor_id=7)), "Confirm Tile for Apr 4")
        self.assertEqual(step(self.work(-3, own_crew=True)), "Tile: was due Mar 29")
        self.assertEqual(step(self.work(3, own_crew=True)), "Set a finish date")


class PhotosTest(unittest.TestCase):
    def test_reads_exif_and_turns_the_picture_upright(self):
        photo = photos.process_photo(make_picture(
            size=(3000, 2000), taken_at="2026:03:02 08:15:00", rotated=True, location=(30.25, -97.75)))
        self.assertEqual((photo.width, photo.height), (2000, 3000))
        self.assertEqual(photo.taken_at, datetime(2026, 3, 2, 8, 15))
        self.assertEqual((photo.latitude, photo.longitude), (30.25, -97.75))
        self.assertEqual(photo.exif["Make"], "TestCam")

        with photos.Image.open(photos.BytesIO(photo.display)) as display:
            self.assertEqual(display.size, (1365, 2048))
            self.assertEqual(len(display.getexif()), 0)  # the copies must not give away the location
        with photos.Image.open(photos.BytesIO(photo.thumb)) as thumb:
            self.assertEqual(thumb.size, (320, 480))

    def test_accepts_phone_and_screenshot_formats(self):
        for format_name, content_type in (("HEIF", "image/heic"), ("WEBP", "image/webp")):
            with self.subTest(format_name):
                photo = photos.process_photo(make_picture(format=format_name))
                self.assertEqual(photo.content_type, content_type)
                self.assertIsNone(photo.taken_at)
        photos.process_photo(make_picture(format="PNG", mode="RGBA"))

    def test_rejects_files_that_are_not_photos(self):
        whole = make_picture()
        for data in (b"", b"<script>alert(1)</script>", whole[: len(whole) // 2], make_picture(format="GIF")):
            with self.assertRaises(UnreadableImage):
                photos.process_photo(data)


class ChangeOrderTest(unittest.TestCase):
    def setUp(self):
        self.job = Job(id=1, name="Bath", customer_id=1, status=JobStatus.IN_PROGRESS, start_on=date(2026, 3, 1),
                       end_on=date(2026, 3, 20))
        self.today = date(2026, 3, 10)

    def written(self, days_added=0, unit_cost="100") -> ChangeOrder:
        order = trim(approved=False)
        order.days_added = days_added
        order.line_items[0].unit_cost = D(unit_cost)
        change_orders.add(self.job, order)
        return order

    def test_numbers_count_up_on_each_job(self):
        self.assertEqual([self.written().number, self.written().number], [1, 2])

    def test_approving_moves_the_finish_and_reopening_moves_it_back(self):
        order = self.written(days_added=3)
        change_orders.approve(self.job, order, "Pat, by text", self.today)
        self.assertEqual((self.job.end_on, order.new_finish), (date(2026, 3, 23), date(2026, 3, 23)))
        for refused in (lambda: change_orders.update(order, trim(False)), lambda: change_orders.decline(order),
                        lambda: change_orders.remove(self.job, order),
                        lambda: change_orders.approve(self.job, order, "Pat", self.today)):
            with self.assertRaises(Conflict):
                refused()
        change_orders.reopen(self.job, order)
        self.assertEqual((self.job.end_on, order.status, order.approved_by), (date(2026, 3, 20), ChangeOrderStatus.DRAFT, None))

    def test_editing_after_sending_makes_it_a_draft_again(self):
        order = self.written()
        change_orders.send(order, self.today)
        with self.assertRaises(Conflict):  # the customer has seen it
            change_orders.remove(self.job, order)
        new = trim(False)
        new.description, new.details = "Extra trim and paint", ""
        change_orders.update(order, new)
        self.assertEqual((order.status, order.sent_on, order.number, len(order.line_items)), (ChangeOrderStatus.DRAFT, None, 1, 1))

    def test_contract_change_shows_the_running_total(self):
        estimate = approved_estimate()  # 600.00, 8% tax
        first, second, third = self.written(), self.written(days_added=2, unit_cost="-40"), self.written()
        change_orders.approve(self.job, first, "Pat", self.today)
        change_orders.approve(self.job, second, "Pat", self.today)
        change = change_orders.contract_change(self.job, second, [estimate])
        self.assertEqual((change.original_contract, change.earlier_changes, change.this_change, change.new_contract),
                         (D("600"), D("100"), D("-40"), D("660")))
        self.assertEqual(change.this_change_with_tax, D("-43.20"))
        self.assertEqual((change.finish_before, change.finish_after), (date(2026, 3, 20), date(2026, 3, 22)))
        self.assertEqual(change_orders.contract_change(self.job, third, [estimate]).new_contract, D("760"))
        # Printing the first one later must still show what was agreed then.
        self.assertEqual(change_orders.contract_change(self.job, first, [estimate]).new_contract, D("700"))

    def test_a_credit_cannot_make_a_bill_negative(self):
        credit = self.written(unit_cost="-40")
        change_orders.approve(self.job, credit, "Pat", self.today)
        with self.assertRaises(Conflict):
            billing.create_invoice_from_change_orders(self.job, [credit], D("8"), self.today)
        invoice = billing.create_invoice_from_estimate(approved_estimate(), self.today, change_orders=[credit])
        self.assertEqual(pricing.subtotal(invoice), D("560"))

    def test_next_step_chases_an_answer(self):
        order = self.written()
        step = lambda: workflow.next_step(self.job, [], [], self.today)
        self.assertEqual((step().text, step().urgency), ("Send change order #1", workflow.Urgency.TO_DO))
        change_orders.send(order, self.today)
        order.answer_by = self.today - timedelta(days=1)
        self.assertEqual((step().text, step().urgency), ("No answer on change order #1", workflow.Urgency.LATE))
        self.assertEqual(jobs.summarize(self.job, [], []).changes_waiting, D("100"))


class LocalStorageTest(unittest.TestCase):
    def test_saves_reads_deletes_and_stays_in_its_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            storage = LocalStorage(folder)
            storage.save("jobs/1/a.jpg", b"bytes")
            self.assertEqual(storage.read("jobs/1/a.jpg"), b"bytes")
            storage.delete("jobs/1/a.jpg")
            storage.delete("jobs/1/a.jpg")  # twice is fine
            with self.assertRaises(FileNotFoundError):
                storage.read("jobs/1/a.jpg")
            for key in ("../outside", "/etc/hosts"):
                with self.assertRaises(ValueError):
                    storage.read(key)


class AccountsTest(unittest.TestCase):
    def test_passwords(self):
        user = accounts.create_user(" Pat@Example.com ", "Pat", "long enough")
        self.assertEqual(user.email, "pat@example.com")
        self.assertNotIn("long enough", user.password_hash)
        self.assertTrue(accounts.password_matches(user, "long enough"))
        self.assertFalse(accounts.password_matches(user, "wrong"))
        self.assertFalse(accounts.password_matches(None, "not a real password"))
        with self.assertRaises(ValueError):
            accounts.create_user("a@b.c", "A", "short")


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
        invoice = billing.create_invoice_from_estimate(approved_estimate(), issued=date(2026, 3, 10))
        billing.record_payment(invoice, payment(None))
        expense = Expense(spent_on=date(2026, 3, 2), description="Paint", amount=D("150"))
        summary = reports.year_end_summary(2026, [invoice], [expense])
        self.assertEqual((summary.revenue, summary.sales_tax_collected, summary.expenses, summary.net),
                         (D("600.00"), D("48.00"), D("150"), D("450.00")))

    def test_each_payment_counts_in_the_year_it_arrived(self):
        invoice = billing.create_invoice_from_estimate(approved_estimate(), issued=date(2025, 12, 1))
        billing.record_payment(invoice, payment("324", date(2025, 12, 20)))
        billing.record_payment(invoice, payment("324", date(2026, 1, 5)))
        for year in (2025, 2026):
            summary = reports.year_end_summary(year, [invoice], [])
            self.assertEqual((summary.revenue, summary.sales_tax_collected), (D("300.00"), D("24.00")))

    def test_splitting_tax_over_uneven_payments_loses_no_cents(self):
        invoice = billing.create_invoice_from_estimate(approved_estimate(), issued=date(2026, 3, 10))
        for amount in ("100.01", "33.33", "0.02", None):
            billing.record_payment(invoice, payment(amount))
        shares = reports.split_payments(invoice)
        self.assertEqual(sum(share.sales_tax for share in shares), D("48.00"))
        self.assertEqual(sum(share.revenue for share in shares), D("600.00"))

    def test_csv_cells_cannot_become_formulas(self):
        expense = Expense(job_id=1, spent_on=date(2026, 3, 2), description="=HYPERLINK(1)", amount=D("-5"),
                          category="materials")
        text = reports.expenses_csv([expense], [Job(id=1, name="Kitchen")])
        self.assertIn("'=HYPERLINK(1)", text)
        self.assertIn(",-5", text)  # a real negative number stays a number


if __name__ == "__main__":
    unittest.main()
