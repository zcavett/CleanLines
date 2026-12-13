"""CleanLines: job management, estimates and invoicing for a service business.

Layers, from the outside in (each one only calls the layers below it):

    api/        HTTP. Flask MethodView classes. Turns requests into calls and results into responses.
    schemas/    Marshalling. Validates incoming JSON and converts models to and from JSON.
    services/   Business rules: pricing, turning an estimate into an invoice, year-end totals.
    database/   Working with data: the Database class (connections, sessions, transactions),
                the table models, and a repository per aggregate for reading and saving them.

Not a point-of-sale system.
"""
