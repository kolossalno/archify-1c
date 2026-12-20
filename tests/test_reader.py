import os
import tempfile
import unittest
from unittest import mock

import common  # noqa: F401
from archify1c import files as fmod


class ReaderTests(unittest.TestCase):
    def test_decode_utf8_bom_and_plain(self):
        text, enc = fmod.decode_bytes("Привет".encode("utf-8"))
        self.assertEqual(text, "Привет")
        self.assertEqual(enc, "utf-8")
        text, enc = fmod.decode_bytes(b"\xef\xbb\xbf" + "Привет".encode("utf-8"))
        self.assertEqual(text, "Привет")
        self.assertEqual(enc, "utf-8-bom")

    def test_decode_utf16_bom(self):
        text, enc = fmod.decode_bytes("Привет".encode("utf-16"))
        self.assertEqual(text, "Привет")
        self.assertTrue(enc.startswith("utf-16"))

    def test_decode_cp1251_russian_identifiers(self):
        source = "Процедура Привет() Экспорт\n    Сообщить(\"Привет, мир\");\nКонецПроцедуры\n"
        text, enc = fmod.decode_bytes(source.encode("cp1251"))
        self.assertEqual(enc, "windows-1251")
        self.assertEqual(text, source)

    def test_read_text_preserves_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "Модуль.bsl")
            raw = "Процедура Тест() Экспорт\nКонецПроцедуры\n".encode("cp1251")
            with open(p, "wb") as h:
                h.write(raw)
            before = os.stat(p)
            text, enc = fmod.read_text(p)
            after = os.stat(p)
            self.assertIn("Процедура Тест", text)
            self.assertEqual(enc, "windows-1251")
            self.assertEqual(before.st_mtime_ns, after.st_mtime_ns)
            self.assertEqual(before.st_size, after.st_size)
            with open(p, "rb") as h:
                self.assertEqual(h.read(), raw)

    def test_transient_lock_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "file.txt")
            with open(p, "wb") as h:
                h.write(b"ok")
            real_open = open
            calls = {"n": 0}

            def fake_open(*args, **kwargs):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise PermissionError("locked by another process")
                return real_open(*args, **kwargs)

            with mock.patch("builtins.open", side_effect=fake_open):
                data = fmod.read_bytes(p, retries=2, delay=0.001)
            self.assertEqual(data, b"ok")
            self.assertEqual(calls["n"], 2)

    def test_read_only_failure_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "missing.txt")
            with self.assertRaises(fmod.FileReadError):
                fmod.read_bytes(p, retries=1, delay=0.001)

    def test_snapshot_tree_detects_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "a.txt")
            with open(p, "wb") as h:
                h.write(b"1")
            snap = fmod.snapshot_tree(tmp)
            self.assertTrue(fmod.tree_unchanged(snap, fmod.snapshot_tree(tmp)))
            with open(p, "wb") as h:
                h.write(b"22")
            self.assertFalse(fmod.tree_unchanged(snap, fmod.snapshot_tree(tmp)))


if __name__ == "__main__":
    unittest.main()
