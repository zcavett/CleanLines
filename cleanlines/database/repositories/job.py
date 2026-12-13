from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from cleanlines.errors import NotFound

from ..models import Expense, Job


class JobRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, job: Job) -> Job:
        self.session.add(job)
        self.session.flush()
        return job

    def get(self, job_id: int) -> Job:
        job = self.session.get(Job, job_id)
        if job is None:
            raise NotFound(f"Job {job_id} not found")
        return job

    def list(self, customer_id: int | None = None) -> list[Job]:
        query = select(Job).order_by(Job.id)
        if customer_id is not None:
            query = query.where(Job.customer_id == customer_id)
        return list(self.session.scalars(query))

    def list_expenses_in_year(self, year: int) -> list[Expense]:
        """Every job's expenses in one year. A reporting query, so it reads across jobs."""
        query = (
            select(Expense)
            .where(Expense.spent_on >= date(year, 1, 1))
            .where(Expense.spent_on < date(year + 1, 1, 1))
            .order_by(Expense.spent_on)
        )
        return list(self.session.scalars(query))

    def delete(self, job: Job) -> None:
        self.session.delete(job)  # its tasks and expenses are deleted too (cascade)
