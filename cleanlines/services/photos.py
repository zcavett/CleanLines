"""Turning an uploaded picture into what we store: three sizes plus the facts in its EXIF.

EXIF is data a camera writes inside the image file: when, where and with what it was taken.
"""
import hashlib
import math
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from io import BytesIO
from uuid import UUID, uuid4

from PIL import ExifTags, Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

from cleanlines.database.models import Job, Photo, PhotoPhase, utc_now
from cleanlines.errors import UnreadableImage

register_heif_opener()  # teaches Pillow to open HEIC, the iPhone's default format

# Longest side in pixels. Display fills a laptop screen; thumb fills a grid square.
DISPLAY_SIZE = 2048
THUMB_SIZE = 480
# A tiny file can claim to be a gigantic picture and use up all memory when opened.
MAX_PIXELS = 100_000_000

# Pillow's name for each format we accept -> (file extension, content type).
# MPO is a JPEG with extra pictures inside, which some phones produce; the JPEG reader opens it.
FORMATS = {
    "JPEG": ("jpg", "image/jpeg"),
    "MPO": ("jpg", "image/jpeg"),
    "PNG": ("png", "image/png"),
    "WEBP": ("webp", "image/webp"),
    "HEIF": ("heic", "image/heic"),
}


@dataclass
class ProcessedPhoto:
    """Everything learned from the uploaded bytes. Not saved anywhere yet."""
    original: bytes
    display: bytes
    thumb: bytes
    extension: str
    content_type: str
    width: int
    height: int
    sha256: str
    taken_at: datetime | None
    latitude: float | None
    longitude: float | None
    exif: dict


def process_photo(data: bytes) -> ProcessedPhoto:
    """Read an uploaded file. Raises UnreadableImage if it is not a picture we support."""
    try:
        # formats limits which of Pillow's many decoders may touch a stranger's file.
        with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP", "HEIF"]) as image:
            if image.width * image.height > MAX_PIXELS:
                raise UnreadableImage("That picture is too large")
            extension, content_type = FORMATS[image.format]
            exif = image.getexif()
            taken_at = _read_taken_at(exif)
            latitude, longitude = _read_location(exif)
            facts = _exif_to_json(exif)

            # Phones save every photo sideways-on and add an EXIF note saying how to turn it.
            # exif_transpose does the turning, so the smaller copies are upright everywhere.
            upright = ImageOps.exif_transpose(image)
            return ProcessedPhoto(
                original=data,
                display=_resized_jpeg(upright, DISPLAY_SIZE),
                thumb=_resized_jpeg(upright, THUMB_SIZE),
                extension=extension,
                content_type=content_type,
                width=upright.width,
                height=upright.height,
                sha256=hashlib.sha256(data).hexdigest(),
                taken_at=taken_at,
                latitude=latitude,
                longitude=longitude,
                exif=facts,
            )
    # Damaged files fail in many ways depending on the format, so several types are caught.
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError) as error:
        raise UnreadableImage("Could not read that file as a photo. Use JPEG, PNG, WebP or HEIC.") from error


def _resized_jpeg(image: Image.Image, longest_side: int) -> bytes:
    """A smaller JPEG copy. The EXIF is left out, so these copies do not reveal the location."""
    copy = image.copy()
    copy.thumbnail((longest_side, longest_side))  # keeps the shape, never enlarges
    if copy.mode != "RGB":
        # JPEG has no transparency. Put see-through pictures on white instead of black.
        with_alpha = copy.convert("RGBA")
        copy = Image.new("RGB", copy.size, "white")
        copy.paste(with_alpha, mask=with_alpha.getchannel("A"))
        profile = None
    else:
        # The colour profile says what the RGB numbers mean. Without it iPhone photos look dull.
        profile = image.info.get("icc_profile")
    output = BytesIO()
    copy.save(output, "JPEG", quality=82, optimize=True, icc_profile=profile)
    return output.getvalue()


def _read_taken_at(exif: Image.Exif) -> datetime | None:
    details = exif.get_ifd(ExifTags.IFD.Exif)
    text = details.get(ExifTags.Base.DateTimeOriginal) or exif.get(ExifTags.Base.DateTime)
    try:
        return datetime.strptime(str(text).strip("\x00 "), "%Y:%m:%d %H:%M:%S")
    except ValueError:  # missing, or a camera with no clock set: "0000:00:00 00:00:00"
        return None


def _read_location(exif: Image.Exif) -> tuple[float | None, float | None]:
    gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
    latitude = _degrees(gps.get(ExifTags.GPS.GPSLatitude), gps.get(ExifTags.GPS.GPSLatitudeRef), "S", 90)
    longitude = _degrees(gps.get(ExifTags.GPS.GPSLongitude), gps.get(ExifTags.GPS.GPSLongitudeRef), "W", 180)
    if latitude is None or longitude is None:
        return None, None  # half a location is no use
    return latitude, longitude


def _degrees(parts, direction, negative_direction: str, limit: int) -> float | None:
    """EXIF stores 30.25 degrees north as (30, 15, 0) and "N". Maps want one signed number."""
    try:
        degrees, minutes, seconds = (float(part) for part in parts)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    value = degrees + minutes / 60 + seconds / 3600
    if not math.isfinite(value) or value > limit:
        return None
    return round(-value if direction == negative_direction else value, 6)


def _exif_to_json(exif: Image.Exif) -> dict:
    """The readable EXIF values as plain JSON types, e.g. {"Make": "Apple", "ISOSpeedRatings": 64}."""
    facts = {}
    for tags in (exif, exif.get_ifd(ExifTags.IFD.Exif)):
        for tag, value in tags.items():
            name = ExifTags.TAGS.get(tag)
            if name is None or isinstance(value, (bytes, dict, tuple)):
                continue  # binary blobs and nested data are of no use to us
            if isinstance(value, str):
                facts[name] = value.replace("\x00", "").strip()
            elif isinstance(value, int):
                facts[name] = value
            else:  # Pillow's fraction type, for values like the exposure time
                try:
                    number = float(value)
                except (TypeError, ValueError, ZeroDivisionError):
                    continue
                if math.isfinite(number):
                    facts[name] = number
    return facts


def build_photo(
    job_id: UUID, processed: ProcessedPhoto, filename: str, phase: PhotoPhase | None, caption: str,
    fallback_taken_at: datetime | None, uploaded_by: str,
) -> Photo:
    """The database row for a processed picture, with new storage keys.

    uuid4() is a random id, so keys never collide and cannot be guessed. fallback_taken_at is
    used when the picture has no capture time of its own (screenshots, pictures from a chat).
    """
    folder = f"jobs/{job_id}/photos/{uuid4()}"
    return Photo(
        job_id=job_id,
        original_key=f"{folder}/original.{processed.extension}",
        display_key=f"{folder}/display.jpg",
        thumb_key=f"{folder}/thumb.jpg",
        original_filename=filename,
        content_type=processed.content_type,
        size_bytes=len(processed.original),
        width=processed.width,
        height=processed.height,
        sha256=processed.sha256,
        taken_at=processed.taken_at or fallback_taken_at or datetime.now(),
        latitude=processed.latitude,
        longitude=processed.longitude,
        phase=phase,
        caption=caption,
        exif=processed.exif,
        uploaded_by=uploaded_by,
    )


def storage_keys(photo: Photo) -> list[str]:
    return [photo.original_key, photo.display_key, photo.thumb_key]


def update_photo(photo: Photo, changes: dict) -> None:
    """Apply only the fields that were sent, e.g. {"caption": "Water damage"}."""
    for field_name, value in changes.items():
        setattr(photo, field_name, value)


def mark_deleted(photo: Photo) -> None:
    photo.deleted_at = utc_now()


class CoverChoice(Enum):
    """Which picture stands for a job on the board and at the top of its page."""
    LATEST = "latest"  # whatever was taken last, so it keeps up by itself
    PHOTO = "photo"    # one that somebody picked
    NONE = "none"


@dataclass
class Cover:
    choice: CoverChoice
    photo: Photo | None

    @property
    def photo_id(self) -> UUID | None:
        return self.photo.id if self.photo else None


def read_cover(job: Job, best_photo: Photo | None) -> Cover:
    """best_photo comes from JobRepository.list_covers(): the chosen photo, or else the latest."""
    if job.hide_cover:
        return Cover(CoverChoice.NONE, None)
    if best_photo is not None and best_photo.is_cover:
        return Cover(CoverChoice.PHOTO, best_photo)
    return Cover(CoverChoice.LATEST, best_photo)


def choose_cover(job: Job, choice: CoverChoice, chosen: Photo | None) -> None:
    """If the chosen photo is deleted later, the job goes back to showing its latest one."""
    job.hide_cover = choice == CoverChoice.NONE
    for photo in job.photos:
        photo.is_cover = photo is chosen
