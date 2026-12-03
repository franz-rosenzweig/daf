"""Get books, on the Kindle (kindle/daf.koplugin/getbooks.lua): Daf's books that aren't on the Kindle,
and Add a book's three places to find more, so a book can be asked for from the Kindle itself.

`library(q)`: Daf's books with a file in Calibre that aren't on the Kindle, the ones I'm reading and
want to read first, then the rest by when I last read them and the newest; a search narrows them by
title or author. One already waiting for the Kindle says so.

`find(src, q)`: Hardcover, Public domain (Standard Ebooks and Gutenberg) or Shelfmark, as Add a book
has them (web/addbook.js). Every result comes with what Daf has of it (`state`), the word on its
button, and what a tap sends back (`do`); Shelfmark's books in its universal mode first need one of
their files (`releases`).

`get(do, shelf)`, what a tap does:
  book    a book Daf has: into the Kindle's queue now ("now"; the plugin downloads it at once)
  hc      a Hardcover book (Add): in Daf on Want to read (if it isn't on a shelf there already), and on the
          Kindle when its file comes (book_adds.kindle_shelf, kindlequeue.follow_up); one Daf has
          the file of already goes now
  free    a public-domain EPUB into Calibre through the import folder, then onto the Kindle once
          Calibre has it ("later": a book_files row that importer._settled ties to the Calibre book)
  sm      a Shelfmark file: Shelfmark downloads it into the import folder, and the book_files row
          for it is tied to the Calibre book by its title (bookfiles.settle), then onto the Kindle
"""
import re
import time

from . import config, kindlequeue

ORDER = {"reading": 0, "to-read": 1, "paused": 2, "read": 4}


def _norm(s):
    return re.sub(r"\s+", " ", (s or "").lower()).strip()


def library(conn, q="", limit=500):
    dev = kindlequeue.on_device(conn)
    words = [w for w in _norm(q).split(" ") if w]
    rows = conn.execute("SELECT id, title, author, status, progress, last_read, calibre_id FROM books "
                        "WHERE kind = 'book' AND private = 0 AND calibre_id IS NOT NULL").fetchall()
    out = []
    for r in rows:
        st = dev.get(r["id"])
        if st and st["state"] == "Kindle":
            continue
        hay = _norm(f"{r['title']} {r['author'] or ''}")
        if words and not all(w in hay for w in words):
            continue
        author = (r["author"] or "").strip(" ;,")
        sub = [author]
        if r["status"] == "reading":
            sub.append(f"Reading · {round(r['progress'] or 0)}%" if (r["progress"] or 0) >= 1 else "Reading")
        elif r["status"] == "to-read":
            sub.append("Want to read")
        elif r["status"] == "read":
            sub.append("Read")
        out.append({"title": r["title"], "author": author, "sub": " · ".join(x for x in sub if x),
                    "state": "Waiting" if st else "", "button": "" if st else "Get",
                    "do": {"kind": "book", "id": r["id"]},
                    "_k": (ORDER.get(r["status"] or "", 3), -(r["last_read"] or 0), -(r["calibre_id"] or 0))})
    out.sort(key=lambda x: x.pop("_k"))
    return out[:limit]


def _have(conn, book_id, dev):
    """A Daf book a search found: on the Kindle, waiting for it, or to Get."""
    st = dev.get(book_id)
    if st:
        return ("On the Kindle" if st["state"] == "Kindle" else "Waiting"), ""
    return "In Daf", "Get"


def find(conn, src, q):
    q = (q or "").strip()[:200]
    if not q:
        return {"results": [], "failed": []}
    dev = kindlequeue.on_device(conn)
    out, failed = [], []
    if src == "hc":
        from . import hardcover
        try:
            hits = hardcover.find_books(conn, q)
        except hardcover.HardcoverError as e:
            return {"results": [], "failed": [str(e)]}
        for h in hits[:30]:
            sub = " · ".join(str(x) for x in (h.get("author"), h.get("year")) if x)
            if h.get("book_id") and h.get("has_file"):
                state, button = _have(conn, h["book_id"], dev)
                do = {"kind": "book", "id": h["book_id"]}
            else:
                state = "In Daf, no file yet" if h.get("book_id") else (f"On Hardcover: {h['status']}" if h.get("status") else "")
                button, do = "Add", {"kind": "hc", "id": h["id"], "title": h.get("title") or "", "author": h.get("author") or ""}
            out.append({"title": h.get("title") or "", "author": h.get("author") or "", "sub": sub, "state": state, "button": button, "do": do})
    elif src == "free":
        from . import freebooks
        r = freebooks.search(q)
        failed = r.get("failed") or []
        names = {"se": "Standard Ebooks", "pg": "Project Gutenberg"}
        for x in r.get("results") or []:
            sub = " · ".join(v for v in (x.get("author"), names.get(x.get("source"))) if v)
            if x.get("have"):
                state, button = _have(conn, x["have"], dev)
                do = {"kind": "book", "id": x["have"]}
            else:
                state, button = "", "Get"
                do = {"kind": "free", "source": x["source"], "id": x["id"], "title": x.get("title") or "", "author": x.get("author") or ""}
            out.append({"title": x.get("title") or "", "author": x.get("author") or "", "sub": sub, "state": state, "button": button, "do": do})
    elif src == "sm":
        from . import shelfmark
        try:
            r = shelfmark.search(q)
        except shelfmark.Unavailable as e:
            return {"results": [], "failed": [str(e)]}
        failed = ["Some of Shelfmark's sources"] if r.get("errors") else []
        for x in (r.get("hits") or [])[:40]:
            if x.get("have"):
                state, button = _have(conn, x["have"], dev)
                do = {"kind": "book", "id": x["have"]}
            elif x.get("release_id"):
                state, button = "", "Get"
                do = {"kind": "sm", "release": x["release_id"], "title": x.get("title") or "", "author": x.get("author") or ""}
            else:
                state, button = "", "Files"
                do = {"kind": "smbook", "provider": x.get("provider") or "", "id": x.get("id") or "", "title": x.get("title") or "", "author": x.get("author") or ""}
            sub = " · ".join(str(v) for v in (x.get("author"), x.get("year"), x.get("format"), x.get("size")) if v)
            out.append({"title": x.get("title") or "", "author": x.get("author") or "", "sub": sub, "state": state, "button": button, "do": do})
    else:
        raise ValueError("Which place?")
    return {"results": out, "failed": failed}


def releases(provider, book_id, title="", author=""):
    """Shelfmark's files for one of its books, as results to Get."""
    from . import shelfmark
    r = shelfmark.releases(provider, book_id, title, author)
    out = []
    for x in r.get("releases") or []:
        sub = " · ".join(str(v) for v in (x.get("format"), x.get("language"), x.get("size"), x.get("source"),
                                          x.get("seeders") is not None and f"{x['seeders']} seeders") if v)
        out.append({"title": x.get("title") or r.get("title") or title, "author": r.get("author") or author, "sub": sub, "state": "", "button": "Get",
                    "do": {"kind": "sm", "release": x["id"], "title": r.get("title") or title, "author": r.get("author") or author}})
    return {"results": out, "failed": ["Some of Shelfmark's sources"] if r.get("errors") else []}


def _later(conn, name, title, author, shelf):
    """A file on its way into Calibre, to go onto the Kindle once Calibre has it."""
    conn.execute("INSERT OR REPLACE INTO book_files (name, hc_id, book_id, title, author, created, kindle_shelf) VALUES (?, NULL, NULL, ?, ?, ?, ?)",
                 (name, title or None, author or None, int(time.time()), shelf))


def get(conn, do, shelf=None):
    """What a tap on the Kindle does (see above). → {"when": "now" | "later" | "want", "title"}."""
    do = do if isinstance(do, dict) else {}
    shelf = kindlequeue._shelf(shelf)
    kind = do.get("kind")
    if kind == "book":
        kindlequeue.queue_book(conn, str(do.get("id") or ""), shelf)          # LookupError: no file
        conn.commit()
        return {"when": "now"}
    if kind == "hc":
        from . import hardcover
        try:
            hid = int(do.get("id"))
        except (TypeError, ValueError):
            raise ValueError("Which book?")
        book_id = hardcover.add_book(conn, config.load_settings(), hid, 1, shelf)
        try:
            kindlequeue.queue_book(conn, book_id, shelf)                       # Daf has its file already
            conn.commit()
            return {"when": "now"}
        except kindlequeue.OnKindle:
            conn.commit()
            raise
        except (LookupError, OSError):
            conn.commit()
            return {"when": "want"}
    if kind == "free":
        from . import freebooks
        try:
            name = freebooks.add(conn, str(do.get("source") or ""), str(do.get("id") or ""), str(do.get("title") or ""), str(do.get("author") or ""))
        except freebooks.Exists as e:                                         # Calibre has it: that one
            kindlequeue.queue_book(conn, e.book_id, shelf)
            conn.commit()
            return {"when": "now"}
        _later(conn, name, do.get("title"), do.get("author"), shelf)
        conn.commit()
        return {"when": "later"}
    if kind == "sm":
        from . import shelfmark
        rid = str(do.get("release") or "")
        shelfmark.download(rid)                                               # KeyError: it's been too long
        _later(conn, f"shelfmark:{rid}", do.get("title"), do.get("author"), shelf)
        conn.commit()
        return {"when": "later"}
    raise ValueError("What to get?")


# ---- what Daf calls each book on the Kindle (kindle/daf.koplugin/meta.lua) ----

def details(conn):
    """Each book on the Kindle as Daf has it now, by KOReader's fingerprint: its title, authors, series
    and number, and its cover's version (the cover file's time; "" for none). The plugin keeps what it
    saw last and, when one changes, sets it as the book's own details in KOReader (custom metadata and
    cover, beside its notes), so an edit in Daf shows on the Kindle without touching the file. Books on
    Daf's private list are left out."""
    from pathlib import Path
    from .db import read_only
    rows = conn.execute("SELECT f.md5, f.path, b.id, b.title, b.author, b.calibre_id, b.calibre_path FROM kindle_files f "
                        "JOIN books b ON b.id = f.book_id WHERE b.private = 0 AND f.md5 IS NOT NULL ORDER BY f.path").fetchall()
    series = {}
    try:
        cal = read_only(config.CALIBRE_DBS[0])
        try:
            for r in cal.execute("SELECT l.book, s.name, b.series_index FROM books_series_link l JOIN series s ON s.id = l.series "
                                 "JOIN books b ON b.id = l.book"):
                series[r[0]] = (r[1], r[2])
        finally:
            cal.close()
    except Exception:  # noqa: BLE001 - Calibre unreadable: no series this time
        pass
    out, seen = [], set()
    for r in rows:
        if r["md5"] in seen:
            continue
        seen.add(r["md5"])
        s = series.get(r["calibre_id"])
        cover = ""
        if r["calibre_path"]:
            try:
                cover = str(int((Path(r["calibre_path"]) / "cover.jpg").stat().st_mtime))
            except OSError:
                pass
        idx = s[1] if s else None
        out.append({"md5": r["md5"], "path": r["path"], "id": r["id"], "title": r["title"] or "",
                    "authors": [a.strip() for a in (r["author"] or "").split(" & ") if a.strip()],
                    "series": s[0] if s else "", "series_index": (int(idx) if idx == int(idx) else idx) if idx is not None else None,
                    "cover": cover})
    return out

