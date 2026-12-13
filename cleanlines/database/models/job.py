"""Jobs: the work for one customer, with tasks to delegate and expenses to track.

Estimates and invoices point at a job through their job_id column.
"""
from datetime import date
from decimal import Decimal

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))
    title: Mapped[str]
    instructions: Mapped[str] = mapped_column(default="")
    assignee: Mapped[str | None]
    done: Mapped[bool] = mapped_column(default=False)


class Expense(Base):
    __tablename__ = "expenses"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))
    spent_on: Mapped[date]
    description: Mapped[str]
    amount: Mapped[Decimal]
    category: Mapped[str] = mapped_column(default="materials")


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))

    tasks: Mapped[list[Task]] = relationship(cascade="all, delete-orphan", order_by=Task.id)
    expenses: Mapped[list[Expense]] = relationship(cascade="all, delete-orphan", order_by=Expense.id)
