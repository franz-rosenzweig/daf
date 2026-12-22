"""Another Calibre library on this server, as a place to add books from (web/addbook.js: Add a book).

config.OTHER_LIBRARY names its folder, and the folder's name is what the page calls it. Daf only ever
reads it: a book picked there is copied into Daf's import folder (importer.py), the way a free book
goes, and ends up in Daf's own library. Unset, or with no metadata.db in it, there is no such place."""
import re
import unicodedata

from . import config, freebooks
from .db import read_only

FORMATS = ("EPUB", "PDF")                # the ones Daf opens, the better first


def _db():
    p = config.OTHER_LIBRARY
    return p / "metadata.db" if p and (p / "metadata.db").is_file() else None


def name():
    """What to call it, or None when there isn't one."""
    return config.OTHER_LIBRARY.name if _db() else None


def _open():
    db = _db()
    if not db:
        raise ValueError("There's no other library on this server")
    return read_only(db)


def _fold(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(ch for ch in s if not unicodedata.combining(ch)).lower()


def _authors(s):
    return ", ".join(a.strip().replace("|", ",") for a in (s or "").split("\x1f") if a.strip())


ROWS = """SELECT b.id, b.title, b.path, b.has_cover,
  (SELECT group_concat(name, char(31)) FROM (SELECT a.name FROM books_authors_link l JOIN authors a ON a.id = l.author
     WHERE l.book = b.id ORDER BY l.id)) AS authors,
  (SELECT group_concat(t.name, ' ') FROM books_tags_link l JOIN tags t ON t.id = l.tag WHERE l.book = b.id) AS tags
  FROM books b WHERE EXISTS (SELECT 1 FROM data d WHERE d.book = b.id AND d.format IN ('EPUB', 'PDF'))"""


def search(q, n=40):
    """Books with every asked-for word in the title, the authors or the tags. The rank is freebooks':
    0 when the title has them all, 1 when it has some, 2 when only the authors do, 3 for the tags."""
    words = re.findall(r"\w+", _fold((q or "").strip()[:200]))
    if not words:
        return {"results": []}
    out = []
    c = _open()
    try:
        for bid, title, _path, cover, authors, tags in c.execute(ROWS):
            t, a = _fold(title), _fold(_authors(authors))
            if not all(w in t or w in a or w in _fold(tags) for w in words):
                continue
            rank = 0 if all(w in t for w in words) else 1 if any(w in t for w in words) else 2 if any(w in a for w in words) else 3
            out.append({"id": bid, "title": title, "author": _authors(authors), "rank": rank,
                        "cover": f"/api/otherlibrary/cover/{bid}" if cover else None})
        out.sort(key=lambda x: (x["rank"], _fold(x["title"])))
        out = out[:n]
        for x in out:
            x["format"] = _format(c, x["id"])[0]
    finally:
        c.close()
    freebooks._mark_have(out)
    return {"results": out}


def _format(c, book_id):
    have = {f: nm for f, nm in c.execute("SELECT format, name FROM data WHERE book = ?", (book_id,))}
    for f in FORMATS:
        if f in have:
            return f, have[f]
    raise ValueError("That book has no EPUB or PDF")


def _inside(p):
    """The path, only if it's really in the library."""
    p = p.resolve()
    if not p.is_relative_to(config.OTHER_LIBRARY.resolve()):
        raise ValueError("That file isn't in the library")
    return p


def cover(book_id):
    c = _open()
    try:
        row = c.execute("SELECT path FROM books WHERE id = ? AND has_cover", (book_id,)).fetchone()
    finally:
        c.close()
    p = _inside(config.OTHER_LIBRARY / row[0] / "cover.jpg") if row else None
    return p if p and p.is_file() else None


def add(conn, book_id, force=False):
    """One book's file into Daf's import folder. → the name it went under. Raises freebooks.Exists
    when Daf's own library has the book already (force sends it anyway)."""
    from . import bookfiles, importer
    c = _open()
    try:
        row = next((r for r in c.execute(ROWS + " AND b.id = ?", (book_id,))), None)
        if not row:
            raise ValueError("That book isn't in the library")
        fmt, stem = _format(c, book_id)
        isbn = c.execute("SELECT val FROM identifiers WHERE book = ? AND type = 'isbn'", (book_id,)).fetchone()
    finally:
        c.close()
    title, author = row[1], _authors(row[4])
    if author == "Unknown":
        author = ""
    if not force:
        got = bookfiles.in_calibre(conn, title=title, author=author or None)
        if got:
            raise freebooks.Exists(f"Calibre has it already: {got['title']}", f"cal:{got['id']}")
    raw = _inside(config.OTHER_LIBRARY / row[2] / f"{stem}.{fmt.lower()}").read_bytes()
    file = freebooks._safe(f"{title} - {author}" if author else title)
    return importer.queue(conn, f"{file}.{fmt.lower()}", raw, "library", title=title, author=author or None,
                          isbn=isbn[0] if isbn else None, force=force)
