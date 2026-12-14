"""The Shortlist past the Library: books and audiobooks on it beside the documents, whose star is their
own (docs.starred, reader.set_starred).

They're kept in Daf's own table (shortlist), with the title and author as they were when starred, so the
Shortlist draws without asking Audiobookshelf; a book's are read again from Daf's books, which follow
Calibre, and a book Daf no longer has drops off.
"""
import time

KINDS = ("book", "audiobook")


def is_on(conn, kind, ref):
    return bool(conn.execute("SELECT 1 FROM shortlist WHERE kind = ? AND ref = ?", (kind, ref)).fetchone())


def set_on(conn, kind, ref, on):
    """On or off the Shortlist → on. KeyError: no such book or audiobook."""
    if kind not in KINDS:
        raise ValueError("A book or an audiobook")
    if not on:
        conn.execute("DELETE FROM shortlist WHERE kind = ? AND ref = ?", (kind, ref))
        return False
    if kind == "book":
        b = conn.execute("SELECT title, author FROM books WHERE id = ?", (ref,)).fetchone()
        if not b:
            raise KeyError(ref)
        title, author = b["title"], b["author"]
    else:
        from . import absapi
        it = absapi.item(ref)
        if it.get("mediaType") not in (None, "book"):
            raise KeyError(ref)
        md = (it.get("media") or {}).get("metadata") or {}
        title, author = md.get("title") or "", md.get("authorName") or ""
    conn.execute("INSERT OR IGNORE INTO shortlist (kind, ref, title, author, added) VALUES (?, ?, ?, ?, ?)",
                 (kind, ref, title or "", author or "", int(time.time())))
    return True


def things(conn):
    """The books and audiobooks on the Shortlist, the last starred first."""
    out = []
    for r in conn.execute("SELECT s.kind, s.ref, s.title, s.author, s.added, b.title AS bt, b.author AS ba, b.calibre_path FROM shortlist s "
                          "LEFT JOIN books b ON s.kind = 'book' AND b.id = s.ref ORDER BY s.added DESC"):
        book = r["kind"] == "book"
        if book and r["bt"] is None:
            continue
        out.append({"kind": r["kind"], "id": r["ref"], "title": (r["bt"] if book else r["title"]) or "",
                    "author": (r["ba"] if book else r["author"]) or "", "added": r["added"],
                    "has_cover": bool(r["calibre_path"]) if book else True})
    return out
