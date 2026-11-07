"""Bounded raster-image validation and confined transfer-object reads."""
from io import BytesIO
from pathlib import Path
import re
import warnings

import falcon
from PIL import Image

MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_PIXELS = 40 * 1000 * 1000
IMAGE_FORMATS = {
    "PNG": (".png",), "JPEG": (".jpg", ".jpeg"),
    "GIF": (".gif",), "WEBP": (".webp",), "BMP": (".bmp",),
    "ICO": (".ico",), "TIFF": (".tif", ".tiff"), "AVIF": (".avif",),
}
IMAGE_SUFFIXES = frozenset(s for suffixes in IMAGE_FORMATS.values() for s in suffixes)


def invalid_image():
    return falcon.HTTPBadRequest(
        title="Invalid image",
        description="Upload a supported raster image with a matching file extension.",
    )


def image_suffix(filename):
    if not isinstance(filename, str):
        raise invalid_image()
    suffix = Path(filename).suffix.lower()
    if suffix not in IMAGE_SUFFIXES:
        raise invalid_image()
    return suffix


def validate_image(data, filename):
    suffix = image_suffix(filename)
    if len(data) > MAX_IMAGE_BYTES:
        raise falcon.HTTPPayloadTooLarge(title="Image is too large")
    if not data:
        raise invalid_image()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                allowed = IMAGE_FORMATS.get(image.format)
                if (not allowed or suffix not in allowed or
                        image.width * image.height > MAX_IMAGE_PIXELS):
                    raise invalid_image()
                image.verify()
                return allowed[0]
    except (OSError, ValueError, SyntaxError,
            Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise invalid_image()


def read_import_image(bucket, key):
    if (not isinstance(key, str) or len(key) > 160 or
            not re.fullmatch(r"images/[A-Za-z0-9_-]+\.[A-Za-z0-9]{2,5}", key)):
        raise falcon.HTTPBadRequest(title="Invalid image import key")
    image_suffix(key)
    try:
        root = Path(bucket).resolve(strict=True)
        source = (root / key).resolve(strict=True)
        if root not in source.parents or not source.is_file():
            raise falcon.HTTPBadRequest(title="Invalid image import key")
        with source.open("rb") as stream:
            data = stream.read(MAX_IMAGE_BYTES + 1)
    except (OSError, ValueError):
        raise falcon.HTTPBadRequest(title="Invalid image import key")
    return data, validate_image(data, key)
