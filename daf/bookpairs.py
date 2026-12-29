"""An audiobook paired with its book by hand: "The same book as…" on the audiobook's page, or "Not the
same book" to undo one.

A pairing is kept by the audiobook's key ("abs:<item>", as book_keys has it) → the Daf book it is (a
`cal:`, `vault:`, `hc:` or `md5:` id), or NULL for a book of its own. library.rebuild looks here before
it matches anything by title, so what you set stays set; when the book's id moves on (its note or its
file arrived), library.rekey moves the pairing with it. A pairing to a book that's gone falls back to
the automatic match.
"""
import re
import time

KEY = re.compile(r"^abs:[\w-]+$")


def overrides(conn):
    """"abs:<item>" → the book's id, or None (a book of its own)."""
    return {r[0]: r[1] for r in conn.execute("SELECT key, book_id FROM book_pairs")}


def get(conn, item):
    r = conn.execute("SELECT book_id FROM book_pairs WHERE key = ?", (f"abs:{item}",)).fetchone()
    return (True, r[0]) if r else (False, None)


def pair(conn, item, book_id):
    """The audiobook `item` is the book `book_id` (None: a book of its own). Raises KeyError for a book
    Daf hasn't got, ValueError for one it can't be (another audiobook, an article)."""
    key = f"abs:{item}"
    if not KEY.match(key):
        raise ValueError("An Audiobookshelf item")
    if book_id is not None:
        b = conn.execute("SELECT id, kind FROM books WHERE id = ?", (book_id,)).fetchone()
        if not b:
            raise KeyError(book_id)
        if b["kind"] != "book" or b["id"].startswith("abs:") or conn.execute(
                "SELECT 1 FROM manga_books WHERE book_id = ?", (book_id,)).fetchone():
            raise ValueError("Not a book an audiobook can be")
    conn.execute("INSERT OR REPLACE INTO book_pairs (key, book_id, at) VALUES (?, ?, ?)", (key, book_id, int(time.time())))


def forget(conn, item):
    """Back to the automatic match."""
    conn.execute("DELETE FROM book_pairs WHERE key = ?", (f"abs:{item}",))
