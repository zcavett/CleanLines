"""Report endpoints, mounted at /api/reports."""
from flask import Blueprint
from flask.views import MethodView

from cleanlines.database.repositories import InvoiceRepository, JobRepository
from cleanlines.schemas import YearEndSummarySchema
from cleanlines.services import reports

from .dependencies import get_database

blueprint = Blueprint("reports", __name__)

year_end_summary_schema = YearEndSummarySchema()


class YearEndReportAPI(MethodView):
    """/api/reports/year-end/<year>"""

    def get(self, year: int):
        """
        ---
        summary: End-of-year totals for taxes
        description: Revenue and sales tax from invoices paid that year, and expenses from every job.
        responses:
          200:
            content:
              application/json:
                schema: YearEndSummarySchema
        """
        with get_database().session() as session:
            paid_invoices = InvoiceRepository(session).list_paid_in_year(year)
            expenses = JobRepository(session).list_expenses_in_year(year)
            summary = reports.year_end_summary(year, paid_invoices, expenses)
            return year_end_summary_schema.dump(summary)


blueprint.add_url_rule("/year-end/<int:year>", view_func=YearEndReportAPI.as_view("year_end"))
