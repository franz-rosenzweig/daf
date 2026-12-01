"""Daf's own import: a book file into the Calibre library.

Everything that brings a book in leaves its file in the import folder (config.INBOX): a book's file
added from its page (bookfiles.py), a file dropped on Daf, a free book (freebooks.py), Shelfmark's
downloads, or a file put there by hand. Every few seconds `scan` takes each file that has stopped
growing and hands it to Calibre (calibrewrite's `import` op, in Daf's Calibre container, which sees
the folder as config.INBOX_IN):

- a book the library has already (Calibre's own test, the same title and authors; or the same ISBN
  or Hardcover book), in the same language, is held for me to decide: add it anyway, add the file to
  that book, or let it go;
- otherwise Calibre adds it, and anything but an EPUB or a PDF gets an EPUB made from it too (both
  stay in the book's record);
- then the details: what Daf knows when the file was sent for one of its books (title, author, ISBN,
  Hardcover id), then Find details' sure answers for whatever is still empty, the cover included
  (calibrefind.fill_one), which Calibre then writes into the files.

A file Calibre can't take waits in the folder's .failed with the reason, until I try it again or let
it go. Nothing else is kept: once it's in the library, the file in the folder is deleted.

Each file has a row in `book_imports` (queued → working → added | held | failed | gone).
"""
import logging
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from . import config

log = logging.getLogger("daf.importer")

FORMATS = {"epub", "kepub", "mobi", "azw", "azw3", "azw4", "prc", "pdb", "fb2", "fbz", "cbz", "cbr", "cb7", "pdf", "djvu",
           "docx", "odt", "rtf", "txt", "txtz", "htmlz", "lit", "lrf", "snb", "tcr", "pml", "rb", "chm"}
KEEP = {"epub", "pdf"}                   # added as they are; anything else gets an EPUB too
PARTIAL = (".part", ".tmp", ".crdownload", ".download", ".partial", ".!qb")
SETTLE = 10                              # seconds a file must sit unchanged before it's taken
EVERY = 15
WORK, HELD, FAILED = ".working", ".held", ".failed"
MAX_BYTES = 500 * 1024 * 1024

_lock = threading.Lock()                 # one file at a time, scan and a decision alike
_seen = {}                               # path → (size, mtime) at the last look


def _safe(s):
    s = re.sub(r"[\\/:*?\"<>|\x00-\x1f]+", " ", s or "").strip().strip(".")
    return re.sub(r"\s+", " ", s)[:150] or "book"


def _ext(name):
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def _stem(name):
    """The name without its extension or the id Daf put in front of it."""
    n = Path(name).name
    n = re.sub(r"^\d+-", "", n)
    return n.rsplit(".", 1)[0] if "." in n else n


def queue(conn, name, raw, source, book_id=None, hc_id=None, title=None, author=None, isbn=None, force=False):
    """A file into the import folder, with what Daf knows about it. → the name it went under."""
    config.INBOX.mkdir(parents=True, exist_ok=True)
    name = _safe(name)
    stem, ext = (name.rsplit(".", 1) + [""])[:2] if "." in name else (name, "")
    dest, n = config.INBOX / name, 2
    while dest.exists() or conn.execute("SELECT 1 FROM book_imports WHERE name = ? AND status IN ('queued', 'working')", (dest.name,)).fetchone():
        dest, n = config.INBOX / (f"{stem} ({n}).{ext}" if ext else f"{stem} ({n})"), n + 1
    part = config.INBOX / ("." + dest.name + ".part")          # hidden until whole: the scan skips it
    part.write_bytes(raw)
    part.replace(dest)
    conn.execute("INSERT INTO book_imports (name, file, source, status, book_id, hc_id, title, author, isbn, force, created) "
                 "VALUES (?, ?, ?, 'queued', ?, ?, ?, ?, ?, ?, ?)",
                 (dest.name, dest.name, source, book_id, hc_id, title, author, isbn, int(bool(force)), int(time.time())))
    conn.commit()
    return dest.name


def _waiting():
    """Files in the folder (and its subfolders, not the hidden ones) that have stopped changing."""
    root = config.INBOX
    if not root.is_dir():
        return []
    out, now, seen = [], time.time(), {}
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for f in sorted(files):
            if f.startswith(".") or f.lower().endswith(PARTIAL):
                continue
            p = Path(dirpath) / f
            try:
                st = p.stat()
            except OSError:
                continue
            seen[p] = (st.st_size, st.st_mtime)
            if _seen.get(p) == seen[p] and now - st.st_mtime >= SETTLE and st.st_size > 0:
                out.append(p)
    _seen.clear()
    _seen.update(seen)
    return out


def _move(src, sub, iid):
    d = config.INBOX / sub
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"{iid}-{Path(src).name}"
    shutil.move(str(src), dest)
    return dest.relative_to(config.INBOX).as_posix()


def scan(connect=None):
    """One look at the folder: each settled file into Calibre. → how many were taken."""
    from .db import connect as _connect
    connect = connect or _connect
    taken = 0
    for p in _waiting():
        with _lock:
            if not p.exists():
                continue
            conn = connect()
            try:
                rel = p.relative_to(config.INBOX).as_posix()
                row = conn.execute("SELECT * FROM book_imports WHERE file = ? AND status = 'queued' ORDER BY id DESC LIMIT 1", (rel,)).fetchone()
                if row:
                    iid = row["id"]
                else:
                    iid = conn.execute("INSERT INTO book_imports (name, file, source, status, created) VALUES (?, ?, 'folder', 'queued', ?)",
                                       (p.name, rel, int(time.time()))).lastrowid
                if _ext(p.name) not in FORMATS:
                    _fail(conn, iid, _move(p, FAILED, iid), f"Calibre doesn't take .{_ext(p.name) or 'files without an extension'}")
                    continue
                if p.stat().st_size > MAX_BYTES:
                    _fail(conn, iid, _move(p, FAILED, iid), "Over 500 MB")
                    continue
                conn.execute("UPDATE book_imports SET file = ?, status = 'working' WHERE id = ?", (_move(p, WORK, iid), iid))
                conn.commit()
                _process(conn, iid)
                taken += 1
            except Exception:  # noqa: BLE001 - one file mustn't stop the folder
                log.exception("import of %s", p)
            finally:
                conn.close()
    if taken:
        _rebuild()
    return taken


def _fail(conn, iid, rel, error):
    conn.execute("UPDATE book_imports SET file = ?, status = 'failed', error = ?, done = ? WHERE id = ?", (rel, error[:500], int(time.time()), iid))
    row = conn.execute("SELECT name FROM book_imports WHERE id = ?", (iid,)).fetchone()
    if row:
        conn.execute("UPDATE book_files SET error = ? WHERE name = ? AND cal_id IS NULL", ("Calibre couldn't take it: " + error[:300], row["name"]))
    conn.commit()


def _process(conn, iid, into=None):
    """The file of import iid (in .working) into Calibre, then its details."""
    from . import calibrewrite
    row = conn.execute("SELECT * FROM book_imports WHERE id = ?", (iid,)).fetchone()
    path = config.INBOX / row["file"]
    ext = _ext(path.name)
    meta = {}
    if row["title"] and row["book_id"]:                  # sent for one of Daf's books: that book is what it is
        meta["title"] = row["title"]
        if row["author"]:
            meta["authors"] = [a.strip() for a in row["author"].split("&") if a.strip()]
    idents = {k: v for k, v in (("isbn", re.sub(r"[^0-9Xx]", "", row["isbn"] or "")), ("hardcover-book", row["hc_id"])) if v}
    if idents:
        meta["identifiers"] = idents
    stem = _stem(path.name)
    op = {"op": "import", "path": f"{config.INBOX_IN}/{row['file']}", "fmt": ext, "stem": stem,
          "force": bool(row["force"]), "convert": ext not in KEEP, "meta": meta, "fallback": from_name(stem, row["source"])}
    if into is not None:
        op["into"] = into
    try:
        res = calibrewrite.run([op], timeout=1800).get("imported") or {}
    except calibrewrite.CalibreError as e:
        _fail(conn, iid, _move(path, FAILED, iid) if path.exists() else row["file"], str(e))
        return
    if res.get("dup") is not None and res.get("id") is None:
        conn.execute("UPDATE book_imports SET file = ?, status = 'held', dup_of = ?, title = COALESCE(title, ?), author = COALESCE(author, ?) WHERE id = ?",
                     (_move(path, HELD, iid), res["dup"], res.get("title"), " & ".join(res.get("authors") or []) or None, iid))
        conn.commit()
        return
    cid = int(res["id"])
    try:
        path.unlink()
    except OSError:
        pass
    conn.execute("UPDATE book_imports SET file = NULL, status = 'added', cal_id = ?, note = ?, error = NULL, done = ?, "
                 "title = COALESCE(title, ?), author = COALESCE(author, ?) WHERE id = ?",
                 (cid, res.get("convert_error") and "No EPUB: " + res["convert_error"], int(time.time()),
                  res.get("title"), " & ".join(res.get("authors") or []) or None, iid))
    _settled(conn, row["name"], cid)
    conn.commit()
    if into is None:
        _details_later(cid)


_details_at_once = threading.Semaphore(2)


def _details_later(cid):
    """Find details takes a minute or two a book: in the background, so the next file needn't wait."""
    def work():
        with _details_at_once:
            try:
                details(cid)
            except Exception:  # noqa: BLE001 - the book is in; its details can be found later
                log.exception("details for Calibre book %s", cid)
    threading.Thread(target=work, daemon=True, name="daf-import-details").start()


def from_name(stem, source):
    """A title (and author) from a file's name, for a file with nothing inside it. Shelfmark names its
    downloads "Author - Title (Publisher) (Year)"; Daf's own files are "Title - Author"."""
    m = re.match(r"^(.+?) - (.+)$", stem)
    if not m:
        return {"title": stem}
    first, rest = m.group(1).strip(), re.sub(r"(\s*\([^()]*\))+$", "", m.group(2)).strip() or m.group(2).strip()
    if source == "folder":
        return {"title": rest, "authors": [first]}
    return {"title": first, "authors": [rest]}


def _settled(conn, name, cid):
    """A file sent for a Daf book (book_files) is that Calibre book now (bookfiles.settle's match)."""
    f = conn.execute("SELECT hc_id FROM book_files WHERE name = ? AND cal_id IS NULL", (name,)).fetchone()
    if not f:
        return
    conn.execute("UPDATE book_files SET cal_id = ?, error = NULL WHERE name = ?", (cid, name))
    if f["hc_id"]:
        conn.execute("INSERT OR REPLACE INTO hc_links (book_id, hc_book_id, linked) VALUES (?, ?, ?)", (f"cal:{cid}", f["hc_id"], int(time.time())))


def details(cid):
    """Find details for a new book: its empty fields (and the cover, if it has none) from sure answers."""
    from . import app, calibrefind, calibrewrite, catalog
    have, custom_keys = catalog.brief([cid])
    if cid not in have:
        return
    fill, _src, _found, _errs = calibrefind.fill_one(have[cid], calibrefind.FILL_FIELDS, uuid.uuid4().hex[:12], custom_keys)
    if fill:
        ops = app.fill_ops(cid, fill, have, custom_keys)
        if ops:
            calibrewrite.run(ops, timeout=600)


def _rebuild():
    """Daf's Books, with the new books in them (and a file sent for a Daf book becoming that book)."""
    from . import db, library, sync
    with sync._lock:
        c = db.connect()
        try:
            library.rebuild(c, config.load_settings())
            c.commit()
        except Exception:  # noqa: BLE001
            log.exception("rebuild after an import")
        finally:
            c.close()


# ---- what I see and decide ------------------------------------------------------------------------

def listing(conn):
    """{need: held and failed, waiting, done: the last 30 added}, newest first."""
    from . import library
    cal = {b["id"]: b for b in library.calibre_books()}

    def row(r):
        d = {k: r[k] for k in ("id", "name", "source", "status", "title", "author", "cal_id", "dup_of", "note", "error", "created", "done")}
        if r["dup_of"] and r["dup_of"] in cal:
            d["dup"] = {"id": r["dup_of"], "title": cal[r["dup_of"]]["title"], "author": cal[r["dup_of"]].get("author")}
        if r["cal_id"] and r["cal_id"] in cal:
            d["title"] = cal[r["cal_id"]]["title"]
        return d
    need = [row(r) for r in conn.execute("SELECT * FROM book_imports WHERE status IN ('held', 'failed') ORDER BY id DESC")]
    waiting = [row(r) for r in conn.execute("SELECT * FROM book_imports WHERE status IN ('queued', 'working') ORDER BY id")]
    done = [row(r) for r in conn.execute("SELECT * FROM book_imports WHERE status = 'added' ORDER BY done DESC LIMIT 30")]
    return {"need": need, "waiting": waiting, "done": done}


def decide(conn, iid, do):
    """A held or failed file: "add" (anyway), "format" (into the book it's the same as), "retry", "drop"."""
    row = conn.execute("SELECT * FROM book_imports WHERE id = ?", (iid,)).fetchone()
    if not row or row["status"] not in ("held", "failed"):
        raise KeyError(iid)
    path = config.INBOX / (row["file"] or "")
    if not row["file"] or not path.is_file():
        conn.execute("UPDATE book_imports SET status = 'gone', file = NULL, done = ? WHERE id = ?", (int(time.time()), iid))
        conn.commit()
        raise FileNotFoundError(iid)
    if do == "drop":
        path.unlink()
        conn.execute("UPDATE book_imports SET status = 'gone', file = NULL, done = ? WHERE id = ?", (int(time.time()), iid))
        conn.execute("UPDATE book_files SET error = ? WHERE name = ? AND cal_id IS NULL", ("Let go", row["name"]))
        conn.commit()
        return
    if do == "format" and not row["dup_of"]:
        raise ValueError("It isn't the same as a book in Calibre")
    if do not in ("add", "format", "retry"):
        raise ValueError("add, format, retry or drop")
    conn.execute("UPDATE book_imports SET file = ?, status = 'working', error = NULL, force = ? WHERE id = ?",
                 (_move(path, WORK, iid), int(do == "add" or bool(row["force"])), iid))
    conn.commit()
    into = row["dup_of"] if do == "format" else None

    def work():
        from .db import connect
        with _lock:
            c = connect()
            try:
                _process(c, iid, into=into)
            except Exception:  # noqa: BLE001
                log.exception("import %s", iid)
            finally:
                c.close()
        _rebuild()
    threading.Thread(target=work, daemon=True, name="daf-import").start()


def loop(stop):
    while not stop.is_set():
        try:
            scan()
        except Exception:  # noqa: BLE001
            log.exception("imports")
        stop.wait(EVERY)


def start(stop):
    if not config.INBOX_ON:
        return None
    t = threading.Thread(target=loop, args=(stop,), name="daf-import", daemon=True)
    t.start()
    return t
