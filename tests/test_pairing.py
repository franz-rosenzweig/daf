"""Which book an audiobook is (library.py, bookpairs.py), and the note an audiobook alone gets (vaultnotes.py).

A made-up library: a Calibre with The Lord of the Rings twice over (the three books, then the
three volumes of an edition whose titles start with the series), Harry Potter under its US title
and Dune; an Audiobookshelf with The Two Towers, Philosopher's Stone, Dune as "Book 1", Life of Pi
(in neither) and a Two Towers read by somebody else's author line; and a vault in a temporary
folder. Nothing here touches the real state, Calibre, Audiobookshelf or vault.

- the title forms, the author check and the ISBN;
- the rebuild: a title as it was matched before stays matched (The Fellowship of the Ring), the ones
  only the second look finds are found (The Two Towers → Vol. 2), and an author who disagrees keeps
  them apart;
- a pairing set by hand: The same book as… comes before every match, Not the same book makes it a
  book of its own, a pairing to a book that's gone falls back, and one follows its book to Calibre;
- what an audiobook had as a book of its own goes with it, and its bookmarks' highlights move rather
  than double;
- an audiobook alone gets its vault note with a reading note, a named bookmark or a typed quote, never
  with a bookmark named after its chapter, and the next rebuild finds the audiobook by that note.

Run: .venv/bin/python -m unittest discover -s tests -q
"""
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).parent
os.environ.setdefault("DAF_STATE", str(HERE / "state-unused"))   # importing daf never touches the real state

from daf import absapi, bookpairs, config, db, library, notes, vaultnotes  # noqa: E402
from daf.sources import highlights as hl_source  # noqa: E402

CALIBRE = [  # id, title, author, identifiers
    (1, "The Fellowship of the Ring (The Lord of the Rings, Part 1)", "J. R. R. Tolkien", {"isbn": "9780547928210"}),
    (2, "The Lord of the Rings, Vol. 1 - The Fellowship of the Ring", "J. R. R. Tolkien", {}),
    (3, "The Lord of the Rings, Vol. 2 - The Two Towers", "J. R. R. Tolkien", {"isbn": "9780788739583"}),
    (4, "The Lord of the Rings, Vol. 3 - The Return of the King", "J. R. R. Tolkien", {}),
    (5, "Harry Potter and the Sorcerer's Stone", "J. K. Rowling", {}),
    (6, "Dune", "Frank Herbert", {"hardcover-book": "312"}),
    (7, "Gilead", "Marilynne Robinson", {"isbn": "0-306-40615-2"}),
]
AUDIO = [  # item, title, author, isbn, asin
    ("fotr", "The Fellowship of the Ring", "J. R. R. Tolkien", "", ""),
    ("tt", "The Two Towers", "J. R. R. Tolkien", "9781470337605", "B009ABHTF4"),
    ("hp", "Harry Potter and the Philosopher's Stone (Unabridged)", "J.K. Rowling", "", ""),
    ("dune", "Dune, Book 1", "Frank Herbert", "", ""),
    ("pi", "Life of Pi", "Yann Martel", "", ""),
    ("other", "The Two Towers", "Somebody Else", "", ""),
    ("isbn", "A Study Guide", "Marilynne Robinson", "9780306406157", ""),
    ("wrongisbn", "Notes on a Novel", "A. Student", "9780306406157", ""),
]
CHAPTERS = [{"start": 0, "end": 600, "title": "Opening Credits"}, {"start": 600, "end": 4000, "title": "The Shadow of the Past"}]


def calibre_db(path):
    c = sqlite3.connect(path)
    c.executescript("CREATE TABLE books (id INTEGER PRIMARY KEY, title TEXT, path TEXT, has_cover INTEGER, timestamp TEXT);"
                    "CREATE TABLE authors (id INTEGER PRIMARY KEY, name TEXT);"
                    "CREATE TABLE books_authors_link (book INTEGER, author INTEGER);"
                    "CREATE TABLE identifiers (book INTEGER, type TEXT, val TEXT);"
                    "CREATE TABLE data (book INTEGER, format TEXT, name TEXT);")
    for bid, title, author, ids in CALIBRE:
        c.execute("INSERT INTO books VALUES (?, ?, ?, 0, '2026-01-01 00:00:00')", (bid, title, f"a/{bid}"))
        c.execute("INSERT INTO authors VALUES (?, ?)", (bid, author))
        c.execute("INSERT INTO books_authors_link VALUES (?, ?)", (bid, bid))
        for t, v in ids.items():
            c.execute("INSERT INTO identifiers VALUES (?, ?, ?)", (bid, t, v))
        c.execute("INSERT INTO data VALUES (?, 'EPUB', 'book')", (bid,))
    c.commit()
    c.close()


def abs_db(path, bookmarks=()):
    c = sqlite3.connect(path)
    c.executescript("CREATE TABLE users (id TEXT, username TEXT, bookmarks TEXT);"
                    "CREATE TABLE libraryItems (id TEXT, mediaId TEXT, mediaType TEXT);"
                    "CREATE TABLE books (id TEXT, title TEXT, isbn TEXT, asin TEXT, chapters TEXT);"
                    "CREATE TABLE bookAuthors (bookId TEXT, authorId TEXT);"
                    "CREATE TABLE authors (id TEXT, name TEXT);"
                    "CREATE TABLE mediaProgresses (mediaItemId TEXT, currentTime REAL, duration REAL, isFinished INTEGER, userId TEXT, mediaItemType TEXT);")
    c.execute("INSERT INTO users VALUES ('u1', ?, ?)", (config.ABS_USER, json.dumps(list(bookmarks))))
    for item, title, author, isbn, asin in AUDIO:
        c.execute("INSERT INTO libraryItems VALUES (?, ?, 'book')", (item, "m-" + item))
        c.execute("INSERT INTO books VALUES (?, ?, ?, ?, ?)", ("m-" + item, title, isbn, asin, json.dumps(CHAPTERS)))
        c.execute("INSERT INTO authors VALUES (?, ?)", ("a-" + item, author))
        c.execute("INSERT INTO bookAuthors VALUES (?, ?)", ("m-" + item, "a-" + item))
    c.commit()
    c.close()


class Forms(unittest.TestCase):
    def test_title_forms(self):
        self.assertIn("two towers", library.forms("The Lord of the Rings, Vol. 2 - The Two Towers"))
        self.assertIn("leviathan wakes", library.forms("The Expanse, Book 1: Leviathan Wakes"))
        self.assertNotIn("novel of japan", library.forms("Shogun: A Novel of Japan"))     # a subtitle, not a series
        self.assertIn("dune", library.forms("Dune, Book 1"))
        self.assertIn("dune", library.forms("Dune (Book One)") + [library.norm("Dune (Book One)")])
        self.assertIn("third pillar", library.forms("The Third Pillar Unabridged"))
        self.assertIn("frankenstein", library.forms("Frankenstein; or, The Modern Prometheus"))
        self.assertIn("hobbit", library.forms("The Hobbit, or There and Back Again"))
        self.assertIn("lion the witch and the wardrobe", library.forms("The Lion, the Witch & the Wardrobe"))
        self.assertIn(library.norm("Harry Potter and the Sorcerer's Stone"), library.forms("Harry Potter and the Philosopher's Stone"))
        self.assertIn("1984", library.forms("Nineteen Eighty-Four"))
        self.assertNotIn(library.norm("Daring Greatly"), library.forms("Daring Greatly"))      # its own key is never a form
        self.assertEqual(library.forms("The Book"), [])

    def test_same_author(self):
        self.assertTrue(library.same_author("J. R. R. Tolkien", "Tolkien, J. R. R."))
        self.assertTrue(library.same_author("Katherine Ketcham & Ernest Kurtz", "Ernest Kurtz & Katherine Ketcham"))
        self.assertTrue(library.same_author("Katherine Ketcham, Ernest Kurtz", "Ernest Kurtz"))
        self.assertTrue(library.same_author("Bessel Van der Kolk", "Bessel Van Der Kolk"))
        self.assertTrue(library.same_author("Brené Brown", "Brene Brown"))
        self.assertFalse(library.same_author("J. R. R. Tolkien", "Somebody Else"))
        self.assertFalse(library.same_author("", "J. R. R. Tolkien"))
        self.assertFalse(library.same_author("J. R. R. Tolkien", None))

    def test_isbn13(self):
        self.assertEqual(library.isbn13("0-306-40615-2"), "9780306406157")
        self.assertEqual(library.isbn13("978-0-306-40615-7"), "9780306406157")
        self.assertEqual(library.isbn13("B009ABHTF4"), "")
        self.assertEqual(library.isbn13(None), "")

    def test_clean_title(self):
        self.assertEqual(library.clean_title("The Body Keeps the Score (Unabridged)"), "The Body Keeps the Score")
        self.assertEqual(library.clean_title("The Third Pillar: How Markets Leave the Community Behind [Unabridged]"),
                         "The Third Pillar: How Markets Leave the Community Behind")
        self.assertEqual(library.clean_title("Life of Pi"), "Life of Pi")


class Pairing(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = root = Path(t.name)
        self.vault = root / "vault"
        (self.vault / "Reference" / "books").mkdir(parents=True)
        (root / "state").mkdir()
        calibre_db(root / "metadata.db")
        self.abs_path = root / "abs.sqlite"
        abs_db(self.abs_path)
        for p in (mock.patch.object(config, "STATE", root / "state"), mock.patch.object(config, "DB_PATH", root / "state" / "daf.db"),
                  mock.patch.object(config, "SETTINGS_PATH", root / "state" / "settings.json"),
                  mock.patch.object(config, "VAULT", self.vault), mock.patch.object(config, "CALIBRE_DBS", [root / "metadata.db"]),
                  mock.patch.object(config, "ABS_DB", self.abs_path), mock.patch.object(library, "sidecars", lambda conn=None: iter(()))):
            p.start()
            self.addCleanup(p.stop)
        self.c = db.connect()
        self.addCleanup(self.c.close)
        self.s = config.load_settings()

    def rebuild(self):
        library.rebuild(self.c, self.s)
        return {r[0][4:]: r[1] for r in self.c.execute("SELECT key, book_id FROM book_keys WHERE key LIKE 'abs:%'")}

    def test_automatic(self):
        k = self.rebuild()
        self.assertEqual(k["fotr"], "cal:1")               # as before: the exact title, not the Vol. 1 that also says it
        self.assertEqual(k["tt"], "cal:3")                 # the part after "Vol. 2 - "
        self.assertEqual(k["hp"], "cal:5")                 # the UK title of the US one
        self.assertEqual(k["dune"], "cal:6")               # without "Book 1"
        self.assertEqual(k["pi"], "abs:pi")                # in neither: a book of its own
        self.assertEqual(k["other"], "abs:other")          # the same title by somebody else: no
        self.assertEqual(k["isbn"], "cal:7")               # the same ISBN (10 and 13) by the same author
        self.assertEqual(k["wrongisbn"], "abs:wrongisbn")  # the same ISBN by somebody else: no
        self.assertEqual(self.c.execute("SELECT book_id FROM book_keys WHERE key = 'absmedia:m-tt'").fetchone()[0], "cal:3")

    def test_by_hand(self):
        self.rebuild()
        notes.add_reading_note(self.c, self.s, "abs:pi", "Richard Parker, again")
        bookpairs.pair(self.c, "pi", "cal:6")
        k = self.rebuild()
        self.assertEqual(k["pi"], "cal:6")
        self.assertIsNone(self.c.execute("SELECT 1 FROM books WHERE id = 'abs:pi'").fetchone())
        self.assertEqual(self.c.execute("SELECT book_id FROM reading_notes").fetchone()[0], "cal:6")     # what it had goes with it
        bookpairs.pair(self.c, "tt", None)                 # Not the same book
        k = self.rebuild()
        self.assertEqual(k["tt"], "abs:tt")
        self.assertEqual(self.c.execute("SELECT title FROM books WHERE id = 'abs:tt'").fetchone()[0], "The Two Towers")
        bookpairs.forget(self.c, "tt")                     # back to the automatic match
        self.assertEqual(self.rebuild()["tt"], "cal:3")
        self.c.execute("INSERT INTO book_pairs (key, book_id, at) VALUES ('abs:dune', 'cal:999', 0)")
        self.assertEqual(self.rebuild()["dune"], "cal:6")  # a book that's gone: the automatic match
        with self.assertRaises(KeyError):
            bookpairs.pair(self.c, "pi", "cal:999")
        with self.assertRaises(ValueError):
            bookpairs.pair(self.c, "pi", "abs:other")      # not another audiobook
        self.assertEqual([a["item"] for a in absapi.audiobooks_of(self.c, "cal:6")], ["dune", "pi"])
        self.assertEqual({a["item"]: a["by_hand"] for a in absapi.audiobooks_of(self.c, "cal:6")}, {"dune": True, "pi": True})

    def test_pin_follows_its_book(self):
        (self.vault / "Reference" / "books" / "📚 Paper Thing.md").write_text(
            "---\ntype: book\ntitle: Paper Thing\nauthor: Ann Writer\nhardcoverBookId: 777\n---\n", encoding="utf-8")
        self.rebuild()
        bookpairs.pair(self.c, "pi", "vault:paper-thing")
        self.assertEqual(self.rebuild()["pi"], "vault:paper-thing")
        c = sqlite3.connect(self.root / "metadata.db")        # Calibre gets its file
        c.execute("INSERT INTO books VALUES (8, 'Paper Thing: A Novel', 'a/8', 0, '2026-01-01')")
        c.execute("INSERT INTO identifiers VALUES (8, 'hardcover-book', '777')")
        c.commit()
        c.close()
        self.assertEqual(self.rebuild()["pi"], "cal:8")
        self.assertEqual(bookpairs.overrides(self.c)["abs:pi"], "cal:8")     # rekey moved the pairing too

    def test_endpoint_and_bookmarks(self):
        from daf import app
        abs_db_path = self.abs_path
        abs_db_path.unlink()
        abs_db(abs_db_path, [{"libraryItemId": "tt", "time": 1234.5, "title": "Not all those who wander are lost, they say", "createdAt": 1700000000000},
                             {"libraryItemId": "tt", "time": 2000, "title": "The Shadow of the Past", "createdAt": 1700000000000}])
        self.rebuild()
        hl_source.audiobook_bookmarks(self.c)
        self.c.execute("INSERT INTO highlights (id, book_id, source, text, note, created, pos, seen, deleted) VALUES (?, 'cal:3', 'audiobookshelf', "
                       "'what whisper heard', 'The Shadow of the Past', 0, '{\"t\": 2000}', 0, 0)",
                       ("abm" + __import__("hashlib").sha1(b"tt:2000").hexdigest()[:16],))
        quote = lambda: self.c.execute("SELECT id, book_id FROM highlights WHERE source = 'audiobookshelf' AND id NOT LIKE 'abm%'").fetchall()
        self.assertEqual([r[1] for r in quote()], ["cal:3"])
        first = quote()[0][0]
        self.assertEqual(app.post_abs_pair("tt", {"book": None}, c=self.c), {"book": "abs:tt"})
        self.assertEqual([tuple(r) for r in quote()], [(first, "abs:tt")])                   # moved, not doubled
        self.assertEqual(self.c.execute("SELECT book_id FROM highlights WHERE id LIKE 'abm%'").fetchone()[0], "abs:tt")
        self.assertEqual(self.c.execute("SELECT DISTINCT book_id FROM audio_bookmarks").fetchone()[0], "abs:tt")
        self.assertEqual(app.post_abs_pair("tt", {"book": "cal:3"}, c=self.c), {"book": "cal:3"})
        self.assertEqual([tuple(r) for r in quote()], [(first, "cal:3")])
        self.assertEqual(app.post_abs_pair("tt", {"book": None}, c=self.c), {"book": "abs:tt"})
        note = "Reference/books/📚 The Two Towers (J. R. R. Tolkien).md"               # its typed quote made it a note
        self.assertEqual(self.c.execute("SELECT vault_path FROM books WHERE id = 'abs:tt'").fetchone()[0], note)
        self.assertEqual(app.post_abs_pair("tt", {"auto": True}, c=self.c), {"book": "cal:3"})
        self.assertEqual(self.c.execute("SELECT vault_path FROM books WHERE id = 'cal:3'").fetchone()[0], note)   # the book takes the note
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM books WHERE vault_path = ?", (note,)).fetchone()[0], 1)
        for bad, code in ((("tt", {"book": "cal:999"}), 404), (("tt", {"book": "abs:pi"}), 400), (("nope", {"book": None}), 404), (("../x", {}), 400)):
            with self.assertRaises(app.HTTPException) as e:
                app.post_abs_pair(*bad, c=self.c)
            self.assertEqual(e.exception.status_code, code)


class AudiobookNote(Pairing):
    """An audiobook alone (abs:<item>) gets its vault note the way a highlight in an EPUB makes one."""
    def note(self):
        return [p.name for p in (self.vault / "Reference" / "books").glob("*.md")]

    def mark(self, note, t=2000, kind="abm"):
        self.c.execute("INSERT INTO highlights (id, book_id, source, text, note, created, pos, seen, deleted) VALUES "
                       "(?, 'abs:pi', 'audiobookshelf', 'what was said there', ?, 0, ?, 0, 0)", (f"{kind}{t}", note, json.dumps({"t": t})))
        return vaultnotes.write_book(self.c, self.s, "abs:pi")

    def test_a_bookmark_named_after_its_chapter_is_not_enough(self):
        self.rebuild()
        self.assertEqual(self.mark("The Shadow of the Past"), "no vault note")
        self.assertEqual(self.mark("Bookmark", 2100), "no vault note")
        self.assertEqual(self.mark(None, 2200), "no vault note")
        self.assertEqual(vaultnotes.write_all(self.c, self.s).get("abs:pi"), "no vault note")
        self.assertEqual(self.note(), [])

    def test_a_named_bookmark_makes_it(self):
        self.rebuild()
        self.assertEqual(self.mark("the tiger, finally"), "written")
        self.assertEqual(self.note(), ["📚 Life of Pi (Yann Martel).md"])
        text = (self.vault / "Reference" / "books" / "📚 Life of Pi (Yann Martel).md").read_text(encoding="utf-8")
        self.assertIn("format: audiobook", text)
        self.assertIn("**Audiobook, ", text)
        self.assertIn("· the tiger, finally", text)

    def test_a_typed_quote_makes_it(self):
        self.rebuild()
        self.assertEqual(self.mark(None, 3000, kind="a"), "written")

    def test_a_reading_note_makes_it_and_the_rebuild_finds_it(self):
        c = sqlite3.connect(self.abs_path)
        c.execute("UPDATE books SET title = 'Life of Pi (Unabridged)' WHERE id = 'm-pi'")
        c.commit()
        c.close()
        self.rebuild()
        _nid, res = notes.add_reading_note(self.c, self.s, "abs:pi", "The island at night")
        self.assertEqual(res, "written")
        text = (self.vault / "Reference" / "books" / "📚 Life of Pi (Yann Martel).md").read_text(encoding="utf-8")
        self.assertIn('title: "Life of Pi"\n', text)          # without "(Unabridged)"
        self.assertIn("The island at night ^daf-n", text)
        self.assertEqual(self.rebuild()["pi"], "vault:life-of-pi")
        self.assertEqual(self.c.execute("SELECT book_id FROM reading_notes").fetchone()[0], "vault:life-of-pi")

    def test_never_a_private_one(self):
        self.s["private_titles"] = ["life of pi"]
        self.rebuild()
        self.assertEqual(self.mark("the tiger, finally"), "no vault note")
        self.assertEqual(self.note(), [])


if __name__ == "__main__":
    unittest.main()
