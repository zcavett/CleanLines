"""Catalog endpoints (work and materials you sell), mounted at /api/catalog."""
from uuid import UUID

from flask import Blueprint, request
from flask.views import MethodView

from cleanlines.database.repositories import CatalogRepository
from cleanlines.schemas import CatalogItemSchema

from .dependencies import get_database

blueprint = Blueprint("catalog", __name__)

catalog_item_schema = CatalogItemSchema()
catalog_item_list_schema = CatalogItemSchema(many=True)


class CatalogItemListAPI(MethodView):
    """The catalog: /api/catalog"""

    def get(self):
        """
        ---
        summary: List catalog items
        responses:
          200:
            content:
              application/json:
                schema:
                  type: array
                  items: CatalogItemSchema
        """
        with get_database().session() as session:
            items = CatalogRepository(session).list()
            return catalog_item_list_schema.dump(items)

    def post(self):
        """
        ---
        summary: Create a catalog item
        requestBody:
          content:
            application/json:
              schema: CatalogItemSchema
        responses:
          201:
            content:
              application/json:
                schema: CatalogItemSchema
        """
        item = catalog_item_schema.load(request.get_json())
        with get_database().session() as session:
            CatalogRepository(session).add(item)
            return catalog_item_schema.dump(item), 201


class CatalogItemAPI(MethodView):
    """One catalog item: /api/catalog/<item_id>"""

    def get(self, item_id: UUID):
        """
        ---
        summary: Get a catalog item
        responses:
          200:
            content:
              application/json:
                schema: CatalogItemSchema
        """
        with get_database().session() as session:
            item = CatalogRepository(session).get(item_id)
            return catalog_item_schema.dump(item)

    def put(self, item_id: UUID):
        """
        ---
        summary: Replace a catalog item
        description: Existing estimates keep the prices they were created with.
        requestBody:
          content:
            application/json:
              schema: CatalogItemSchema
        responses:
          200:
            content:
              application/json:
                schema: CatalogItemSchema
        """
        new_item = catalog_item_schema.load(request.get_json())
        with get_database().session() as session:
            item = CatalogRepository(session).replace(item_id, new_item)
            return catalog_item_schema.dump(item)

    def delete(self, item_id: UUID):
        """
        ---
        summary: Delete a catalog item
        responses:
          204:
            description: Deleted
        """
        with get_database().session() as session:
            repository = CatalogRepository(session)
            repository.delete(repository.get(item_id))
        return "", 204


blueprint.add_url_rule("", view_func=CatalogItemListAPI.as_view("catalog_item_list"))
blueprint.add_url_rule("/<uuid:item_id>", view_func=CatalogItemAPI.as_view("catalog_item"))
