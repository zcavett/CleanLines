    
# CleanLines

Jobs, jobsite photos, estimates and invoicing for a 1-2 person contracting business. The job is the
hub everything relates to. Not a point-of-sale system, and not accounting: the books stay in
Wave/QuickBooks, fed by the CSV exports.

This is a POC that doubles as **teaching material for new developers** and may grow into a
production app. Write code a newcomer can follow: explicit and a little repetitive beats clever
and abstract. Comment the *why* and any concept a beginner wouldn't know (sessions, flush vs
commit, cascade, blueprints, `as_view`, `post_load`).

## Commands

```sh
.venv/bin/alembic upgrade head                            # create or update the database
.venv/bin/flask --app cleanlines.app seed-demo            # example data + demo login (empty database only)
.venv/bin/flask --app cleanlines.app create-user          # add a login; also: purge-photos
.venv/bin/python -m cleanlines.app                        # dev server on port 5001 (5000 is macOS AirPlay)
.venv/bin/python -W error::ResourceWarning -m unittest    # all tests; must stay warning-free
```

- Web page: http://127.0.0.1:5001/ · Swagger: http://127.0.0.1:5001/api/docs
- Python 3.14, deps in `requirements.txt` (Flask, Flask-Login, SQLAlchemy 2, Alembic, marshmallow 4, apispec,
  Pillow + pillow-heif).
- `DATABASE_URL` overrides the default SQLite file `instance/cleanlines.db`; `DATABASE_ECHO=true` logs SQL.
- Other settings: `SECRET_KEY`, `UPLOAD_FOLDER`, `HTTPS_ONLY=true` (production), `COMPANY_NAME`,
  `COMPANY_DETAILS`, `HOST=0.0.0.0` (try it from a phone on the same wifi; turns debug off). See `config.py`.
- The dev server auto-reloads, so it crashes mid-way through multi-file edits. Restart it afterwards.

## Layers

Each layer only calls the ones below it: `web → api → schemas, services → database`.

| Package | Job | Rules |
|---|---|---|
| `api/` | HTTP | One `Blueprint` per module; one explicit `MethodView` class per URL (`CustomerListAPI`, `CustomerAPI`), never shared generic CRUD views. Routes are added with `blueprint.add_url_rule(...)` at the bottom of the module. |
| `schemas/` | Marshalling | marshmallow. **All** incoming data goes through a schema: JSON bodies *and* query strings (`schema.load(request.args)`). Views never read raw `request.args` or JSON values. `@post_load` returns a model or a small request dataclass, not a dict. Exception: PATCH update schemas (e.g. `TaskUpdateSchema`) return a dict of only the fields sent. |
| `services/` | Business rules | Plain functions on models: no HTTP, JSON or commits. Pricing, invoicing and year-end totals live here. |
| `database/` | Data | `Database` (engine, session factory, `session()` = one transaction). Models are plain SQLAlchemy `DeclarativeBase` classes grouped as DDD aggregates (see `models/__init__.py`). One repository per aggregate root; repositories are the only code that queries, and they never commit. No Flask imports here; plain SQLAlchemy, not Flask-SQLAlchemy. |
| `storage.py` | Files | `LocalStorage` / `MemoryStorage` (tests), later R2. Same three methods each. File bytes never go in the database. |
| `web/` | Browser pages | Vanilla JS modules calling `/api`, no build step. `js/main.js` routes `#/jobs/3/photos` to a function in `js/views/`. No business rules, no database access, no summing money. Build elements with `el()`, never `innerHTML`. Choosing from a list that can grow (customers, catalog) uses the type-to-search `picker()`, not a `<select>`. |

## How a view is written

```python
thing = thing_schema.load(request.get_json())        # marshal input; ValidationError -> 400
with get_database().session() as session:            # commits on exit, rolls back on error
    OtherRepository(session).get(thing.other_id)      # NotFound -> 404
    ThingRepository(session).add(thing)
    return thing_schema.dump(thing), 201
```

- Optional bodies: `request.get_json() if request.content_length else {}`. Never `silent=True`.
- Child entities are reached through their root (`job.tasks`, `invoice.payments`); look them up with a service helper such as `find_task`.
- PUT goes through the repository's `replace()` (`session.merge`).
- Raise `cleanlines.errors.NotFound` for missing records (404) and `Conflict` when a business rule says no
  (409). `api/errors.py` maps exceptions to JSON errors.
- Anything worth seeing in a job's history: `record_job_event(session, job_id, "...")`.
- Every route needs a login unless it is in `PUBLIC_ENDPOINTS` (`api/session.py`).

## Money rules (services/billing.py)

- An approved estimate is locked. Later work is a change order, which belongs to the **job**.
- An invoice bills `billed_pct` of an estimate (deposits, progress) plus whole change orders. Non-void
  invoices can never bill more than 100% of an estimate.
- "Paid", "partial" and "overdue" are worked out from payments and the due date, never stored.
- Reports are cash basis: each payment counts in the year it arrived, split into revenue and sales tax.

## What a job needs next (services/workflow.py)

`next_step()` decides the one line shown on each job card and at the top of the job page: late, to_do or
waiting. New stages or rules belong there, not in JavaScript. Change a status only through
`jobs.change_status()`, which restarts the days-in-stage count.

## Subcontractors and the schedule (services/schedule.py)

- A work package is one part of a job, done by one subcontractor, by `own_crew`, or by nobody yet. `agreed_price` is
  our cost; never show it on anything the customer sees.
- planned -> asked -> confirmed -> done. Changing the dates or the company puts asked/confirmed back to planned.
- Paying a sub creates a job `Expense` with `work_package_id` set, so costs and year-end reports need no special case.
- Warnings (late, double booked, nobody on it, not confirmed, insurance) are worked out by `build_schedule()`, never
  stored. It needs all jobs, even to show one: a double booking is about two.
- `web/static/js/timeline.js` draws the swimlanes, for both the Schedule page and a job's Schedule tab. Text never
  leaves its bar: the days get as wide as the text needs and the chart scrolls sideways.

## Photos and receipts

- `Photo` is what the customer may see (gallery, printed report). `Receipt` belongs to an `Expense` and is private:
  never show one, or count it as a photo, on anything the customer sees.
- Save files before the row and delete them after the commit, so a row never points at a missing file.
- A receipt may be a PDF, which has no `thumb` or `display` copy.

## Adding an endpoint

1. Model change: edit `database/models/`, then `alembic revision --autogenerate -m "..."`, read the result, and
   `alembic upgrade head`. Add a repository method for any new query.
2. Schema in `schemas/` (with `@post_load`).
3. Business rule in `services/`.
4. `MethodView` class in an `api/` module, then `blueprint.add_url_rule(...)`.
5. New `api/` module: register it in `register_blueprints()` in `app.py` **and** add it to `DOCUMENTED_BLUEPRINTS` in `api/docs.py`.
6. Tests in the matching file: `test_services.py` (no DB), `test_database.py` (in-memory SQLite), `test_api.py` (test client with `TestConfig`).

## Gotchas

- **Swagger** is built from the YAML after `---` in each view method's docstring. YAML containing `{` or `:` must be single-quoted, e.g. `description: 'Send {"done": true}'`. Refer to schemas by class name (`schema: CustomerSchema`); query params use `- in: query` with `schema: XFilterSchema`.
- **IDs** are random UUIDs (`id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)`, `<uuid:thing_id>` in URLs,
  `fields.UUID` in schemas). Never sort by id: use `created_at`, `position` or `number`. People see `number`
  (Invoice #1001), which the repository gives out.
- **Money** is always `Decimal`: `Numeric(12, 2)` in the database, strings in JSON (`Money()` / `Percent()` in `schemas/fields.py`). Never floats.
- **Migrations:** a test fails if the models and `database/migrations/` disagree. Tests build tables with `create_tables()`.
- **Weak references:** a session does not keep objects alive. Put `job = repository.get(id)` in a variable before
  changing `job.photos`; chaining them raises `ObjectDereferencedError`.
- **Two kinds of time:** `taken_at` is local camera time from EXIF; other timestamps are UTC (`utc_now()`, `UtcDateTime`).
- marshmallow 4 validators must **raise** `ValidationError`; returning `False` does nothing.
- Column defaults in `mapped_column(default=...)` apply on INSERT only. Unsaved models built in services or tests need every value passed explicitly.
- Tests must close what they open: `app.extensions["database"].dispose()` in `tearDown`, and `with` around static-file responses.

## Git

- Remote is `origin` (github.com/zcavett/CleanLines), branch `main`. Credentials come from the `gh` CLI.
- `instance/`, `.venv/`, `.idea/`, `.mcp.json` and `.claude/settings.local.json` are ignored. Keep it that way.
