"""Work package endpoints, mounted at /api/jobs.

A work package is one part of a job with one company (or our own crew) doing it.
"""
from uuid import UUID

from flask import Blueprint, request
from flask.views import MethodView
from sqlalchemy.orm import Session

from cleanlines.database.models import WorkPackage, WorkStatus
from cleanlines.database.repositories import JobRepository, SubcontractorRepository
from cleanlines.schemas import SubcontractorPaymentSchema, WorkPackageSchema, WorkPackageUpdateSchema
from cleanlines.services import schedule

from .dependencies import get_database, record_job_event

blueprint = Blueprint("work_packages", __name__)

work_schema = WorkPackageSchema()
work_list_schema = WorkPackageSchema(many=True)
work_update_schema = WorkPackageUpdateSchema()
payment_schema = SubcontractorPaymentSchema()


def company_name(session: Session, work: WorkPackage) -> str:
    if work.subcontractor_id is None:
        return "Our crew"
    return SubcontractorRepository(session).get(work.subcontractor_id).name  # NotFound -> 404


class WorkPackageListAPI(MethodView):
    """/api/jobs/<job_id>/work-packages"""

    def get(self, job_id: UUID):
        """
        ---
        summary: List a job's work packages
        responses:
          200:
            content:
              application/json:
                schema:
                  type: array
                  items: WorkPackageSchema
        """
        with get_database().session() as session:
            return work_list_schema.dump(JobRepository(session).get(job_id).work_packages)

    def post(self, job_id: UUID):
        """
        ---
        summary: Add a work package
        description: Give it a subcontractor_id, or own_crew, or neither while you are still looking for somebody.
        requestBody:
          content:
            application/json:
              schema: WorkPackageSchema
        responses:
          201:
            content:
              application/json:
                schema: WorkPackageSchema
        """
        work = work_schema.load(request.get_json())
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            company_name(session, work)  # 404 if the subcontractor does not exist
            schedule.add_work(job, work)
            session.flush()  # assigns work.id
            return work_schema.dump(work), 201


class WorkPackageAPI(MethodView):
    """/api/jobs/<job_id>/work-packages/<work_id>"""

    def patch(self, job_id: UUID, work_id: UUID):
        """
        ---
        summary: Update a work package
        description: 'Send only the fields to change, e.g. {"status": "confirmed"}. Changing the dates or the
          subcontractor of work that was asked or confirmed sets it back to planned.'
        requestBody:
          content:
            application/json:
              schema: WorkPackageUpdateSchema
        responses:
          200:
            content:
              application/json:
                schema: WorkPackageSchema
        """
        changes = work_update_schema.load(request.get_json())
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            work = schedule.find_work(job, work_id)
            old_status = work.status
            schedule.update_work(work, changes)
            name = company_name(session, work)
            if schedule.is_step_back(old_status, work.status) and "status" in changes:
                # Somebody corrected the status by hand, so the history should not say the dates changed.
                record_job_event(session, job_id, f"{work.title} set back to {work.status.value}")
            elif work.status != old_status:
                happened = {
                    WorkStatus.PLANNED: f"{work.title} changed, so {name} must be asked again",
                    WorkStatus.ASKED: f"Asked {name} to do {work.title}",
                    WorkStatus.CONFIRMED: f"{name} confirmed {work.title}",
                    WorkStatus.DONE: f"{name} finished {work.title}",
                }
                record_job_event(session, job_id, happened[work.status])
            return work_schema.dump(work)

    def delete(self, job_id: UUID, work_id: UUID):
        """
        ---
        summary: Delete a work package nobody has been paid for
        responses:
          204:
            description: Deleted
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            schedule.remove_work(job, schedule.find_work(job, work_id))
        return "", 204


class WorkPackageDeclineAPI(MethodView):
    """/api/jobs/<job_id>/work-packages/<work_id>/decline"""

    def post(self, job_id: UUID, work_id: UUID):
        """
        ---
        summary: The subcontractor said no
        description: Takes them off the work. Its scope and dates stay for the next one.
        responses:
          200:
            content:
              application/json:
                schema: WorkPackageSchema
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            work = schedule.find_work(job, work_id)
            name = company_name(session, work)
            schedule.decline(work)
            record_job_event(session, job_id, f"{name} said no to {work.title}")
            return work_schema.dump(work)


class WorkPackagePaymentAPI(MethodView):
    """/api/jobs/<job_id>/work-packages/<work_id>/payments"""

    def post(self, job_id: UUID, work_id: UUID):
        """
        ---
        summary: Record a payment to the subcontractor
        description: Saved as a job expense. To undo it, delete that expense.
        requestBody:
          content:
            application/json:
              schema: SubcontractorPaymentSchema
        responses:
          201:
            content:
              application/json:
                schema: WorkPackageSchema
        """
        expense = payment_schema.load(request.get_json() if request.content_length else {})
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            work = schedule.find_work(job, work_id)
            subcontractor = None
            if work.subcontractor_id is not None:
                subcontractor = SubcontractorRepository(session).get(work.subcontractor_id)
            schedule.record_payment(job, work, subcontractor, expense)
            record_job_event(session, job_id, f"Paid {subcontractor.name} ${expense.amount:,.2f} for {work.title}")
            session.flush()
            return work_schema.dump(work), 201


blueprint.add_url_rule("/<uuid:job_id>/work-packages", view_func=WorkPackageListAPI.as_view("work_package_list"))
blueprint.add_url_rule(
    "/<uuid:job_id>/work-packages/<uuid:work_id>", view_func=WorkPackageAPI.as_view("work_package"))
blueprint.add_url_rule(
    "/<uuid:job_id>/work-packages/<uuid:work_id>/decline", view_func=WorkPackageDeclineAPI.as_view("decline"))
blueprint.add_url_rule(
    "/<uuid:job_id>/work-packages/<uuid:work_id>/payments", view_func=WorkPackagePaymentAPI.as_view("payments"))
