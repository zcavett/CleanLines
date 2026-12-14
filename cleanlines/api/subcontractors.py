"""Subcontractor endpoints, mounted at /api/subcontractors."""
from uuid import UUID

from flask import Blueprint, request
from flask.views import MethodView

from cleanlines.database.repositories import SubcontractorRepository
from cleanlines.schemas import SubcontractorFilterSchema, SubcontractorSchema

from .dependencies import get_database

blueprint = Blueprint("subcontractors", __name__)

subcontractor_schema = SubcontractorSchema()
subcontractor_list_schema = SubcontractorSchema(many=True)
subcontractor_filter_schema = SubcontractorFilterSchema()


class SubcontractorListAPI(MethodView):
    """/api/subcontractors"""

    def get(self):
        """
        ---
        summary: List subcontractors
        parameters:
          - in: query
            schema: SubcontractorFilterSchema
        responses:
          200:
            content:
              application/json:
                schema:
                  type: array
                  items: SubcontractorSchema
        """
        filters = subcontractor_filter_schema.load(request.args)
        with get_database().session() as session:
            return subcontractor_list_schema.dump(SubcontractorRepository(session).list(search=filters.search))

    def post(self):
        """
        ---
        summary: Add a subcontractor
        requestBody:
          content:
            application/json:
              schema: SubcontractorSchema
        responses:
          201:
            content:
              application/json:
                schema: SubcontractorSchema
        """
        subcontractor = subcontractor_schema.load(request.get_json())
        with get_database().session() as session:
            SubcontractorRepository(session).add(subcontractor)
            return subcontractor_schema.dump(subcontractor), 201


class SubcontractorAPI(MethodView):
    """/api/subcontractors/<subcontractor_id>"""

    def get(self, subcontractor_id: UUID):
        """
        ---
        summary: Get a subcontractor
        responses:
          200:
            content:
              application/json:
                schema: SubcontractorSchema
        """
        with get_database().session() as session:
            return subcontractor_schema.dump(SubcontractorRepository(session).get(subcontractor_id))

    def put(self, subcontractor_id: UUID):
        """
        ---
        summary: Replace a subcontractor
        description: Fields left out are reset to their defaults.
        requestBody:
          content:
            application/json:
              schema: SubcontractorSchema
        responses:
          200:
            content:
              application/json:
                schema: SubcontractorSchema
        """
        changed = subcontractor_schema.load(request.get_json())
        with get_database().session() as session:
            return subcontractor_schema.dump(SubcontractorRepository(session).replace(subcontractor_id, changed))

    def delete(self, subcontractor_id: UUID):
        """
        ---
        summary: Delete a subcontractor
        description: Only possible while they have no work on any job.
        responses:
          204:
            description: Deleted
        """
        with get_database().session() as session:
            repository = SubcontractorRepository(session)
            repository.delete(repository.get(subcontractor_id))
        return "", 204


blueprint.add_url_rule("", view_func=SubcontractorListAPI.as_view("subcontractor_list"))
blueprint.add_url_rule("/<uuid:subcontractor_id>", view_func=SubcontractorAPI.as_view("subcontractor"))
