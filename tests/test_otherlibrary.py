"""Another Calibre library as a place to add books from (daf/otherlibrary.py), against a small one made here."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from daf import bookfiles, config, freebooks, importer, otherlibrary

SCHEMA = """CREATE TABLE books (id INTEGER PRIMARY KEY, title TEXT, path TEXT, has_cover BOOL);
CREATE TABLE authors (id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE books_authors_link (id INTEGER PRIMARY KEY, book INT, author INT);
CREATE TABLE tags (id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE books_tags_link (id INTEGER PRIMARY KEY, book INT, tag INT);
CREATE TABLE data (id INTEGER PRIMARY KEY, book INT, format TEXT, name TEXT);
CREATE TABLE identifiers (id INTEGER PRIMARY KEY, book INT, type TEXT, val TEXT);
INSERT INTO books VALUES (1, 'Meditations', 'A/M (1)', 1), (2, 'Poems', 'B/P (2)', 0), (3, 'Notes', 'C/N (3)', 0), (4, 'Escape', '../out', 1);
INSERT INTO authors VALUES (1, 'Marcus Aurelius'), (2, 'César Vallejo'), (3, 'King| Jr.');
INSERT INTO books_authors_link VALUES (1, 1, 1), (2, 2, 2), (3, 3, 3);
INSERT INTO tags VALUES (1, 'The Romans');
INSERT INTO books_tags_link VALUES (1, 1, 1);
INSERT INTO data VALUES (1, 1, 'PDF', 'm'), (2, 1, 'EPUB', 'm'), (3, 2, 'PDF', 'p'), (4, 3, 'MOBI', 'n'), (5, 4, 'EPUB', 'x');
INSERT INTO identifiers VALUES (1, 1, 'isbn', '9780140449334');"""


class OtherLibrary(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name) / "Shelf"
        for d, f in (("A/M (1)", "m.epub"), ("A/M (1)", "m.pdf"), ("A/M (1)", "cover.jpg"), ("B/P (2)", "p.pdf"), ("../out", "x.epub"), ("../out", "cover.jpg")):
            (self.root / d).mkdir(parents=True, exist_ok=True)
            (self.root / d / f).write_bytes(f.encode())
        c = sqlite3.connect(self.root / "metadata.db")
        c.executescript(SCHEMA)
        c.close()
        for p in (mock.patch.object(config, "OTHER_LIBRARY", self.root), mock.patch.object(freebooks, "_mark_have", lambda r: None)):
            p.start()
            self.addCleanup(p.stop)

    def ids(self, q):
        return [x["id"] for x in otherlibrary.search(q)["results"]]

    def test_search(self):
        self.assertEqual(otherlibrary.name(), "Shelf")
        self.assertEqual(self.ids("aurelius meditations"), [1])
        self.assertEqual(self.ids("cesar"), [2])                 # accents don't matter
        self.assertEqual(self.ids("romans"), [1])                # a tag
        self.assertEqual(self.ids("notes"), [])                  # nothing Daf opens
        self.assertEqual(self.ids(""), [])
        self.assertEqual([x["format"] for x in otherlibrary.search("poems")["results"]], ["PDF"])

    def test_none(self):
        with mock.patch.object(config, "OTHER_LIBRARY", None):
            self.assertIsNone(otherlibrary.name())
            with self.assertRaises(ValueError):
                otherlibrary.search("x")

    def test_add(self):
        with mock.patch.object(bookfiles, "in_calibre", lambda *a, **k: None), mock.patch.object(importer, "queue", return_value="n") as q:
            otherlibrary.add(None, 1)
            self.assertEqual(q.call_args.args[1:], ("Meditations - Marcus Aurelius.epub", b"m.epub", "library"))
            self.assertEqual(q.call_args.kwargs["isbn"], "9780140449334")
            for bad in (3, 4, 99):                               # no EPUB or PDF, outside the folder, no such book
                with self.assertRaises(ValueError):
                    otherlibrary.add(None, bad)

    def test_have_it_already(self):
        with mock.patch.object(bookfiles, "in_calibre", lambda *a, **k: {"id": 7, "title": "Meditations"}), mock.patch.object(importer, "queue", return_value="n") as q:
            with self.assertRaises(freebooks.Exists):
                otherlibrary.add(None, 1)
            self.assertEqual(otherlibrary.add(None, 1, force=True), "n")
            self.assertEqual(q.call_count, 1)

    def test_cover(self):
        self.assertEqual(otherlibrary.cover(1).read_bytes(), b"cover.jpg")
        self.assertIsNone(otherlibrary.cover(2))
        with self.assertRaises(ValueError):
            otherlibrary.cover(4)


if __name__ == "__main__":
    unittest.main()
