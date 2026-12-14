"""The schedule across all jobs, mounted at /api/schedule."""
from datetime import date

from flask import Blueprint, request
from flask.views import MethodView

from cleanlines.database.repositories import JobRepository, SubcontractorRepository
from cleanlines.schemas import ScheduledWorkSchema, ScheduleFilterSchema
from cleanlines.services import schedule

from .dependencies import get_database

blueprint = Blueprint("schedule", __name__)

scheduled_work_list_schema = ScheduledWorkSchema(many=True)
schedule_filter_schema = ScheduleFilterSchema()


class ScheduleAPI(MethodView):
    """/api/schedule"""

    def get(self):
        """
        ---
        summary: Work packages with their job, subcontractor and warnings
        description: Work without dates is always included. Lost and closed jobs are left out unless you ask for
          one job or one subcontractor.
        parameters:
          - in: query
            schema: ScheduleFilterSchema
        responses:
          200:
            content:
              application/json:
                schema:
                  type: array
                  items: ScheduledWorkSchema
        """
        filters = schedule_filter_schema.load(request.args)
        with get_database().session() as session:
            items = schedule.build_schedule(
                JobRepository(session).list(), SubcontractorRepository(session).list(), date.today())
            # Filtered afterwards, because the warnings need to know about every job.
            return scheduled_work_list_schema.dump(schedule.filter_schedule(
                items, start=filters.start, end=filters.end, job_id=filters.job_id,
                subcontractor_id=filters.subcontractor_id))


blueprint.add_url_rule("", view_func=ScheduleAPI.as_view("schedule"))
