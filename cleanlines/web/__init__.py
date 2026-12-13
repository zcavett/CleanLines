"""The web layer: a browser page for working with the data.

The page is plain HTML plus JavaScript (static/app.js) that calls the JSON API under /api.
It holds no business rules and never touches the database; it is just another API client,
the same as Swagger or a future mobile app. Validation errors shown on the page come
straight from the API's schemas.
"""
