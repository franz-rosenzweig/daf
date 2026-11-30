"""Sefaria's library in Daf: its table of contents, each book's chapters, and any text in the reader.

The Torah shelf (torah.py) reads the week's parasha from Sefaria; this is the rest of the library.
A chapter (a daf of Talmud, a chapter of Rashi, a node of a complex text like the Haggadah) opens
as one doc of verse blocks, Hebrew beside English, the way the parasha does. So highlights, the
Notebook and reading time work on it as on any doc, and highlights go to Reference/torah in the
vault with each verse's reference.

What's fetched is kept in `sefaria_cache`: the contents for two weeks, a book's layout and a
verse's links for a month (an old copy serves when Sefaria doesn't answer), and an opened text for
good, as its doc. No key is needed; requests go out as Daf, with no address of the reader's.
"""
import html
import json
import re
import time
import urllib.error
import urllib.parse

from . import torah

API = torah.API
DAY = 86400
TTL = {"toc": 14 * DAY, "book": 30 * DAY, "links": 30 * DAY, "text": 30 * DAY, "name": 7 * DAY}
INLINE = ("b", "i", "strong", "em", "small", "big", "u", "sup", "sub")
# The order a verse's connections are listed in, as Sefaria's own panel has them; the rest follow.
# Within a category the best-known come first, then the rest oldest first.
FIRST = ["Rashi", "Onkelos", "Targum Jonathan", "Ramban", "Ibn Ezra", "Rashbam", "Sforno", "Tosafot", "Bartenura",
         "Rambam", "Steinsaltz", "Or HaChaim", "Kli Yakar", "Radak", "Malbim"]
ORDER = ["Commentary", "Targum", "Mishnah", "Talmud", "Midrash", "Halakhah", "Tanakh", "Tosefta", "Kabbalah",
         "Chasidut", "Jewish Thought", "Musar", "Liturgy", "Responsa", "Second Temple", "Quoting Commentary", "Reference"]


class NotFound(LookupError):
    pass


def _q(s):
    return urllib.parse.quote(s, safe="")


def _get(path):
    try:
        d = torah._get(API + path)
    except urllib.error.HTTPError as e:
        if e.code in (400, 404):               # a ref Sefaria can't read, or a part of a book with parts under it
            raise NotFound("Not on Sefaria: " + urllib.parse.unquote(path.rsplit("/", 1)[-1].split("?")[0])) from None
        raise
    if isinstance(d, dict) and d.get("error"):
        e = str(d["error"])                      # "Could not find title in reference: Nothing 7"
        raise NotFound(("Not on Sefaria: " + e.split(": ", 1)[-1]) if "reference" in e else e)
    return d


def _cached(conn, key, ttl, fetch):
    """A kept answer while it's fresh; past that, a new one, or the old one when Sefaria fails."""
    row = conn.execute("SELECT v, at FROM sefaria_cache WHERE k = ?", (key,)).fetchone()
    if row and (ttl is None or time.time() - row["at"] < ttl):
        return json.loads(row["v"])
    try:
        v = fetch()
    except NotFound:
        raise
    except Exception:  # noqa: BLE001 - Sefaria down: an old copy is better than none
        if row:
            return json.loads(row["v"])
        raise
    conn.execute("INSERT OR REPLACE INTO sefaria_cache (k, v, at) VALUES (?, ?, ?)",
                 (key, json.dumps(v, ensure_ascii=False), int(time.time())))
    return v


# ---- the text itself ----------------------------------------------------------

def _balance(s):
    """Close what's left open and drop what was never opened, so a <b> can't run into the next verse."""
    out, stack = [], []
    for part in re.split(r"(</?[a-z]+>)", s):
        m = re.fullmatch(r"<(/?)([a-z]+)>", part)
        if not m:
            out.append(part)
        elif not m.group(1):
            stack.append(m.group(2))
            out.append(part)
        elif m.group(2) in stack:
            while stack:
                t = stack.pop()
                out.append(f"</{t}>")
                if t == m.group(2):
                    break
    out += [f"</{t}>" for t in reversed(stack)]
    return "".join(out)


def inline(s, he=False):
    """Sefaria's html as Daf shows it: bold, italics and small kept (Talmud's literal translation is
    the bold, a commentary's opening words too), footnotes and every other tag gone, escaped."""
    s = s or ""
    s = re.sub(r'<sup class="footnote-marker">.*?</sup>', "", s, flags=re.S)
    s = re.sub(r'<i class="footnote">.*?</i>', "", s, flags=re.S)
    s = re.sub(r"<br\s*/?>", " ", s)
    if he:
        s = re.sub(r"\{[פס]\}", "", s)
    s = re.sub(r"<(/?)(" + "|".join(INLINE) + r")(?:\s[^>]*)?>", "\x00\\1\\2\x01", s, flags=re.I)
    s = re.sub(r"<[^>]*>", "", s)
    s = html.escape(html.unescape(s), quote=False)
    if he:
        s = torah.CANTILLATION.sub("", s).replace("־", "-")
    s = re.sub(r"\x00(/?)([A-Za-z]+)\x01", lambda m: f"<{m.group(1)}{m.group(2).lower()}>", s)
    s = re.sub(r"\s+", " ", s).strip()
    return _balance(s)


def plain(h):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", h or ""))).strip()


def unit_of(r):
    """The doc a ref opens in: a chapter (or daf, or a depth-1 node) of its book, and where in it."""
    sec = [str(x) for x in (r.get("sections") or [])]
    book = r.get("book") or r.get("indexTitle") or r.get("ref")
    if (r.get("textDepth") or 1) < 2:
        return book
    if sec:
        return f"{book} {sec[0]}"
    return to_unit(r.get("firstAvailableSectionRef")) or f"{book} 1"      # a whole book: its first chapter


def doc_id(ref):
    return "sef:" + ref.replace(" ", "_")


def to_unit(ref):
    """'Rashi on Genesis 2:2' (Sefaria's next, a verse of a depth-3 text) -> 'Rashi on Genesis 2'."""
    if not ref:
        return None
    m = re.match(r"^(.*\s)([0-9]+[ab]?)((?::[0-9]+[ab]?)+)$", ref)
    return m.group(1) + m.group(2) if m else ref


def build(r, unit):
    """Verse blocks for one unit: the Hebrew and English versions side by side, segment by segment,
    with each one's Sefaria reference. A verse with only one language shows it in every view."""
    vers = {}
    for v in r.get("versions") or []:
        vers.setdefault(v.get("language"), v)
    he, en = (vers.get("he") or {}).get("text"), (vers.get("en") or {}).get("text")
    sec = [str(x) for x in (r.get("sections") or [])]
    depth = r.get("textDepth") or 1
    blocks, words = [], 0

    def segment(h, e, path):
        nonlocal words
        hh, eh = inline(h if isinstance(h, str) else "", he=True), inline(e if isinstance(e, str) else "")
        hp, ep = plain(hh), plain(eh)
        if not hp and not ep:
            return
        addr = ":".join(str(p + 1) for p in path)
        ref = f"{unit}:{addr}" if depth >= 2 and sec else f"{unit} {addr}"
        # the number beside it: the verse (or segment); in a commentary every comment's, verse:comment
        n = addr
        b = {"t": "verse", "n": n, "ref": ref, "he": hp, "x": ep or hp, "h": eh}
        if hh != html.escape(hp, quote=False):
            b["hh"] = hh
        blocks.append(b)
        words += len((ep or hp).split())

    def walk(h, e, path):
        if isinstance(h, list) or isinstance(e, list):
            hl, el = (h if isinstance(h, list) else []), (e if isinstance(e, list) else [])
            for i in range(max(len(hl), len(el))):
                walk(hl[i] if i < len(hl) else "", el[i] if i < len(el) else "", path + [i])
        elif path:
            segment(h, e, path)
        else:
            segment(h, e, [0])

    walk(he if he is not None else [], en if en is not None else [], [])
    credit = [{"lang": lang, "title": v.get("versionTitle"), "license": v.get("license")}
              for lang, v in vers.items() if lang in ("he", "en") and v.get("text")]
    return blocks, words, credit


def open_ref(conn, ref):
    """Make a ref readable in Daf: {id, at}, at the block it points to (a verse) or None. The text
    is fetched once; after that it opens from Daf."""
    ref = re.sub(r"\s+", " ", str(ref or "")).strip()[:300]
    if not ref:
        raise NotFound("Which text?")
    kept = _kept(conn, ref)                       # a chapter Daf has: no need to ask Sefaria
    if kept:
        return kept
    r = _get(f"/v3/texts/{_q(ref)}?version=hebrew&version=english")
    asked, unit = r.get("ref") or ref, unit_of(r)
    did = doc_id(unit)
    if not conn.execute("SELECT 1 FROM doc_content WHERE id = ?", (did,)).fetchone():
        if unit != asked:
            r = _get(f"/v3/texts/{_q(unit)}?version=hebrew&version=english")
        _store(conn, r, unit)
    at = None
    if asked != unit:
        want = asked.split("-")[0]
        row = conn.execute("SELECT blocks FROM doc_content WHERE id = ?", (did,)).fetchone()
        for i, b in enumerate(json.loads(row[0]) if row else []):
            if b.get("ref") == want or b.get("ref", "").startswith(want + ":"):
                at = i
                break
    return {"id": did, "at": at}


def _kept(conn, ref):
    """The kept doc a ref falls in ("Genesis 1:3" in Genesis 1, "Rashi on Genesis 1:1:2" in Rashi on
    Genesis 1) and the block it points to, or None."""
    want, cand = ref.split("-")[0], ref
    while True:
        row = conn.execute("SELECT blocks FROM doc_content WHERE id = ?", (doc_id(cand),)).fetchone()
        if row:
            if cand == ref:
                return {"id": doc_id(cand), "at": None}
            for i, b in enumerate(json.loads(row[0])):
                if b.get("ref") == want or b.get("ref", "").startswith(want + ":"):
                    return {"id": doc_id(cand), "at": i}
            return None
        m = re.match(r"^(.*\s[0-9]+[ab]?(?::[0-9]+[ab]?)*):[0-9]+[ab]?(?:-.*)?$", cand)
        if not m:
            return None
        cand = m.group(1)


def _store(conn, r, unit):
    blocks, words, credit = build(r, unit)
    if not blocks:
        raise NotFound(f"{unit}: no text on Sefaria")
    did = doc_id(unit)
    he_ref = r.get("heRef") if unit == r.get("ref") else (r.get("heSectionRef") or r.get("heRef"))
    cats = r.get("categories") or []
    url = "https://www.sefaria.org/" + urllib.parse.quote(unit.replace(" ", "_"), safe=",:'")
    now = int(time.time())
    conn.execute("INSERT INTO docs (id, kind, where_, status, title, author, source, category, url, published, added, words, summary) "
                 "VALUES (?, 'torah', 'torah', 'inbox', ?, ?, 'Sefaria', ?, ?, NULL, ?, ?, ?) "
                 "ON CONFLICT(id) DO UPDATE SET title = excluded.title, author = excluded.author, category = excluded.category, "
                 "words = excluded.words, summary = excluded.summary",
                 (did, unit, he_ref, r.get("primary_category") or (cats[0] if cats else None), url, now, words, he_ref))
    conn.execute("INSERT OR REPLACE INTO doc_content (id, blocks, fetched) VALUES (?, ?, ?)",
                 (did, json.dumps(blocks, ensure_ascii=False), now))
    meta = {"ref": unit, "he": he_ref, "book": r.get("indexTitle"), "he_book": r.get("heIndexTitle"),
            "next": to_unit(r.get("next")), "prev": to_unit(r.get("prev")), "credit": credit, "cats": cats}
    conn.execute("INSERT OR REPLACE INTO sefaria_cache (k, v, at) VALUES (?, ?, ?)",
                 ("doc:" + did, json.dumps(meta, ensure_ascii=False), now))


def meta(conn, did):
    """For the reader: what a Sefaria doc is (its ref, book, the chapters before and after, and the
    versions it's from). The week's parasha (torah.py) gets its book, so its verses' links work."""
    if not did.startswith("sef:"):
        return None
    row = conn.execute("SELECT v FROM sefaria_cache WHERE k = ?", ("doc:" + did,)).fetchone()
    if row:
        return json.loads(row[0])
    book, _start = torah._verse_starts(did[4:].replace("_", " "))
    return {"ref": did[4:].replace("_", " "), "book": book, "parasha": True, "next": None, "prev": None, "credit": []}


# ---- the table of contents ----------------------------------------------------

def _trim(node):
    if "category" in node:
        return {"c": node["category"], "he": node.get("heCategory"),
                "n": [t for t in (_trim(x) for x in node.get("contents") or []) if t]}
    if node.get("title"):
        return {"b": node["title"], "he": node.get("heTitle")}
    return None


def _count(node):
    return sum(_count(x) for x in node["n"]) if "c" in node else 1


def toc(conn):
    return _cached(conn, "toc", TTL["toc"], lambda: [t for t in (_trim(x) for x in _get("/index")) if t])


def shelf(conn, path=()):
    """One level of the contents: the categories (with how many books are under each) and the books."""
    nodes, trail = toc(conn), []
    for name in [p for p in path if p]:
        hit = next((x for x in nodes if x.get("c") == name), None)
        if not hit:
            raise NotFound("Not in the Library: " + " › ".join(p for p in path if p))
        trail.append({"c": hit["c"], "he": hit.get("he")})
        nodes = hit["n"]
    nodes = [x for x in nodes if "b" in x or _count(x)]                      # a shelf with no books isn't shown
    while trail and len(nodes) == 1 and "c" in nodes[0]:                      # nor one holding just one shelf: its shelf is
        trail.append({"c": nodes[0]["c"], "he": nodes[0].get("he")})
        nodes = [x for x in nodes[0]["n"] if "b" in x or _count(x)]
    items = [{"c": x["c"], "he": x.get("he"), "count": _count(x)} if "c" in x else {"b": x["b"], "he": x.get("he")} for x in nodes]
    out = {"path": trail, "items": items}
    if not trail:
        out["recent"] = recent(conn)
    return out


def recent(conn, n=8):
    """The Sefaria texts read last (not the week's parasha, which has its own shelf)."""
    rows = conn.execute(
        "SELECT * FROM (SELECT d.id, d.title, d.author, d.category, d.progress, d.opened, MAX(COALESCE(s.start, 0)) AS last "
        "FROM docs d LEFT JOIN sessions s ON s.item = d.id WHERE d.id LIKE 'sef:%' AND d.kind = 'torah' "
        "AND COALESCE(d.author, '') NOT IN ('Torah', 'Haftarah') AND d.status != 'deleted' AND d.opened IS NOT NULL "
        "GROUP BY d.id) ORDER BY MAX(last, COALESCE(opened, 0)) DESC LIMIT ?", (n,)).fetchall()
    return [{"id": r["id"], "title": r["title"], "he": r["author"], "category": r["category"], "progress": r["progress"]} for r in rows]


# ---- a book's chapters --------------------------------------------------------

def _titles(node):
    en = he = None
    for t in node.get("titles") or []:
        if t.get("primary") and t.get("lang") == "en":
            en = t.get("text")
        elif t.get("primary") and t.get("lang") == "he":
            he = t.get("text")
    return en or node.get("title") or node.get("key"), he or node.get("heTitle")


def _has(x):
    return any(_has(y) for y in x) if isinstance(x, list) else bool(x)


def section_label(i, address):
    """A section's name in a ref: chapter 3 is '3'; Talmud counts sides of a page, 2a, 2b, 3a."""
    return f"{i // 2 + 1}{'ab'[i % 2]}" if address == "Talmud" else str(i + 1)


def _leaf(node, ref, counts):
    depth = node.get("depth") or 1
    ch = counts.get(ref)
    if depth < 2:
        return {"ref": ref, "open": True}
    if not isinstance(ch, list):
        n = (node.get("lengths") or [0])[0] or 0
        ch = [1] * n
    addr = (node.get("addressTypes") or ["Integer"])[0]
    return {"ref": ref, "secs": [section_label(i, addr) for i, c in enumerate(ch) if _has(c)], "name": (node.get("sectionNames") or ["Chapter"])[0]}


def _node(node, ref, counts, top=False):
    en, he = _titles(node)
    own = ref if top or node.get("default") or node.get("key") == "default" else f"{ref}, {en}"
    out = {"t": None if top or node.get("default") else en, "he": None if top or node.get("default") else he}
    if node.get("nodes"):
        out["ref"] = own
        out["kids"] = [_node(x, own, counts) for x in node["nodes"]]
    else:
        out.update(_leaf(node, own, counts))
    return out


def _book(title):
    idx = _get(f"/v2/raw/index/{_q(title)}")
    if not isinstance(idx, dict) or not idx.get("schema"):
        raise NotFound(title)
    shape = _get(f"/shape/{_q(title)}")
    counts = {}
    for s in shape if isinstance(shape, list) else [shape]:
        for leaf in (s.get("chapters") if s.get("isComplex") else [s]) or []:
            if isinstance(leaf, dict) and leaf.get("title"):
                counts[leaf["title"]] = leaf.get("chapters")
    name = idx.get("title") or title
    _en, he = _titles(idx["schema"])
    return {"title": name, "he": he, "cats": idx.get("categories") or [], "node": _node(idx["schema"], name, counts, top=True)}


def book(conn, title):
    title = re.sub(r"\s+", " ", str(title or "")).strip()[:200]
    if not title:
        raise NotFound("Which book?")
    b = _cached(conn, "book:" + title, TTL["book"], lambda: _book(title))
    pre = doc_id(b["title"])
    opened = {r[0][4:].replace("_", " "): r[1] for r in conn.execute(
        "SELECT id, progress FROM docs WHERE substr(id, 1, ?) = ? AND kind = 'torah' AND opened IS NOT NULL", (len(pre), pre))}
    b["read"] = opened                     # the chapters opened before, with how far
    return b


# ---- finding a text -----------------------------------------------------------

def find(conn, q):
    """What Sefaria makes of what's typed: a ref to open ('Psalms 23', 'ברכות ב.'), a book, and the
    titles and categories it could be."""
    q = re.sub(r"\s+", " ", str(q or "")).strip()[:120]
    if not q:
        return {"hits": []}
    d = _cached(conn, "name:" + q.lower(), TTL["name"], lambda: _get(f"/name/{_q(q)}?limit=14"))
    out = {"hits": []}
    if d.get("is_ref") and (d.get("is_section") or d.get("is_segment") or d.get("is_range")):
        out["ref"] = d.get("ref")
    elif d.get("is_ref") and d.get("is_book"):
        out["book"] = d.get("index") or d.get("book")
    elif d.get("is_ref") and d.get("is_node"):
        out["go"] = d.get("ref")                # a part of a book, like one prayer of a Siddur
    seen, ql = set(), q.lower()
    objs = list(enumerate(d.get("completion_objects") or []))
    # what's typed exactly first ("Talmud" the shelf, not Talmud Eser HaSefirot), then what starts with it
    objs.sort(key=lambda io: (0 if str(io[1].get("title") or "").lower() == ql else 1 if str(io[1].get("title") or "").lower().startswith(ql) else 2, io[0]))
    for _i, o in objs:
        t, key = o.get("title"), o.get("key")
        if o.get("type") == "ref" and isinstance(key, str) and key not in seen:
            seen.add(key)
            out["hits"].append({"t": t, "ref": key})
        elif o.get("type") == "TocCategory" and isinstance(key, list):
            out["hits"].append({"t": t, "path": key})
    return out


def go(conn, ref):
    """A title from the search: a book opens its page, a part of one (a Siddur's prayer) opens to read."""
    ref = re.sub(r"\s+", " ", str(ref or "")).strip()[:300]
    d = _cached(conn, "name:" + ref.lower(), TTL["name"], lambda: _get(f"/name/{_q(ref)}?limit=14"))
    if d.get("is_book") or not d.get("is_ref"):
        return {"book": d.get("index") or d.get("book") or ref}
    try:
        return open_ref(conn, d.get("ref") or ref)
    except NotFound:
        return {"book": d.get("index") or d.get("book") or ref}


# ---- a verse's links ----------------------------------------------------------

def links(conn, ref):
    """What Sefaria connects to one verse: commentaries, Talmud, Midrash and the rest, by category,
    each category's books oldest first, with the refs that open them."""
    ref = re.sub(r"\s+", " ", str(ref or "")).strip()[:300]

    def fetch():
        raw = _get(f"/links/{_q(ref)}?with_text=0")
        cats = {}
        for x in raw if isinstance(raw, list) else []:
            if not isinstance(x, dict) or not x.get("ref"):
                continue
            ct = x.get("collectiveTitle") or {}
            name = ct.get("en") or x.get("index_title") or x["ref"]
            bk = cats.setdefault(x.get("category") or "Other", {}).setdefault(
                name, {"t": name, "he": ct.get("he") or x.get("heTitle"), "date": 9999, "refs": []})
            if [x["ref"], x.get("sourceHeRef")] not in bk["refs"]:
                bk["refs"].append([x["ref"], x.get("sourceHeRef")])
            d = x.get("compDate")
            if isinstance(d, list) and d and isinstance(d[0], (int, float)):
                bk["date"] = min(bk["date"], d[0])
        out = []
        for cat in sorted(cats, key=lambda c: (ORDER.index(c) if c in ORDER else len(ORDER), c)):
            books = sorted(cats[cat].values(), key=lambda b: (FIRST.index(b["t"]) if b["t"] in FIRST else len(FIRST), b["date"], b["t"]))
            for b in books:
                b["refs"].sort(key=lambda r: [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", r[0])])
                b.pop("date")
            out.append({"cat": cat, "n": sum(len(b["refs"]) for b in books), "books": books})
        return out
    return {"ref": ref, "cats": _cached(conn, "links:" + ref, TTL["links"], fetch)}


def snippet(conn, ref):
    """One linked passage, Hebrew and English, to read in the verse's connections."""
    ref = re.sub(r"\s+", " ", str(ref or "")).strip()[:300]

    def fetch():
        r = _get(f"/v3/texts/{_q(ref)}?version=hebrew&version=english")
        vers = {}
        for v in r.get("versions") or []:
            vers.setdefault(v.get("language"), v.get("text"))

        def flat(x):
            return [s for y in x for s in flat(y)] if isinstance(x, list) else [x] if isinstance(x, str) else []
        he = " ".join(t for t in (inline(s, he=True) for s in flat(vers.get("he"))) if t)
        en = " ".join(t for t in (inline(s) for s in flat(vers.get("en"))) if t)
        return {"ref": r.get("ref") or ref, "he_ref": r.get("heRef"), "he": he, "en": en}
    return _cached(conn, "text:" + ref, TTL["text"], fetch)
