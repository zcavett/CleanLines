"""Job endpoints (jobs, their tasks and expenses), mounted at /api/jobs."""
from flask import Blueprint, request
from flask.views import MethodView

from cleanlines.database.repositories import CustomerRepository, JobRepository
from cleanlines.schemas import ExpenseSchema, JobFilterSchema, JobSchema, TaskSchema, TaskUpdateSchema
from cleanlines.services import jobs

from .dependencies import get_database

blueprint = Blueprint("jobs", __name__)

job_schema = JobSchema()
job_list_schema = JobSchema(many=True)
job_filter_schema = JobFilterSchema()
task_schema = TaskSchema()
task_update_schema = TaskUpdateSchema()
task_list_schema = TaskSchema(many=True)
expense_schema = ExpenseSchema()
expense_list_schema = ExpenseSchema(many=True)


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
            return job_list_schema.dump(JobRepository(session).list(customer_id=filters.customer_id))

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
        with get_database().session() as session:
            CustomerRepository(session).get(job.customer_id)  # 404 if the customer does not exist
            JobRepository(session).add(job)
            return job_schema.dump(job), 201


class JobAPI(MethodView):
    """One job: /api/jobs/<job_id>"""

    def get(self, job_id: int):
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

    def delete(self, job_id: int):
        """
        ---
        summary: Delete a job and its tasks and expenses
        responses:
          204:
            description: Deleted
        """
        with get_database().session() as session:
            repository = JobRepository(session)
            repository.delete(repository.get(job_id))
        return "", 204


class TaskListAPI(MethodView):
    """A job's tasks: /api/jobs/<job_id>/tasks"""

    def get(self, job_id: int):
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

    def post(self, job_id: int):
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

    def patch(self, job_id: int, task_id: int):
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


class ExpenseListAPI(MethodView):
    """A job's expenses: /api/jobs/<job_id>/expenses"""

    def get(self, job_id: int):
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

    def post(self, job_id: int):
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


blueprint.add_url_rule("", view_func=JobListAPI.as_view("job_list"))
blueprint.add_url_rule("/<int:job_id>", view_func=JobAPI.as_view("job"))
blueprint.add_url_rule("/<int:job_id>/tasks", view_func=TaskListAPI.as_view("task_list"))
blueprint.add_url_rule("/<int:job_id>/tasks/<int:task_id>", view_func=TaskAPI.as_view("task"))
blueprint.add_url_rule("/<int:job_id>/expenses", view_func=ExpenseListAPI.as_view("expense_list"))
