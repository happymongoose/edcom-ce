import io
from pathlib import Path
import tempfile
import unittest
import sys
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api.shared import s3


class TestStoragePathSecurity(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="edcom-owned-storage-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.bucket = self.root / "bucket"
        self.bucket.mkdir()
        self.sentinel = self.root / "owned-outside.txt"
        self.sentinel.write_bytes(b"Owned boundary sentinel")

    def test_normal_namespaced_read_write_copy_range_stream_list_and_delete(self):
        bucket = str(self.bucket)
        s3.s3_write(bucket, "templates/owned.html", b"Owned send body")
        self.assertEqual(s3.s3_read(bucket, "templates/owned.html"), b"Owned send body")
        self.assertEqual(s3.s3_read_range(bucket, "templates/owned.html", 6, 4), b"send")
        with s3.s3_read_stream(bucket, "templates/owned.html") as stream:
            self.assertEqual(stream.read(), b"Owned send body")
        s3.s3_copy(bucket, "templates/owned.html", bucket, "images/copied.png")
        s3.s3_write_stream(bucket, "lists/owned.txt", io.BytesIO(b"Email\nowned@example.invalid\n"))
        with s3.s3_open_write(bucket, "lists/second.txt") as stream:
            stream.write(b"Second")
        self.assertEqual([x.key for x in s3.s3_list(bucket, "templates/")], ["templates/owned.html"])
        self.assertEqual(len(s3.s3_list(bucket, "")), 4)
        s3.s3_delete(bucket, "templates/owned.html")
        self.assertFalse((self.bucket / "templates/owned.html").exists())

    def test_invalid_keys_are_rejected_before_read_write_or_delete(self):
        keys = ["../owned-outside.txt", str(self.sentinel), "images/../../owned-outside.txt",
                "images/..\\owned-outside.txt", "", None, 123, "owned\x00.txt"]
        for key in keys:
            for operation in [
                lambda: s3.s3_read(str(self.bucket), key),
                lambda: s3.s3_read_stream(str(self.bucket), key),
                lambda: s3.s3_read_range(str(self.bucket), key, 0, 1),
                lambda: s3.s3_size(str(self.bucket), key),
                lambda: s3.s3_delete(str(self.bucket), key),
                lambda: s3.s3_write(str(self.bucket), key, b"Owned"),
                lambda: s3.s3_write_stream(str(self.bucket), key, io.BytesIO(b"Owned")),
                lambda: s3.s3_open_write(str(self.bucket), key),
            ]:
                with self.subTest(key=key):
                    with self.assertRaises(s3.InvalidObjectKey):
                        operation()
                    self.assertEqual(self.sentinel.read_bytes(), b"Owned boundary sentinel")

    def test_copy_confines_both_its_source_and_destination(self):
        s3.s3_write(str(self.bucket), "owned.txt", b"Inside")
        for source, target in [("../owned-outside.txt", "copy.txt"), ("owned.txt", "../owned-outside.txt")]:
            with self.subTest(source=source, target=target):
                with self.assertRaises(s3.InvalidObjectKey):
                    s3.s3_copy(str(self.bucket), source, str(self.bucket), target)
        self.assertEqual(self.sentinel.read_bytes(), b"Owned boundary sentinel")
        self.assertFalse((self.bucket / "copy.txt").exists())

    def test_symlink_escape_is_rejected_for_files_and_parent_directories(self):
        (self.bucket / "outside.txt").symlink_to(self.sentinel)
        (self.bucket / "outside-dir").symlink_to(self.root, target_is_directory=True)
        for key in ["outside.txt", "outside-dir/owned-outside.txt"]:
            with self.subTest(key=key):
                with self.assertRaises(s3.InvalidObjectKey):
                    s3.s3_read(str(self.bucket), key)
                with self.assertRaises(s3.InvalidObjectKey):
                    s3.s3_delete(str(self.bucket), key)
                with self.assertRaises(s3.InvalidObjectKey):
                    s3.s3_write(str(self.bucket), key, b"Owned")
        self.assertEqual(self.sentinel.read_bytes(), b"Owned boundary sentinel")
        self.assertEqual(s3.s3_list(str(self.bucket), ""), [])

    def test_listing_rejects_escape_prefix_and_keeps_internal_symlink_semantics(self):
        with self.assertRaises(s3.InvalidObjectKey):
            s3.s3_list(str(self.bucket), "../")
        s3.s3_write(str(self.bucket), "owned.txt", b"Inside")
        (self.bucket / "link.txt").symlink_to(self.bucket / "owned.txt")
        self.assertEqual(s3.s3_read(str(self.bucket), "link.txt"), b"Inside")
        s3.s3_delete(str(self.bucket), "link.txt")
        self.assertEqual((self.bucket / "owned.txt").read_bytes(), b"Inside")

    def test_invalid_writes_do_not_allocate_unowned_temporary_files(self):
        with patch("api.shared.s3.tempfile.mkstemp") as temporary:
            for write in [
                lambda: s3.s3_write(str(self.bucket), "../owned-outside.txt", b"Owned"),
                lambda: s3.s3_write_stream(str(self.bucket), "../owned-outside.txt", io.BytesIO(b"Owned")),
            ]:
                with self.assertRaises(s3.InvalidObjectKey):
                    write()
            temporary.assert_not_called()
