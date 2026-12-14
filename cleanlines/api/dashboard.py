"""The dashboard endpoint, mounted at /api/dashboard."""
from datetime import date

from flask import Blueprint
from flask.views import MethodView

from cleanlines.database.repositories import EstimateRepository, InvoiceRepository, JobRepository
from cleanlines.schemas import DashboardSchema
from cleanlines.services import reports

from .dependencies import get_database

blueprint = Blueprint("dashboard", __name__)

dashboard_schema = DashboardSchema()


class DashboardAPI(MethodView):
    """/api/dashboard"""

    def get(self):
        """
        ---
        summary: What needs attention today
        responses:
          200:
            content:
              application/json:
                schema: DashboardSchema
        """
        with get_database().session() as session:
            jobs = JobRepository(session)
            dashboard = reports.dashboard(
                today=date.today(),
                jobs=jobs.list(),
                estimates=EstimateRepository(session).list(),
                invoices=InvoiceRepository(session).list(),
                tasks=jobs.list_open_tasks(limit=10),
                photos=jobs.list_recent_photos(limit=8),
            )
            return dashboard_schema.dump(dashboard)


blueprint.add_url_rule("", view_func=DashboardAPI.as_view("dashboard"))
