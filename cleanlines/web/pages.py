"""Routes for the web pages, registered at "/" in app.py."""
from uuid import UUID

from flask import Blueprint, current_app, render_template
from flask.views import MethodView

# template_folder and static_folder are relative to this file. static_url_path is where the
# browser fetches them: static/style.css is served at /web/static/style.css.
blueprint = Blueprint(
    "web", __name__,
    template_folder="templates",
    static_folder="static",
    static_url_path="/web/static",
)


class HomePage(MethodView):
    """/ : the whole app on one page. JavaScript loads the data from the API."""

    def get(self):
        # render_template looks in templates/ and fills in {{ ... }} placeholders.
        return render_template("index.html")


class LoginPage(MethodView):
    """/login : the only page visible without logging in."""

    def get(self):
        return render_template("login.html")


class PrintPage(MethodView):
    """/print/estimate/3 : a clean page to print or save as a PDF for the customer.

    Like the home page, it is an empty frame that JavaScript (print.js) fills in from the API.
    """

    def get(self, kind: str, record_id: UUID):
        return render_template(
            "print.html", kind=kind, record_id=record_id,
            company_name=current_app.config["COMPANY_NAME"], company_details=current_app.config["COMPANY_DETAILS"],
        )


blueprint.add_url_rule("/", view_func=HomePage.as_view("home"))
blueprint.add_url_rule("/login", view_func=LoginPage.as_view("login"))
blueprint.add_url_rule(
    "/print/<any(estimate, invoice, photos, change_order):kind>/<uuid:record_id>", view_func=PrintPage.as_view("print")
)
