# CleanLines

Jobs, jobsite photos, estimates and invoicing for a small contracting business, in one place.
A proof of concept written to be read: each layer has one job, and the comments explain why.

## Run it

```sh
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/alembic upgrade head                        # create the database
.venv/bin/flask --app cleanlines.app seed-demo        # example data; prints a demo login
.venv/bin/python -m cleanlines.app                    # http://127.0.0.1:5001
.venv/bin/python -m unittest                          # tests
```

To start with your own data, skip `seed-demo` and run `.venv/bin/flask --app cleanlines.app create-user`.
API docs are at http://127.0.0.1:5001/api/docs (log in first).

Set `DATABASE_URL` to use another database (default: SQLite in `instance/cleanlines.db`),
and `DATABASE_ECHO=true` to print every SQL statement. `COMPANY_NAME` and `COMPANY_DETAILS` appear on
printed estimates and invoices. All settings are in `cleanlines/config.py`.

## How a job flows

```
lead -> estimate -> approved -> deposit invoice -> photos, tasks, expenses, change orders
     -> progress or final invoice -> payments -> closed
```

## Layers

```
cleanlines/
  app.py            create_app(): settings -> database, storage -> login -> routes -> errors
  config.py         Config / TestConfig
  errors.py         NotFound, Conflict: shared by every layer
  storage.py        Where photo files are kept (the database only holds their names)
  commands.py       create-user, purge-photos, seed-demo

  api/              HTTP. One Blueprint per module, MethodView classes, routes added at the bottom
  schemas/          Marshalling. marshmallow schemas: JSON in (load + validate), JSON out (dump)
  services/         Business rules: pricing, invoicing, year-end totals. Plain functions on models
  database/
    database.py     Database: engine, session factory, session() = one transaction
    models/         SQLAlchemy tables, grouped into aggregates (see models/__init__.py)
    repositories/   One per aggregate root. The only code that queries the database
    migrations/     Alembic scripts that create and change the tables
  web/              Browser pages: plain JavaScript modules that call the API
```

Each layer only calls the ones below it: `web -> api -> schemas, services -> database`.

## One request, step by step

`POST /api/customers` with `{"name": "Pat"}`:

1. `app.py` registered `api/customers.py`'s blueprint at `/api/customers`, so Flask routes the
   request to `CustomerListAPI.post`.
2. `CustomerSchema().load(...)` validates the JSON and builds a `Customer`. Bad input raises `ValidationError` -> 400.
3. `with get_database().session() as session:` opens a transaction.
4. `CustomerRepository(session).add(customer)` inserts the row and fills in its id.
5. `CustomerSchema().dump(customer)` builds the response; leaving the `with` block commits.

## Adding an endpoint

1. Model change? Edit `database/models/`, run `.venv/bin/alembic revision --autogenerate -m "what changed"`,
   read the new file in `database/migrations/versions/`, then `.venv/bin/alembic upgrade head`.
   Add a repository method if you need a new query.
2. Add or extend a schema in `schemas/`.
3. Put any business rule in `services/`.
4. Add a MethodView class in an `api/` module, and `blueprint.add_url_rule(...)` it.
5. New `api/` module? Register its blueprint in `register_blueprints()` in `app.py`,
   and add its name to `DOCUMENTED_BLUEPRINTS` in `api/docs.py`.
