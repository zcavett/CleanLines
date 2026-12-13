"""The application factory: builds and wires up the Flask app.

Run the dev server:   python -m cleanlines.app
    web page:  http://127.0.0.1:5001/
    API docs:  http://127.0.0.1:5001/api/docs

create_app() runs in four steps. Reading it top to bottom shows everything the app is made of.
"""
import os

from flask import Flask

from cleanlines.api import catalog, customers, docs, estimates, invoices, jobs, reports
from cleanlines.api.errors import register_error_handlers
from cleanlines.web import pages
from cleanlines.config import INSTANCE_FOLDER, Config
from cleanlines.database import Database


def create_app(config_class: type[Config] = Config) -> Flask:
    app = Flask(__name__, instance_path=INSTANCE_FOLDER)

    # 1. Settings: copies the UPPERCASE attributes of the config class into app.config.
    app.config.from_object(config_class)

    # 2. Database: one Database (engine + session factory) for the whole app.
    #    Views reach it through api.dependencies.get_database().
    os.makedirs(app.instance_path, exist_ok=True)  # where the SQLite file lives
    database = Database(app.config["DATABASE_URL"], echo=app.config["DATABASE_ECHO"])
    database.create_tables()
    app.extensions["database"] = database

    # 3. Routes: see register_blueprints below.
    register_blueprints(app)

    # 4. Errors: turn exceptions into JSON responses (404, 400, ...).
    register_error_handlers(app)

    return app


def register_blueprints(app: Flask) -> None:
    """Mount each API module's routes under its URL prefix.

    Each module in cleanlines/api/ defines a Blueprint and adds its routes to it.
    A blueprint's routes do not exist until it is registered here. The url_prefix is put in
    front of every route in the blueprint, e.g. customers' "/<int:customer_id>" becomes
    "/api/customers/<customer_id>". To add a new API module, create it and register it here.
    """
    app.register_blueprint(customers.blueprint, url_prefix="/api/customers")
    app.register_blueprint(catalog.blueprint, url_prefix="/api/catalog")
    app.register_blueprint(jobs.blueprint, url_prefix="/api/jobs")
    app.register_blueprint(estimates.blueprint, url_prefix="/api/estimates")
    app.register_blueprint(invoices.blueprint, url_prefix="/api/invoices")
    app.register_blueprint(reports.blueprint, url_prefix="/api/reports")
    app.register_blueprint(docs.blueprint, url_prefix="/api")  # /api/docs and /api/openapi.json

    # The web page. No prefix, so its "/" route is the site's home page.
    app.register_blueprint(pages.blueprint)


if __name__ == "__main__":
    # debug=True reloads the server when code changes and shows detailed errors.
    # Port 5001 because macOS uses 5000 for AirPlay Receiver.
    create_app().run(debug=True, port=5001)
