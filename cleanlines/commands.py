"""Terminal commands. Run them with:  .venv/bin/flask --app cleanlines.app <command>

    create-user     add a login
    purge-photos    remove the files of photos deleted a while ago
    seed-demo       fill an empty database with example data

@with_appcontext makes current_app available, as it is inside a view.
"""
from datetime import timedelta

import click
from flask import Flask, current_app
from flask.cli import with_appcontext

from cleanlines.database.models import utc_now
from cleanlines.database.repositories import CustomerRepository, JobRepository, UserRepository
from cleanlines.demo import DEMO_EMAIL, DEMO_PASSWORD, add_demo_data
from cleanlines.services import accounts, photos


def register_commands(app: Flask) -> None:
    app.cli.add_command(create_user)
    app.cli.add_command(purge_photos)
    app.cli.add_command(seed_demo)


@click.command("create-user")
@click.option("--email", prompt=True)
@click.option("--name", prompt=True)
@click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
@with_appcontext
def create_user(email: str, name: str, password: str) -> None:
    """Add a login. There is no sign-up page, so strangers cannot make accounts."""
    with current_app.extensions["database"].session() as session:
        repository = UserRepository(session)
        if repository.find_by_email(email) is not None:
            raise click.ClickException("That email already has a login")
        try:
            repository.add(accounts.create_user(email, name, password))
        except ValueError as error:
            raise click.ClickException(str(error)) from error
    click.echo(f"{name} can now log in")


@click.command("purge-photos")
@click.option("--days", default=30, show_default=True, help="Only photos deleted at least this long ago")
@with_appcontext
def purge_photos(days: int) -> None:
    """Remove deleted photos for good: the files first, then the row. If this stops half way,
    the row is still there, so the next run finishes the job."""
    storage = current_app.extensions["storage"]
    with current_app.extensions["database"].session() as session:
        repository = JobRepository(session)
        deleted = repository.list_photos_deleted_before(utc_now() - timedelta(days=days))
        for photo in deleted:
            for key in photos.storage_keys(photo):
                storage.delete(key)
            repository.delete_photo_row(photo)
    click.echo(f"Removed {len(deleted)} photos")


@click.command("seed-demo")
@with_appcontext
def seed_demo() -> None:
    """Fill an empty database with example data, and a demo login."""
    with current_app.extensions["database"].session() as session:
        if CustomerRepository(session).list() or UserRepository(session).find_by_email(DEMO_EMAIL):
            raise click.ClickException("The database already has data in it. Nothing was changed.")
        add_demo_data(session, current_app.extensions["storage"])
    click.echo(f"Done. Log in as {DEMO_EMAIL} with the password {DEMO_PASSWORD}")
