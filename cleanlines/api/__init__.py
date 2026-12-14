"""The API layer: HTTP endpoints built from Flask MethodView classes.

How a module here becomes reachable routes (follow it in this order):

  1. Each module creates a Blueprint, a named group of routes:
         blueprint = Blueprint("customers", __name__)

  2. It defines MethodView classes. Flask calls the method named after the HTTP verb:
     a GET request runs .get(), a POST runs .post(), and so on. A verb with no method
     gets a 405 Method Not Allowed automatically.

  3. At the bottom of the module, each class is attached to a URL on the blueprint:
         blueprint.add_url_rule("/<uuid:customer_id>", view_func=CustomerAPI.as_view("customer"))
     as_view("customer") turns the class into a view function named "customer".
     <uuid:customer_id> captures that part of the URL, converts it to a UUID and passes it in.

  4. cleanlines/app.py registers each blueprint with a URL prefix:
         app.register_blueprint(customers.blueprint, url_prefix="/api/customers")
     Only then do the routes exist. "/<uuid:customer_id>" becomes "/api/customers/<customer_id>",
     and the endpoint name becomes "customers.customer" (blueprint name + view name).

Inside a view, the work always follows the same steps:
    schema.load(request JSON or query string)   marshal the input into a model or request object
    -> open a session -> repository / services -> schema.dump(result)
Views never read request.args or request.get_json() values directly; they go through a schema.

The YAML after "---" in each method's docstring describes the endpoint for Swagger (see docs.py).
"""
