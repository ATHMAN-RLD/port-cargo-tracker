"""Vessel photo rules: what may be uploaded, and how it is stored.

Three jobs live here, so the model, the admin and the API all follow the
same rules:

1. vessel_photo_path   the stored file always gets a random name
2. validate_photo      refuse anything that is not a small, real photo
3. process_photo       shrink the photo and remove its hidden metadata
"""

import io
import uuid

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps

MAX_BYTES = 10 * 1024 * 1024  # 10 MB per upload (a phone photo is 2 to 8 MB)
MAX_PIXELS = 50_000_000  # refuses "decompression bombs": tiny file, huge picture.
# 50 million pixels still allows an 8000 x 6000 (48 megapixel) phone photo.
MAX_SIDE = 1600  # stored photos are shrunk to fit inside 1600 x 1600
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


def vessel_photo_path(instance, filename):
    """Where a vessel photo is saved. The name the user chose is ignored:
    a random name cannot clash with another file, and cannot smuggle in
    a path or an odd extension."""
    return f"vessels/{uuid.uuid4().hex}.jpg"


def validate_photo(upload):
    """Accept only a JPEG, PNG or WebP picture of at most 10 MB."""
    # A photo that is already stored was checked when it was uploaded.
    if getattr(upload, "_committed", False):
        return

    if upload.size > MAX_BYTES:
        raise ValidationError("The photo is larger than 10 MB. Choose a smaller one.")

    try:
        upload.seek(0)
        with Image.open(upload) as image:
            if image.format not in ALLOWED_FORMATS:
                raise ValidationError("Use a JPG, PNG or WebP photo.")
            if image.width * image.height > MAX_PIXELS:
                raise ValidationError(
                    "The photo has too many pixels. Choose a smaller picture."
                )
            image.load()  # decodes it fully: a damaged file fails here, not later
    except ValidationError:
        raise
    except Exception:  # Pillow raises several kinds of error for a bad file
        raise ValidationError("This file is not a readable photo.")
    finally:
        upload.seek(0)


def process_photo(upload):
    """Return a cleaned copy of the photo, ready to be stored.

    - turned upright if the camera recorded a rotation
    - shrunk to at most 1600 pixels on the long side (smaller files)
    - saved as JPEG, which drops hidden metadata such as the GPS position
      a phone writes into its pictures
    """
    upload.seek(0)
    with Image.open(upload) as image:
        image = ImageOps.exif_transpose(image)
        if image.mode in ("RGBA", "LA") or (
            image.mode == "P" and "transparency" in image.info
        ):
            # JPEG has no see-through areas: put the picture on white
            image = image.convert("RGBA")
            flat = Image.new("RGB", image.size, (255, 255, 255))
            flat.paste(image, mask=image.getchannel("A"))
            image = flat
        else:
            image = image.convert("RGB")
        image.thumbnail((MAX_SIDE, MAX_SIDE))

        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=85, optimize=True)
    return ContentFile(buffer.getvalue(), name=f"{uuid.uuid4().hex}.jpg") 