"""Swagger docs, mounted at /api: the OpenAPI spec at /api/openapi.json and Swagger UI at /api/docs.

The spec is built from two sources, so it stays in step with the code:
  - the app's registered routes (paths, HTTP methods, path parameters), and
  - the YAML after "---" in each view method's docstring (summary, request and response bodies).
Schema names in that YAML, such as "CustomerSchema", are converted from the marshmallow
classes by apispec's MarshmallowPlugin.
"""
import re

from apispec import APISpec, yaml_utils
from apispec.ext.marshmallow import MarshmallowPlugin
from flask import Blueprint, Flask, current_app, url_for
from flask.views import MethodView

blueprint = Blueprint("docs", __name__)

# Blueprints whose routes are documented. Matches the API blueprints registered in app.py.
DOCUMENTED_BLUEPRINTS = (
    "session", "dashboard", "customers", "catalog", "jobs", "photos", "change_orders", "estimates", "invoices",
    "people", "receipts", "reports", "schedule", "subcontractors", "work_packages",
)


def build_spec(app: Flask) -> dict:
    spec = APISpec(
        title="CleanLines API",
        version="0.2.0",
        openapi_version="3.0.3",
        plugins=[MarshmallowPlugin()],
    )
    for rule in app.url_map.iter_rules():
        blueprint_name = rule.endpoint.split(".")[0]
        if blueprint_name not in DOCUMENTED_BLUEPRINTS:
            continue

        view_class = app.view_functions[rule.endpoint].view_class
        operations = {}
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            view_method = getattr(view_class, method.lower())
            operation = yaml_utils.load_yaml_from_docstring(view_method.__doc__) or {}
            operation.setdefault("tags", [blueprint_name])
            for response in operation.get("responses", {}).values():
                response.setdefault("description", "OK")
            operations[method.lower()] = operation

        # Flask writes path parameters as <uuid:customer_id>; OpenAPI wants {customer_id}.
        path = re.sub(r"<(?:[^:<>]+:)?(\w+)>", r"{\1}", rule.rule)
        parameters = []
        for converter, name in re.findall(r"<(?:([^:<>]+):)?(\w+)>", rule.rule):
            if converter == "uuid":
                schema = {"type": "string", "format": "uuid"}
            elif converter.startswith("int"):
                schema = {"type": "integer"}
            else:
                schema = {"type": "string"}
            parameters.append({"in": "path", "name": name, "required": True, "schema": schema})
        spec.path(path=path, operations=operations, parameters=parameters)
    return spec.to_dict()


class OpenAPISpecAPI(MethodView):
    def get(self):
        return build_spec(current_app)


class SwaggerUIAPI(MethodView):
    """An HTML page that loads Swagger UI from a CDN and points it at our spec."""

    def get(self):
        spec_url = url_for("docs.openapi_spec")
        html = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>CleanLines API</title>
  <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css">
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script>SwaggerUIBundle({{url: "{spec_url}", dom_id: "#swagger-ui"}});</script>
</body>
</html>"""
        return html, 200, {"Content-Type": "text/html"}


blueprint.add_url_rule("/openapi.json", view_func=OpenAPISpecAPI.as_view("openapi_spec"))
blueprint.add_url_rule("/docs", view_func=SwaggerUIAPI.as_view("swagger_ui"))
