"""Tests for vessel photo upload: the rules, the clean-up and the API.

Kept in its own file so tests.py is not touched. Run all tests with
    python manage.py test
or only these with
    python manage.py test terminal.test_vessel_photos
"""

import io
import logging
import os
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from .models import Vessel
from .photos import MAX_BYTES

TEMP_MEDIA = tempfile.mkdtemp(prefix="test-media-")


def make_image(fmt="PNG", size=(400, 300), color=(30, 90, 160), mode="RGB", exif=None):
    """A real picture, as bytes."""
    buffer = io.BytesIO()
    image = Image.new(mode, size, color)
    kwargs = {}
    if exif is not None:
        kwargs["exif"] = exif
    image.save(buffer, fmt, **kwargs)
    return buffer.getvalue()


def upload(data, name="ship.png", content_type="image/png"):
    return SimpleUploadedFile(name, data, content_type=content_type)


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class VesselPhotoApiTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA, ignore_errors=True)

    def setUp(self):
        self.user = get_user_model().objects.create_user("clerk", password="pw-12345-x")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.vessel = Vessel.objects.create(
            imo_number="9123456", name="MV Test", length_m=200, draft_m=10
        )
        self.url = f"/api/vessels/{self.vessel.pk}/photo/"

    def post_photo(self, file):
        return self.client.post(self.url, {"photo": file}, format="multipart")

    # --- reading ---------------------------------------------------------

    def test_vessel_without_photo_has_null_photo_url(self):
        response = self.client.get(f"/api/vessels/{self.vessel.pk}/")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["photo_url"])
        self.assertNotIn("photo", response.data)

    # --- a good upload ---------------------------------------------------

    def test_upload_png_is_stored_as_jpeg_with_random_name(self):
        response = self.post_photo(upload(make_image("PNG")))
        self.assertEqual(response.status_code, 200, response.data)
        url = response.data["photo_url"]
        self.assertTrue(url.startswith("/api/media/vessels/"), url)
        self.assertTrue(url.endswith(".jpg"))
        self.assertNotIn("ship", url)  # the user's file name is not kept

        self.vessel.refresh_from_db()
        with Image.open(self.vessel.photo.path) as stored:
            self.assertEqual(stored.format, "JPEG")

    def test_webp_and_jpeg_are_accepted(self):
        for fmt, name in (("WEBP", "a.webp"), ("JPEG", "a.jpg")):
            response = self.post_photo(upload(make_image(fmt), name=name))
            self.assertEqual(response.status_code, 200, (fmt, response.data))

    def test_big_picture_is_shrunk_to_1600(self):
        response = self.post_photo(upload(make_image("PNG", size=(4000, 1000))))
        self.assertEqual(response.status_code, 200, response.data)
        self.vessel.refresh_from_db()
        with Image.open(self.vessel.photo.path) as stored:
            self.assertEqual(max(stored.size), 1600)
            self.assertEqual(stored.size, (1600, 400))  # shape kept

    def test_transparent_png_is_put_on_white(self):
        data = make_image("PNG", mode="RGBA", color=(0, 0, 0, 0))
        response = self.post_photo(upload(data))
        self.assertEqual(response.status_code, 200, response.data)
        self.vessel.refresh_from_db()
        with Image.open(self.vessel.photo.path) as stored:
            self.assertEqual(stored.mode, "RGB")
            r, g, b = stored.getpixel((10, 10))
            self.assertGreater(min(r, g, b), 240)

    def test_hidden_metadata_such_as_gps_is_removed(self):
        exif = Image.Exif()
        exif[0x010F] = "SecretCameraMaker"  # Make
        exif[0x8825] = {1: "S", 2: (4.0, 3.0, 0.0)}  # a GPS block
        data = make_image("JPEG", exif=exif.tobytes())
        with Image.open(io.BytesIO(data)) as check:
            self.assertIn(0x010F, check.getexif())  # the test file does have it
        response = self.post_photo(upload(data, "p.jpg", "image/jpeg"))
        self.assertEqual(response.status_code, 200, response.data)
        self.vessel.refresh_from_db()
        with Image.open(self.vessel.photo.path) as stored:
            self.assertEqual(len(stored.getexif()), 0)
        with open(self.vessel.photo.path, "rb") as handle:
            self.assertNotIn(b"SecretCameraMaker", handle.read())

    # --- refused uploads -------------------------------------------------

    def test_text_file_named_jpg_is_refused(self):
        file = upload(b"<script>alert(1)</script>", "evil.jpg", "image/jpeg")
        response = self.post_photo(file)
        self.assertEqual(response.status_code, 400)
        self.assertIn("photo", response.data)

    def test_gif_is_refused(self):
        response = self.post_photo(upload(make_image("GIF"), "a.gif", "image/gif"))
        self.assertEqual(response.status_code, 400)
        self.assertIn("JPG, PNG or WebP", str(response.data["photo"]))

    def test_file_over_10mb_is_refused(self):
        noise = os.urandom(2000 * 2000 * 3)  # random pixels do not compress
        image = Image.frombytes("RGB", (2000, 2000), noise)
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        self.assertGreater(len(buffer.getvalue()), MAX_BYTES)
        response = self.post_photo(upload(buffer.getvalue()))
        self.assertEqual(response.status_code, 400)
        self.assertIn("10 MB", str(response.data["photo"]))

    def test_phone_photo_of_48_megapixels_is_accepted(self):
        # 8000 x 6000: the biggest phone cameras. Must still be allowed.
        response = self.post_photo(upload(make_image("PNG", size=(8000, 6000))))
        self.assertEqual(response.status_code, 200, response.data)

    def test_picture_with_too_many_pixels_is_refused(self):
        # tiny file (one flat colour) but 56 million pixels
        response = self.post_photo(upload(make_image("PNG", size=(7500, 7500))))
        self.assertEqual(response.status_code, 400)
        self.assertIn("too many pixels", str(response.data["photo"]))

    def test_truncated_picture_is_refused_not_a_server_error(self):
        data = make_image("PNG", size=(800, 800))
        response = self.post_photo(upload(data[: len(data) // 2]))
        self.assertEqual(response.status_code, 400)

    def test_request_without_a_photo_is_refused(self):
        response = self.client.post(self.url, {}, format="multipart")
        self.assertEqual(response.status_code, 400)

    def test_refused_upload_changes_nothing(self):
        self.post_photo(upload(make_image("PNG")))
        self.vessel.refresh_from_db()
        before = self.vessel.photo.name
        self.post_photo(upload(b"not a picture", "x.png"))
        self.vessel.refresh_from_db()
        self.assertEqual(self.vessel.photo.name, before)

    # --- replace and remove ----------------------------------------------

    def test_replacing_deletes_the_old_file(self):
        self.post_photo(upload(make_image("PNG")))
        self.vessel.refresh_from_db()
        old_path = self.vessel.photo.path
        self.assertTrue(os.path.exists(old_path))

        self.post_photo(upload(make_image("PNG", color=(200, 0, 0))))
        self.vessel.refresh_from_db()
        self.assertNotEqual(self.vessel.photo.path, old_path)
        self.assertFalse(os.path.exists(old_path))
        self.assertTrue(os.path.exists(self.vessel.photo.path))

    def test_delete_removes_photo_and_file(self):
        self.post_photo(upload(make_image("PNG")))
        self.vessel.refresh_from_db()
        path = self.vessel.photo.path

        response = self.client.delete(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["photo_url"])
        self.assertFalse(os.path.exists(path))
        self.vessel.refresh_from_db()
        self.assertFalse(self.vessel.photo)

    def test_delete_when_there_is_no_photo_is_harmless(self):
        response = self.client.delete(self.url)
        self.assertEqual(response.status_code, 200)

    # --- who may do it ---------------------------------------------------

    def test_must_be_logged_in(self):
        anonymous = APIClient()
        response = anonymous.post(
            self.url, {"photo": upload(make_image("PNG"))}, format="multipart"
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(anonymous.delete(self.url).status_code, 401)

    def test_unknown_vessel_is_404(self):
        response = self.client.post(
            "/api/vessels/99999/photo/",
            {"photo": upload(make_image("PNG"))},
            format="multipart",
        )
        self.assertEqual(response.status_code, 404)

    def test_vessels_still_cannot_be_created_or_edited_through_the_api(self):
        self.assertEqual(
            self.client.post("/api/vessels/", {"name": "X"}).status_code, 405
        )
        self.assertEqual(
            self.client.patch(f"/api/vessels/{self.vessel.pk}/", {"name": "X"}).status_code,
            405,
        )

    @override_settings(DEBUG=True)
    def test_uploaded_photo_can_be_fetched_while_developing(self):
        response = self.post_photo(upload(make_image("PNG")))
        fetched = APIClient().get(response.data["photo_url"])
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched["Content-Type"], "image/jpeg")

    @override_settings(DEBUG=False)
    def test_media_route_is_closed_when_debug_is_off(self):
        response = self.post_photo(upload(make_image("PNG")))
        self.assertEqual(APIClient().get(response.data["photo_url"]).status_code, 404)

    @override_settings(DEBUG=True)
    def test_media_route_cannot_read_outside_the_media_folder(self):
        # Django logs a long error message for each refused path. It is
        # expected here, so keep it out of the test output.
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        for address in (
            "/api/media/../../manage.py",
            "/api/media/%2e%2e/%2e%2e/manage.py",
        ):
            status = APIClient().get(address).status_code
            self.assertIn(status, (400, 404), address)  # refused, never served 