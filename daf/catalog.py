"""The library as a spreadsheet (#catalog, "All books"): every Calibre book with its Calibre fields
(custom columns too) and what Daf knows about it (status from the vault note, progress, last read,
highlights, shelves), searched the way Calibre searches, sorted by any column, saved as views and
exported as CSV. Calibre's metadata.db is only read here.

Search (Calibre's syntax, mostly):
  words                 every word somewhere in the title, authors, series, tags, publisher, shelves…
  tags:fic              contains   tags:"=Fiction" exact   tags:~^hist regex   tags:false none at all
  rating:>3  pages:<200  size:>5mb  highlights:>0  progress:>=50
  added:>30daysago  added:thismonth  published:<1950  modified:2026-11  (today, yesterday, thisweek,
  thismonth, thisyear, lastmonth, lastyear, Ndaysago, YYYY, YYYY-MM, YYYY-MM-DD; date: = added:)
  formats:false (no file)  cover:false  #read:=Finished  #pages:>300  ondevice:true (on the Kindle or waiting for it)
  and, or, not, (…)     "-" before a field term is not too
"""
import csv
import html
import io
import re
import unicodedata
from datetime import date, datetime, timedelta

from . import composite, config
from .db import read_only

# key, label, type, Calibre's own name for the field (search aliases)
BUILTIN = [
    ("title", "Title", "text", ()),
    ("authors", "Author", "list", ("author",)),
    ("series", "Series", "text", ()),
    ("tags", "Tags", "list", ("tag",)),
    ("rating", "Rating", "rating", ()),
    ("added", "Added", "date", ("date", "timestamp")),
    ("published", "Published", "date", ("pubdate",)),
    ("modified", "Modified", "date", ("last_modified",)),
    ("publisher", "Publisher", "text", ()),
    ("languages", "Language", "list", ("language", "lang")),
    ("formats", "Formats", "list", ("format",)),
    ("size", "Size", "size", ()),
    ("isbn", "ISBN", "text", ()),
    ("identifiers", "Identifiers", "list", ("identifier", "id_")),
    ("cover", "Cover", "bool", ()),
    ("status", "Status", "text", ()),
    ("progress", "Progress", "percent", ("kindle",)),
    ("last_read", "Last read", "date", ("read_date", "lastread")),
    ("audio", "Audiobook", "percent", ()),
    ("highlights", "Highlights", "number", ()),
    ("shelves", "Shelves", "list", ("shelf",)),
    ("calibre_id", "Calibre ID", "number", ("id",)),
    ("duplicate", "Duplicate", "bool", ("duplicates", "dupe", "dupes")),
    ("marked", "Marked", "bool", ("mark",)),
    ("ondevice", "On device", "text", ("on_device",)),       # the Kindle (kindlequeue.on_device): "Kindle", "Waiting" or nothing
    ("paper", "Paper copy", "bool", ("physical", "onpaper")),   # a paper copy on my shelves (paperbooks.py)
]
DEFAULT_COLS = ["title", "authors", "series", "tags", "rating", "added", "formats", "#pages", "status", "progress"]
STATUS = {"to-read": "Want to read", "reading": "Reading", "read": "Read", "paused": "Paused", "dropped": "Dropped"}
TEXTISH = ("title", "authors", "series", "tags", "publisher", "shelves", "status", "formats", "isbn")


def fold(s):
    """Text to compare: lower case, without accents or Hebrew points."""
    return "".join(ch for ch in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(ch)).casefold()


def _tz(settings):
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(settings.get("home_tz") or "America/Phoenix")
    except Exception:  # noqa: BLE001
        return None


def _day(ts, tz):
    """Calibre's 'YYYY-MM-DD HH:MM:SS(.ffffff)+00:00' → the date at home, 'YYYY-MM-DD'. Calibre's empty
    date (year 101) → None."""
    if not ts or str(ts).startswith("0101") or str(ts).startswith("0100"):
        return None
    try:
        d = datetime.fromisoformat(str(ts).replace(" ", "T"))
        if d.tzinfo and tz:
            d = d.astimezone(tz)
        return d.date().isoformat()
    except ValueError:
        return str(ts)[:10]


# ---------- reading the library ----------
_cache = {"key": None, "books": None, "custom": None}


def _custom_columns(c):
    out = []
    import json as _json
    for cid, label, name, dtype, multi, normalized, display in c.execute(
            "SELECT id, label, name, datatype, is_multiple, normalized, display FROM custom_columns WHERE mark_for_delete = 0 ORDER BY id"):
        if dtype in ("composite",):
            continue
        try:
            enum = (_json.loads(display or "{}") or {}).get("enum_values") or None
        except ValueError:
            enum = None
        typ = {"int": "number", "float": "number", "bool": "bool", "rating": "rating", "datetime": "date"}.get(dtype, "list" if multi else "text")
        if re.fullmatch(r"\W*", name or ""):
            name = "#" + label
        out.append({"id": cid, "key": "#" + label, "label": name, "type": typ, "dtype": dtype, "multi": bool(multi), "normalized": bool(normalized), "enum": enum})
    return out


def calibre_rows(settings=None):
    """Every book in Calibre, as {calibre_id: {field: value}}, kept until metadata.db changes."""
    db = config.CALIBRE_DBS[0]
    try:
        st = db.stat()
        key = (st.st_mtime_ns, st.st_size)
    except OSError:
        return {}, []
    if _cache["key"] == key:
        return _cache["books"], _cache["custom"]
    tz = _tz(settings or config.load_settings())
    c = read_only(db)
    try:
        books = {}
        for bid, title, tsort, ts, pub, sidx, asort, has_cover, mod, path in c.execute(
                "SELECT id, title, sort, timestamp, pubdate, series_index, author_sort, has_cover, last_modified, path FROM books"):
            try:                                     # the cover's own time: its address changes with it
                cover_v = int((db.parent / path / "cover.jpg").stat().st_mtime) if has_cover else 0
            except OSError:
                cover_v = 0
            books[bid] = {"calibre_id": bid, "title": title, "title_sort": tsort or title, "author_sort": asort or "", "cover_v": cover_v,
                          "added": _day(ts, tz), "published": _day(pub, tz), "modified": _day(mod, tz), "series_index": sidx,
                          "cover": bool(has_cover), "authors": [], "tags": [], "languages": [], "formats": [], "identifiers": [],
                          "series": None, "series_sort": None, "publisher": None, "rating": None, "size": None, "isbn": None}
        for b, name in c.execute("SELECT l.book, a.name FROM books_authors_link l JOIN authors a ON a.id = l.author ORDER BY l.id"):
            if b in books:
                books[b]["authors"].append((name or "").replace("|", ","))     # Calibre keeps an author's comma as |
        for b, name in c.execute("SELECT l.book, t.name FROM books_tags_link l JOIN tags t ON t.id = l.tag ORDER BY t.name COLLATE NOCASE"):
            if b in books:
                books[b]["tags"].append(name)
        for b, name, ssort in c.execute("SELECT l.book, s.name, s.sort FROM books_series_link l JOIN series s ON s.id = l.series"):
            if b in books:
                books[b]["series"], books[b]["series_sort"] = name, ssort or name
        for b, name in c.execute("SELECT l.book, p.name FROM books_publishers_link l JOIN publishers p ON p.id = l.publisher"):
            if b in books:
                books[b]["publisher"] = name
        for b, r in c.execute("SELECT l.book, r.rating FROM books_ratings_link l JOIN ratings r ON r.id = l.rating"):
            if b in books and r:
                books[b]["rating"] = r / 2
        for b, code in c.execute("SELECT l.book, g.lang_code FROM books_languages_link l JOIN languages g ON g.id = l.lang_code ORDER BY l.item_order"):
            if b in books:
                books[b]["languages"].append(code)
        for b, fmt, size in c.execute("SELECT book, format, uncompressed_size FROM data ORDER BY format"):
            if b in books:
                books[b]["formats"].append(fmt.upper())
                books[b]["size"] = max(books[b]["size"] or 0, size or 0) or None
        for b, typ, val in c.execute("SELECT book, type, val FROM identifiers ORDER BY type"):
            if b in books:
                books[b]["identifiers"].append(f"{typ}:{val}")
                if typ in ("isbn", "isbn13", "isbn10") and not books[b]["isbn"]:
                    books[b]["isbn"] = re.sub(r"[^0-9Xx]", "", str(val))
        custom = _custom_columns(c)
        comp = composite.columns(c)
        for col in custom:
            n, k = col["id"], col["key"]
            for b in books.values():
                b[k] = [] if col["type"] == "list" else None
            if col["normalized"]:
                q = f"SELECT l.book, v.value FROM books_custom_column_{n}_link l JOIN custom_column_{n} v ON v.id = l.value ORDER BY l.id"
            else:
                q = f"SELECT book, value FROM custom_column_{n}"
            try:
                rows = c.execute(q).fetchall()
            except Exception:  # noqa: BLE001 - a column Calibre half-made
                continue
            for b, v in rows:
                if b not in books or v is None:
                    continue
                if col["dtype"] == "rating":
                    v = v / 2
                elif col["dtype"] == "datetime":
                    v = _day(v, tz)
                elif col["dtype"] == "bool":
                    v = bool(v)
                elif col["dtype"] == "comments":
                    v = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(v)))).strip()
                if col["type"] == "list":
                    books[b][k].append(v)
                else:
                    books[b][k] = v
    finally:
        c.close()
    # Possible duplicates: the same title (its subtitle, articles and punctuation aside) by the same author.
    from .library import norm, surname
    groups = {}
    for b in books.values():
        groups.setdefault((norm(b["title"]), surname(b["authors"][0] if b["authors"] else "")), []).append(b["calibre_id"])
    for g in groups.values():
        for i in g:
            books[i]["duplicate"] = len(g) > 1
    _cache.update(key=key, books=books, custom=custom, comp=comp)
    return books, custom


def composites():
    """My columns built from other columns (composite.py): [{id, key, label, template, multi}]."""
    calibre_rows()
    return _cache.get("comp") or []


def columns(custom):
    out = [{"key": k, "label": l, "type": t} for k, l, t, _ in BUILTIN]
    out += [{"key": c["key"], "label": c["label"], "type": c["type"], "custom": True, "dtype": c.get("dtype"), "multi": c.get("multi", False), "enum": c.get("enum")} for c in custom]
    return out


def rows(conn, settings=None, private=False):
    """Every Calibre book with Daf's side joined in: [{id, …fields}]."""
    settings = settings or config.load_settings()
    cal, custom = calibre_rows(settings)
    comp = _cache.get("comp") or []
    cvals = composite.values(_cache.get("key"), comp)
    tz = _tz(settings)
    daf = {r["calibre_id"]: dict(r) for r in conn.execute(
        "SELECT id, calibre_id, status, progress, progress_note, last_read, audio_pct, private FROM books WHERE calibre_id IS NOT NULL")}
    hl = {r[0]: r[1] for r in conn.execute("SELECT book_id, COUNT(*) FROM highlights WHERE deleted = 0 GROUP BY book_id")}
    shelves, shelf_ids = {}, {}
    for bid, sid, name in conn.execute("SELECT sb.book_id, s.id, s.name FROM shelf_books sb JOIN shelves s ON s.id = sb.shelf_id ORDER BY s.name"):
        shelves.setdefault(bid, []).append(name)
        shelf_ids.setdefault(bid, []).append(sid)
    marks = set(marked(settings))
    from . import kindlequeue, paperbooks
    dev = kindlequeue.on_device(conn)
    onpaper = paperbooks.paper_set(conn)
    out = []
    for cid, b in cal.items():
        d = daf.get(cid) or {}
        if d.get("private") and not private:
            continue
        bid = d.get("id") or f"cal:{cid}"
        lr = d.get("last_read")
        out.append(b | {
            "id": bid, "private": bool(d.get("private")),
            "status": STATUS.get(d.get("status"), (d.get("status") or "").capitalize() or None),
            "progress": d.get("progress"), "progress_note": d.get("progress_note"),
            "last_read": datetime.fromtimestamp(lr, tz).date().isoformat() if lr else None,
            "audio": d.get("audio_pct"), "highlights": hl.get(bid, 0), "shelves": shelves.get(bid, []), "shelf_ids": shelf_ids.get(bid, []),
            "marked": cid in marks, "ondevice": (dev.get(bid) or {}).get("state"), "paper": bid in onpaper,
            **{col["key"]: composite.cell(cvals.get(col["key"], {}).get(cid), col["multi"]) for col in comp},
        })
    builtin = {lab.lower() for _k, lab, _t, _a in BUILTIN}
    return out, columns(custom) + [{"key": col["key"], "label": col["label"] + (f" ({col['key']})" if col["label"].lower() in builtin else ""),
                                    "type": "list" if col["multi"] else "text", "custom": True,
                                    "dtype": "composite", "multi": col["multi"], "enum": None} for col in comp]


def marked(settings=None):
    """The books I've marked (Calibre's Mark books: a pin to come back to; marked:true finds them)."""
    s = settings if settings is not None else config.load_settings()
    return [int(i) for i in s.get("catalog_marks") or [] if str(i).isdigit()]


# ---------- search ----------
class SearchError(ValueError):
    pass


def _tokens(q):
    toks, i, n = [], 0, len(q)
    while i < n:
        ch = q[i]
        if ch.isspace():
            i += 1
        elif ch in "()":
            toks.append(ch)
            i += 1
        elif ch == '"':
            j = q.find('"', i + 1)
            j = n if j < 0 else j
            toks.append(("word", q[i + 1:j], True))
            i = j + 1
        else:
            j, buf = i, ""
            while j < n and not q[j].isspace() and q[j] not in "()":
                if q[j] == '"':                       # field:"a quoted value"
                    k = q.find('"', j + 1)
                    k = n if k < 0 else k
                    buf += q[j + 1:k]
                    j = k + 1
                    continue
                buf += q[j]
                j += 1
            low = buf.lower()
            toks.append(low if low in ("and", "or", "not") else ("word", buf, False))
            i = j
    return toks


def _fields(cols):
    f = {}
    for k, label, typ, aliases in BUILTIN:
        f[k] = (k, typ)
        for a in aliases:
            f[a] = (k, typ)
    for c in cols:
        if c.get("custom"):
            f[c["key"].lower()] = (c["key"], c["type"])
            f.setdefault(c["key"][1:].lower(), (c["key"], c["type"]))
    f["file"] = ("formats", "list")
    return f


def parse(q, cols):
    """The search → a function book → bool."""
    toks, fields = _tokens(q or ""), _fields(cols)
    pos = [0]

    def peek():
        return toks[pos[0]] if pos[0] < len(toks) else None

    def take():
        pos[0] += 1
        return toks[pos[0] - 1]

    def or_():
        left = and_()
        while peek() == "or":
            take()
            right = and_()
            left = (lambda a, b: lambda x: a(x) or b(x))(left, right)
        return left

    def and_():
        left = not_()
        while peek() is not None and peek() not in ("or", ")"):
            if peek() == "and":
                take()
                if peek() is None:
                    break
            right = not_()
            left = (lambda a, b: lambda x: a(x) and b(x))(left, right)
        return left

    def not_():
        if peek() == "not":
            take()
            if peek() is None:
                return lambda x: True
            inner = not_()
            return lambda x: not inner(x)
        return atom()

    def atom():
        t = take()
        if t == "(":
            if peek() in (None, ")"):
                if peek() == ")":
                    take()
                return lambda x: True
            e = or_()
            if peek() == ")":
                take()
            return e
        if t == ")":                                  # a stray one: nothing to do
            return lambda x: True
        if t in ("and", "or"):
            return lambda x: True
        _, text, quoted = t
        if not quoted:
            m = re.match(r"^(-?)(#?[A-Za-z_][\w]*):(.*)$", text, re.S)
            if m and m.group(2).lower() in fields:
                key, typ = fields[m.group(2).lower()]
                f = term(key, typ, m.group(3))
                return (lambda g: lambda x: not g(x))(f) if m.group(1) else f
        return plain(text)

    e = or_() if toks else (lambda x: True)
    return e


def plain(text):
    w = fold(text)
    if not w:
        return lambda x: True

    def f(x):
        hay = x.get("_hay")
        if hay is None:
            parts = [x.get("title"), x.get("series"), x.get("publisher"), x.get("status"), x.get("isbn")]
            parts += x.get("authors", []) + x.get("tags", []) + x.get("shelves", []) + x.get("formats", [])
            parts += [v for k, v in x.items() if k.startswith("#") and isinstance(v, str)]
            parts += [i for k, v in x.items() if k.startswith("#") and isinstance(v, list) for i in v if isinstance(i, str)]
            hay = x["_hay"] = fold(" ".join(p for p in parts if p))
        return w in hay
    return f


OPS = (">=", "<=", "!=", ">", "<", "=")


def _op(v):
    for o in OPS:
        if v.startswith(o):
            return o, v[len(o):].strip()
    return None, v.strip()


def _period(v, today=None):
    """A date search value → [start, end) dates."""
    today = today or date.today()
    s = v.strip().lower().replace(" ", "")
    if s == "today":
        return today, today + timedelta(1)
    if s == "yesterday":
        return today - timedelta(1), today
    if s == "thisweek":                                # the week starts on Sunday
        start = today - timedelta((today.weekday() + 1) % 7)
        return start, start + timedelta(7)
    if s == "thismonth":
        start = today.replace(day=1)
        return start, (start + timedelta(32)).replace(day=1)
    if s == "lastmonth":
        end = today.replace(day=1)
        return (end - timedelta(1)).replace(day=1), end
    if s == "thisyear":
        return date(today.year, 1, 1), date(today.year + 1, 1, 1)
    if s == "lastyear":
        return date(today.year - 1, 1, 1), date(today.year, 1, 1)
    m = re.fullmatch(r"(\d+)(days?|weeks?|months?|years?)ago", s)
    if m:
        n, unit = int(m.group(1)), m.group(2)[0]
        days = n * {"d": 1, "w": 7, "m": 30, "y": 365}[unit]
        d = today - timedelta(days)
        return d, d + timedelta(1)
    m = re.fullmatch(r"(\d{4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?", s)
    if m:
        y, mo, d = int(m.group(1)), m.group(2), m.group(3)
        if d:
            start = date(y, int(mo), int(d))
            return start, start + timedelta(1)
        if mo:
            start = date(y, int(mo), 1)
            return start, (start + timedelta(32)).replace(day=1)
        return date(y, 1, 1), date(y + 1, 1, 1)
    raise SearchError(f"“{v}” isn't a date")


def _size(v):
    m = re.fullmatch(r"([\d.]+)\s*(kb|k|mb|m|gb|g|b)?", v.strip().lower())
    if not m:
        raise SearchError(f"“{v}” isn't a size")
    mult = {"b": 1, "k": 1024, "kb": 1024, "m": 1024 ** 2, "mb": 1024 ** 2, "g": 1024 ** 3, "gb": 1024 ** 3, None: 1024 ** 2}[m.group(2)]
    return float(m.group(1)) * mult


def _cmp(o, a, b):
    return {"=": a == b, "!=": a != b, ">": a > b, "<": a < b, ">=": a >= b, "<=": a <= b}[o or "="]


def term(key, typ, raw):
    v = raw.strip()
    low = v.lower()
    if not v:
        return lambda x: True
    if low in ("true", "false") or (typ == "bool" and low in ("yes", "no")):
        want = low in ("true", "yes")
        if typ == "bool":
            return lambda x: bool(x.get(key)) == want
        return lambda x: (x.get(key) not in (None, "", [])) == want
    if typ == "bool":
        want = low not in ("false", "no", "0", "n")
        return lambda x: bool(x.get(key)) == want
    if typ in ("number", "rating", "percent", "size"):
        o, n = _op(v)
        try:
            num = _size(n) if typ == "size" else float(n.rstrip("%"))
        except ValueError:
            raise SearchError(f"“{raw}” isn't a number")

        def f(x):
            val = x.get(key)
            if typ == "rating" and val is None:
                val = 0
            if val is None:
                return o == "!="
            if typ == "rating" and (o or "=") == "=":
                return round(val * 2) == round(num * 2) or (num == int(num) and int(val) == int(num))
            return _cmp(o, float(val), num)
        return f
    if typ == "date":
        o, n = _op(v)
        start, end = _period(n)

        def f(x):
            val = x.get(key)
            if not val:
                return o == "!="
            d = date.fromisoformat(val[:10])
            return {None: start <= d < end, "=": start <= d < end, "!=": not (start <= d < end), ">": d >= end,
                    ">=": d >= start, "<": d < start, "<=": d < end}[o]
        return f
    # text and lists
    if v.startswith("="):
        w = fold(v[1:])
        test = lambda s: fold(s) == w                     # noqa: E731
    elif v.startswith("~"):
        try:
            rx = re.compile(v[1:], re.I)
        except re.error:
            raise SearchError(f"“{v[1:]}” isn't a pattern")
        test = lambda s: bool(rx.search(str(s)))         # noqa: E731
    else:
        w = fold(v)
        test = lambda s: w in fold(s)                    # noqa: E731

    def f(x):
        val = x.get(key)
        if key == "series" and val:
            val = [val, f"{val} [{x.get('series_index') or 0:g}]"]
        if isinstance(val, list):
            return any(test(i) for i in val if i is not None)
        return val is not None and val != "" and test(val)
    return f


def search(books, q, cols):
    f = parse(q, cols)
    return [b for b in books if f(b)]


# ---------- sorting ----------
def sort(books, key, desc=False, cols=None, then=()):
    """By one column, then by each of `then` [(key, desc)] where the ones before are the same (Calibre's
    sort on several columns); a book without a value goes after the rest, for each column."""
    out = sorted(books, key=lambda x: fold(x.get("title_sort")))
    for k, d in reversed([(key, desc)] + [t for t in then if t[0] != key]):
        f = _sort_key(k, cols)
        have = [b for b in out if f(b) is not None]
        none = [b for b in out if f(b) is None]
        have.sort(key=f, reverse=bool(d))         # Python's sort keeps the order of equals, reversed or not
        out = have + none
    return out


def parse_then(s, cols):
    """The page's "then" (key:1,key:0) → [(key, desc)], known columns only, three at most."""
    known = {c["key"] for c in cols}
    out = []
    for part in str(s or "").split(","):
        k, _, d = part.strip().rpartition(":")
        if k in known and k not in [x[0] for x in out]:
            out.append((k, d == "1"))
    return out[:3]


def _sort_key(key, cols):
    typ = next((c["type"] for c in (cols or []) if c["key"] == key), "text")

    def k(x):
        if key == "title":
            return fold(x.get("title_sort"))
        if key == "authors":
            return fold(x.get("author_sort")) or None
        if key == "series":
            return (fold(x.get("series_sort")), x.get("series_index") or 0) if x.get("series") else None
        v = x.get(key)
        if isinstance(v, list):
            return fold(", ".join(map(str, v))) or None
        if typ in ("number", "rating", "percent", "size"):
            return float(v) if v is not None else None
        if typ == "bool":
            return int(bool(v))
        return fold(v) if v not in (None, "") else None
    return k


# ---------- facets: the values to filter by, with counts (Calibre's Tag browser) ----------
FACETS = [("status", "Status"), ("tags", "Tags"), ("authors", "Authors"), ("series", "Series"), ("formats", "Formats"),
          ("languages", "Languages"), ("publisher", "Publishers"), ("rating", "Rating"), ("shelves", "Shelves")]


def facets(books, cols):
    out = []
    keys = FACETS + [(c["key"], c["label"]) for c in cols if c.get("custom") and c["type"] in ("text", "list", "rating") and c.get("dtype") != "composite"]
    for key, label in keys:
        counts = {}
        for b in books:
            v = b.get(key)
            for i in (v if isinstance(v, list) else [v]):
                if i is None or i == "":
                    continue
                counts[i] = counts.get(i, 0) + 1
        if not counts:
            continue
        if key == "rating":
            vals = sorted(counts.items(), key=lambda kv: -kv[0])
        elif key == "status":
            order = list(STATUS.values())
            vals = sorted(counts.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else 99)
        else:
            vals = sorted(counts.items(), key=lambda kv: (-kv[1], fold(kv[0])) if key in ("tags", "authors", "publisher") else fold(kv[0]))
        out.append({"key": key, "label": label, "values": [[v, n] for v, n in vals]})
    return out


# ---------- the view as a whole ----------
def view(conn, q="", sort_key="added", desc=True, private=False, with_facets=False, then="", highlight=False):
    s = config.load_settings()
    books, cols = rows(conn, s, private)
    total = len(books)
    err = None
    try:
        found = search(books, q, cols)
    except SearchError as e:
        found, err = [], str(e)
    if sort_key not in {c["key"] for c in cols}:
        sort_key = "added"
    then = parse_then(then, cols)
    matches = None
    if highlight and q.strip() and not err:          # Calibre's "highlight instead of restricting": every book, the matches marked
        matches = [b["calibre_id"] for b in found]
        found = books
    found = sort(found, sort_key, desc, cols, then)
    for b in found:
        b.pop("_hay", None)
    out = {"total": total, "count": len(found), "books": found, "columns": cols, "error": err, "sort": sort_key, "desc": bool(desc),
           "then": [[k, d] for k, d in then],
           **({"matches": matches} if matches is not None else {}),
           "default_columns": DEFAULT_COLS, "views": s.get("catalog_views") or [], "marks": len(marked(s))}
    if with_facets:
        out["facets"] = facets(books, cols)
    return out


def cell(b, key, typ):
    v = b.get(key)
    if v is None:
        return ""
    if key == "series":
        return f"{v} [{b.get('series_index') or 0:g}]"
    if isinstance(v, list):
        return (" & " if key == "authors" else ", ").join(map(str, v))
    if typ == "bool":
        return "Yes" if v else "No"
    if typ == "size":
        return f"{v / 1024 / 1024:.1f}"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def to_csv(result, cols):
    known = {c["key"]: c for c in result["columns"]}
    keys = [k for k in cols if k in known] or [k for k in DEFAULT_COLS if k in known]
    buf = io.StringIO()
    buf.write("﻿")                                  # so Excel reads it as UTF-8
    w = csv.writer(buf)
    w.writerow([known[k]["label"] + (" (MB)" if known[k]["type"] == "size" else "") for k in keys])
    for b in result["books"]:
        w.writerow([cell(b, k, known[k]["type"]) for k in keys])
    return buf.getvalue()


def clean_views(views):
    """Saved views from the page: [{name, q, sort, desc, cols, widths}]."""
    out = []
    for v in views if isinstance(views, list) else []:
        if not isinstance(v, dict) or not isinstance(v.get("name"), str) or not v["name"].strip():
            continue
        cols = [c for c in v.get("cols") or [] if isinstance(c, str) and len(c) < 60][:40]
        widths = {k: int(w) for k, w in (v.get("widths") or {}).items() if isinstance(k, str) and isinstance(w, (int, float)) and 40 <= w <= 900}
        then = [[str(t[0])[:60], bool(t[1])] for t in v.get("then") or [] if isinstance(t, list) and len(t) == 2 and isinstance(t[0], str)][:3]
        out.append({"name": v["name"].strip()[:60], "q": str(v.get("q") or "")[:500], "sort": str(v.get("sort") or "added")[:60],
                    "desc": bool(v.get("desc")), "then": then, "cols": cols, "widths": widths})
    seen, uniq = set(), []
    for v in out:
        if v["name"].lower() not in seen:
            seen.add(v["name"].lower())
            uniq.append(v)
    return uniq[:40]


# ---------- one book, everything there is to edit (the Edit sheet, bookedit.js) ----------
EDITABLE = ["title", "title_sort", "authors", "author_sort", "series", "series_index", "tags", "rating", "publisher", "published", "languages", "identifiers", "comments"]


def details(conn, cid, settings=None):
    """One Calibre book for editing: its fields (custom columns too), its description as text, its
    identifiers, its files and the choices each field has (existing tags, series, publishers…)."""
    settings = settings or config.load_settings()
    books, _cols = rows(conn, settings, private=True)
    custom = calibre_rows(settings)[1]
    b = next((x for x in books if x["calibre_id"] == cid), None)
    if not b:
        return None
    db = config.CALIBRE_DBS[0]
    c = read_only(db)
    try:
        com = c.execute("SELECT text FROM comments WHERE book = ?", (cid,)).fetchone()
        idents = {t: v for t, v in c.execute("SELECT type, val FROM identifiers WHERE book = ? ORDER BY type", (cid,))}
        path = c.execute("SELECT path FROM books WHERE id = ?", (cid,)).fetchone()[0]
        files = [{"format": f.upper(), "size": s, "name": n} for f, s, n in c.execute("SELECT format, uncompressed_size, name FROM data WHERE book = ? ORDER BY format", (cid,))]
        choices = {
            "tags": [r[0] for r in c.execute("SELECT name FROM tags ORDER BY name COLLATE NOCASE")],
            "series": [r[0] for r in c.execute("SELECT name FROM series ORDER BY sort COLLATE NOCASE")],
            "publisher": [r[0] for r in c.execute("SELECT name FROM publishers ORDER BY name COLLATE NOCASE")],
            "authors": [(r[0] or "").replace("|", ",") for r in c.execute("SELECT name FROM authors ORDER BY sort COLLATE NOCASE")],
            "languages": [r[0] for r in c.execute("SELECT lang_code FROM languages ORDER BY lang_code")],
        }
        for col in custom:
            if col["normalized"] and col["dtype"] in ("text", "series"):
                try:
                    choices[col["key"]] = [r[0] for r in c.execute(f"SELECT value FROM custom_column_{col['id']} ORDER BY value COLLATE NOCASE")]
                except Exception:  # noqa: BLE001
                    pass
    finally:
        c.close()
    html_text = com[0] if com and com[0] else ""
    text = re.sub(r"\n{3,}", "\n\n", html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>", "\n", html_text)))).strip()
    for f in files:
        f["exists"] = (db.parent / path / f"{f['name']}.{f['format'].lower()}").exists()
    return b | {"comments": text, "comments_html": html_text, "comments_clean": clean_html(html_text), "identifiers": idents, "files": files, "choices": choices,
                "custom": [{"key": col["key"], "label": col["label"], "dtype": col["dtype"], "multi": col["multi"], "enum": col.get("enum")} for col in custom]}


_KEEP = {"p", "br", "b", "strong", "i", "em", "ul", "ol", "li", "blockquote"}
_HEAD = {"h1", "h2", "h3", "h4", "h5", "h6"}


def clean_html(src):
    """A Calibre description as safe HTML for a book's page: paragraphs, line breaks, bold, italics,
    lists and quotes are kept, without their attributes; headings become bold paragraphs; anything
    else keeps only its words."""
    from html.parser import HTMLParser
    out, skip = [], [0]

    class P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag in ("script", "style"):
                skip[0] += 1
            elif tag in _KEEP:
                out.append("<br>" if tag == "br" else f"<{tag}>")
            elif tag in _HEAD:
                out.append("<p><b>")
            elif tag == "div":
                out.append("<p>")

        def handle_startendtag(self, tag, attrs):
            if tag == "br":
                out.append("<br>")

        def handle_endtag(self, tag):
            if tag in ("script", "style"):
                skip[0] = max(0, skip[0] - 1)
            elif tag in _KEEP and tag != "br":
                out.append(f"</{tag}>")
            elif tag in _HEAD:
                out.append("</b></p>")
            elif tag == "div":
                out.append("</p>")

        def handle_data(self, data):
            if not skip[0]:
                out.append(html.escape(data))

    p = P(convert_charrefs=True)
    p.feed(src or "")
    p.close()
    # a div round paragraphs: one paragraph each, never one inside another, no closing left over
    bal, inside = [], False
    for part in re.split(r"(</?p>)", "".join(out)):
        if part == "<p>":
            bal.append("</p><p>" if inside else "<p>")
            inside = True
        elif part == "</p>":
            if inside:
                bal.append("</p>")
            inside = False
        else:
            bal.append(part)
    if inside:
        bal.append("</p>")
    h = re.sub(r"<p>\s*</p>", "", "".join(bal)).strip()
    if h and not h.startswith("<"):
        h = "<p>" + h + "</p>"
    return h


LINKS = [("hardcover", "Hardcover", "https://hardcover.app/books/{}"), ("goodreads", "Goodreads", "https://www.goodreads.com/book/show/{}"),
         ("amazon", "Amazon", "https://www.amazon.com/dp/{}"), ("google", "Google Books", "https://books.google.com/books?id={}"),
         ("openlibrary", "Open Library", "https://openlibrary.org/books/{}"), ("evrit", "Evrit", "https://www.e-vrit.co.il/product/{}"),
         ("storygraph", "StoryGraph", "https://app.thestorygraph.com/books/{}")]


def card_details(conn, cid, settings=None):
    """What a book's page shows of its Calibre record (web/app.js bookDetails): the description as
    safe HTML, the series with its place and how many of it Calibre has, tags, rating, publisher,
    date, languages, pages, formats and links out by its identifiers."""
    d = details(conn, cid, settings)
    if not d:
        return None
    n = 0
    if d.get("series"):
        c = read_only(config.CALIBRE_DBS[0])
        try:
            n = c.execute("SELECT count(*) FROM books_series_link l JOIN series s ON s.id = l.series WHERE s.name = ?",
                          (d["series"],)).fetchone()[0]
        finally:
            c.close()
    ids = d.get("identifiers") or {}
    links = []
    for k, label, url in LINKS:
        v = ids.get(k)
        if v and not (k == "hardcover" and str(v).isdigit()):       # Hardcover's page is by its slug, not its number
            links.append({"label": label, "url": url.format(v)})
    return {"description": clean_html(d.get("comments_html") or ""), "series": d.get("series"), "series_index": d.get("series_index"),
            "series_count": n, "tags": d.get("tags") or [], "rating": d.get("rating"), "publisher": d.get("publisher"),
            "published": d.get("published"), "languages": d.get("languages") or [], "pages": d.get("#pages"),
            "formats": d.get("formats") or [], "links": links, "isbn": d.get("isbn")}


def comments_html(text):
    """Plain text from the Edit sheet → Calibre's HTML description: a paragraph each."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]
    return "".join("<p>" + html.escape(p).replace("\n", "<br>") + "</p>" for p in paras)


EBOOK_EXTS = {"epub", "kepub", "mobi", "azw", "azw3", "kfx", "pdf", "fb2", "cbz", "cbr", "djvu", "docx", "rtf", "txt", "lit", "pdb", "htmlz", "lrf"}


def check_library():
    """Calibre's records against its folders, read only (All books → ⋯ → Check library): files a book
    lists that aren't there, books with no file, covers missing, folders missing, book files in a
    book's folder that it doesn't list, and folders that no book points to."""
    db = config.CALIBRE_DBS[0]
    lib = db.parent
    c = read_only(db)
    try:
        books = c.execute("SELECT id, title, path, has_cover FROM books ORDER BY title COLLATE NOCASE").fetchall()
        data = c.execute("SELECT book, format, name FROM data").fetchall()
    finally:
        c.close()
    files = {}
    for b, f, n in data:
        files.setdefault(b, []).append((f.upper(), n))
    out = {k: [] for k in ("missing_files", "no_files", "missing_cover", "missing_folder", "extra_files", "unknown_folders")}
    known = set()
    for bid, title, path, cover in books:
        known.add(path)
        folder = lib / path
        if not folder.is_dir():
            out["missing_folder"].append({"id": bid, "title": title})
            continue
        listed = set()
        if not files.get(bid):
            out["no_files"].append({"id": bid, "title": title})
        for fmt, name in files.get(bid, []):
            fn = f"{name}.{fmt.lower()}"
            listed.add(fn)
            if not (folder / fn).exists():
                out["missing_files"].append({"id": bid, "title": title, "format": fmt})
        if cover and not (folder / "cover.jpg").exists():
            out["missing_cover"].append({"id": bid, "title": title})
        for f in sorted(folder.iterdir()):
            if f.is_file() and f.suffix.lower().lstrip(".") in EBOOK_EXTS and f.name not in listed:
                out["extra_files"].append({"id": bid, "title": title, "file": f.name})
    # the details Calibre's Quality Check plugin looks at
    c = read_only(db)
    try:
        def ids(sql):
            return {r[0] for r in c.execute(sql)}
        has_desc = ids("SELECT book FROM comments WHERE trim(coalesce(text, '')) <> ''")
        has_isbn = ids("SELECT book FROM identifiers WHERE type IN ('isbn', 'isbn13', 'isbn10') AND trim(val) <> ''")
        has_lang = ids("SELECT book FROM books_languages_link")
        unknown = ids("SELECT l.book FROM books_authors_link l JOIN authors a ON a.id = l.author WHERE a.name = 'Unknown'")
        pc = c.execute("SELECT id FROM custom_columns WHERE label = 'pages' AND datatype = 'int'").fetchone()
        has_pages = ids(f"SELECT book FROM custom_column_{pc[0]} WHERE value > 0") if pc else None
    finally:
        c.close()
    for k in ("no_description", "no_isbn", "no_language", "no_pages", "caps_title", "unknown_author"):
        out[k] = []
    for bid, title, path, cover in books:
        x = {"id": bid, "title": title}
        if bid not in has_desc:
            out["no_description"].append(x)
        if bid not in has_isbn:
            out["no_isbn"].append(x)
        if bid not in has_lang:
            out["no_language"].append(x)
        if has_pages is not None and bid not in has_pages and files.get(bid):
            out["no_pages"].append(x)
        if re.search(r"[A-Z]{2}", title or "") and not re.search(r"[a-z]", title or ""):
            out["caps_title"].append(x)
        if bid in unknown:
            out["unknown_author"].append(x)
    for a in sorted(lib.iterdir()):
        if a.is_dir() and not a.name.startswith("."):
            for t in sorted(a.iterdir()):
                if t.is_dir() and f"{a.name}/{t.name}" not in known:
                    out["unknown_folders"].append({"path": f"{a.name}/{t.name}"})
    out["books"] = len(books)
    return out


def formats_of(cid):
    """A Calibre book's formats, upper case."""
    c = read_only(config.CALIBRE_DBS[0])
    try:
        return [r[0].upper() for r in c.execute("SELECT format FROM data WHERE book = ? ORDER BY format", (cid,))]
    finally:
        c.close()


def book_file(cid, fmt):
    """The host path of a book's file in one format, or None."""
    db = config.CALIBRE_DBS[0]
    c = read_only(db)
    try:
        r = c.execute("SELECT b.path, d.name FROM books b JOIN data d ON d.book = b.id WHERE b.id = ? AND upper(d.format) = ?", (cid, fmt.upper())).fetchone()
    finally:
        c.close()
    if not r:
        return None
    p = db.parent / r[0] / f"{r[1]}.{fmt.lower()}"
    return p if p.exists() else None


# ---------- Tags, authors and series: every name a field has, across the library ----------
ITEM_FIELDS = [("tags", "Tags", "tags", "books_tags_link", "tag"), ("authors", "Authors", "authors", "books_authors_link", "author"),
               ("series", "Series", "series", "books_series_link", "series"), ("publisher", "Publishers", "publishers", "books_publishers_link", "publisher")]


def item_fields():
    """The fields whose names can be renamed and combined: Calibre's, and my own columns that keep
    their values as a list of names (not choices: those are Calibre's column settings)."""
    _books, custom = calibre_rows()
    out = [{"key": k, "label": l} for k, l, *_ in ITEM_FIELDS]
    out += [{"key": c["key"], "label": c["label"]} for c in custom if c["normalized"] and c["dtype"] in ("text", "series")]
    return out


def items(field):
    """Every name in a field, with how many books have it (private ones too)."""
    _books, custom = calibre_rows()
    spec = next((x for x in ITEM_FIELDS if x[0] == field), None)
    if spec:
        _k, _l, table, link, col = spec
        q = f"SELECT t.name, COUNT(l.book) FROM {table} t LEFT JOIN {link} l ON l.{col} = t.id GROUP BY t.id"
    else:
        c = next((x for x in custom if x["key"] == field and x["normalized"] and x["dtype"] in ("text", "series")), None)
        if not c:
            raise ValueError(f"Daf doesn't manage {field}")
        q = f"SELECT t.value, COUNT(l.book) FROM custom_column_{c['id']} t LEFT JOIN books_custom_column_{c['id']}_link l ON l.value = t.id GROUP BY t.id"
    db = read_only(config.CALIBRE_DBS[0])
    try:
        rows = [(r[0], r[1]) for r in db.execute(q) if r[0] is not None]
    finally:
        db.close()
    names = [{"name": (n.replace("|", ",") if field == "authors" else n), "raw": n, "count": k} for n, k in rows if k]   # unused ones hidden, as Calibre does
    if field == "authors":                          # Calibre's Manage authors: each one's sort and link too
        db = read_only(config.CALIBRE_DBS[0])
        try:
            meta = {r[0]: (r[1] or "", r[2] or "") for r in db.execute("SELECT name, sort, link FROM authors")}
        finally:
            db.close()
        for x in names:
            x["sort"], x["link"] = meta.get(x["raw"], ("", ""))
    names.sort(key=lambda x: (-x["count"], fold(x["name"])))
    return {"field": field, "items": names, "alike": alike([x["name"] for x in names], field)}


def _alike_key(name, field):
    words = re.findall(r"[a-z0-9]+", fold(name))
    if field == "authors":
        return " ".join(sorted(words))                      # "J.R.R. Tolkien", "J R R Tolkien", "Tolkien, J. R. R."
    words = [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words]
    return "".join(words)                                   # "Self Help", "Self-Help", "Essays", "Essay"


def alike(names, field):
    """Names that are probably the same one written differently, in groups of two or more."""
    groups = {}
    for n in names:
        k = _alike_key(n, field)
        if k:
            groups.setdefault(k, []).append(n)
    return [g for g in groups.values() if len(g) > 1]


def brief(cids):
    """What each book has now, for filling in what's missing: {id: {title, authors, comments, identifiers, …}}."""
    books, custom = calibre_rows()
    db = read_only(config.CALIBRE_DBS[0])
    try:
        com = {b: t for b, t in db.execute(f"SELECT book, text FROM comments WHERE book IN ({','.join('?' * len(cids))})", list(cids))}
        idents = {}
        for b, t, v in db.execute(f"SELECT book, type, val FROM identifiers WHERE book IN ({','.join('?' * len(cids))})", list(cids)):
            idents.setdefault(b, {})[t] = v
    finally:
        db.close()
    out = {}
    for cid in cids:
        b = books.get(cid)
        if b:
            out[cid] = dict(b) | {"comments": (com.get(cid) or "").strip(), "identifiers_map": idents.get(cid, {})}
    return out, {c["key"] for c in custom}
