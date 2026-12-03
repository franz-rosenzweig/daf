"""A course in Learn: a folder of lectures (lectures.py) as an area of its own.

`add(folder)` scans the folder into the Library (each lecture a video doc with its transcript) and
makes an area for it, or brings an area it already has up to date: the lectures in their order, then
the books of its reading list that Daf has. The area keeps what the course is in `areas.course`
(JSON: the folder, the lecturer, who gave it, its page, the reading list's lines), and the page gets
`view`: the lectures in order with how far each is, how many are watched and how long is left, the
next one to go on with, and the reading list, each line tied to the book in Daf when there is one.

A course can have a pace (`set_pace`): the days of the week I study and how many lectures on each
(or the day to be finished by, and Daf works the number out). `view` then gives every lecture left
its day, counting what was watched today, says when it ends, and whether I'm on pace. `due` is what
Today shows of it: each paced course's lecture for today.

To the Kindle (`set_kindle`): each lecture's readings that Daf has go to the Kindle the day before its
day (with a pace), or once it's the next lecture (without one), onto the Kindle's shelf
Courses/<the course>. `kindle_readings` sends them, each book once, when the Kindle asks what's waiting.

The reading list is `Recommended Reading.txt` beside the lectures, a line a reading:
    Plato, Phaedo
    Shelly Kagan, Death (Yale University Press, 2012) - the book of this course
    Thomas Nagel, "Death," in Mortal Questions (1979)
    Thinking Fast and Slow by Daniel Kahneman
    Calomiris and Jaremski, "Florida (Un)chained," in Journal of Financial Intermediation (2023) - https://doi.org/…
Nothing is written into the folder. A course that came without .nfo files or a reading list can have
Daf keep them (lectures.extra: its code, about, each lecture's about, the reading list, a poster), and
that list then wins over the folder's.
"""
import json
import math
import os
import re
import time
import urllib.parse
from datetime import date, timedelta
from pathlib import Path

from . import areas, lectures

READING = ("Recommended Reading.txt", "Recomended Reading.txt")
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


_URL = re.compile(r"https?://[^\s<>\"]+")
_BY = re.compile(r"^(?P<title>.+?)\s+by\s+(?:dr\.?\s+)?(?P<by>[A-Z][\w.'’-]*(?:\s+[\w.'’-]+){0,7})$", re.I)


def parse_reading(line):
    """One line of a reading list → {text, by, title, book, essay, note, url}: `title` is what the line names,
    `book` the book to look for (the reading itself, or the one an essay is in: "" when it names none), `url`
    a link on the line (a paper online). `Author, Title`, `Title by Author`, `Author, "Essay," in Book` and
    a bare link all work; anything after " - " is a note."""
    text = line.strip().lstrip("-•*").strip()
    if not text:
        return None
    m = _URL.search(text)
    url = m.group(0).rstrip(").,;") if m else ""
    rest = _URL.sub("", text).strip().rstrip("-–·:").strip() if url else text
    if not rest:                                       # a link alone: its site, until it's opened
        host = urllib.parse.urlsplit(url).hostname or url
        return {"text": text, "by": "", "title": host.removeprefix("www."), "book": "", "essay": False, "note": "", "url": url}
    body, _, note = rest.partition(" - ")
    body = body.strip()
    m = _ESSAY.match(body)
    if m:
        book = _TAIL.sub("", (m["book"] or "").strip()).strip()
        return {"text": text, "by": m["by"].strip(), "title": m["title"].strip().rstrip(","), "book": book, "essay": True, "note": note.strip(), "url": url}
    m = _BY.match(body)
    if m and "," in m["title"] and len(m["by"].split()) < 2:
        m = None                                       # ("Calomiris and Haber, Fragile by Design" is Author, Title)
    if m:
        title = _TAIL.sub("", m["title"].strip()).strip() or m["title"].strip()
        return {"text": text, "by": m["by"].strip(), "title": title, "book": title, "essay": False, "note": note.strip(), "url": url}
    by, _, title = body.partition(",")
    if not title.strip():
        by, title = "", by
    title = _TAIL.sub("", title.strip()).strip() or title.strip()
    return {"text": text, "by": by.strip(), "title": title, "book": title, "essay": False, "note": note.strip(), "url": url}


def lecture_numbers(note):
    """The lectures a reading's note names: "Lecture 2" → [2], "Lectures 5 and 6" → [5, 6], "Lectures 1–3" → [1, 2, 3]."""
    m = re.match(r"^\s*lectures?\s+([\d\s,–-]+(?:\s*(?:and|&)\s*\d+)?)\s*$", note or "", re.I)
    if not m:
        return []
    out = []
    for part in re.split(r"\s*(?:,|and|&)\s*", m.group(1)):
        r = re.match(r"^(\d+)\s*[–-]\s*(\d+)$", part.strip())
        if r and int(r[1]) <= int(r[2]) <= int(r[1]) + 40:
            out += list(range(int(r[1]), int(r[2]) + 1))
        elif part.strip().isdigit():
            out.append(int(part))
    return sorted(set(out))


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
    ex = lectures.extra(rel)                          # (what Daf keeps about it: its list wins over the folder's)
    lines = ex["readings"] if isinstance(ex.get("readings"), list) else next((t for t in (_text(d / n) for n in READING) if t), "").splitlines()
    course = {"folder": rel, "lecturer": first["author"] or "", "provider": first["category"] or "", "url": url or ex.get("url"),
              "readings": [x["text"] for x in (parse_reading(str(l)) for l in lines) if x]}
    for k in ("code", "about", "subjects", "exam", "syllabus"):
        if ex.get(k):
            course[k] = ex[k]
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


# ---- its pace ----------------------------------------------------------------------------------------
# pace = {days: [0 Sunday … 6 Saturday], per: lectures a study day, finish: "YYYY-MM-DD" or None,
#         start: the day it was set, base: how many were watched by then}

DONE = "lecdone:"                       # kv: when a lecture was watched to the end (app.put_doc_progress)


def _study(d, days):
    return (d.weekday() + 1) % 7 in days


def _label(d, today):
    n = (d - today).days
    if n in (0, 1):
        return ("Today", "Tomorrow")[n]
    return d.strftime("%a") if 1 < n < 7 else d.strftime("%b ") + str(d.day) + (", " + str(d.year) if d.year != today.year else "")


def set_pace(conn, aid, b, today=None):
    """{days, per, finish?} for the course in area aid, or {clear: true}."""
    a = conn.execute("SELECT * FROM areas WHERE id = ?", (aid,)).fetchone()
    c = _of(a) if a else None
    if not c:
        raise KeyError(aid)
    today = today or date.today()
    if b.get("clear"):
        c.pop("pace", None)
    else:
        days = sorted({int(d) for d in b.get("days") or [] if str(d).isdigit() and 0 <= int(d) <= 6})
        if not days:
            raise ValueError("Which days?")
        try:
            per = max(1, min(6, int(b.get("per") or 1)))
        except (TypeError, ValueError):
            raise ValueError("How many a day?")
        finish = None
        if b.get("finish"):
            try:
                finish = date.fromisoformat(str(b["finish"])[:10])
            except ValueError:
                raise ValueError("Finish by: a day")
            if finish <= today:
                raise ValueError("Finish by: a day after today")
        k = view(conn, a, areas._items(conn, aid), today=today)
        c["pace"] = {"days": days, "per": per, "finish": finish.isoformat() if finish else None,
                     "start": today.isoformat(), "base": k["watched"]}
    conn.execute("UPDATE areas SET course = ? WHERE id = ?", (json.dumps(c, ensure_ascii=False), aid))
    conn.commit()


def _done_today(conn, lecs, today):
    """How many of these lectures were watched to the end today."""
    midnight = time.mktime(today.timetuple())
    ids = {l["id"] for l in lecs}
    return sum(1 for r in conn.execute("SELECT k, v FROM kv WHERE k LIKE ?", (DONE + "%",))
               if r["k"][len(DONE):] in ids and midnight <= float(r["v"] or 0) < midnight + 86400)


def _paced(pace, lecs, today, done_today):
    """Each lecture left gets its day (`due`, `when`); → what the page says about the pace, or None."""
    days = {int(d) for d in pace.get("days") or []}
    left = [l for l in lecs if l["st"] != "Done"]
    if not days or not left:
        return None
    per, target = int(pace.get("per") or 1), None
    if pace.get("finish"):
        target = date.fromisoformat(pace["finish"])
        first = today if _study(today, days) and not done_today else today + timedelta(1)
        room = sum(1 for i in range(max(0, (target - first).days + 1)) if _study(first + timedelta(i), days))
        per = max(1, math.ceil(len(left) / max(1, room)))
    d = today
    free = max(0, per - done_today) if _study(today, days) else 0
    for l in left:
        while free <= 0:
            d += timedelta(1)
            free = per if _study(d, days) else 0
        l["due"], l["when"] = d.isoformat(), _label(d, today)
        free -= 1
    out = {"days": sorted(days), "per": per, "finish": pace.get("finish"), "ends": _label(d, today), "ends_iso": d.isoformat(),
           "today": sum(1 for l in left if l["due"] == today.isoformat()), "status": "", "off": 0}
    if target and d > target:
        out["status"], out["off"] = "late", (d - target).days
    elif not target and pace.get("start"):                      # against the pace as it was set: where I'd be by last night, and by tonight
        start = date.fromisoformat(pace["start"])
        before = sum(1 for i in range(max(0, (today - start).days)) if _study(start + timedelta(i), days))
        watched, base = len(lecs) - len(left), int(pace.get("base") or 0)
        behind = min(len(left), base + per * before - watched)
        ahead = watched - (base + per * (before + (1 if _study(today, days) else 0)))
        if behind > 0:
            out["status"], out["off"] = "behind", behind
        elif ahead > 0:
            out["status"], out["off"] = "ahead", ahead
        else:
            out["status"] = "on"
    return out


def due(conn, today=None):
    """Today's lecture in each course with a pace (the first of them, and how many are today), for Today."""
    today = today or date.today()
    out = []
    for a in conn.execute("SELECT * FROM areas WHERE course IS NOT NULL AND course != '' ORDER BY ord, created").fetchall():
        c = _of(a)
        if not c or not c.get("pace"):
            continue
        k = view(conn, a, areas._items(conn, a["id"]), today=today)
        todays = [l for l in (k or {}).get("lectures", []) if l["st"] != "Done" and l.get("due") == today.isoformat()]
        if not todays:
            continue
        l = todays[0]
        out.append({"area": a["id"], "name": a["name"], "n": l["n"], "title": l["title"], "go": l["go"], "len": l["len"], "pct": l["pct"],
                    "today": len(todays), "status": k["pace"]["status"], "off": k["pace"]["off"]})
    return out


# ---- its readings to the Kindle ------------------------------------------------------------------------

KINDLE = "kread:"                      # kv: kread:<area>:<book id> = when that reading was sent to the Kindle


def set_kindle(conn, aid, on):
    a = conn.execute("SELECT * FROM areas WHERE id = ?", (aid,)).fetchone()
    c = _of(a) if a else None
    if not c:
        raise KeyError(aid)
    if on:
        c["kindle"] = True
    else:
        c.pop("kindle", None)
    conn.execute("UPDATE areas SET course = ? WHERE id = ?", (json.dumps(c, ensure_ascii=False), aid))
    conn.commit()
    return kindle_readings(conn, only=aid) if on else []


def kindle_readings(conn, today=None, only=None):
    """Readings to send now, from every course with To the Kindle on (or only that one) → the book ids queued."""
    from . import kindlequeue
    today = today or date.today()
    soon = {today.isoformat(), (today + timedelta(1)).isoformat()}
    sent, on_kindle = [], None
    for a in conn.execute("SELECT * FROM areas WHERE course IS NOT NULL AND course != ''" + (" AND id = ?" if only else ""), (only,) if only else ()).fetchall():
        c = _of(a)
        if not c or not c.get("kindle"):
            continue
        k = view(conn, a, areas._items(conn, a["id"]), today=today)
        if not k:
            continue
        if k["pace"]:
            up = {l["n"] for l in k["lectures"] if l["st"] != "Done" and l.get("due") in soon}
        else:
            up = {k["next"]["n"]} if k["next"] else set()
        shelf = "Courses/" + kindlequeue._safe(a["name"], 60)
        for r in k["readings"]:
            b = r.get("book")
            if not b or not b.get("id") or not up.intersection(r["lectures"] or []):
                continue
            mark = f"{KINDLE}{a['id']}:{b['id']}"
            if conn.execute("SELECT 1 FROM kv WHERE k = ?", (mark,)).fetchone():
                continue
            if on_kindle is None:
                on_kindle = kindlequeue.on_device(conn)
            if b["id"] not in on_kindle:
                try:
                    kindlequeue.queue_book(conn, b["id"], shelf)
                except (LookupError, OSError):
                    continue                    # no file in Daf yet: looked at again next time
                sent.append(b["id"])
            conn.execute("INSERT OR REPLACE INTO kv (k, v) VALUES (?, ?)", (mark, str(int(time.time()))))
    conn.commit()
    return sent


# ---- what its page shows ---------------------------------------------------------------------------

def view(conn, a, things, today=None):
    """The course on its area's page (`things` are the area's own, as areas.page resolved them)."""
    c = _of(a)
    if not c:
        return None
    by_ref = {x["ref"]: x for x in things}
    under = c["folder"] + "/"                         # the videos right in the folder, in their order
    rows = [r for r in conn.execute("SELECT id, ext_id, duration, thumb, summary FROM docs WHERE id LIKE 'lec:%' AND COALESCE(status, '') != 'deleted'")
            if (r["ext_id"] or "").startswith(under) and "/" not in r["ext_id"][len(under):]]
    rows.sort(key=lambda r: lectures.order_key(Path(r["ext_id"]).name))
    lecs, left, poster = [], 0.0, ""
    for r in rows:
        x = by_ref.get("doc:" + r["id"])
        if not x:                                     # (taken out of the area: not part of the course here)
            continue
        poster = poster or r["thumb"] or ""
        lecs.append({"n": len(lecs) + 1, "id": r["id"], "ref": x["ref"], "title": x["title"], "len": x["len"], "st": x["st"],
                     "pct": round(x["pct"] or 0), "go": x["go"], "about": r["summary"] or ""})
        if x["st"] != "Done":
            left += (r["duration"] or 0) * (1 - (x["pct"] or 0) / 100)
    today = today or date.today()
    done_today = _done_today(conn, lecs, today)
    pace = _paced(c["pace"], lecs, today, done_today) if c.get("pace") else None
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
        readings.append({"title": p["title"], "by": p["by"], "in": p["book"] if p["essay"] else "", "note": p["note"], "book": have, "url": p["url"],
                         "lectures": lecture_numbers(p["note"]),
                         "find": "" if p["url"] else p["book"] if p["essay"] and p["book"] else " ".join(x for x in (p["title"], p["by"]) if x)})
    return {"folder": c["folder"], "lecturer": c.get("lecturer") or "", "provider": c.get("provider") or "", "url": c.get("url"),
            "code": c.get("code") or "", "about": c.get("about") or "", "exam": c.get("exam"), "syllabus": c.get("syllabus") or "",
            "poster": poster, "lectures": lecs, "total": len(lecs), "watched": sum(1 for l in lecs if l["st"] == "Done"),
            "left": areas._hm(left) if left >= 60 else "", "next": nxt, "readings": readings, "pace": pace, "done_today": done_today,
            "kindle": bool(c.get("kindle"))}
