"""The application factory: builds and wires up the Flask app.

Create the database:  alembic upgrade head
Add a login:          flask --app cleanlines.app create-user
Run the dev server:   python -m cleanlines.app
    web page:  http://127.0.0.1:5001/
    API docs:  http://127.0.0.1:5001/api/docs

create_app() runs in six steps. Reading it top to bottom shows everything the app is made of.
"""
import os
import secrets

from flask import Flask

from cleanlines.api import (
    catalog, change_orders, customers, dashboard, docs, estimates, invoices, jobs, people, photos,
    receipts, reports, schedule, session, subcontractors, work_packages,
)
from cleanlines.api.errors import register_error_handlers
from cleanlines.commands import register_commands
from cleanlines.config import INSTANCE_FOLDER, Config
from cleanlines.database import Database
from cleanlines.storage import LocalStorage, MemoryStorage
from cleanlines.web import pages


def create_app(config_class: type[Config] = Config) -> Flask:
    app = Flask(__name__, instance_path=INSTANCE_FOLDER)

    # 1. Settings: copies the UPPERCASE attributes of the config class into app.config.
    app.config.from_object(config_class)
    os.makedirs(app.instance_path, exist_ok=True)  # where the SQLite file, photos and secret key live
    if not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = load_or_create_secret_key(os.path.join(app.instance_path, "secret_key"))

    # 2. Database and file storage: one of each for the whole app.
    #    Views reach them through api/dependencies.py. The tables are created by Alembic.
    app.extensions["database"] = Database(app.config["DATABASE_URL"], echo=app.config["DATABASE_ECHO"])
    if app.config["UPLOAD_FOLDER"] is None:
        app.extensions["storage"] = MemoryStorage()
    else:
        app.extensions["storage"] = LocalStorage(app.config["UPLOAD_FOLDER"])

    # 3. Login: every route needs one, apart from a short public list.
    session.set_up_login(app)

    # 4. Routes: see register_blueprints below.
    register_blueprints(app)

    # 5. Errors: turn exceptions into JSON responses (404, 400, ...).
    register_error_handlers(app)

    # 6. Terminal commands, such as "flask create-user".
    register_commands(app)

    return app


def load_or_create_secret_key(path: str) -> str:
    """Reuse the saved key, because a new one on every start would log everybody out."""
    if not os.path.exists(path):
        # 0o600 means only this computer user can read the file.
        with open(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600), "w") as file:
            file.write(secrets.token_hex(32))
    with open(path) as file:
        return file.read()


def register_blueprints(app: Flask) -> None:
    """Mount each API module's routes under its URL prefix.

    Each module in cleanlines/api/ defines a Blueprint and adds its routes to it.
    A blueprint's routes do not exist until it is registered here. The url_prefix is put in
    front of every route in the blueprint, e.g. customers' "/<uuid:customer_id>" becomes
    "/api/customers/<customer_id>". To add a new API module, create it and register it here.
    """
    app.register_blueprint(session.blueprint, url_prefix="/api/session")
    app.register_blueprint(dashboard.blueprint, url_prefix="/api/dashboard")
    app.register_blueprint(customers.blueprint, url_prefix="/api/customers")
    app.register_blueprint(catalog.blueprint, url_prefix="/api/catalog")
    app.register_blueprint(jobs.blueprint, url_prefix="/api/jobs")
    app.register_blueprint(people.blueprint, url_prefix="/api/people")
    app.register_blueprint(photos.blueprint, url_prefix="/api/jobs")  # /api/jobs/<id>/photos
    app.register_blueprint(receipts.blueprint, url_prefix="/api/jobs")  # /api/jobs/<id>/expenses/<id>/receipts
    app.register_blueprint(change_orders.blueprint, url_prefix="/api/jobs")  # /api/jobs/<id>/change-orders
    app.register_blueprint(work_packages.blueprint, url_prefix="/api/jobs")  # /api/jobs/<id>/work-packages
    app.register_blueprint(subcontractors.blueprint, url_prefix="/api/subcontractors")
    app.register_blueprint(schedule.blueprint, url_prefix="/api/schedule")
    app.register_blueprint(estimates.blueprint, url_prefix="/api/estimates")
    app.register_blueprint(invoices.blueprint, url_prefix="/api/invoices")
    app.register_blueprint(reports.blueprint, url_prefix="/api/reports")
    app.register_blueprint(docs.blueprint, url_prefix="/api")  # /api/docs and /api/openapi.json

    # The web page. No prefix, so its "/" route is the site's home page.
    app.register_blueprint(pages.blueprint)


if __name__ == "__main__":
    # Port 5001 because macOS uses 5000 for AirPlay Receiver.
    #
    # 127.0.0.1 means only this computer can connect. HOST=0.0.0.0 lets a phone on the same wifi
    # try it. debug=True reloads the server when code changes, but its error page can run code on
    # this computer, so it is switched off whenever other devices can connect.
    host = os.environ.get("HOST", "127.0.0.1")
    create_app().run(host=host, port=5001, debug=host == "127.0.0.1")
