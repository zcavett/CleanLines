from datetime import date, datetime
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from cleanlines.errors import NotFound

from ..models import ChangeOrder, Customer, Expense, Job, JobStatus, Photo, PhotoPhase, Task, WorkPackage


class JobRepository:
    def __init__(self, session: Session):
        self.session = session

    def add(self, job: Job) -> Job:
        self.session.add(job)
        self.session.flush()
        return job

    def get(self, job_id: UUID) -> Job:
        job = self.session.get(Job, job_id)
        if job is None:
            raise NotFound(f"Job {job_id} not found")
        return job

    def list(
        self, customer_id: UUID | None = None, status: JobStatus | None = None, search: str | None = None
    ) -> list[Job]:
        # selectinload: see EstimateRepository.list.
        query = select(Job).options(
            selectinload(Job.tasks), selectinload(Job.expenses),
            selectinload(Job.change_orders).selectinload(ChangeOrder.line_items),
            selectinload(Job.work_packages).selectinload(WorkPackage.payments),
        ).order_by(Job.created_at)
        if customer_id is not None:
            query = query.where(Job.customer_id == customer_id)
        if status is not None:
            query = query.where(Job.status == status)
        if search:
            # join() brings in each job's customer, so searching "Pat" finds Pat's jobs.
            query = query.join(Customer, Customer.id == Job.customer_id).where(or_(
                Job.name.icontains(search, autoescape=True),
                Job.street.icontains(search, autoescape=True),
                Customer.name.icontains(search, autoescape=True),
            ))
        return list(self.session.scalars(query))

    def delete(self, job: Job) -> None:
        self.session.delete(job)  # its tasks, expenses, photos... are deleted too (cascade)

    # -- Photos. Queries rather than job.photos, because deleted photos must be left out. --

    def list_covers(self, job_id: UUID | None = None) -> dict[UUID, tuple[Photo, int]]:
        """Each job's cover photo and how many photos it has, by job id. The cover is the photo
        somebody chose, or else the most recent one. job_id: only that job.

        row_number() and count() here are "window functions": they number and count the rows
        within each job without merging them. Keeping only number 1 leaves one photo per job, so
        a job with 500 photos does not mean loading 500 rows.
        """
        best_first = func.row_number().over(
            partition_by=Photo.job_id, order_by=(Photo.is_cover.desc(), Photo.taken_at.desc(), Photo.id.desc())
        ).label("position")
        how_many = func.count().over(partition_by=Photo.job_id).label("how_many")
        ranked = select(Photo.id, best_first, how_many).where(Photo.deleted_at.is_(None)).subquery()
        query = select(Photo, ranked.c.how_many).join(ranked, ranked.c.id == Photo.id).where(ranked.c.position == 1)
        if job_id is not None:
            query = query.where(Photo.job_id == job_id)
        return {photo.job_id: (photo, count) for photo, count in self.session.execute(query)}

    def list_photos(self, job_id: UUID, phase: PhotoPhase | None = None) -> list[Photo]:
        """A job's photos, most recently taken first."""
        query = (
            select(Photo)
            .where(Photo.job_id == job_id, Photo.deleted_at.is_(None))
            .order_by(Photo.taken_at.desc(), Photo.id.desc())
        )
        if phase is not None:
            query = query.where(Photo.phase == phase)
        return list(self.session.scalars(query))

    def get_photo(self, job_id: UUID, photo_id: UUID) -> Photo:
        photo = self.session.get(Photo, photo_id)
        if photo is None or photo.job_id != job_id or photo.deleted_at is not None:
            raise NotFound(f"Photo {photo_id} not found on job {job_id}")
        return photo

    def find_photo_by_hash(self, job_id: UUID, sha256: str) -> Photo | None:
        query = select(Photo).where(Photo.job_id == job_id, Photo.sha256 == sha256, Photo.deleted_at.is_(None))
        return self.session.scalars(query).first()

    def list_photos_deleted_before(self, moment: datetime) -> list[Photo]:
        return list(self.session.scalars(select(Photo).where(Photo.deleted_at < moment)))

    def delete_photo_row(self, photo: Photo) -> None:
        """Remove the row for good. Only for photos whose files are already gone."""
        self.session.delete(photo)

    # -- Queries that read across jobs, for reports and the dashboard. --

    def list_expenses_in_year(self, year: int) -> list[Expense]:
        query = (
            select(Expense)
            .where(Expense.spent_on >= date(year, 1, 1))
            .where(Expense.spent_on < date(year + 1, 1, 1))
            .order_by(Expense.spent_on, Expense.created_at)
        )
        return list(self.session.scalars(query))

    def list_assignees(self) -> list[str]:
        """Every name ever put on a task, once each."""
        return list(self.session.scalars(select(Task.assignee).where(Task.assignee.is_not(None)).distinct()))

    def list_open_tasks(self, limit: int, assignee: str | None = None) -> list[Task]:
        """Unfinished tasks on live jobs, soonest due first and undated ones last.

        assignee: only this person's. Names are typed by hand, so capitals do not matter.
        """
        query = (
            select(Task)
            .join(Job, Job.id == Task.job_id)
            .where(Task.done.is_(False), Job.status.not_in([JobStatus.CLOSED, JobStatus.LOST]))
            .order_by(Task.due_on.is_(None), Task.due_on, Task.created_at)
            .limit(limit)
        )
        if assignee is not None:
            query = query.where(func.lower(Task.assignee) == func.lower(assignee))
        return list(self.session.scalars(query))

    def list_recent_photos(self, limit: int) -> list[Photo]:
        query = select(Photo).where(Photo.deleted_at.is_(None)).order_by(Photo.uploaded_at.desc()).limit(limit)
        return list(self.session.scalars(query))
