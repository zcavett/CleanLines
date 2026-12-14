"""Makes small picture files for tests, with the EXIF a phone would write."""
from io import BytesIO

from PIL import ExifTags, Image
from pillow_heif import register_heif_opener

register_heif_opener()


def make_picture(
    size=(400, 300), color="blue", format="JPEG", mode="RGB", taken_at=None, rotated=False, location=None
) -> bytes:
    exif = Image.Exif()
    if taken_at or rotated or location:
        exif[ExifTags.Base.Make] = "TestCam"
    if taken_at:
        exif.get_ifd(ExifTags.IFD.Exif)[ExifTags.Base.DateTimeOriginal] = taken_at
    if rotated:
        exif[ExifTags.Base.Orientation] = 6  # "turn me a quarter turn clockwise"
    if location:
        latitude, longitude = location
        gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
        gps[ExifTags.GPS.GPSLatitudeRef] = "S" if latitude < 0 else "N"
        gps[ExifTags.GPS.GPSLatitude] = _degrees_minutes_seconds(latitude)
        gps[ExifTags.GPS.GPSLongitudeRef] = "W" if longitude < 0 else "E"
        gps[ExifTags.GPS.GPSLongitude] = _degrees_minutes_seconds(longitude)
    output = BytesIO()
    Image.new(mode, size, color).save(output, format, exif=exif)
    return output.getvalue()


def _degrees_minutes_seconds(value: float) -> tuple[float, float, float]:
    value = abs(value)
    return float(int(value)), (value - int(value)) * 60, 0.0
