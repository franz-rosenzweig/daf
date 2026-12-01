"""A course in Learn: a folder of lectures (lectures.py) as an area of its own.

`add(folder)` scans the folder into the Library (each lecture a video doc with its transcript) and
makes an area for it, or brings an area it already has up to date: the lectures in their order, then
the books of its reading list that Daf has. The area keeps what the course is in `areas.course`
(JSON: the folder, the lecturer, who gave it, its page, the reading list's lines), and the page gets
`view`: the lectures in order with how far each is, how many are watched and how long is left, the
next one to go on with, and the reading list, each line tied to the book in Daf when there is one.

The reading list is `Recommended Reading.txt` beside the lectures, a line a reading:
    Plato, Phaedo
    Shelly Kagan, Death (Yale University Press, 2012) - the book of this course
    Thomas Nagel, "Death," in Mortal Questions (1979)
Nothing is written into the folder.
"""
import json
import os
import re
from pathlib import Path

from . import areas, lectures

READING = "Recommended Reading.txt"
ABOUT = "About this course.txt"


# ---- the folders there are --------------------------------------------------------------------

def _of(a):
    try:
        v = json.loads(a["course"] or "null")
    except (TypeError, ValueError):
        v = None
    return v if isinstance(v, dict) and v.get("folder") else None


def folders(conn):
    """The course folders under the lectures folder (any folder with videos right in it), each with the
    area it has, if it's a course already: [{folder, name, lecturer, provider, lectures, area}]."""
    r = lectures.root()
    if not r or not r.is_dir():
        return []
    have = {}
    for a in conn.execute("SELECT id, course FROM areas WHERE course IS NOT NULL"):
        c = _of(a)
        if c:
            have[c["folder"]] = a["id"]
    out = []
    for dirpath, dirs, files in os.walk(r):
        dirs[:] = sorted((d for d in dirs if not d.startswith(".")), key=str.casefold)
        parts = Path(dirpath).relative_to(r).parts
        n = sum(1 for f in files if f.lower().endswith(lectures.VIDEO))
        if n and parts and lectures.inside(dirpath):
            rel = "/".join(parts)
            out.append({"folder": rel, "name": parts[-1], "lecturer": parts[-2] if len(parts) > 1 else "",
                        "provider": parts[-3] if len(parts) > 2 else "", "lectures": n, "area": have.get(rel)})
            dirs[:] = []                              # (a course's own subfolders aren't courses)
        elif len(parts) >= 4:
            dirs[:] = []
    return out


# ---- the reading list ----------------------------------------------------------------------------

_ESSAY = re.compile(r"^(?P<by>[^,\"“]+?),\s*[\"“](?P<title>.+?)[\"”],?\s*(?:in\s+(?P<book>.+?))?\s*(?:\(\d{4}\))?$")
_TAIL = re.compile(r"(\s*\([^()]*\)|,\s*(?:ed|eds|trans|tr)\.?\s.+|,\s*(?:part|chapter|book|vol|volume)\b.+)+$", re.I)


def parse_reading(line):
    """One line of a reading list → {text, by, title, book, essay, note}: `title` is what the line names,
    `book` the book to look for (the reading itself, or the one an essay is in: "" when it names none)."""
    text = line.strip().lstrip("-•*").strip()
    if not text:
        return None
    body, _, note = text.partition(" - ")
    m = _ESSAY.match(body.strip())
    if m:
        book = _TAIL.sub("", (m["book"] or "").strip()).strip()
        return {"text": text, "by": m["by"].strip(), "title": m["title"].strip().rstrip(","), "book": book, "essay": True, "note": note.strip()}
    by, _, title = body.partition(",")
    if not title.strip():
        by, title = "", by
    title = _TAIL.sub("", title.strip()).strip() or title.strip()
    return {"text": text, "by": by.strip(), "title": title, "book": title, "essay": False, "note": note.strip()}


def _text(path, n=20000):
    p = lectures.inside(path)
    try:
        return p.read_text(encoding="utf-8", errors="replace")[:n] if p and p.is_file() else ""
    except OSError:
        return ""


def _book_for(conn, reading, books=None):
    """Daf's book for a reading (its title, and the author's surname when the book has an author), or None."""
    from . import library
    want = library.norm(reading.get("book") or "")
    if not want:
        return None
    sur = library.surname(reading.get("by") or "")
    essay = bool(reading.get("essay"))
    books = books if books is not None else conn.execute("SELECT id, title, author FROM books WHERE kind = 'book' AND private = 0").fetchall()
    for b in books:
        if library.norm(b["title"]) != want:
            continue
        # an essay sits in a book that may be someone else's (an anthology): the title is enough when it's a long one
        if not sur or sur in (b["author"] or "").lower() or (essay and len(want.split()) >= 3):
            return b["id"]
    return None


# ---- a folder into Learn ---------------------------------------------------------------------------

def add(conn, folder):
    """The course in `folder` (under the lectures folder) as an area: made, or brought up to date.
    → {"area": id, "added": new lectures, "lectures": how many it has}."""
    r = lectures.root()
    res = lectures.scan(conn, folder)                 # (raises ValueError for a folder that isn't one)
    d = lectures.inside(folder if Path(folder).is_absolute() else r / folder)
    rel = d.relative_to(r).as_posix()
    if not res["lectures"]:
        raise ValueError("No lectures in that folder")
    first = conn.execute("SELECT author, category, source FROM docs WHERE id = ?", (res["lectures"][0],)).fetchone()
    about = _text(d / ABOUT)
    url = next(iter(re.findall(r"https?://\S+", about)), None)
    course = {"folder": rel, "lecturer": first["author"] or "", "provider": first["category"] or "", "url": url,
              "readings": [x["text"] for x in (parse_reading(l) for l in _text(d / READING).splitlines()) if x]}
    aid = None
    for a in conn.execute("SELECT id, course FROM areas WHERE course IS NOT NULL"):
        c = _of(a)
        if c and c["folder"] == rel:
            aid = a["id"]
    if not aid:
        n = conn.execute("SELECT COUNT(*) FROM areas").fetchone()[0]
        aid = areas.create(conn, res["course"] or d.name, color=areas.COLORS[n % len(areas.COLORS)], suggest=False)
    conn.execute("UPDATE areas SET course = ? WHERE id = ?", (json.dumps(course, ensure_ascii=False), aid))
    for did in res["lectures"]:
        areas.add(conn, aid, "doc:" + did, save=None)
    for line in course["readings"]:
        bid = _book_for(conn, parse_reading(line))
        if bid:
            areas.add(conn, aid, "book:" + bid, save=None)
    conn.commit()
    return {"area": aid, "added": res["added"], "lectures": len(res["lectures"])}


# ---- what its page shows ---------------------------------------------------------------------------

def view(conn, a, things):
    """The course on its area's page (`things` are the area's own, as areas.page resolved them)."""
    c = _of(a)
    if not c:
        return None
    by_ref = {x["ref"]: x for x in things}
    under = c["folder"] + "/"                         # the videos right in the folder, in their order
    rows = [r for r in conn.execute("SELECT id, ext_id, duration, thumb FROM docs WHERE id LIKE 'lec:%' AND COALESCE(status, '') != 'deleted'")
            if (r["ext_id"] or "").startswith(under) and "/" not in r["ext_id"][len(under):]]
    rows.sort(key=lambda r: lectures.order_key(Path(r["ext_id"]).name))
    lecs, left, poster = [], 0.0, ""
    for r in rows:
        x = by_ref.get("doc:" + r["id"])
        if not x:                                     # (taken out of the area: not part of the course here)
            continue
        poster = poster or r["thumb"] or ""
        lecs.append({"n": len(lecs) + 1, "id": r["id"], "ref": x["ref"], "title": x["title"], "len": x["len"], "st": x["st"],
                     "pct": round(x["pct"] or 0), "go": x["go"]})
        if x["st"] != "Done":
            left += (r["duration"] or 0) * (1 - (x["pct"] or 0) / 100)
    nxt = next((l for l in lecs if l["st"] != "Done"), None)
    books = conn.execute("SELECT id, title, author FROM books WHERE kind = 'book' AND private = 0").fetchall()
    readings = []
    for line in c.get("readings") or []:
        p = parse_reading(line)
        if not p:
            continue
        bid = _book_for(conn, p, books)
        have = areas._resolve(conn, "book:" + bid) if bid else None
        # Find looks for the book an essay is in (whoever edited it), else for the reading by its author
        readings.append({"title": p["title"], "by": p["by"], "in": p["book"] if p["essay"] else "", "note": p["note"], "book": have,
                         "find": p["book"] if p["essay"] and p["book"] else " ".join(x for x in (p["title"], p["by"]) if x)})
    return {"folder": c["folder"], "lecturer": c.get("lecturer") or "", "provider": c.get("provider") or "", "url": c.get("url"),
            "poster": poster, "lectures": lecs, "total": len(lecs), "watched": sum(1 for l in lecs if l["st"] == "Done"),
            "left": areas._hm(left) if left >= 60 else "", "next": nxt, "readings": readings}
