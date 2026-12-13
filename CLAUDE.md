    
# CleanLines

Job management, estimates and invoicing for a service business. Not a point-of-sale system.

This is a POC that doubles as **teaching material for new developers** and may grow into a
production app. Write code a newcomer can follow: explicit and a little repetitive beats clever
and abstract. Comment the *why* and any concept a beginner wouldn't know (sessions, flush vs
commit, cascade, blueprints, `as_view`, `post_load`).

## Commands

```sh
.venv/bin/python -m cleanlines.app                        # dev server on port 5001 (5000 is macOS AirPlay)
.venv/bin/python -W error::ResourceWarning -m unittest    # all tests; must stay warning-free
```

- Web page: http://127.0.0.1:5001/ · Swagger: http://127.0.0.1:5001/api/docs
- Python 3.14, deps in `requirements.txt` (Flask, SQLAlchemy 2, marshmallow 4, apispec).
- `DATABASE_URL` overrides the default SQLite file `instance/cleanlines.db`; `DATABASE_ECHO=true` logs SQL.
- The dev server auto-reloads, so it crashes mid-way through multi-file edits. Restart it afterwards.

## Layers

Each layer only calls the ones below it: `web → api → schemas, services → database`.

| Package | Job | Rules |
|---|---|---|
| `api/` | HTTP | One `Blueprint` per module; one explicit `MethodView` class per URL (`CustomerListAPI`, `CustomerAPI`), never shared generic CRUD views. Routes are added with `blueprint.add_url_rule(...)` at the bottom of the module. |
| `schemas/` | Marshalling | marshmallow. **All** incoming data goes through a schema: JSON bodies *and* query strings (`schema.load(request.args)`). Views never read raw `request.args` or JSON values. `@post_load` returns a model or a small request dataclass, not a dict. Exception: PATCH update schemas (e.g. `TaskUpdateSchema`) return a dict of only the fields sent. |
| `services/` | Business rules | Plain functions on models: no HTTP, JSON or commits. Pricing, invoicing and year-end totals live here. |
| `database/` | Data | `Database` (engine, session factory, `session()` = one transaction). Models are plain SQLAlchemy `DeclarativeBase` classes grouped as DDD aggregates (see `models/__init__.py`). One repository per aggregate root; repositories are the only code that queries, and they never commit. No Flask imports here; plain SQLAlchemy, not Flask-SQLAlchemy. |
| `web/` | Browser page | Vanilla HTML/CSS/JS calling `/api`. No business rules, no database access. Insert text with `textContent`, never `innerHTML`. |

## How a view is written

```python
thing = thing_schema.load(request.get_json())        # marshal input; ValidationError -> 400
with get_database().session() as session:            # commits on exit, rolls back on error
    OtherRepository(session).get(thing.other_id)      # NotFound -> 404
    ThingRepository(session).add(thing)
    return thing_schema.dump(thing), 201
```

- Optional bodies: `request.get_json() if request.content_length else {}`. Never `silent=True`.
- Child entities are reached through their root (`job.tasks`, `invoice.change_orders`); look them up with a service helper such as `find_task`.
- PUT goes through the repository's `replace()` (`session.merge`).
- Raise `cleanlines.errors.NotFound` for missing records. `api/errors.py` maps exceptions to JSON errors.

## Adding an endpoint

1. Model change: edit `database/models/`, plus a repository method for any new query.
2. Schema in `schemas/` (with `@post_load`).
3. Business rule in `services/`.
4. `MethodView` class in an `api/` module, then `blueprint.add_url_rule(...)`.
5. New `api/` module: register it in `register_blueprints()` in `app.py` **and** add it to `DOCUMENTED_BLUEPRINTS` in `api/docs.py`.
6. Tests in the matching file: `test_services.py` (no DB), `test_database.py` (in-memory SQLite), `test_api.py` (test client with `TestConfig`).

## Gotchas

- **Swagger** is built from the YAML after `---` in each view method's docstring. YAML containing `{` or `:` must be single-quoted, e.g. `description: 'Send {"done": true}'`. Refer to schemas by class name (`schema: CustomerSchema`); query params use `- in: query` with `schema: XFilterSchema`.
- **Money** is always `Decimal`: `Numeric(12, 2)` in the database, strings in JSON (`Money()` / `Percent()` in `schemas/fields.py`). Never floats.
- **No migrations yet.** Changing a model means deleting `instance/cleanlines.db`, which holds real data, so ask first. Add Alembic before production.
- Column defaults in `mapped_column(default=...)` apply on INSERT only. Unsaved models built in services or tests need every value passed explicitly.
- Tests must close what they open: `app.extensions["database"].dispose()` in `tearDown`, and `with` around static-file responses.

## Git

- Remote is `origin` (github.com/zcavett/CleanLines), branch `main`. Credentials come from the `gh` CLI.
- `instance/`, `.venv/`, `.idea/`, `.mcp.json` and `.claude/settings.local.json` are ignored. Keep it that way.
