"""Books on paper: reading-log lines that name the book and the pages, Daf's own paper copies, and a manga
line that stays out of the paper minutes (manga lines once came back as paper sittings and counted twice)."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).parent
os.environ.setdefault("DAF_STATE", str(HERE / "state-unused"))   # importing daf never touches the real state

from daf import config, db, paperbooks  # noqa: E402
from daf.sources import paper  # noqa: E402

LOG = """---
type: reading-log
---

- 2026-12-19 · paper · 15 min · 8 pages
- 2026-12-20 · paper · 30 min · 24 pages · p. 112–136 · [[📚 The Odyssey|The Odyssey]] · on the porch
- 2026-12-21 · paper · 20 min · p. 136-150 · *The Odyssey*
- 2026-12-21 · manga · 12 min · A Manga v1
- 2026-12-21 · paper · 10 min · *A Magazine*
"""


class PaperBooks(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root = Path(t.name)
        vault = root / "vault"
        (vault / "Reference" / "reading").mkdir(parents=True)
        (vault / "Reference" / "reading" / "Reading Log 2026.md").write_text(LOG, encoding="utf-8")
        for p in (mock.patch.object(config, "STATE", root / "state"), mock.patch.object(config, "DB_PATH", root / "state" / "daf.db"),
                  mock.patch.object(config, "VAULT", vault), mock.patch.object(config, "READING_LOG_DIR", vault / "Reference" / "reading")):
            p.start()
            self.addCleanup(p.stop)
        self.c = db.connect()
        self.addCleanup(self.c.close)
        self.c.execute("INSERT INTO books (id, kind, title, author, vault_path) VALUES "
                       "('vault:the-odyssey', 'book', 'The Odyssey', 'Homer', 'Reference/books/📚 The Odyssey.md'), "
                       "('cal:7', 'book', 'Walden', 'Thoreau', NULL)")

    def test_parse(self):
        e = paper.parse(LOG)
        self.assertEqual([x["kind"] for x in e], ["paper", "paper", "paper", "manga", "paper"])
        self.assertEqual((e[0]["pages"], e[0]["page_from"], e[0]["book"]), (8, None, None))              # an old line
        self.assertEqual((e[1]["pages"], e[1]["page_from"], e[1]["page_to"], e[1]["note"]), (24, 112, 136, "on the porch"))
        self.assertEqual(e[1]["book"], {"note": "📚 The Odyssey", "title": "The Odyssey"})
        self.assertEqual((e[2]["pages"], e[2]["book"]), (14, {"note": None, "title": "The Odyssey"}))   # pages from the range

    def test_import_and_copy(self):
        paper.import_entries(self.c)
        rows = self.c.execute("SELECT source, item, title, pages, page_to, seconds FROM sessions ORDER BY day, id").fetchall()
        self.assertEqual([r["source"] for r in rows], ["paper"] * 4)                                        # no manga as paper
        self.assertEqual([r["item"] for r in rows], [None, "vault:the-odyssey", "vault:the-odyssey", None])
        self.assertEqual(rows[3]["title"], "A Magazine")
        paperbooks.set_copy(self.c, "vault:the-odyssey", reading=True, total=374)
        i = paperbooks.info(self.c, "vault:the-odyssey")
        self.assertEqual((i["reading"], i["total"], i["page"], i["last_day"], i["minutes"]), (True, 374, 150, "2026-12-21", 50))
        self.assertAlmostEqual(paperbooks.pace(self.c), round(65 / 46, 2))
        listed = paperbooks.listing(self.c, lambda r: {"id": r["id"], "title": r["title"]})
        self.assertEqual([b["id"] for b in listed["reading"]], ["vault:the-odyssey"])

    def test_set_copy(self):
        with self.assertRaises(KeyError):
            paperbooks.set_copy(self.c, "cal:999")
        self.assertFalse(paperbooks.set_copy(self.c, "cal:7")["reading"])
        self.assertTrue(paperbooks.set_copy(self.c, "cal:7", reading=True)["reading"])
        done = paperbooks.set_copy(self.c, "cal:7", finished=True, total=0)
        self.assertEqual((done["reading"], done["total"], bool(done["finished"])), (False, None, True))
        self.assertIsNone(paperbooks.set_copy(self.c, "cal:7", on=False))
        self.assertIsNone(paperbooks.info(self.c, "cal:7"))

    def test_book_text(self):
        rows = {r["id"]: r for r in self.c.execute("SELECT * FROM books")}
        self.assertEqual(paper.book_text(rows["vault:the-odyssey"]), "[[📚 The Odyssey|The Odyssey]]")
        self.assertEqual(paper.book_text(rows["cal:7"]), "*Walden*")
        self.c.execute("UPDATE books SET title = 'Odd [title] | *with* · marks' WHERE id = 'cal:7'")
        self.assertEqual(paper.book_text(self.c.execute("SELECT * FROM books WHERE id = 'cal:7'").fetchone()), "*Odd title with marks*")


if __name__ == "__main__":
    unittest.main()
