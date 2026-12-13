"""Job management: delegating tasks with instructions, and tracking expenses."""
from cleanlines.database.models import Expense, Job, Task
from cleanlines.errors import NotFound


def assign_task(job: Job, task: Task) -> Task:
    """Add a task to a job."""
    job.tasks.append(task)  # appending to the list sets task.job_id when the session saves
    return task


def find_task(job: Job, task_id: int) -> Task:
    """Tasks belong to a job, so they are looked up through it."""
    for task in job.tasks:
        if task.id == task_id:
            return task
    raise NotFound(f"Task {task_id} not found on job {job.id}")


def update_task(task: Task, changes: dict) -> None:
    """Apply only the fields that were sent, e.g. {"done": True}."""
    for field_name in ("title", "assignee", "instructions", "done"):
        if field_name in changes:
            setattr(task, field_name, changes[field_name])


def add_expense(job: Job, expense: Expense) -> Expense:
    job.expenses.append(expense)
    return expense
