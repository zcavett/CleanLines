"""Example data for trying the app out. Run:  .venv/bin/flask --app cleanlines.app seed-demo

It goes through the same services as the API, so it is also a short tour of how a job moves
from a phone call to a paid invoice. Never run it on a server other people can reach: the
password is right here in the code.
"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from io import BytesIO

from PIL import Image, ImageColor, ImageDraw
from sqlalchemy.orm import Session

from cleanlines.database.models import (
    CatalogItem, ChangeOrder, ChangeReason, ContactMethod, Customer, Estimate, Expense, ItemKind, Job, JobStatus, LineItem, Payment, PaymentMethod,
    PhotoPhase, Subcontractor, Task, WorkPackage, WorkStatus, utc_now,
)
from cleanlines.database.repositories import (
    CatalogRepository, CustomerRepository, EstimateRepository, InvoiceRepository, JobRepository, SubcontractorRepository,
    UserRepository,
)
from cleanlines.services import accounts, billing, change_orders, jobs, photos, receipts, schedule
from cleanlines.storage import Storage

DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "cleanlines-demo"
AUTHOR = "Demo User"


def add_demo_data(session: Session, storage: Storage) -> None:
    today = date.today()
    UserRepository(session).add(accounts.create_user(DEMO_EMAIL, AUTHOR, DEMO_PASSWORD))

    catalog = CatalogRepository(session)
    labor = catalog.add(_item("Labor", ItemKind.SERVICE, "hour", "45", "60"))
    tile = catalog.add(_item("Porcelain tile", ItemKind.MATERIAL, "sq ft", "4.50", "30"))
    paint = catalog.add(_item("Interior paint", ItemKind.MATERIAL, "gallon", "42", "25"))
    catalog.add(_item("Debris haul-away", ItemKind.SERVICE, "load", "180", "25"))

    customers = CustomerRepository(session)
    pat = customers.add(Customer(
        name="Pat Alvarez", email="pat@example.com", phones=["555-0100"], street="12 Oak Lane", city="Austin",
        state="TX", postal_code="78704", referral="Neighbor", preferred_contact=ContactMethod.TEXT, notes="Gate code 4321. Friendly dog."))
    morgan = customers.add(Customer(
        name="Morgan Lee", email="morgan@example.com", phones=["555-0101"], street="88 River Rd", city="Austin",
        state="TX", postal_code="78702", notes=""))
    sky = customers.add(Customer(name="Skyline Rentals", email="office@example.com", phones=["555-0102"], notes=""))

    jordan = customers.add(Customer(name="Jordan Blake", email="jordan@example.com", phones=["555-0103"],
                                    street="7 Cedar Ct", city="Austin", state="TX", notes=""))

    repository = JobRepository(session)

    # A job in full swing: approved estimate, paid deposit, a change order, photos and tasks.
    bath = repository.add(Job(
        name="Primary bath remodel", customer_id=pat.id, status=JobStatus.ESTIMATING, street=pat.street, city=pat.city,
        state=pat.state, postal_code=pat.postal_code, start_on=today - timedelta(days=12),
        end_on=today + timedelta(days=16), description="Full gut, new tile shower, vanity and paint."))
    jobs.record_event(bath, "Job created", AUTHOR)
    estimate = EstimateRepository(session).add(Estimate(
        customer_id=pat.id, job_id=bath.id, created=today - timedelta(days=25), tax_rate_pct=Decimal("8.25"),
        valid_until=today + timedelta(days=5), notes="Includes demolition and disposal. Excludes plumbing fixtures.",
        line_items=[
            billing.line_from_catalog(labor, Decimal("80")),
            billing.line_from_catalog(tile, Decimal("140")),
            billing.line_from_catalog(paint, Decimal("3")),
        ]))
    billing.approve_estimate(estimate, "Pat Alvarez, by text", today - timedelta(days=20))
    jobs.advance_on_approval(bath)
    jobs.update_job(bath, {"status": JobStatus.IN_PROGRESS})
    jobs.record_event(bath, f"Estimate #{estimate.number} approved by Pat Alvarez, by text", AUTHOR)
    deposit = InvoiceRepository(session).add(
        billing.create_invoice_from_estimate(estimate, today - timedelta(days=20), percent=Decimal("30")))
    billing.record_payment(deposit, Payment(
        paid_on=today - timedelta(days=18), amount=None, method=PaymentMethod.CHECK, reference="1042"))
    jobs.record_event(bath, f"Deposit received on invoice #{deposit.number}", AUTHOR)
    rot = ChangeOrder(
        description="Replace rotted subfloor", reason=ChangeReason.HIDDEN_PROBLEM, created=today - timedelta(days=6),
        details="The floor under the tub was rotted through. Cut it out and put in new plywood.", line_items=[
        LineItem(description="Subfloor repair", quantity=Decimal("1"), unit_cost=Decimal("420"),
                 markup_pct=Decimal("35"), taxable=True)])
    change_orders.add(bath, rot)
    change_orders.send(rot, today - timedelta(days=6))
    change_orders.approve(bath, rot, "Pat Alvarez, by text", today - timedelta(days=5))
    heated_floor = ChangeOrder(
        description="Heated floor", reason=ChangeReason.CUSTOMER_REQUEST, created=today - timedelta(days=1),
        details="Heating mat under the new tile, with a thermostat by the door.", days_added=1,
        answer_by=today + timedelta(days=2), line_items=[
            LineItem(description="Heating mat and thermostat", quantity=Decimal("1"), unit_cost=Decimal("540"),
                     markup_pct=Decimal("30"), taxable=True)])
    change_orders.add(bath, heated_floor)
    change_orders.send(heated_floor, today - timedelta(days=1))
    jobs.add_note(bath, "Found rot under the tub. Sent photos, Pat is OK with the extra cost.", AUTHOR)
    jobs.assign_task(bath, Task(title="Waterproof the shower walls", assignee="Sam", due_on=today,
                                instructions="Two coats, let the first one dry overnight"))
    jobs.assign_task(bath, Task(title="Pick up vanity", assignee=AUTHOR, due_on=today + timedelta(days=3)))
    jobs.assign_task(bath, Task(title="Demolition", assignee="Sam", done=True))
    jobs.add_expense(bath, Expense(spent_on=today - timedelta(days=11), description="Dumpster", vendor="Hill Country Waste",
                                   amount=Decimal("385"), category="disposal"))
    tile_bill = jobs.add_expense(bath, Expense(spent_on=today - timedelta(days=9), description="Tile and thinset",
                                               vendor="Floor & Decor", amount=Decimal("712.40")))
    session.flush()  # fills in tile_bill.job_id, which the receipt's storage keys need
    _add_receipt(tile_bill, storage)
    pictures = [
        (PhotoPhase.BEFORE, "Original tub and tile", 12, "#c9b99b", "#8a7a66"),
        (PhotoPhase.DURING, "Demo done", 10, "#a99a88", "#6b5a48"),
        (PhotoPhase.ISSUE, "Rot under the tub", 6, "#8f8271", "#4d3527"),
        (PhotoPhase.DURING, "New tile going up", 4, "#9fb8bd", "#5f7478"),
    ]
    for phase, caption, days_ago, wall, floor in pictures:
        _add_picture(bath, storage, phase, caption, datetime.now() - timedelta(days=days_ago), wall, floor)

    # An estimate the customer has not answered yet.
    fence = repository.add(Job(name="Cedar fence", customer_id=morgan.id, status=JobStatus.ESTIMATING,
                               street=morgan.street, city=morgan.city, state=morgan.state))
    jobs.record_event(fence, "Job created", AUTHOR)
    quote = EstimateRepository(session).add(Estimate(
        customer_id=morgan.id, job_id=fence.id, created=today - timedelta(days=3), tax_rate_pct=Decimal("8.25"),
        line_items=[billing.line_from_catalog(labor, Decimal("32"))]))
    billing.send_estimate(quote)

    # Finished work with an overdue invoice.
    turnover = repository.add(Job(name="Unit 4 repaint", customer_id=sky.id, status=JobStatus.COMPLETED,
                                  street="400 Congress Ave, Unit 4", city="Austin", state="TX"))
    jobs.record_event(turnover, "Job created", AUTHOR)
    repaint = EstimateRepository(session).add(Estimate(
        customer_id=sky.id, job_id=turnover.id, created=today - timedelta(days=60), tax_rate_pct=Decimal("8.25"),
        line_items=[billing.line_from_catalog(labor, Decimal("16")), billing.line_from_catalog(paint, Decimal("6"))]))
    billing.approve_estimate(repaint, "Skyline office", today - timedelta(days=58))
    bill = InvoiceRepository(session).add(billing.create_invoice_from_estimate(repaint, today - timedelta(days=45)))
    billing.send_invoice(bill)
    jobs.add_expense(turnover, Expense(spent_on=today - timedelta(days=50), description="Paint and rollers",
                                       vendor="Sherwin-Williams", amount=Decimal("298.15")))

    _add_picture(turnover, storage, PhotoPhase.AFTER, "Living room done", datetime.now() - timedelta(days=46), "#dfe3dc", "#a8845c")

    lead = repository.add(Job(name="Deck repair", customer_id=morgan.id, status=JobStatus.LEAD))
    jobs.record_event(lead, "Job created", AUTHOR)

    # Won, with a start date. The photo is from the first visit.
    kitchen = repository.add(Job(name="Kitchen backsplash", customer_id=jordan.id, status=JobStatus.ESTIMATING,
                                 street=jordan.street, city=jordan.city, state=jordan.state,
                                 start_on=today + timedelta(days=6), end_on=today + timedelta(days=9)))
    jobs.record_event(kitchen, "Job created", AUTHOR)
    tiling = EstimateRepository(session).add(Estimate(
        customer_id=jordan.id, job_id=kitchen.id, created=today - timedelta(days=8), tax_rate_pct=Decimal("8.25"),
        line_items=[billing.line_from_catalog(labor, Decimal("18")), billing.line_from_catalog(tile, Decimal("45"))]))
    billing.approve_estimate(tiling, "Jordan Blake", today - timedelta(days=2))
    jobs.advance_on_approval(kitchen)
    _add_picture(kitchen, storage, PhotoPhase.BEFORE, "Wall to tile", datetime.now() - timedelta(days=9), "#e4d3b0", "#7d8a8c")

    # A second job under way, with a task nobody got to.
    drywall = repository.add(Job(name="Garage drywall", customer_id=jordan.id, status=JobStatus.IN_PROGRESS,
                                 street=jordan.street, city=jordan.city, state=jordan.state,
                                 start_on=today - timedelta(days=5), end_on=today + timedelta(days=2)))
    jobs.record_event(drywall, "Job created", AUTHOR)
    boards = EstimateRepository(session).add(Estimate(
        customer_id=jordan.id, job_id=drywall.id, created=today - timedelta(days=15), tax_rate_pct=Decimal("8.25"),
        line_items=[billing.line_from_catalog(labor, Decimal("26"))]))
    billing.approve_estimate(boards, "Jordan Blake", today - timedelta(days=12))
    jobs.assign_task(drywall, Task(title="Call for inspection", assignee="Sam", due_on=today - timedelta(days=1)))
    jobs.assign_task(drywall, Task(title="Hang boards", assignee="Sam", done=True))
    _add_picture(drywall, storage, PhotoPhase.DURING, "Boards up", datetime.now() - timedelta(days=2), "#cfcdc6", "#84817a")

    _add_work(session, today, bath, kitchen, drywall, fence)

    # Pretend these reached their current stage a while ago.
    for job, days in ((bath, 12), (fence, 3), (turnover, 45), (lead, 1), (kitchen, 2), (drywall, 5)):
        job.status_changed_at = utc_now() - timedelta(days=days)


def _add_work(session: Session, today: date, bath: Job, kitchen: Job, drywall: Job, fence: Job) -> None:
    """Subcontractors and who does what. The tile setter is double booked on purpose."""
    companies = SubcontractorRepository(session)

    def company(name: str, trade: str, phone: str, insured_days: int | None, w9: bool = True,
                prefers: ContactMethod | None = None) -> Subcontractor:
        return companies.add(Subcontractor(
            name=name, trade=trade, phone=phone, email=f"office@{name.split()[0].lower()}.example.com", w9_on_file=w9,
            preferred_contact=prefers,
            insurance_expires_on=None if insured_days is None else today + timedelta(days=insured_days)))

    plumber = company("Rivera Plumbing", "Plumbing", "555-0140", 200, prefers=ContactMethod.PHONE)
    electrician = company("Brightwire Electric", "Electrical", "555-0141", 10, prefers=ContactMethod.TEXT)
    tiler = company("Stone & Set", "Tile", "555-0142", 90, w9=False, prefers=ContactMethod.EMAIL)
    company("Lakeside HVAC", "Heating and cooling", "555-0143", 150)

    def work(
        job: Job, title: str, who: Subcontractor | None, start: int, days: int, status: WorkStatus = WorkStatus.PLANNED,
        price: str | None = None, own_crew: bool = False, scope: str = "",
    ) -> WorkPackage:
        return schedule.add_work(job, WorkPackage(
            title=title, scope=scope, subcontractor_id=who.id if who else None, own_crew=own_crew, status=status,
            start_on=today + timedelta(days=start), end_on=today + timedelta(days=start + days - 1),
            agreed_price=Decimal(price) if price else None))

    work(bath, "Demolition", None, -12, 3, WorkStatus.DONE, own_crew=True)
    rough_in = work(bath, "Plumbing rough-in", plumber, -8, 3, WorkStatus.DONE, "1800",
                    scope="Move shower drain and supply lines, pressure test. Excludes fixtures.")
    work(bath, "Waterproofing", None, 0, 2, own_crew=True)
    work(bath, "Tile shower and floor", tiler, 3, 5, WorkStatus.CONFIRMED, "2100",
         scope="Set and grout 140 sq ft of porcelain. We supply the tile, you supply thinset and grout.")
    work(bath, "Fan and lights", electrician, 9, 2, WorkStatus.ASKED, "650")
    work(bath, "Set fixtures", plumber, 12, 1, WorkStatus.PLANNED, "700")
    work(kitchen, "Tile backsplash", tiler, 6, 3, WorkStatus.ASKED, "900")
    work(kitchen, "Outlets", electrician, 5, 1, WorkStatus.CONFIRMED, "320")
    work(drywall, "Hang and tape", None, -4, 6, own_crew=True)
    work(drywall, "Texture and paint", None, 5, 3)
    work(fence, "Set posts", None, 14, 3, own_crew=True)

    session.flush()  # the payment needs rough_in.id
    schedule.record_payment(bath, rough_in, plumber, Expense(spent_on=today - timedelta(days=4), amount=Decimal("1200")))
    jobs.record_event(bath, "Paid Rivera Plumbing $1,200.00 for Plumbing rough-in", AUTHOR)


def _item(name: str, kind: ItemKind, unit: str, cost: str, markup: str) -> CatalogItem:
    return CatalogItem(name=name, kind=kind, unit=unit, cost=Decimal(cost), markup_pct=Decimal(markup))


def _add_receipt(expense: Expense, storage: Storage) -> None:
    """A stand-in receipt, plainly marked as an example."""
    image = Image.new("RGB", (700, 1000), "#fbfaf5")
    draw = ImageDraw.Draw(image)
    lines = ["EXAMPLE RECEIPT", "not a real purchase", "", expense.description, f"Total  ${expense.amount}"]
    for number, line in enumerate(lines):
        draw.text((60, 80 + number * 90), line, fill="#333333", font_size=44)
    output = BytesIO()
    image.save(output, "JPEG")
    processed = receipts.process_receipt(output.getvalue())
    receipt = receipts.build_receipt(expense, processed, "receipt.jpg", AUTHOR)
    storage.save(receipt.original_key, processed.original)
    storage.save(receipt.display_key, processed.display)
    storage.save(receipt.thumb_key, processed.thumb)
    expense.receipts.append(receipt)


def _add_picture(
    job: Job, storage: Storage, phase: PhotoPhase, caption: str, taken_at: datetime, wall: str, floor: str
) -> None:
    """A stand-in photo: a drawing of a room, run through the real processing."""
    image = Image.new("RGB", (1600, 1200), wall)
    draw = ImageDraw.Draw(image)
    line = ImageColor.getrgb(floor)
    if phase in (PhotoPhase.BEFORE, PhotoPhase.DURING):  # tiles or boards on the wall
        for x in range(0, 1600, 160):
            draw.line([(x, 0), (x, 800)], fill=line, width=4)
        for y in range(0, 800, 160):
            draw.line([(0, y), (1600, y)], fill=line, width=4)
    draw.polygon([(0, 1200), (0, 900), (250, 800), (1600, 800), (1600, 1200)], fill=floor)
    draw.rectangle([(980, 150), (1380, 560)], fill="#f2f6f7", outline="white", width=24)  # a window
    draw.line([(1180, 150), (1180, 560)], fill="white", width=16)
    if phase == PhotoPhase.ISSUE:
        draw.ellipse([(350, 860), (980, 1120)], fill="#241811")
    output = BytesIO()
    image.save(output, "JPEG")
    processed = photos.process_photo(output.getvalue())
    photo = photos.build_photo(job.id, processed, f"{phase.value}.jpg", phase, caption, taken_at, AUTHOR)
    storage.save(photo.original_key, processed.original)
    storage.save(photo.display_key, processed.display)
    storage.save(photo.thumb_key, processed.thumb)
    job.photos.append(photo)
