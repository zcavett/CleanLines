"""Jobsite photo endpoints, mounted at /api/jobs.

An upload touches two places, the file storage and the database, and no transaction covers
both. So the files are saved first and the row second. If something fails in between, the worst
case is an unused file, never a row pointing at a picture that does not exist.
"""
from uuid import UUID

from flask import Blueprint, Response, request
from flask.views import MethodView
from flask_login import current_user

from cleanlines.database.repositories import JobRepository
from cleanlines.schemas import CoverSchema, PhotoFilterSchema, PhotoSchema, PhotoUpdateSchema, PhotoUploadSchema
from cleanlines.services import photos

from .dependencies import get_database, get_storage

blueprint = Blueprint("photos", __name__)

photo_schema = PhotoSchema()
photo_list_schema = PhotoSchema(many=True)
photo_filter_schema = PhotoFilterSchema()
photo_upload_schema = PhotoUploadSchema()
photo_update_schema = PhotoUpdateSchema()
cover_schema = CoverSchema()


class PhotoListAPI(MethodView):
    """A job's photos: /api/jobs/<job_id>/photos"""

    def get(self, job_id: UUID):
        """
        ---
        summary: List a job's photos, newest first
        parameters:
          - in: query
            schema: PhotoFilterSchema
        responses:
          200:
            content:
              application/json:
                schema:
                  type: array
                  items: PhotoSchema
        """
        filters = photo_filter_schema.load(request.args)
        with get_database().session() as session:
            repository = JobRepository(session)
            repository.get(job_id)  # 404 if there is no such job
            return photo_list_schema.dump(repository.list_photos(job_id, phase=filters.phase))

    def post(self, job_id: UUID):
        """
        ---
        summary: Upload one photo
        description: Uploading the same file to the same job again returns the photo already there, with a 200.
        requestBody:
          content:
            multipart/form-data:
              schema: PhotoUploadSchema
        responses:
          201:
            content:
              application/json:
                schema: PhotoSchema
          200:
            description: This job already has that photo
            content:
              application/json:
                schema: PhotoSchema
        """
        # A file upload arrives in two parts: text fields in request.form, files in request.files.
        upload = photo_upload_schema.load({**request.form, **request.files})
        with get_database().session() as session:
            JobRepository(session).get(job_id)  # 404 before doing any slow work

        # Resizing takes a second or so. It happens outside a session so that nothing in the
        # database is held up meanwhile.
        processed = photos.process_photo(upload.photo.read())
        photo = photos.build_photo(
            job_id, processed, upload.photo.filename or "photo", upload.phase, upload.caption, upload.taken_at,
            current_user.name,
        )
        storage = get_storage()
        try:
            with get_database().session() as session:
                repository = JobRepository(session)
                existing = repository.find_photo_by_hash(job_id, processed.sha256)
                if existing is not None:
                    return photo_schema.dump(existing), 200

                storage.save(photo.original_key, processed.original)
                storage.save(photo.display_key, processed.display)
                storage.save(photo.thumb_key, processed.thumb)
                # The session only holds loaded objects weakly, so keep the job in a variable.
                job = repository.get(job_id)
                job.photos.append(photo)
                session.flush()  # assigns photo.id
                result = photo_schema.dump(photo)
        except Exception:
            for key in photos.storage_keys(photo):  # the row was not saved, so do not keep the files
                storage.delete(key)
            raise
        return result, 201


class PhotoAPI(MethodView):
    """One photo's details: /api/jobs/<job_id>/photos/<photo_id>"""

    def get(self, job_id: UUID, photo_id: UUID):
        """
        ---
        summary: Get a photo's details
        responses:
          200:
            content:
              application/json:
                schema: PhotoSchema
        """
        with get_database().session() as session:
            return photo_schema.dump(JobRepository(session).get_photo(job_id, photo_id))

    def patch(self, job_id: UUID, photo_id: UUID):
        """
        ---
        summary: Change a photo's caption or phase
        requestBody:
          content:
            application/json:
              schema: PhotoUpdateSchema
        responses:
          200:
            content:
              application/json:
                schema: PhotoSchema
        """
        changes = photo_update_schema.load(request.get_json())
        with get_database().session() as session:
            photo = JobRepository(session).get_photo(job_id, photo_id)
            photos.update_photo(photo, changes)
            return photo_schema.dump(photo)

    def delete(self, job_id: UUID, photo_id: UUID):
        """
        ---
        summary: Delete a photo
        description: Hides it at once. The files are removed later by "flask purge-photos".
        responses:
          204:
            description: Deleted
        """
        with get_database().session() as session:
            photos.mark_deleted(JobRepository(session).get_photo(job_id, photo_id))
        return "", 204


class PhotoFileAPI(MethodView):
    """The picture itself: /api/jobs/<job_id>/photos/<photo_id>/<size>"""

    def get(self, job_id: UUID, photo_id: UUID, size: str):
        """
        ---
        summary: Fetch the picture
        responses:
          200:
            description: The image file
            content:
              image/*: {}
        """
        with get_database().session() as session:
            photo = JobRepository(session).get_photo(job_id, photo_id)
        if size == "original":
            key, content_type = photo.original_key, photo.content_type
        elif size == "display":
            key, content_type = photo.display_key, "image/jpeg"
        else:
            key, content_type = photo.thumb_key, "image/jpeg"

        response = Response(get_storage().read(key), content_type=content_type)
        # A photo's files never change, so the browser may keep them for a year. "private" stops
        # shared caches between us and the browser from keeping a copy.
        response.headers["Cache-Control"] = "private, max-age=31536000, immutable"
        # Never let a browser guess that an uploaded file is really a web page.
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response


class CoverAPI(MethodView):
    """The picture that stands for a job: /api/jobs/<job_id>/cover"""

    def get(self, job_id: UUID):
        """
        ---
        summary: Get a job's picture
        responses:
          200:
            content:
              application/json:
                schema: CoverSchema
        """
        with get_database().session() as session:
            repository = JobRepository(session)
            job = repository.get(job_id)
            best_photo, _ = repository.list_covers(job_id).get(job_id, (None, 0))
            return cover_schema.dump(photos.read_cover(job, best_photo))

    def put(self, job_id: UUID):
        """
        ---
        summary: Choose a job's picture
        description: 'One of its photos, its latest photo ("latest", as it is at the start), or no picture ("none").'
        requestBody:
          content:
            application/json:
              schema: CoverSchema
        responses:
          200:
            content:
              application/json:
                schema: CoverSchema
        """
        cover_request = cover_schema.load(request.get_json())
        with get_database().session() as session:
            repository = JobRepository(session)
            job = repository.get(job_id)
            chosen = repository.get_photo(job_id, cover_request.photo_id) if cover_request.photo_id else None
            photos.choose_cover(job, cover_request.choice, chosen)
            session.flush()  # list_covers below reads the database, so it must know the choice
            best_photo, _ = repository.list_covers(job_id).get(job_id, (None, 0))
            return cover_schema.dump(photos.read_cover(job, best_photo))


blueprint.add_url_rule("/<uuid:job_id>/cover", view_func=CoverAPI.as_view("cover"))
blueprint.add_url_rule("/<uuid:job_id>/photos", view_func=PhotoListAPI.as_view("photo_list"))
blueprint.add_url_rule("/<uuid:job_id>/photos/<uuid:photo_id>", view_func=PhotoAPI.as_view("photo"))
# any(...) accepts only these three words; anything else is a 404.
blueprint.add_url_rule(
    "/<uuid:job_id>/photos/<uuid:photo_id>/<any(thumb, display, original):size>",
    view_func=PhotoFileAPI.as_view("photo_file"),
)
