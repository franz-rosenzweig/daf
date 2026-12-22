"""Books on paper: the copies on my shelves, the ones I'm reading now, and where I stopped in each, so
logging a sitting is a tap and two page numbers (/api/onpaper, web/onpaper.js).

A paper copy is Daf's own (paper_copies), for any book Daf knows: a Calibre book, a vault note, a book
added from Hardcover. It follows the book when its id changes (library.BOOK_REFS). The sittings stay
lines in the vault's reading log (sources/paper.py), which now name the book and the pages, so the
minutes are where they always were and where I stopped comes back from them.
"""
import re
import time

from . import config, library

PACE = 2.0          # minutes a page, until there are sittings with both to go by


def info(conn, book_id):
    """The paper copy of a book, or None: {reading, total, finished, page, last_day, minutes}."""
    r = conn.execute("SELECT * FROM paper_copies WHERE book_id = ?", (book_id,)).fetchone()
    if not r:
        return None
    return _info(conn, dict(r))


def _info(conn, r, last=None):
    if last is None:
        last = _last(conn, [r["book_id"]]).get(r["book_id"]) or {}
    return {"reading": bool(r["reading"]), "total": r["total"], "finished": r["finished"], "added": r["added"],
            "page": last.get("page"), "last_day": last.get("day"), "minutes": last.get("minutes", 0)}


def _last(conn, ids):
    """For each book: the page the newest sitting stopped at, its day, and the minutes on paper in all."""
    if not ids:
        return {}
    out = {}
    q = ",".join("?" * len(ids))
    for r in conn.execute(f"SELECT item, day, page_to, seconds FROM sessions WHERE source = 'paper' AND item IN ({q}) "
                          "ORDER BY day, rowid", ids):
        o = out.setdefault(r["item"], {"minutes": 0})
        o["minutes"] += round((r["seconds"] or 0) / 60)
        o["day"] = r["day"]
        if r["page_to"] is not None:
            o["page"] = r["page_to"]
    return out


def set_copy(conn, book_id, on=True, reading=None, total=None, finished=None):
    """A paper copy on or off; reading, total and finished change only when given. → info() or None."""
    if not conn.execute("SELECT 1 FROM books WHERE id = ?", (book_id,)).fetchone():
        raise KeyError(book_id)
    if not on:
        conn.execute("DELETE FROM paper_copies WHERE book_id = ?", (book_id,))
        return None
    conn.execute("INSERT OR IGNORE INTO paper_copies (book_id, added) VALUES (?, ?)", (book_id, int(time.time())))
    if reading is not None:
        conn.execute("UPDATE paper_copies SET reading = ? WHERE book_id = ?", (1 if reading else 0, book_id))
        if reading:
            conn.execute("UPDATE paper_copies SET finished = NULL WHERE book_id = ?", (book_id,))
    if finished is not None:
        conn.execute("UPDATE paper_copies SET finished = ?, reading = CASE WHEN ? THEN 0 ELSE reading END WHERE book_id = ?",
                     (int(time.time()) if finished else None, 1 if finished else 0, book_id))
    if total is not None:
        conn.execute("UPDATE paper_copies SET total = ? WHERE book_id = ?", (total or None, book_id))
    return info(conn, book_id)


def pace(conn):
    """Minutes a page on paper, from the sittings that have both (the newest 40), else PACE."""
    rows = conn.execute("SELECT seconds, pages FROM sessions WHERE source = 'paper' AND pages > 0 AND seconds > 0 "
                        "ORDER BY day DESC LIMIT 40").fetchall()
    pages = sum(r["pages"] for r in rows)
    if pages < 10:
        return PACE
    return round(min(10.0, max(0.3, sum(r["seconds"] for r in rows) / 60 / pages)), 2)


def listing(conn, card):
    """On paper: {reading: [...], shelf: [...], pace}; card(row) is the app's book card."""
    rows = [dict(r) for r in conn.execute(
        "SELECT p.*, b.title, b.author FROM paper_copies p JOIN books b ON b.id = p.book_id")]
    last = _last(conn, [r["book_id"] for r in rows])
    books = {r["id"]: r for r in conn.execute(
        f"SELECT * FROM books WHERE id IN ({','.join('?' * len(rows))})", [r["book_id"] for r in rows])} if rows else {}
    reading, shelf = [], []
    for r in rows:
        b = books.get(r["book_id"])
        if not b:
            continue
        c = card(b) | {"paper": _info(conn, r, last.get(r["book_id"]) or {}), "private": bool(b["private"])}
        (reading if r["reading"] else shelf).append(c)
    reading.sort(key=lambda c: (c["paper"]["last_day"] or "", c["paper"]["added"]), reverse=True)
    shelf.sort(key=lambda c: library.norm(c["title"]))
    return {"reading": reading, "shelf": shelf, "pace": pace(conn)}


def paper_set(conn):
    return {r[0] for r in conn.execute("SELECT book_id FROM paper_copies")}


def seed(conn):
    """Once: the books whose vault note says `format: paper` (paper pages made those) have a paper copy."""
    if conn.execute("SELECT 1 FROM kv WHERE k = 'paper_copies_seeded'").fetchone():
        return 0
    n = 0
    for r in conn.execute("SELECT id, vault_path FROM books WHERE kind = 'book' AND vault_path IS NOT NULL").fetchall():
        p = config.VAULT / r["vault_path"]
        try:
            head = p.read_text(encoding="utf-8")[:800]
        except (OSError, UnicodeDecodeError):
            continue
        if head.startswith("---") and re.search(r"^format:\s*[\"']?(paper|physical|print|hardcover|paperback)\b", head.split("\n---", 1)[0], re.M | re.I):
            n += conn.execute("INSERT OR IGNORE INTO paper_copies (book_id, added) VALUES (?, ?)", (r["id"], int(time.time()))).rowcount
    conn.execute("INSERT OR REPLACE INTO kv (k, v) VALUES ('paper_copies_seeded', ?)", (str(n),))
    return n
