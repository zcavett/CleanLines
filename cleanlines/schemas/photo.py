from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from marshmallow import Schema, ValidationError, fields, post_load, validates_schema
from werkzeug.datastructures import FileStorage

from cleanlines.database.models import Photo, PhotoPhase
from cleanlines.services.photos import Cover, CoverChoice

from .fields import UtcDateTime


def photo_url(photo: Photo, size: str) -> str:
    """Our own address, not a storage key. The API checks the login and finds the file, so moving
    the files to R2 later changes nothing for the browser."""
    return f"/api/jobs/{photo.job_id}/photos/{photo.id}/{size}"


class PhotoSchema(Schema):
    """Response only: photos are created from an upload (see PhotoUploadSchema)."""
    id = fields.UUID(dump_only=True)
    job_id = fields.UUID(dump_only=True)
    phase = fields.Enum(PhotoPhase, by_value=True, dump_only=True)
    caption = fields.String(dump_only=True)
    # No timezone: this is the clock time where the photo was taken (see models/job.py).
    taken_at = fields.NaiveDateTime(dump_only=True)
    latitude = fields.Float(dump_only=True)
    longitude = fields.Float(dump_only=True)
    width = fields.Integer(dump_only=True)
    height = fields.Integer(dump_only=True)
    original_filename = fields.String(dump_only=True)
    size_bytes = fields.Integer(dump_only=True)
    exif = fields.Dict(dump_only=True)
    uploaded_by = fields.String(dump_only=True)
    uploaded_at = UtcDateTime(dump_only=True)
    urls = fields.Method("get_urls", dump_only=True, metadata={"description": "Where to fetch each size"})

    def get_urls(self, photo: Photo) -> dict[str, str]:
        return {size: photo_url(photo, size) for size in ("thumb", "display", "original")}


def check_is_file(value) -> None:
    """Refuse an ordinary text field that happens to be called "photo"."""
    if not isinstance(value, FileStorage):
        raise ValidationError("Not a file.")


@dataclass
class PhotoUpload:
    photo: FileStorage
    phase: PhotoPhase | None
    caption: str
    taken_at: datetime | None


class PhotoUploadSchema(Schema):
    """Form for POST /jobs/<id>/photos. Sent as multipart/form-data, the format browsers use
    for files, because JSON cannot carry a file's bytes."""
    photo = fields.Raw(
        required=True, metadata={"type": "string", "format": "binary"},
        validate=check_is_file,
    )
    phase = fields.Enum(PhotoPhase, by_value=True, load_default=None)
    caption = fields.String(load_default="")
    taken_at = fields.NaiveDateTime(
        load_default=None, metadata={"description": "Used only if the photo has no capture time of its own"}
    )

    @post_load
    def make_upload(self, data: dict, **kwargs) -> PhotoUpload:
        return PhotoUpload(**data)


class PhotoUpdateSchema(Schema):
    """Body for PATCH: only the fields to change. Returns a dict, like TaskUpdateSchema."""
    phase = fields.Enum(PhotoPhase, by_value=True, allow_none=True)
    caption = fields.String()


@dataclass
class PhotoFilter:
    phase: PhotoPhase | None


class PhotoFilterSchema(Schema):
    """Query string for GET /jobs/<id>/photos, e.g. ?phase=before"""
    phase = fields.Enum(PhotoPhase, by_value=True, load_default=None)

    @post_load
    def make_filter(self, data: dict, **kwargs) -> PhotoFilter:
        return PhotoFilter(**data)


@dataclass
class CoverRequest:
    choice: CoverChoice
    photo_id: UUID | None


class CoverSchema(Schema):
    """A job's picture: GET and PUT /jobs/<id>/cover"""
    choice = fields.Enum(CoverChoice, by_value=True, required=True)
    photo_id = fields.UUID(load_default=None, allow_none=True, metadata={
        "description": 'Needed with the choice "photo"'})
    url = fields.Method("get_url", dump_only=True, metadata={"description": "The small picture, or null for none"})

    def get_url(self, cover: Cover) -> str | None:
        return photo_url(cover.photo, "thumb") if cover.photo else None

    @validates_schema
    def check_photo_is_given(self, data: dict, **kwargs):
        if (data["choice"] == CoverChoice.PHOTO) != (data.get("photo_id") is not None):
            raise ValidationError('Give photo_id with the choice "photo", and only then.')

    @post_load
    def make_request(self, data: dict, **kwargs) -> CoverRequest:
        return CoverRequest(**data)
