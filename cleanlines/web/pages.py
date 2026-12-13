"""Routes for the web pages, registered at "/" in app.py."""
from flask import Blueprint, render_template
from flask.views import MethodView

# template_folder and static_folder are relative to this file. static_url_path is where the
# browser fetches them: static/app.js is served at /web/static/app.js.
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


blueprint.add_url_rule("/", view_func=HomePage.as_view("home"))
