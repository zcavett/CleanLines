"""Report endpoints, mounted at /api/reports."""
from flask import Blueprint, Response
from flask.views import MethodView

from cleanlines.database.repositories import CustomerRepository, InvoiceRepository, JobRepository, SubcontractorRepository
from cleanlines.schemas import YearEndSummarySchema
from cleanlines.services import reports

from .dependencies import get_database

blueprint = Blueprint("reports", __name__)

year_end_summary_schema = YearEndSummarySchema()


def csv_download(text: str, filename: str) -> Response:
    """Content-Disposition: attachment makes the browser save the file instead of showing it."""
    return Response(
        text, content_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class YearEndReportAPI(MethodView):
    """/api/reports/year-end/<year>"""

    def get(self, year: int):
        """
        ---
        summary: End-of-year totals for taxes
        description: Revenue and sales tax from payments received that year, and expenses from every job.
        responses:
          200:
            content:
              application/json:
                schema: YearEndSummarySchema
        """
        with get_database().session() as session:
            invoices = InvoiceRepository(session).list_paid_in_year(year)
            expenses = JobRepository(session).list_expenses_in_year(year)
            return year_end_summary_schema.dump(reports.year_end_summary(year, invoices, expenses))


class PaymentsExportAPI(MethodView):
    """/api/reports/payments/<year>.csv"""

    def get(self, year: int):
        """
        ---
        summary: Every payment received in a year, as a spreadsheet
        responses:
          200:
            content:
              text/csv: {}
        """
        with get_database().session() as session:
            invoices = InvoiceRepository(session).list_paid_in_year(year)
            text = reports.payments_csv(year, invoices, CustomerRepository(session).list())
        return csv_download(text, f"payments-{year}.csv")


class ExpensesExportAPI(MethodView):
    """/api/reports/expenses/<year>.csv"""

    def get(self, year: int):
        """
        ---
        summary: Every expense in a year, as a spreadsheet
        responses:
          200:
            content:
              text/csv: {}
        """
        with get_database().session() as session:
            repository = JobRepository(session)
            text = reports.expenses_csv(repository.list_expenses_in_year(year), repository.list())
        return csv_download(text, f"expenses-{year}.csv")


class SubcontractorsExportAPI(MethodView):
    """/api/reports/subcontractors/<year>.csv"""

    def get(self, year: int):
        """
        ---
        summary: What each subcontractor was paid in a year, as a spreadsheet
        responses:
          200:
            content:
              text/csv: {}
        """
        with get_database().session() as session:
            repository = JobRepository(session)
            text = reports.subcontractors_csv(
                repository.list_expenses_in_year(year), repository.list(), SubcontractorRepository(session).list())
        return csv_download(text, f"subcontractors-{year}.csv")


# min/max: date() only accepts years 1 to 9999, and the queries look one year ahead.
blueprint.add_url_rule("/year-end/<int(min=1, max=9998):year>", view_func=YearEndReportAPI.as_view("year_end"))
blueprint.add_url_rule("/payments/<int(min=1, max=9998):year>.csv", view_func=PaymentsExportAPI.as_view("payments"))
blueprint.add_url_rule("/expenses/<int(min=1, max=9998):year>.csv", view_func=ExpensesExportAPI.as_view("expenses"))
blueprint.add_url_rule(
    "/subcontractors/<int(min=1, max=9998):year>.csv", view_func=SubcontractorsExportAPI.as_view("subcontractors"))
