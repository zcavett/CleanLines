# CleanLines

Jobs, jobsite photos, estimates, invoicing and subcontractor scheduling for a small contracting
business, in one place. It is not accounting software: the books stay in Wave or QuickBooks, fed by CSV exports.

A proof of concept written to be read: each layer has one job, and the comments explain why.

## What it does

- **Jobs:** a board of every job by stage, each showing the one thing it needs next. Tasks, expenses and history.
- **Receipts:** a photo or PDF attached to each expense, and a list of which expenses have none.
- **Photos:** taken on site or uploaded, including iPhone HEIC files.
- **Estimates and invoices:** deposits, progress billing and payments, with pages to print.
- **Change orders:** numbered, with the new contract total and finish date. The customer signs on the screen, or
  you record who said yes and how. Credits for work taken out too.
- **Subcontractors:** who does which part of a job, what they charge, and their insurance and W-9.
- **Schedule:** one row per company, for a single job or for all of them, with warnings such as double bookings.
- **Customers:** contact details, and whether they prefer a call, a text or an email. Subcontractors have this too.
- **Year-end:** income, sales tax and costs, with CSV exports.

What is planned next is in [TODO.md](TODO.md).

## Run it

There are two ways. Use **Python** to change the code: the server reloads when you save a file.
Use **Docker** to run the app the way a server would, without installing Python or any packages.
Each way keeps its own data, so what you enter in one does not appear in the other.

### With Python

Needs Python 3.14. From the project folder:

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/alembic upgrade head                        # create the database
.venv/bin/flask --app cleanlines.app seed-demo        # example data; prints a demo login
.venv/bin/python -m cleanlines.app                    # http://127.0.0.1:5001
```

To start with your own data, skip `seed-demo` and run `.venv/bin/flask --app cleanlines.app create-user`.

Run the tests with `.venv/bin/python -m unittest`.

After every `git pull`, install any new packages and update the database. Your data is kept:

```sh
.venv/bin/pip install -r requirements.txt
.venv/bin/alembic upgrade head
```

### With Docker

**1. Install Docker.** On a Mac, [Docker Desktop](https://docs.docker.com/desktop/) works, or the smaller Colima:

```sh
brew install colima docker docker-compose docker-buildx
colima start                                          # again after each restart of the Mac
```

If `docker compose` is then an unknown command, do what `brew info docker-compose` says under "Caveats".
On Ubuntu, follow [Docker's instructions](https://docs.docker.com/engine/install/ubuntu/).

**2. Start the app.** From the project folder:

```sh
docker compose up -d --build                          # http://127.0.0.1:8000
```

**3. Add a login.** Pick one:

```sh
docker compose exec app flask --app cleanlines.app create-user    # start with your own data
docker compose exec app flask --app cleanlines.app seed-demo      # example data; prints a demo login
```

Everyday commands:

| To do this | Run |
|---|---|
| Update after a `git pull` or a code change | `docker compose up -d --build` |
| See the logs | `docker compose logs -f` |
| Stop | `docker compose down` |
| Start again | `docker compose up -d` |

There is no separate database step: the container runs `alembic upgrade head` each time it starts.

**Where the data is.** The database, photos and secret key are in a Docker volume, outside the container.
Updating or stopping the app keeps them. **`docker compose down -v` deletes them for good.**

**Back up** by copying them out while the app is stopped, so that nothing changes half way:

```sh
docker compose stop
docker compose cp app:/app/instance ../cleanlines-backup-$(date +%Y-%m-%d)
docker compose start
```

Keep the copy on another computer. It holds customer details and the key that signs logins, so keep it private.

**How it works.** `Dockerfile` builds the image, `.dockerignore` lists what stays out of it, and
`compose.yaml` runs it. The comments in each explain every step.

**Not ready for the public internet yet.** The app only accepts connections from the computer it runs on.
Before that changes it needs https, a limit on login attempts and automatic backups. Never use the demo
login on a public server: its password is in this repository.

## Settings

Settings are environment variables. With Python, put them in front of the command:
`COMPANY_NAME="Smith Tile" .venv/bin/python -m cleanlines.app`. With Docker, write them in a file named
`.env` next to `compose.yaml`, one `NAME=value` per line, then run `docker compose up -d`.

| Setting | What it does | With Docker |
|---|---|---|
| `COMPANY_NAME`, `COMPANY_DETAILS` | Printed at the top of estimates and invoices | yes |
| `HTTPS_ONLY` | `true` sends the login cookie over https only. Logging in over plain http then stops working | yes |
| `TZ` | Time zone that decides when "today" starts, such as `America/Chicago` (the default in Docker) | yes |
| `DATABASE_URL` | Another database. Default: SQLite in `instance/cleanlines.db` | no |
| `DATABASE_ECHO` | `true` prints every SQL statement | no |
| `UPLOAD_FOLDER` | Where photos are kept. Default: `instance/uploads` | no |
| `SECRET_KEY` | Signs the login cookie. Default: a random one, kept in `instance/secret_key` | no |
| `HOST` | `0.0.0.0` lets a phone on the same wifi open the development server | no |

"No" means `compose.yaml` does not pass it on; add it under `environment` there if you need it.
See `cleanlines/config.py` for more.

API docs are at `/api/docs` on either address (log in first).

## How a job flows

```
lead -> estimate -> approved -> deposit invoice
     -> photos, tasks, expenses, change orders, subcontractors' work
     -> progress or final invoice -> payments -> closed

change order: draft -> sent -> approved, perhaps signed -> on an invoice     (or declined)
```

## Design

What talks to what. Every request goes down through the layers, and each layer only knows the ones below it.

```mermaid
flowchart TB
    browser["Phone or computer<br/>web page in plain JavaScript"]
    subgraph app["CleanLines: one Python app, or one Docker container"]
        web["web/<br/>the page itself"]
        api["api/<br/>web addresses, login check"]
        schemas["schemas/<br/>checks what comes in, shapes what goes out"]
        services["services/<br/>business rules: prices, billing, schedule"]
        repos["database/<br/>tables and queries"]
        storage["storage.py<br/>saves and reads files"]
    end
    db[("SQLite database<br/>records")]
    files[("Folder of files<br/>photos, receipts, signatures")]

    browser -->|"loads the page"| web
    browser -->|"JSON and photos, at /api"| api
    api --> schemas
    api --> services
    api --> repos
    api --> storage
    services --> repos
    repos --> db
    storage --> files
```

What the app keeps. The job is the hub: nearly everything belongs to one.

```mermaid
erDiagram
    CUSTOMER ||--o{ JOB : "has"
    JOB |o--o{ ESTIMATE : "is priced by"
    JOB ||--o{ CHANGE_ORDER : "changes through"
    JOB |o--o{ INVOICE : "is billed by"
    ESTIMATE |o--o{ INVOICE : "billed in parts"
    INVOICE |o--o{ CHANGE_ORDER : "bills"
    INVOICE ||--o{ PAYMENT : "is paid by"
    JOB ||--o{ WORK_PACKAGE : "is split into"
    SUBCONTRACTOR |o--o{ WORK_PACKAGE : "does"
    WORK_PACKAGE |o--o{ EXPENSE : "is paid through"
    JOB ||--o{ EXPENSE : "costs"
    EXPENSE ||--o{ RECEIPT : "is proved by"
    JOB ||--o{ PHOTO : "shows"
    JOB ||--o{ TASK : "needs"
    JOB ||--o{ ACTIVITY : "remembers"
```

Left out to keep it readable: the priced lines on estimates, change orders and invoices, the catalog they can be
copied from, and the users who log in.

## Layers

```
cleanlines/
  app.py            create_app(): settings -> database, storage -> login -> routes -> errors
  config.py         Config / TestConfig
  errors.py         NotFound, Conflict: shared by every layer
  storage.py        Where photos, receipts and signatures are kept (the database only holds their names)
  commands.py       create-user, purge-photos, seed-demo

  api/              HTTP. One Blueprint per module, MethodView classes, routes added at the bottom
  schemas/          Marshalling. marshmallow schemas: JSON in (load + validate), JSON out (dump)
  services/         Business rules: pricing, invoicing, schedule, next step, year-end totals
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
