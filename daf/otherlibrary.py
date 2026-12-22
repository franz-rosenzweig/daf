"""Another Calibre library on this server: a place to add books from (web/addbook.js: Add a book), and
a shelf of its own (web/otherlib.js), with search inside its books (booktext.py).

config.OTHER_LIBRARY names its folder, and the folder's name is what the pages call it. Daf only ever
reads it: a book picked there is copied into Daf's import folder (importer.py), the way a free book
goes, and ends up in Daf's own library. Unset, or with no metadata.db in it, there is no such place.

The shelf groups the books by their tags, taken as paths ("The Chaotic Age / France" is France under
The Chaotic Age), with the tags that aren't paths after them."""
import functools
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


def cover(book_id, width=None):
    """The book's cover, or with `width` a smaller copy of it, made once (in Daf's cache). A cover of
    one colour (a blank page Calibre was given) is none: the page draws the title instead."""
    c = _open()
    try:
        row = c.execute("SELECT path FROM books WHERE id = ? AND has_cover", (book_id,)).fetchone()
    finally:
        c.close()
    p = _inside(config.OTHER_LIBRARY / row[0] / "cover.jpg") if row else None
    if not p or not p.is_file():
        return None
    if not width:
        return p
    w = max(80, min(600, int(width)))
    small = config.STATE / "cache" / "otherlibrary" / re.sub(r"[^\w.-]+", "-", name() or "library") / "covers" / f"{book_id}-{w}.jpg"
    blank = small.with_suffix(".blank")
    try:
        if small.is_file() and small.stat().st_mtime >= p.stat().st_mtime:
            return small
        if blank.is_file() and blank.stat().st_mtime >= p.stat().st_mtime:
            return None
        from PIL import Image
        small.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(p) as im:
            im = im.convert("RGB")
            im.thumbnail((w, w * 2))
            if all(hi - lo < 8 for lo, hi in im.getextrema()):
                blank.touch()
                return None
            tmp = small.with_suffix(".part")
            im.save(tmp, "JPEG", quality=82, optimize=True)
            tmp.replace(small)
        return small
    except Exception:  # noqa: BLE001 - a picture Pillow can't read: the cover as it is
        return p


# ---- the shelf ----------------------------------------------------------------------------------

# Harold Bloom's four ages and the eras a classics list goes by, in the order they came, for a library
# whose tags use them ("The Chaotic Age / France"). Other groups follow, the biggest first.
ERAS = ("The Ancient World", "The Theocratic Age", "The Middle Ages", "Early Modern Europe", "The Aristocratic Age",
        "The Democratic Age", "The Industrial Age", "The Chaotic Age")
SEP = re.compile(r"\s+/\s+")

ALL = """SELECT b.id, b.title, b.sort, b.author_sort, b.path, b.has_cover, b.timestamp,
  (SELECT group_concat(name, char(31)) FROM (SELECT a.name FROM books_authors_link l JOIN authors a ON a.id = l.author
     WHERE l.book = b.id ORDER BY l.id)) AS authors,
  (SELECT group_concat(t.name, char(31)) FROM books_tags_link l JOIN tags t ON t.id = l.tag WHERE l.book = b.id) AS tags,
  (SELECT group_concat(d.format || char(30) || d.name, char(31)) FROM data d WHERE d.book = b.id AND d.format IN ('EPUB', 'PDF')) AS files
  FROM books b WHERE EXISTS (SELECT 1 FROM data d WHERE d.book = b.id AND d.format IN ('EPUB', 'PDF'))"""


def _catalog():
    db = _db()
    if not db:
        raise ValueError("There's no other library on this server")
    return _read_all(str(db), db.stat().st_mtime_ns)


@functools.lru_cache(maxsize=2)
def _read_all(db, _mtime):
    """Every book Daf could open there, read once each time the library changes: {id: book}."""
    from .db import read_only
    c = read_only(db)
    try:
        rows = c.execute(ALL).fetchall()
    finally:
        c.close()
    out = {}
    for bid, title, sort, asort, path, has_cover, added, authors, tags, files in rows:
        fs = dict(x.split("\x1e", 1) for x in (files or "").split("\x1f") if "\x1e" in x)
        out[bid] = {"id": bid, "title": title or "", "sort": (sort or title or "").casefold(), "author": _authors(authors),
                    "author_sort": (asort or "").casefold(), "path": path, "has_cover": bool(has_cover), "added": added or "",
                    "tags": [t for t in (tags or "").split("\x1f") if t], "fmt": next((f for f in FORMATS if f in fs), None), "files": fs}
    return out


def files():
    """{book id: (format, its file)} for every book Daf can open there, the EPUB where there is one."""
    root = config.OTHER_LIBRARY
    return {b["id"]: (b["fmt"], root / b["path"] / f"{b['files'][b['fmt']]}.{b['fmt'].lower()}") for b in _catalog().values() if b["fmt"]}


def _card(b):
    return {"id": b["id"], "title": b["title"], "author": "" if b["author"] == "Unknown" else b["author"], "format": b["fmt"],
            "cover": f"/api/otherlibrary/cover/{b['id']}" if b["has_cover"] else None}


def brief(ids):
    """{id: {id, title, author, format, cover, have}} for these books (have: Daf's own copy's id)."""
    cat = _catalog()
    out = [_card(cat[i]) for i in ids if i in cat]
    freebooks._mark_have(out)
    return {x["id"]: x for x in out}


def _paths(tag):
    """'A / B / C' → ['A', 'A / B', 'A / B / C']."""
    parts = SEP.split(tag.strip())
    return [" / ".join(parts[:i]) for i in range(1, len(parts) + 1)]


def shelf():
    """{name, total, groups: [{name, count, kids: [{name, path, count}]}], tags: [{name, count}]}: the
    tags that are paths as groups (each with the level under it), then the ones that aren't."""
    cat = _catalog()
    under = {}
    for b in cat.values():
        for t in b["tags"]:
            for p in _paths(t):
                under.setdefault(p, set()).add(b["id"])
    groups, flat = [], []
    for p, ids in under.items():
        if " / " in p:
            continue
        kids = sorted(({"name": k.rsplit(" / ", 1)[1], "path": k, "count": len(under[k])} for k in under
                       if k.startswith(p + " / ") and k.count(" / ") == 1), key=lambda k: (-k["count"], k["name"]))
        (groups if kids else flat).append({"name": p, "count": len(ids), "kids": kids} if kids else {"name": p, "count": len(ids)})
    groups.sort(key=lambda g: (ERAS.index(g["name"]) if g["name"] in ERAS else len(ERAS), -g["count"] if g["name"] not in ERAS else 0, g["name"]))
    flat.sort(key=lambda g: (-g["count"], g["name"]))
    return {"name": name(), "total": len(cat), "groups": groups, "tags": flat}


SORTS = {"author": lambda b: (b["author_sort"] or "~", b["sort"]), "title": lambda b: (b["sort"], b["author_sort"]),
         "added": lambda b: b["added"]}


def books(tag="", q="", sort="author", offset=0, n=60):
    """The books under a tag (the tag itself or any deeper one), or every book, whose title, authors or
    tags have all the words in `q`: {path, total, kids: the next level under it, books}."""
    cat = _catalog()
    tag = " / ".join(SEP.split(tag.strip())) if tag else ""
    words = re.findall(r"\w+", _fold(q.strip()[:200])) if q else []
    pick = []
    for b in cat.values():
        if tag and not any(t == tag or t.startswith(tag + " / ") for t in (SEP.sub(" / ", x) for x in b["tags"])):
            continue
        if words:
            hay = _fold(" ".join([b["title"], b["author"]] + b["tags"]))
            if not all(w in hay for w in words):
                continue
        pick.append(b)
    pick.sort(key=SORTS.get(sort, SORTS["author"]), reverse=sort == "added")
    kids = {}
    if tag:
        for b in pick:
            for t in b["tags"]:
                t = SEP.sub(" / ", t)
                if t.startswith(tag + " / "):
                    k = tag + " / " + t[len(tag) + 3:].split(" / ", 1)[0]
                    kids.setdefault(k, set()).add(b["id"])
    offset, n = max(0, int(offset)), max(1, min(200, int(n)))
    page = [_card(b) for b in pick[offset:offset + n]]
    freebooks._mark_have(page)
    return {"path": tag, "total": len(pick), "books": page,
            "kids": sorted(({"name": k.rsplit(" / ", 1)[1], "path": k, "count": len(v)} for k, v in kids.items()), key=lambda k: (-k["count"], k["name"]))}


def book(book_id):
    """One book's details: {id, title, author, format, cover, have, tags, description (Calibre's HTML,
    made safe), publisher, year, languages, series, isbn, formats, words: what search inside has of it}."""
    from .catalog import clean_html
    b = _catalog().get(book_id)
    if not b:
        raise KeyError(book_id)
    out = brief([book_id])[book_id]
    c = _open()
    try:
        one = lambda sql: (c.execute(sql, (book_id,)).fetchone() or [None])[0]
        desc = one("SELECT text FROM comments WHERE book = ?")
        pub = one("SELECT p.name FROM books_publishers_link l JOIN publishers p ON p.id = l.publisher WHERE l.book = ?")
        date = one("SELECT pubdate FROM books WHERE id = ?")
        series = c.execute("SELECT s.name, b.series_index FROM books_series_link l JOIN series s ON s.id = l.series "
                           "JOIN books b ON b.id = l.book WHERE l.book = ?", (book_id,)).fetchone()
        langs = [r[0] for r in c.execute("SELECT l.lang_code FROM books_languages_link bl JOIN languages l ON l.id = bl.lang_code "
                                         "WHERE bl.book = ? ORDER BY bl.item_order", (book_id,))]
        isbn = one("SELECT val FROM identifiers WHERE book = ? AND type = 'isbn'")
        fmts = [r[0] for r in c.execute("SELECT format FROM data WHERE book = ? ORDER BY format", (book_id,))]
    finally:
        c.close()
    year = int(date[:4]) if date and date[:4].isdigit() and int(date[:4]) > 101 else None
    from . import booktext
    out.update({"tags": [SEP.sub(" / ", t) for t in b["tags"]], "description": clean_html(desc) if desc else "", "publisher": pub or "",
                "year": year, "languages": langs, "isbn": isbn or "", "formats": fmts,
                "series": {"name": series[0], "index": series[1]} if series else None, "words": booktext.book_state(book_id)})
    return out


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
