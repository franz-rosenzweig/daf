"""Manga read on the Kindle goes on to Komga (manga.from_kindle): the furthest page of each volume,
97% counting as the end, forward only, each step once, and nothing from before the first run.

Komga is stood in for: manga.library and manga.set_progress.
"""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).parent
os.environ.setdefault("DAF_STATE", str(HERE / "state-unused"))   # importing daf never touches the real state

from daf import config, db, manga  # noqa: E402

MD5 = "0123456789abcdef0123456789abcdef"
NOW = int(time.time())


class FromKindle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        state = Path(self.tmp.name)
        self.p = [mock.patch.object(config, "STATE", state), mock.patch.object(config, "DB_PATH", state / "daf.db")]
        for p in self.p:
            p.start()
        with db.session() as c:
            c.execute("INSERT INTO books (id, kind, title) VALUES ('md5:x', 'book', 'Some Series v03')")
            c.execute("INSERT INTO book_keys (key, book_id) VALUES (?, 'md5:x')", ("md5:" + MD5,))
            c.execute("INSERT INTO manga_books (book_id, komga_book, series, series_name) VALUES ('md5:x', 'kb1', 's1', 'Some Series')")
        self.komga = {"page": 0, "completed": False}
        self.calls = []

        def library(force=False, max_age=60):
            return {"series": {}, "books": {"kb1": {"id": "kb1", "pages": 200, **self.komga}}}

        def set_progress(bid, page, completed=False, at=None):
            self.calls.append((bid, page, completed))
            self.komga.update(page=page, completed=completed or self.komga["completed"])
            return True
        self.q = [mock.patch.object(manga, "library", library), mock.patch.object(manga, "set_progress", set_progress)]
        for q in self.q:
            q.start()

    def tearDown(self):
        for q in self.q:
            q.stop()
        for p in self.p:
            p.stop()
        self.tmp.cleanup()

    def turns(self, pages, at=None, total=200):
        at = at or NOW
        with db.session() as c:
            c.executemany("INSERT OR IGNORE INTO pages (md5, start, duration, page, total, origin) VALUES (?, ?, 20, ?, ?, 'plugin')",
                          [(MD5, at + i, n, total) for i, n in enumerate(pages)])

    def start(self, since):
        with db.session() as c:
            c.execute("INSERT INTO kv (k, v) VALUES ('manga_kindle_since', ?)", (str(since),))

    def test_first_run_only_marks_the_start(self):
        self.turns(range(1, 201), at=NOW - 86400)
        self.assertEqual(manga.from_kindle(), 0)
        self.assertEqual(self.calls, [])
        self.assertEqual(manga.from_kindle(), 0)          # reading from before the start is never sent
        self.assertEqual(self.calls, [])

    def test_furthest_page_goes_forward_once(self):
        self.start(NOW - 60)
        self.turns([10, 11, 12, 40, 41])
        self.assertEqual(manga.from_kindle(), 1)
        self.assertEqual(self.calls, [("kb1", 41, False)])
        self.assertEqual(manga.from_kindle(), 0)          # the same step isn't sent again
        self.komga.update(page=5)                         # taken back in Daf's reader
        self.assertEqual(manga.from_kindle(), 0)          # old Kindle pages don't push it forward again
        self.turns([42, 43], at=NOW + 100)
        self.assertEqual(manga.from_kindle(), 1)
        self.assertEqual(self.calls[-1], ("kb1", 43, False))

    def test_near_the_end_is_finished(self):
        self.start(NOW - 60)
        self.turns(list(range(150, 195)))                 # 194 of 200: past 97%
        self.assertEqual(manga.from_kindle(), 1)
        self.assertEqual(self.calls, [("kb1", 200, True)])

    def test_never_behind_komga(self):
        self.start(NOW - 60)
        self.komga.update(page=120)
        self.turns([50, 60])
        self.assertEqual(manga.from_kindle(), 0)
        self.assertEqual(self.calls, [])
        self.komga.update(page=200, completed=True)
        self.turns([199, 200], at=NOW + 100)
        self.assertEqual(manga.from_kindle(), 0)          # finished in Komga already
        self.assertEqual(self.calls, [])

    def test_not_a_manga_volume(self):
        self.start(NOW - 60)
        with db.session() as c:
            c.execute("DELETE FROM manga_books")
        self.turns([10, 20])
        self.assertEqual(manga.from_kindle(), 0)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
