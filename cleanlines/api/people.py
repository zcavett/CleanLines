"""The names to suggest for a task, mounted at /api/people."""
from flask import Blueprint
from flask.views import MethodView
from flask_login import current_user

from cleanlines.database.repositories import JobRepository, UserRepository
from cleanlines.schemas import PersonSchema
from cleanlines.services import people

from .dependencies import get_database

blueprint = Blueprint("people", __name__)

person_list_schema = PersonSchema(many=True)


class PersonListAPI(MethodView):
    """/api/people"""

    def get(self):
        """
        ---
        summary: Names to suggest for a task
        description: You first, then everyone with a login, then other names already used on tasks.
        responses:
          200:
            content:
              application/json:
                schema:
                  type: array
                  items: PersonSchema
        """
        with get_database().session() as session:
            user_names = [user.name for user in UserRepository(session).list()]
            assignees = JobRepository(session).list_assignees()
            return person_list_schema.dump(people.list_people(current_user.name, user_names, assignees))


blueprint.add_url_rule("", view_func=PersonListAPI.as_view("people"))
