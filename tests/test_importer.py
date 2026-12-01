"""Daf's import folder (daf/importer.py): files that have settled go to Calibre's import op, a
duplicate is held for a decision, a failure waits in .failed, and a file sent for a Daf book ties to
the Calibre book it became. Calibre itself is a stand-in here (calibrewrite.run)."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).parent
os.environ.setdefault("DAF_STATE", str(HERE / "state-unused"))   # importing daf never touches the real state

from daf import calibrewrite, config, db, importer  # noqa: E402


class Imports(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.inbox = base / "inbox"
        state = base / "state"
        self.ops, self.answers, self.details = [], [], []
        self.p = [mock.patch.object(config, "STATE", state), mock.patch.object(config, "DB_PATH", state / "daf.db"),
                  mock.patch.object(config, "INBOX", self.inbox), mock.patch.object(config, "INBOX_IN", "/inbox"),
                  mock.patch.object(importer, "SETTLE", 0), mock.patch.object(importer, "_rebuild", lambda: None),
                  mock.patch.object(importer, "_details_later", lambda cid: self.details.append(cid)),
                  mock.patch.object(calibrewrite, "run", self.calibre)]
        for p in self.p:
            p.start()
        importer._seen.clear()
        self.c = db.connect()

    def tearDown(self):
        self.c.close()
        for p in self.p:
            p.stop()
        self.tmp.cleanup()

    def calibre(self, ops, timeout=120):
        self.ops += ops
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return {"imported": a}

    def scan(self):
        importer.scan(db.connect)                 # first look: sizes noted
        return importer.scan(db.connect)          # second: whatever hasn't changed is taken

    def row(self, iid=None):
        q = "SELECT * FROM book_imports" + (" WHERE id = ?" if iid else " ORDER BY id DESC LIMIT 1")
        return self.c.execute(q, (iid,) if iid else ()).fetchone()

    def test_a_file_dropped_in_goes_to_calibre(self):
        self.inbox.mkdir()
        (self.inbox / "Some Book.mobi").write_bytes(b"MOBI")
        self.answers.append({"id": 42, "title": "Some Book", "authors": ["A. Writer"]})
        self.assertEqual(self.scan(), 1)
        op = self.ops[0]
        self.assertEqual((op["op"], op["fmt"], op["convert"], op["force"], op["stem"]), ("import", "mobi", True, False, "Some Book"))
        self.assertTrue(op["path"].startswith("/inbox/.working/"))
        r = self.row()
        self.assertEqual((r["status"], r["cal_id"], r["source"], r["file"]), ("added", 42, "folder", None))
        self.assertEqual(list(self.inbox.rglob("*.mobi")), [])          # in the library now, so gone from the folder
        self.assertEqual(self.details, [42])

    def test_an_epub_or_pdf_isnt_converted(self):
        for name in ("a.epub", "b.pdf"):
            self.answers.append({"id": 1})
            importer.queue(self.c, name, b"x", "drop")
        self.scan()
        self.assertEqual([o["convert"] for o in self.ops], [False, False])

    def test_still_growing_or_hidden_files_wait(self):
        self.inbox.mkdir()
        (self.inbox / ".half.epub.part").write_bytes(b"x")
        (self.inbox / "half.epub.crdownload").write_bytes(b"x")
        importer.scan(db.connect)
        (self.inbox / "late.epub").write_bytes(b"x")
        self.assertEqual(importer.scan(db.connect), 0)                    # seen once only: not taken yet
        self.answers.append({"id": 5})
        self.assertEqual(importer.scan(db.connect), 1)
        self.assertEqual(len(self.ops), 1)

    def test_a_duplicate_is_held_then_decided(self):
        name = importer.queue(self.c, "Dune.epub", b"x", "drop")
        self.answers.append({"dup": 7, "title": "Dune", "authors": ["Frank Herbert"]})
        self.scan()
        r = self.row()
        self.assertEqual((r["status"], r["dup_of"], r["title"], r["author"]), ("held", 7, "Dune", "Frank Herbert"))
        self.assertTrue((self.inbox / r["file"]).is_file() and r["file"].startswith(".held/"))
        self.assertEqual([x["id"] for x in importer.listing(self.c)["need"]], [r["id"]])
        # Add to that book: the same file, into book 7
        self.answers.append({"id": 7})
        with mock.patch.object(importer.threading, "Thread", lambda target, **k: mock.Mock(start=target)):
            importer.decide(self.c, r["id"], "format")
        self.assertEqual(self.ops[-1]["into"], 7)
        r = self.row(r["id"])
        self.assertEqual((r["status"], r["cal_id"]), ("added", 7))
        self.assertEqual(self.details, [])                                 # an existing book keeps its details
        self.assertTrue(name)

    def test_add_anyway_and_let_go(self):
        for n in ("One.epub", "Two.epub"):
            importer.queue(self.c, n, b"x", "drop")
            self.answers.append({"dup": 3})
        self.scan()
        one, two = [r["id"] for r in self.c.execute("SELECT id FROM book_imports ORDER BY id")]
        self.answers.append({"id": 9})
        with mock.patch.object(importer.threading, "Thread", lambda target, **k: mock.Mock(start=target)):
            importer.decide(self.c, one, "add")
        self.assertTrue(self.ops[-1]["force"])
        self.assertEqual(self.row(one)["status"], "added")
        importer.decide(self.c, two, "drop")
        self.assertEqual(self.row(two)["status"], "gone")
        self.assertEqual([p for p in self.inbox.rglob("*") if p.is_file()], [])
        with self.assertRaises(KeyError):
            importer.decide(self.c, two, "add")                            # not waiting any more

    def test_a_failure_waits_with_its_reason(self):
        importer.queue(self.c, "Broken.epub", b"x", "drop")
        self.answers.append(calibrewrite.CalibreError("Calibre said no"))
        self.scan()
        r = self.row()
        self.assertEqual((r["status"], r["error"]), ("failed", "Calibre said no"))
        self.assertTrue(r["file"].startswith(".failed/") and (self.inbox / r["file"]).is_file())
        self.answers.append({"id": 11})
        with mock.patch.object(importer.threading, "Thread", lambda target, **k: mock.Mock(start=target)):
            importer.decide(self.c, r["id"], "retry")
        self.assertEqual(self.row(r["id"])["status"], "added")

    def test_not_a_book(self):
        self.inbox.mkdir()
        (self.inbox / "cover.jpg").write_bytes(b"\xff\xd8\xff")
        self.scan()
        r = self.row()
        self.assertEqual(r["status"], "failed")
        self.assertIn(".jpg", r["error"])
        self.assertEqual(self.ops, [])

    def test_a_file_sent_for_a_daf_book(self):
        name = importer.queue(self.c, "Dune - Frank Herbert.epub", b"x", "book", book_id="hc:12", hc_id=12,
                              title="Dune", author="Frank Herbert", isbn="978-0-441-17271-9")
        self.c.execute("INSERT INTO book_files (name, hc_id, book_id, title, author, created) VALUES (?, 12, 'hc:12', 'Dune', 'Frank Herbert', ?)",
                       (name, int(time.time())))
        self.c.commit()
        self.answers.append({"id": 30})
        self.scan()
        m = self.ops[0]["meta"]
        self.assertEqual((m["title"], m["authors"], m["identifiers"]), ("Dune", ["Frank Herbert"], {"isbn": "9780441172719", "hardcover-book": 12}))
        f = self.c.execute("SELECT cal_id, error FROM book_files WHERE name = ?", (name,)).fetchone()
        self.assertEqual(tuple(f), (30, None))
        self.assertEqual(tuple(self.c.execute("SELECT book_id, hc_book_id FROM hc_links").fetchone()), ("cal:30", 12))

    def test_names_dont_collide(self):
        a = importer.queue(self.c, "Same.epub", b"1", "drop")
        b = importer.queue(self.c, "Same.epub", b"2", "drop")
        self.assertEqual((a, b), ("Same.epub", "Same (2).epub"))
        self.assertEqual((self.inbox / b).read_bytes(), b"2")

    def test_a_title_from_the_files_name(self):
        self.assertEqual(importer.from_name("Jonathan Wolff - An Introduction to Political Philosophy (OPUS) (1996)", "folder"),
                         {"title": "An Introduction to Political Philosophy", "authors": ["Jonathan Wolff"]})
        self.assertEqual(importer.from_name("Dune - Frank Herbert", "book"), {"title": "Dune", "authors": ["Frank Herbert"]})
        self.assertEqual(importer.from_name("notes", "drop"), {"title": "notes"})
        self.inbox.mkdir()
        (self.inbox / "A Writer - A Book (2001).djvu").write_bytes(b"x")
        self.answers.append({"id": 1})
        self.scan()
        self.assertEqual(self.ops[0]["fallback"], {"title": "A Book", "authors": ["A Writer"]})

    def test_its_routes_are_its_own(self):
        from daf import app
        seen = {}
        for r in app.app.routes:
            for m in getattr(r, "methods", None) or ():
                seen.setdefault((m, r.path), []).append(r.name)
        twice = {k: v for k, v in seen.items() if len(v) > 1}
        self.assertEqual(twice, {})                                        # the first of two routes on one address hides the other
        self.assertEqual(set(app.get_book_imports(self.c)), {"need", "waiting", "done"})

    def test_the_script_has_the_import_op(self):
        self.assertIn('elif k == "import":', calibrewrite.SCRIPT)
        self.assertIn("import", calibrewrite.EMBED_AFTER)


if __name__ == "__main__":
    unittest.main()
