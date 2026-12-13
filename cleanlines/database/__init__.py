"""The database layer: everything about storing and loading data.

    database.py      Database: one engine (connection pool) and a factory for sessions.
    models/          Table definitions. Each class is one table; each instance is one row.
    repositories/    One class per aggregate with the queries the app needs.

Nothing in here knows about Flask or HTTP, so it can be reused by scripts, workers or tests.
"""
from .database import Database
