"""Job endpoints (jobs, their tasks, expenses and history), mounted at /api/jobs.

Photos and change orders are also part of a job, but have enough endpoints for modules of
their own: photos.py and change_orders.py.
"""
from collections import defaultdict
from datetime import date
from uuid import UUID

from flask import Blueprint, request
from flask.views import MethodView
from flask_login import current_user

from cleanlines.database.repositories import (
    CustomerRepository, EstimateRepository, InvoiceRepository, JobRepository,
)
from cleanlines.schemas import (
    ActivitySchema, ExpenseSchema, JobCardSchema, JobFilterSchema, JobSchema, JobSummarySchema, JobUpdateSchema,
    NextStepSchema, TaskSchema, TaskUpdateSchema,
)
from cleanlines.services import jobs, photos, receipts, workflow

from .dependencies import get_database, get_storage, record_job_event

blueprint = Blueprint("jobs", __name__)

job_schema = JobSchema()
job_list_schema = JobSchema(many=True)
job_filter_schema = JobFilterSchema()
job_update_schema = JobUpdateSchema()
job_summary_schema = JobSummarySchema()
job_card_list_schema = JobCardSchema(many=True)
next_step_schema = NextStepSchema()
task_schema = TaskSchema()
task_update_schema = TaskUpdateSchema()
task_list_schema = TaskSchema(many=True)
expense_schema = ExpenseSchema()
expense_list_schema = ExpenseSchema(many=True)
activity_schema = ActivitySchema()
activity_list_schema = ActivitySchema(many=True)


class JobListAPI(MethodView):
    """The job collection: /api/jobs"""

    def get(self):
        """
        ---
        summary: List jobs
        parameters:
          - in: query
            schema: JobFilterSchema
        responses:
          200:
            content:
              application/json:
                schema:
                  type: array
                  items: JobSchema
        """
        filters = job_filter_schema.load(request.args)
        with get_database().session() as session:
            return job_list_schema.dump(JobRepository(session).list(
                customer_id=filters.customer_id, status=filters.status, search=filters.search
            ))

    def post(self):
        """
        ---
        summary: Create a job
        requestBody:
          content:
            application/json:
              schema: JobSchema
        responses:
          201:
            content:
              application/json:
                schema: JobSchema
        """
        job = job_schema.load(request.get_json())
        jobs.check_dates(job)
        with get_database().session() as session:
            CustomerRepository(session).get(job.customer_id)  # 404 if the customer does not exist
            JobRepository(session).add(job)
            record_job_event(session, job.id, "Job created")
            return job_schema.dump(job), 201


class JobBoardAPI(MethodView):
    """Every job with what it needs next: /api/jobs/board"""

    def get(self):
        """
        ---
        summary: Jobs as cards for the board, with value, next step and cover photo
        parameters:
          - in: query
            schema: JobFilterSchema
        responses:
          200:
            content:
              application/json:
                schema:
                  type: array
                  items: JobCardSchema
        """
        filters = job_filter_schema.load(request.args)
        with get_database().session() as session:
            repository = JobRepository(session)
            names = {customer.id: customer.name for customer in CustomerRepository(session).list()}
            covers = repository.list_covers()

            # Load all estimates and invoices once and sort them by job, rather than asking the
            # database again for every job. defaultdict(list) starts each job with an empty list.
            estimates, invoices = defaultdict(list), defaultdict(list)
            for estimate in EstimateRepository(session).list(customer_id=filters.customer_id):
                estimates[estimate.job_id].append(estimate)
            for invoice in InvoiceRepository(session).list(customer_id=filters.customer_id):
                invoices[invoice.job_id].append(invoice)

            cards = []
            for job in repository.list(
                customer_id=filters.customer_id, status=filters.status, search=filters.search
            ):
                cover, photo_count = covers.get(job.id, (None, 0))
                cards.append(workflow.make_card(
                    job, names[job.customer_id], estimates[job.id], invoices[job.id], cover, photo_count, date.today()
                ))
            return job_card_list_schema.dump(cards)


class JobNextStepAPI(MethodView):
    """What one job needs next: /api/jobs/<job_id>/next-step"""

    def get(self, job_id: UUID):
        """
        ---
        summary: What a job needs next
        responses:
          200:
            description: The next step, or an empty object if there is nothing left to do
            content:
              application/json:
                schema: NextStepSchema
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            step = workflow.next_step(
                job, EstimateRepository(session).list(job_id=job_id), InvoiceRepository(session).list(job_id=job_id),
                date.today(),
            )
            return next_step_schema.dump(step) if step else {}


class JobAPI(MethodView):
    """One job: /api/jobs/<job_id>"""

    def get(self, job_id: UUID):
        """
        ---
        summary: Get a job with its tasks and expenses
        responses:
          200:
            content:
              application/json:
                schema: JobSchema
        """
        with get_database().session() as session:
            return job_schema.dump(JobRepository(session).get(job_id))

    def patch(self, job_id: UUID):
        """
        ---
        summary: Update a job
        description: 'Send only the fields to change, e.g. {"status": "in_progress"}.'
        requestBody:
          content:
            application/json:
              schema: JobUpdateSchema
        responses:
          200:
            content:
              application/json:
                schema: JobSchema
        """
        changes = job_update_schema.load(request.get_json())
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            old_status = job.status
            jobs.update_job(job, changes)
            if job.status != old_status:
                record_job_event(session, job_id, f"Status changed from {old_status.value} to {job.status.value}")
            return job_schema.dump(job)

    def delete(self, job_id: UUID):
        """
        ---
        summary: Delete a job with its tasks, expenses, photos, change orders and history
        description: 'Only possible while it has no estimates or invoices. Set the status to "lost" to keep it.'
        responses:
          204:
            description: Deleted
        """
        with get_database().session() as session:
            repository = JobRepository(session)
            job = repository.get(job_id)
            keys = [key for photo in job.photos for key in photos.storage_keys(photo)]
            for expense in job.expenses:
                for receipt in expense.receipts:
                    keys.extend(receipts.storage_keys(receipt))
            keys += [order.signature_key for order in job.change_orders if order.signature_key]
            repository.delete(job)
        # Only after the commit above. If it had failed, the files would still be needed.
        for key in keys:
            get_storage().delete(key)
        return "", 204


class JobSummaryAPI(MethodView):
    """The money side of a job: /api/jobs/<job_id>/summary"""

    def get(self, job_id: UUID):
        """
        ---
        summary: What a job is worth, has cost and is still owed
        responses:
          200:
            content:
              application/json:
                schema: JobSummarySchema
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            estimates = EstimateRepository(session).list(job_id=job_id)
            invoices = InvoiceRepository(session).list(job_id=job_id)
            return job_summary_schema.dump(jobs.summarize(job, estimates, invoices))


class ActivityListAPI(MethodView):
    """A job's history: /api/jobs/<job_id>/activities"""

    def get(self, job_id: UUID):
        """
        ---
        summary: List a job's notes and events, oldest first
        responses:
          200:
            content:
              application/json:
                schema:
                  type: array
                  items: ActivitySchema
        """
        with get_database().session() as session:
            return activity_list_schema.dump(JobRepository(session).get(job_id).activities)

    def post(self, job_id: UUID):
        """
        ---
        summary: Add a note
        requestBody:
          content:
            application/json:
              schema: ActivitySchema
        responses:
          201:
            content:
              application/json:
                schema: ActivitySchema
        """
        note = activity_schema.load(request.get_json())
        with get_database().session() as session:
            activity = jobs.add_note(JobRepository(session).get(job_id), note.text, current_user.name)
            session.flush()  # assigns activity.id and created_at
            return activity_schema.dump(activity), 201


class TaskListAPI(MethodView):
    """A job's tasks: /api/jobs/<job_id>/tasks"""

    def get(self, job_id: UUID):
        """
        ---
        summary: List a job's tasks
        responses:
          200:
            content:
              application/json:
                schema:
                  type: array
                  items: TaskSchema
        """
        with get_database().session() as session:
            return task_list_schema.dump(JobRepository(session).get(job_id).tasks)

    def post(self, job_id: UUID):
        """
        ---
        summary: Assign a task
        requestBody:
          content:
            application/json:
              schema: TaskSchema
        responses:
          201:
            content:
              application/json:
                schema: TaskSchema
        """
        task = task_schema.load(request.get_json())
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            jobs.assign_task(job, task)
            session.flush()  # assigns task.id
            return task_schema.dump(task), 201


class TaskAPI(MethodView):
    """One task: /api/jobs/<job_id>/tasks/<task_id>"""

    def patch(self, job_id: UUID, task_id: UUID):
        """
        ---
        summary: Update a task
        description: 'Send only the fields to change, e.g. {"done": true}.'
        requestBody:
          content:
            application/json:
              schema: TaskUpdateSchema
        responses:
          200:
            content:
              application/json:
                schema: TaskSchema
        """
        # A dict holding only the fields that were sent, e.g. {"done": True}. See TaskUpdateSchema.
        changes = task_update_schema.load(request.get_json())
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            task = jobs.find_task(job, task_id)
            jobs.update_task(task, changes)
            return task_schema.dump(task)

    def delete(self, job_id: UUID, task_id: UUID):
        """
        ---
        summary: Delete a task
        responses:
          204:
            description: Deleted
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            job.tasks.remove(jobs.find_task(job, task_id))  # delete-orphan: leaving the list deletes the row
        return "", 204


class ExpenseListAPI(MethodView):
    """A job's expenses: /api/jobs/<job_id>/expenses"""

    def get(self, job_id: UUID):
        """
        ---
        summary: List a job's expenses
        responses:
          200:
            content:
              application/json:
                schema:
                  type: array
                  items: ExpenseSchema
        """
        with get_database().session() as session:
            return expense_list_schema.dump(JobRepository(session).get(job_id).expenses)

    def post(self, job_id: UUID):
        """
        ---
        summary: Add an expense
        requestBody:
          content:
            application/json:
              schema: ExpenseSchema
        responses:
          201:
            content:
              application/json:
                schema: ExpenseSchema
        """
        expense = expense_schema.load(request.get_json())
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            jobs.add_expense(job, expense)
            session.flush()  # assigns expense.id
            return expense_schema.dump(expense), 201


class ExpenseAPI(MethodView):
    """One expense: /api/jobs/<job_id>/expenses/<expense_id>"""

    def delete(self, job_id: UUID, expense_id: UUID):
        """
        ---
        summary: Delete an expense and its receipts
        responses:
          204:
            description: Deleted
        """
        with get_database().session() as session:
            job = JobRepository(session).get(job_id)
            expense = jobs.find_expense(job, expense_id)
            keys = [key for receipt in expense.receipts for key in receipts.storage_keys(receipt)]
            job.expenses.remove(expense)
        for key in keys:  # after the commit, as in JobAPI.delete
            get_storage().delete(key)
        return "", 204


blueprint.add_url_rule("", view_func=JobListAPI.as_view("job_list"))
blueprint.add_url_rule("/board", view_func=JobBoardAPI.as_view("job_board"))
blueprint.add_url_rule("/<uuid:job_id>", view_func=JobAPI.as_view("job"))
blueprint.add_url_rule("/<uuid:job_id>/next-step", view_func=JobNextStepAPI.as_view("job_next_step"))
blueprint.add_url_rule("/<uuid:job_id>/summary", view_func=JobSummaryAPI.as_view("job_summary"))
blueprint.add_url_rule("/<uuid:job_id>/activities", view_func=ActivityListAPI.as_view("activity_list"))
blueprint.add_url_rule("/<uuid:job_id>/tasks", view_func=TaskListAPI.as_view("task_list"))
blueprint.add_url_rule("/<uuid:job_id>/tasks/<uuid:task_id>", view_func=TaskAPI.as_view("task"))
blueprint.add_url_rule("/<uuid:job_id>/expenses", view_func=ExpenseListAPI.as_view("expense_list"))
blueprint.add_url_rule("/<uuid:job_id>/expenses/<uuid:expense_id>", view_func=ExpenseAPI.as_view("expense"))
