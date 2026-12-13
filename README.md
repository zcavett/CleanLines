# CleanLines

Job management, estimates and invoicing for a service business (not a point-of-sale system).
A proof of concept written to be read: each layer has one job, and the comments explain why.

## Run it

```sh
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m cleanlines.app          # http://127.0.0.1:5001/api/docs
.venv/bin/python -m unittest                # tests
```

Set `DATABASE_URL` to use another database (default: SQLite in `instance/cleanlines.db`),
and `DATABASE_ECHO=true` to print every SQL statement.

## Layers

```
cleanlines/
  app.py            create_app(): settings -> database -> routes -> error handlers
  config.py         Config / TestConfig
  errors.py         NotFound, shared by every layer

  api/              HTTP. One Blueprint per module, MethodView classes, routes added at the bottom
  schemas/          Marshalling. marshmallow schemas: JSON in (load + validate), JSON out (dump)
  services/         Business rules: pricing, invoicing, year-end totals. Plain functions on models
  database/
    database.py     Database: engine, session factory, session() = one transaction
    models/         SQLAlchemy tables, grouped into aggregates (see models/__init__.py)
    repositories/   One per aggregate root. The only code that queries the database
```

Each layer only calls the ones below it: `api -> schemas, services -> database`.

## One request, step by step

`POST /api/customers` with `{"name": "Pat"}`:

1. `app.py` registered `api/customers.py`'s blueprint at `/api/customers`, so Flask routes the
   request to `CustomerListAPI.post`.
2. `CustomerSchema().load(...)` validates the JSON. Bad input raises `ValidationError` -> 400.
3. `with get_database().session() as session:` opens a transaction.
4. `CustomerRepository(session).add(Customer(**data))` inserts the row and fills in its id.
5. `CustomerSchema().dump(customer)` builds the response; leaving the `with` block commits.

## Adding an endpoint

1. Model change? Edit `database/models/`, plus a repository method if it needs a new query.
   (No migrations yet: delete `instance/cleanlines.db` to rebuild tables. Add Alembic before production.)
2. Add or extend a schema in `schemas/`.
3. Put any business rule in `services/`.
4. Add a MethodView class in an `api/` module, and `blueprint.add_url_rule(...)` it.
5. New `api/` module? Register its blueprint in `register_blueprints()` in `app.py`,
   and add its name to `DOCUMENTED_BLUEPRINTS` in `api/docs.py`.
