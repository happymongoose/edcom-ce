import io
import os
from pathlib import Path
import struct
import tempfile
import zlib
from unittest.mock import patch

from PIL import Image
import test_base
from api.shared.image_upload import MAX_IMAGE_BYTES


class TestImageUploadSecurity(test_base.TestBase):
    def setUp(self):
        super().setUp()
        self.directory = tempfile.TemporaryDirectory(prefix="edcom-owned-images-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.public = self.root / "public"
        self.transfer = self.root / "transfer"
        self.public.mkdir()
        (self.transfer / "images").mkdir(parents=True)
        change = patch.dict(os.environ, {
            "s3_imagebucket": str(self.public),
            "s3_transferbucket": str(self.transfer),
        })
        change.start()
        self.addCleanup(change.stop)
        self.headers = {
            "X-Auth-UID": self.user_cookie["uid"],
            "X-Auth-Cookie": self.user_cookie["id"],
        }

    def image(self, kind="PNG"):
        stream = io.BytesIO()
        Image.new("RGB", (4, 3), (20, 90, 120)).save(stream, format=kind)
        return stream.getvalue()

    def multipart(self, filename, data, second=False):
        boundary = "OwnedImageFixtureBoundary"
        part = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                f'filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode()
        body = part + data + b"\r\n"
        if second:
            body += part + data + b"\r\n"
        body += f"--{boundary}--\r\n".encode()
        return self.simulate_post(
            "/api/imageupload", body=body,
            headers=dict(self.headers, **{"Content-Type": "multipart/form-data; boundary=" + boundary}),
        )

    def import_key(self, key):
        return self.simulate_post("/api/imageimport", json={"key": key}, headers=self.headers)

    def test_common_raster_uploads_preserve_exact_bytes(self):
        for kind, suffix in [("PNG", "png"), ("JPEG", "jpeg"), ("GIF", "gif"), ("WEBP", "webp")]:
            with self.subTest(kind=kind):
                data = self.image(kind)
                response = self.multipart("owned." + suffix.upper(), data)
                self.assertEqual(response.status_code, 200, response.text)
                key = response.json["link"].rsplit("/", 1)[1]
                self.assertEqual((self.public / key).read_bytes(), data)
                self.assertEqual(key.rsplit(".", 1)[1], "jpg" if kind == "JPEG" else suffix)

    def test_html_svg_and_script_extensions_are_not_published(self):
        for name, data in [
            ("owned.html", b"<h1>Owned inert HTML</h1>"),
            ("owned.svg", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"),
            ("owned.js", b"/* owned inert probe */"),
            ("owned.html", self.image()),
        ]:
            with self.subTest(name=name):
                self.assertEqual(self.multipart(name, data).status_code, 400)
        self.assertEqual(list(self.public.iterdir()), [])

    def test_disguised_corrupt_empty_and_mismatched_images_are_rejected(self):
        for name, data in [
            ("owned.png", b"<h1>Owned inert HTML</h1>"),
            ("owned.png", b""),
            ("owned.png", b"\x89PNG\r\n\x1a\n"),
            ("owned.jpg", self.image()),
            ("owned.png", self.image()[:-8]),
        ]:
            with self.subTest(name=name, size=len(data)):
                self.assertEqual(self.multipart(name, data).status_code, 400)
        self.assertEqual(list(self.public.iterdir()), [])

    def test_nonmultipart_and_multiple_file_requests_are_rejected(self):
        response = self.simulate_post("/api/imageupload", body=b"owned", headers=dict(
            self.headers, **{"Content-Type": "application/octet-stream"}))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.multipart("owned.png", self.image(), second=True).status_code, 400)
        self.assertEqual(list(self.public.iterdir()), [])

    def test_oversized_multipart_is_rejected_before_publication(self):
        response = self.multipart("owned.png", b"x" * (MAX_IMAGE_BYTES + 1))
        self.assertEqual(response.status_code, 413)
        self.assertEqual(list(self.public.iterdir()), [])

    def test_image_pixel_bomb_is_rejected_without_decoding_pixels(self):
        data = bytearray(self.image())
        data[16:24] = struct.pack(">II", 100000, 100000)
        data[29:33] = struct.pack(">I", zlib.crc32(data[12:29]) & 0xffffffff)
        self.assertEqual(self.multipart("owned.png", bytes(data)).status_code, 400)
        self.assertEqual(list(self.public.iterdir()), [])

    def test_staged_image_round_trip_uses_generated_key_and_preserves_bytes(self):
        data = self.image()
        staged = self.simulate_post("/api/uploadfile?type=img&ext=png", body=data,
                                   headers=dict(self.headers, **{"Content-Type": "application/octet-stream"}))
        self.assertEqual(staged.status_code, 200, staged.text)
        key = staged.json["key"]
        self.assertTrue(key.startswith("images/"))
        self.assertEqual((self.transfer / key).read_bytes(), data)
        response = self.import_key(key)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse((self.transfer / key).exists())
        self.assertEqual((self.public / response.json["url"].rsplit("/", 1)[1]).read_bytes(), data)

    def test_staging_rejects_html_and_disguised_image_bytes(self):
        for extension, data in [("html", b"<h1>Owned</h1>"), ("png", b"<h1>Owned</h1>")]:
            with self.subTest(extension=extension):
                response = self.simulate_post("/api/uploadfile?type=img&ext=" + extension,
                                             body=data, headers=self.headers)
                self.assertEqual(response.status_code, 400)
        self.assertEqual(list((self.transfer / "images").iterdir()), [])

    def test_staging_enforces_the_image_size_limit(self):
        response = self.simulate_post("/api/uploadfile?type=img&ext=png",
                                     body=b"x" * (MAX_IMAGE_BYTES + 1), headers=self.headers)
        self.assertEqual(response.status_code, 413)
        self.assertEqual(list((self.transfer / "images").iterdir()), [])

    def test_import_rejects_traversal_without_reading_or_deleting_the_sentinel(self):
        sentinel = self.root / "owned-sentinel.png"
        data = self.image()
        sentinel.write_bytes(data)
        for key in ["../owned-sentinel.png", str(sentinel), "images/../../owned-sentinel.png",
                    "images/..\\owned-sentinel.png", "images/%2e%2e/owned-sentinel.png"]:
            with self.subTest(key=key):
                self.assertEqual(self.import_key(key).status_code, 400)
                self.assertEqual(sentinel.read_bytes(), data)
        self.assertEqual(list(self.public.iterdir()), [])

    def test_import_rejects_a_symlink_outside_the_transfer_root(self):
        sentinel = self.root / "owned-sentinel.png"
        data = self.image()
        sentinel.write_bytes(data)
        (self.transfer / "images/owned.png").symlink_to(sentinel)
        self.assertEqual(self.import_key("images/owned.png").status_code, 400)
        self.assertEqual(sentinel.read_bytes(), data)
        self.assertEqual(list(self.public.iterdir()), [])

    def test_import_rejects_invalid_keys_and_nonimage_namespaces(self):
        for key in [None, "", 123, [], {}, "lists/owned.txt", "images/owned.html",
                    "images//owned.png", "images/owned.png/more", "images/missing.png"]:
            with self.subTest(key=key):
                self.assertEqual(self.import_key(key).status_code, 400)
        for document in [[], ["owned"], "owned"]:
            response = self.simulate_post("/api/imageimport", json=document, headers=self.headers)
            self.assertEqual(response.status_code, 400)
        self.assertEqual(list(self.public.iterdir()), [])

    def test_import_retains_invalid_and_oversized_private_objects(self):
        for name, data, status in [
            ("images/invalid.png", b"<h1>Owned</h1>", 400),
            ("images/large.png", b"x" * (MAX_IMAGE_BYTES + 1), 413),
        ]:
            with self.subTest(name=name):
                (self.transfer / name).write_bytes(data)
                self.assertEqual(self.import_key(name).status_code, status)
                self.assertTrue((self.transfer / name).exists())
        self.assertEqual(list(self.public.iterdir()), [])

    def test_csv_transfer_upload_remains_unchanged(self):
        data = b"Email,First Name\nowned@example.invalid,Owned\n"
        response = self.simulate_post("/api/uploadfile?type=csv&ext=csv", body=data, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json["key"].startswith("lists/"))
        self.assertEqual((self.transfer / response.json["key"]).read_bytes(), data)

    def test_oversized_feedback_uses_the_installed_falcon_413_exception(self):
        response = self.simulate_post(
            "/api/events/owned-boundary-fixture",
            body=b'{"owned":"' + b"x" * (2 * 1024 * 1024) + b'"}',
            headers=dict(self.headers, **{"Content-Type": "application/json"}),
        )
        self.assertEqual(response.status_code, 413)

    def test_unexpected_request_errors_do_not_log_credentials_or_recipient_values(self):
        from types import SimpleNamespace
        import falcon
        import api.app as application_module
        secret = "owned-secret-test-marker"
        request = SimpleNamespace(
            path="/api/contactdata/owned@example.invalid",
            uri_template="/api/contactdata/{email}", method="GET",
            params={"accesskey": secret}, headers={"X-Auth-Cookie": secret, "Authorization": secret},
        )
        with patch("api.app.log") as logger:
            with self.assertRaises(falcon.HTTPInternalServerError):
                application_module.falcon_error_handler(RuntimeError(secret), request, None, {})
            recorded = repr(logger.mock_calls)
            self.assertNotIn(secret, recorded)
            self.assertNotIn("owned@example.invalid", recorded)
            self.assertIn("/api/contactdata/{email}", recorded)
            self.assertIn("RuntimeError", recorded)

    def test_unmatched_error_diagnostics_keep_frames_without_raw_url_or_exception_text(self):
        from types import SimpleNamespace
        import falcon
        import api.app as application_module
        secret = "owned-sensitive-exception-marker"
        request = SimpleNamespace(path="/owned-private-path", uri_template=None, method="POST")
        try:
            raise ValueError(secret)
        except ValueError as error:
            with patch("api.app.log") as logger:
                with self.assertRaises(falcon.HTTPInternalServerError):
                    application_module.falcon_error_handler(error, request, None, {})
                recorded = repr(logger.mock_calls)
                self.assertNotIn(secret, recorded)
                self.assertNotIn("/owned-private-path", recorded)
                self.assertIn("unmatched-request", recorded)
                self.assertIn("test_image_upload_security.py", recorded)

    def proxy_request(self, cookie):
        from types import SimpleNamespace
        values = {"uid": cookie["uid"], "cookieid": cookie["id"]}
        return SimpleNamespace(get_param=values.get)

    def test_image_proxy_accepts_current_valid_customer_authority(self):
        from api.app import HTMLPreviewImage
        HTMLPreviewImage()._check_auth(self.proxy_request(self.user_cookie))

    def test_image_proxy_rejects_disabled_and_banned_users(self):
        import falcon
        from api.app import HTMLPreviewImage
        uid = self.user_cookie["uid"]
        old = self.db.users.get(uid)
        try:
            for field in ["disabled", "banned"]:
                with self.subTest(field=field):
                    self.db.users.patch(uid, {field: True})
                    with self.assertRaises(falcon.HTTPUnauthorized):
                        HTMLPreviewImage()._check_auth(self.proxy_request(self.user_cookie))
                    self.db.users.patch(uid, {field: old.get(field, False)})
        finally:
            self.db.users.patch(uid, {field: old.get(field, False) for field in ["disabled", "banned"]})

    def test_image_proxy_rejects_stale_admin_role(self):
        import falcon
        from api.app import HTMLPreviewImage
        uid = self.admin_cookie["uid"]
        old = self.db.users.get(uid).get("admin", False)
        try:
            self.db.users.patch(uid, {"admin": False})
            with self.assertRaises(falcon.HTTPUnauthorized):
                HTMLPreviewImage()._check_auth(self.proxy_request(self.admin_cookie))
        finally:
            self.db.users.patch(uid, {"admin": old})

    def test_image_proxy_rejects_moved_accounts(self):
        import falcon
        from api.app import HTMLPreviewImage
        uid = self.user_cookie["uid"]
        old = self.db.users.get(uid)["cid"]
        try:
            self.db.execute("update users set cid=%s where id=%s", self.admin_cookie["cid"], uid)
            with self.assertRaises(falcon.HTTPUnauthorized):
                HTMLPreviewImage()._check_auth(self.proxy_request(self.user_cookie))
        finally:
            self.db.execute("update users set cid=%s where id=%s", old, uid)
