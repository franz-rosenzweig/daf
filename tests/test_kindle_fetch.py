"""Get books on the Kindle (daf/kindlefetch.py): Daf's books that aren't on the Kindle, the ones being
read first; Add a book's searches with what a tap does; and each kind of tap: a book Daf has goes to
the Kindle's queue now, a free book or a Shelfmark file once Calibre has it, a Hardcover book on Want
to read until its file comes.

Hardcover, the public-domain sites, Shelfmark and the book files are stood in for.
"""
import asyncio
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).parent
os.environ.setdefault("DAF_STATE", str(HERE / "state-unused"))   # importing daf never touches the real state

from daf import app, config, db, freebooks, hardcover, importer, kindlefetch, kindlequeue, shelfmark  # noqa: E402

NOW = int(time.time())


class GetBooks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        state = Path(self.tmp.name)
        self.p = [mock.patch.object(config, "STATE", state), mock.patch.object(config, "DB_PATH", state / "daf.db")]
        for p in self.p:
            p.start()
        self.c = db.connect()
        for bid, title, author, status, last, cid in [
                ("cal:1", "Middlemarch", "George Eliot", "read", NOW - 900, 1),
                ("cal:2", "The Brothers Karamazov", "Fyodor Dostoevsky", "reading", NOW - 100, 2),
                ("cal:3", "Phaedo", "Plato", "to-read", None, 3),
                ("cal:4", "Crito", "Plato", None, None, 4),
                ("cal:5", "On the Kindle", "Someone", "reading", NOW, 5),
                ("hc:9", "No File", "Someone", "to-read", None, None)]:
            self.c.execute("INSERT INTO books (id, kind, title, author, status, last_read, calibre_id) VALUES (?, 'book', ?, ?, ?, ?, ?)",
                           (bid, title, author, status, last, cid))
        self.c.execute("INSERT INTO books (id, kind, title, author, calibre_id, private) VALUES ('cal:6', 'book', 'Private', 'X', 6, 1)")
        self.c.execute("INSERT INTO kindle_files (path, book_id, shelf, seen) VALUES ('Books/On the Kindle (5).epub', 'cal:5', 'Books', ?)", (NOW,))
        self.c.commit()
        self.queued = []

    def tearDown(self):
        self.c.close()
        for p in self.p:
            p.stop()
        self.tmp.cleanup()

    def queue(self, c, bid, shelf=None):
        if bid.startswith("hc:"):
            raise LookupError("Daf doesn't have this book's file yet")
        self.queued.append((bid, shelf))
        c.execute("INSERT OR REPLACE INTO kindle_queue (id, kind, ref, name, shelf, path, size, requested) VALUES (?, 'book', ?, 'x', ?, '/x', 1, ?)",
                  (f"book:{bid}", bid, shelf, NOW))

    def test_whats_not_on_the_kindle(self):
        got = kindlefetch.library(self.c)
        self.assertEqual([x["do"]["id"] for x in got], ["cal:2", "cal:3", "cal:4", "cal:1"])   # reading, want to read, the rest, read
        self.assertEqual((got[0]["sub"], got[0]["button"]), ("Fyodor Dostoevsky · Reading", "Get"))
        self.assertEqual([x["do"]["id"] for x in kindlefetch.library(self.c, "plato")], ["cal:3", "cal:4"])
        self.assertEqual([x["do"]["id"] for x in kindlefetch.library(self.c, "brothers dost")], ["cal:2"])
        with mock.patch.object(kindlequeue, "queue_book", self.queue):
            self.assertEqual(kindlefetch.get(self.c, {"kind": "book", "id": "cal:3"}, "Nightstand"), {"when": "now"})
        self.assertEqual(self.queued, [("cal:3", "Nightstand")])
        x = [x for x in kindlefetch.library(self.c) if x["do"]["id"] == "cal:3"][0]
        self.assertEqual((x["state"], x["button"]), ("Waiting", ""))

    def test_a_search_on_hardcover(self):
        hits = [{"id": 11, "title": "Phaedo", "author": "Plato", "year": -360, "book_id": "cal:3", "has_file": True},
                {"id": 12, "title": "Republic", "author": "Plato", "book_id": None, "status": "Want to read"},
                {"id": 13, "title": "Laws", "author": "Plato", "book_id": "hc:9", "has_file": False}]
        with mock.patch.object(hardcover, "find_books", lambda c, q: hits):
            got = kindlefetch.find(self.c, "hc", "plato")["results"]
        self.assertEqual([(x["state"], x["button"], x["do"]["kind"]) for x in got],
                         [("In Daf", "Get", "book"), ("On Hardcover: Want to read", "Add", "hc"), ("In Daf, no file yet", "Add", "hc")])
        with mock.patch.object(kindlequeue, "queue_book", self.queue), \
             mock.patch.object(hardcover, "add_book", lambda c, s, hid, st, shelf: {12: "hc:12", 13: "hc:9"}[hid]):
            self.assertEqual(kindlefetch.get(self.c, got[1]["do"], "Books"), {"when": "want"})   # no file: on the Kindle when it comes
        with mock.patch.object(hardcover, "find_books", mock.Mock(side_effect=hardcover.HardcoverError("Hardcover didn't answer"))):
            self.assertEqual(kindlefetch.find(self.c, "hc", "plato"), {"results": [], "failed": ["Hardcover didn't answer"]})
        with self.assertRaises(ValueError):
            kindlefetch.find(self.c, "elsewhere", "plato")

    def test_a_free_book_goes_on_once_calibre_has_it(self):
        res = {"results": [{"source": "se", "id": "plato/dialogues", "title": "Dialogues", "author": "Plato", "have": None},
                           {"source": "pg", "id": "1658", "title": "Crito", "author": "Plato", "have": "cal:4"}], "failed": ["Project Gutenberg"]}
        with mock.patch.object(freebooks, "search", lambda q: res):
            got = kindlefetch.find(self.c, "free", "plato")
        self.assertEqual(got["failed"], ["Project Gutenberg"])
        self.assertEqual([(x["sub"], x["button"], x["do"]["kind"]) for x in got["results"]],
                         [("Plato · Standard Ebooks", "Get", "free"), ("Plato · Project Gutenberg", "Get", "book")])
        with mock.patch.object(freebooks, "add", lambda c, src, i, t, a: "Dialogues - Plato.epub"):
            self.assertEqual(kindlefetch.get(self.c, got["results"][0]["do"], "Books"), {"when": "later"})
        # the import ties the file to its Calibre book, and the next rebuild sends it
        importer._settled(self.c, "Dialogues - Plato.epub", 7)
        self.c.execute("INSERT INTO books (id, kind, title, author, calibre_id) VALUES ('cal:7', 'book', 'Dialogues', 'Plato', 7)")
        with mock.patch.object(kindlequeue, "queue_book", self.queue):
            kindlequeue.follow_up(self.c)
        self.assertEqual(self.queued, [("cal:7", "Books")])
        # Calibre had it all along: that book, now
        with mock.patch.object(freebooks, "add", mock.Mock(side_effect=freebooks.Exists("Calibre has it already: Crito", "cal:4"))), \
             mock.patch.object(kindlequeue, "queue_book", self.queue):
            self.assertEqual(kindlefetch.get(self.c, {"kind": "free", "source": "pg", "id": "1658", "title": "Crito", "author": "Plato"}, None), {"when": "now"})
        self.assertEqual(self.queued[-1], ("cal:4", "Books"))

    def test_shelfmark(self):
        with mock.patch.object(shelfmark, "search", lambda q: {"mode": "universal", "hits": [{"provider": "hardcover", "id": "77", "title": "Symposium", "author": "Plato", "year": 2001, "have": None}]}):
            got = kindlefetch.find(self.c, "sm", "symposium")["results"]
        self.assertEqual((got[0]["button"], got[0]["do"]["kind"]), ("Files", "smbook"))
        with mock.patch.object(shelfmark, "releases", lambda p, i, t, a: {"title": "Symposium", "author": "Plato", "releases": [{"id": "r1", "format": "epub", "size": "1 MB", "seeders": 4}], "errors": []}):
            files = kindlefetch.releases("hardcover", "77", "Symposium", "Plato")["results"]
        self.assertEqual((files[0]["sub"], files[0]["do"]), ("epub · 1 MB · 4 seeders", {"kind": "sm", "release": "r1", "title": "Symposium", "author": "Plato"}))
        sent = []
        with mock.patch.object(shelfmark, "download", lambda rid: sent.append(rid) or {}):
            self.assertEqual(kindlefetch.get(self.c, files[0]["do"], "Books/Greek"), {"when": "later"})
        self.assertEqual(sent, ["r1"])
        r = self.c.execute("SELECT title, author, kindle_shelf, cal_id FROM book_files WHERE name = 'shelfmark:r1'").fetchone()
        self.assertEqual(tuple(r), ("Symposium", "Plato", "Books/Greek", None))
        with mock.patch.object(shelfmark, "download", mock.Mock(side_effect=KeyError("r2"))):
            with self.assertRaises(KeyError):
                kindlefetch.get(self.c, {"kind": "sm", "release": "r2"}, None)

    def test_one_copy_on_the_kindle(self):
        """A book the Kindle has under another name (a copy from before Daf sent books) isn't sent again:
        the book's page moves it instead, and a send queued before the Kindle said so isn't downloaded."""
        from daf import kindleshelves
        with self.assertRaises(kindlequeue.OnKindle) as e:
            kindlequeue.queue_book(self.c, "cal:5", "Recovery")
        self.assertEqual((e.exception.shelf, str(e.exception)), ("Books", "It's on the Kindle already, in Books"))
        with mock.patch.object(app, "_body", mock.AsyncMock(return_value={"shelf": "Books"})):
            self.assertEqual(asyncio.run(app.put_on_kindle("cal:5", None, self.c)), {"there": "Books"})
        with mock.patch.object(app, "_body", mock.AsyncMock(return_value={"shelf": "Recovery"})):
            self.assertEqual(asyncio.run(app.put_on_kindle("cal:5", None, self.c)), {"moved": "Recovery"})
        self.assertEqual([tuple(r) for r in self.c.execute("SELECT path, dest, book_id FROM kindle_moves WHERE done IS NULL")],
                         [("Books/On the Kindle (5).epub", "Recovery", "cal:5")])
        self.assertEqual(kindlequeue.on_kindle(self.c, "cal:5"), ("Books/On the Kindle (5).epub", "Books"))
        # queued before the Kindle reported its own copy: not offered for download
        f = Path(self.tmp.name) / "x.epub"
        f.write_bytes(b"PK..")
        self.c.execute("INSERT INTO kindle_queue (id, kind, ref, name, shelf, path, size, requested) VALUES ('book:cal:5', 'book', 'cal:5', 'On the Kindle - Someone (5).epub', 'Books', ?, 4, ?)", (str(f), NOW - 5))
        self.c.execute("INSERT INTO kindle_queue (id, kind, ref, name, shelf, path, size, requested) VALUES ('book:cal:4', 'book', 'cal:4', 'Crito - Plato (4).epub', 'Books', ?, 4, ?)", (str(f), NOW))
        self.assertEqual([x["id"] for x in kindlequeue.inbox(self.c)], ["book:cal:4"])
        self.assertEqual(self.c.execute("SELECT error FROM kindle_queue WHERE id = 'book:cal:5'").fetchone()[0], "It's on the Kindle already, in Books")
        # the same name: the plugin sees it's there itself
        self.c.execute("UPDATE kindle_queue SET error = NULL, name = 'On the Kindle (5).epub' WHERE id = 'book:cal:5'")
        self.assertEqual([x["id"] for x in kindlequeue.inbox(self.c)], ["book:cal:5", "book:cal:4"])
        # the bulk send counts it apart
        with mock.patch.object(app, "_daf_ids", lambda c, cids: {5: "cal:5"}), mock.patch.object(app.catalog, "calibre_rows", lambda: ({5: {"title": "x", "authors": []}},)):
            r = app.post_catalog_kindle({"ids": [5], "shelf": "Books"}, self.c)
        self.assertEqual((r["queued"], r["there"], r["skipped"]), (0, [5], []))

    def test_the_kindles_books_as_daf_has_them(self):
        """For the plugin to follow Daf's edits: each book on the Kindle by its fingerprint, with Daf's title,
        authors, series and cover version; private books left out; "same" when nothing changed."""
        self.c.execute("UPDATE kindle_files SET md5 = 'aa' WHERE book_id = 'cal:5'")
        self.c.execute("INSERT INTO books (id, kind, title, author, calibre_id, private) VALUES ('cal:8', 'book', 'Hidden', 'X', 8, 1)")
        self.c.execute("INSERT INTO kindle_files (path, md5, book_id, shelf, seen) VALUES ('Books/Hidden (8).epub', 'bb', 'cal:8', 'Books', ?)", (NOW,))
        self.c.execute("UPDATE books SET author = 'Someone & Another' WHERE id = 'cal:5'")
        with mock.patch.object(config, "CALIBRE_DBS", [Path(self.tmp.name) / "none.db"]):
            got = app.kindle_details("", "kindle", self.c)
            self.assertEqual(got["books"], [{"md5": "aa", "path": "Books/On the Kindle (5).epub", "id": "cal:5", "title": "On the Kindle",
                                             "authors": ["Someone", "Another"], "series": "", "series_index": None, "cover": ""}])
            self.assertEqual(app.kindle_details(got["sig"], "kindle", self.c), {"sig": got["sig"], "same": True})
            self.c.execute("UPDATE books SET title = 'On the Kindle, Edited' WHERE id = 'cal:5'")
            self.assertEqual(app.kindle_details(got["sig"], "kindle", self.c)["books"][0]["title"], "On the Kindle, Edited")

    def test_the_routes(self):
        with mock.patch.object(kindlequeue, "queue_book", self.queue):
            self.assertEqual(app.kindle_get({"do": {"kind": "book", "id": "cal:4"}, "shelf": "Books"}, "kindle", self.c), {"when": "now"})
            with self.assertRaises(app.HTTPException) as e:
                app.kindle_get({"do": {"kind": "book", "id": "hc:9"}}, "kindle", self.c)
            self.assertEqual(e.exception.status_code, 409)
        with mock.patch.object(shelfmark, "download", mock.Mock(side_effect=KeyError("r2"))), self.assertRaises(app.HTTPException) as e:
            app.kindle_get({"do": {"kind": "sm", "release": "r2"}}, "kindle", self.c)
        self.assertEqual(e.exception.status_code, 410)
        with self.assertRaises(app.HTTPException) as e:
            app.kindle_get({"do": {"kind": "nothing"}}, "kindle", self.c)
        self.assertEqual(e.exception.status_code, 400)
        self.assertEqual([x["state"] for x in app.kindle_library("", "kindle", self.c)["results"]], ["", "", "Waiting", ""])


if __name__ == "__main__":
    unittest.main()
