"""Searching inside the other Calibre library's books (otherlibrary.py): the words of every book, indexed.

The index is Daf's own file, config.STATE/cache/booktext/<the library's name>.db, never anything in the
library's folder, and it can always be made again. `daf index-other` reads each book's EPUB, or its PDF
when that's all there is, and keeps the text in passages of a few paragraphs, each with the chapter it's
in (a PDF's from its bookmarks, and its page). Run again, it reads only the books that are new or whose
file changed, and forgets the ones that went. A PDF that's only pictures of pages (a scan) has no words
to keep, and says so.

Searching is SQLite's FTS5 over the passages: words (every one of them, in any order, in one passage),
"a phrase", a beginning* and -a word to leave out. Letters are matched without their accents or case.
The answer is the books whose passages answer best, a few passages each with the words marked; inside
one book, its passages in the order they come. A passage opens with the ones around it, to read on.

The index holds no text of its own (contentless, so it stays small); each passage's words are kept
beside it, compressed."""
import json
import logging
import os
import posixpath
import re
import signal
import sqlite3
import threading
import time
import unicodedata
import urllib.parse
import zipfile
import zlib
from contextlib import contextmanager
from pathlib import Path

from lxml import etree, html as lhtml

from . import config

log = logging.getLogger("daf.booktext")

PART = 2400                  # about how many characters a passage holds
LONG = 3600                  # a paragraph longer than this is cut at a sentence
BLOCKS = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "br", "blockquote", "tr", "td", "th", "dd", "dt", "pre",
          "section", "article", "aside", "header", "footer", "figcaption", "hr", "table", "ul", "ol", "dl", "body"}
# Pages that are only about the edition: nothing in them is worth finding. FRONT ones come before the text,
# so where one runs on to the end of its file the text itself may follow it there with no entry of its own.
FRONT = r"cover|title( page)?|half[- ]?title( page)?|copyright( page)?|(table of )?contents|also by\b.*|praise for\b.*|imprint"
BACK = (r"about the publisher|colophon|(general |subject )?index( of [\w ]+)?|(select(ed)? |a note on )?(bibliography|further reading)|"
        r"suggestions? for further reading|works cited")
SKIP = re.compile(rf"^({FRONT}|{BACK})$", re.I)
SKIP_BACK = re.compile(rf"^({BACK})$", re.I)
COPYRIGHT = re.compile(r"all rights reserved|\bisbn\b|library of congress cataloging", re.I)
WORD = re.compile(r"\w+")
TIMEOUT = {"EPUB": 180, "PDF": 900}          # seconds a book may take before it's given up on
FOUND = 600                                  # passages ranked for one search, at most
SLOW = 6.0                                   # seconds a ranked search may take before it settles for book order

SCHEMA = """
CREATE TABLE IF NOT EXISTS books (id INTEGER PRIMARY KEY, fmt TEXT, size INTEGER, mtime INTEGER, lo INTEGER, hi INTEGER,
  parts INTEGER NOT NULL DEFAULT 0, chars INTEGER NOT NULL DEFAULT 0, err TEXT, done REAL);
CREATE TABLE IF NOT EXISTS parts (id INTEGER PRIMARY KEY, book INTEGER NOT NULL, n INTEGER NOT NULL, page INTEGER,
  chapter TEXT, z BLOB NOT NULL, inner TEXT);
CREATE INDEX IF NOT EXISTS parts_book ON parts (book, n);
CREATE VIRTUAL TABLE IF NOT EXISTS words USING fts5 (text, content='', contentless_delete=1,
  tokenize='unicode61 remove_diacritics 2');
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""


class NoText(Exception):
    """A PDF with no words in it: pictures of the pages."""


def path():
    """The index's file, or None when there's no other library."""
    from . import otherlibrary
    nm = otherlibrary.name()
    if not nm:
        return None
    slug = re.sub(r"[^\w.-]+", "-", nm).strip("-.") or "library"
    return config.STATE / "cache" / "booktext" / f"{slug}.db"


def _connect(p, write=False):
    c = sqlite3.connect(p, timeout=30, check_same_thread=False)
    c.row_factory = sqlite3.Row
    if write:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(SCHEMA)
    else:
        c.execute("PRAGMA query_only=1")
    return c


def _read():
    p = path()
    if not p or not p.exists():
        return None
    try:
        c = _connect(p)
        c.execute("SELECT 1 FROM parts LIMIT 1")
        return c
    except sqlite3.Error:
        return None


def fold(s):
    """Lower case, without accents: how the index compares letters (unicode61's remove_diacritics 2)."""
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(ch for ch in s if not unicodedata.combining(ch)).casefold()


# ---- a book's text ------------------------------------------------------------------------------

def _lines(data):
    """A section's text, a line for each paragraph (and each line of a poem), with where every id is."""
    from .audiomap import _xml
    try:
        root = _xml(data)
        if root is None:
            raise ValueError
    except (etree.XMLSyntaxError, ValueError):
        root = lhtml.fromstring(data)
    body = next((e for e in root.iter() if isinstance(e.tag, str) and etree.QName(e).localname == "body"), root)
    out, ids, st = [], {}, {"n": 0, "last": "\n"}

    def put(s):
        if not s:
            return
        s = re.sub(r"\s+", " ", s)
        if st["last"] in " \n":
            s = s.lstrip(" ")
        if s:
            out.append(s)
            st["n"] += len(s)
            st["last"] = s[-1]

    def brk():
        if st["last"] == " ":
            out[-1] = out[-1][:-1]
            st["n"] -= 1
            while out and not out[-1]:
                out.pop()
            st["last"] = out[-1][-1] if out else "\n"
        if st["last"] != "\n":
            out.append("\n")
            st["n"] += 1
            st["last"] = "\n"

    end = object()                                        # where a block ends
    todo = [body]                                         # a list, not recursion: some books nest thousands deep
    while todo:
        el = todo.pop()
        if el is end:
            brk()
            continue
        if isinstance(el, str):
            put(el)                                       # what follows an element, up to the next
            continue
        if not isinstance(el.tag, str):
            continue                                      # a comment: its tail is the parent's to put
        tag = etree.QName(el).localname.lower()
        if el.get("id"):
            ids.setdefault(el.get("id"), st["n"])
        if tag in ("script", "style", "head", "title"):
            continue
        if tag in BLOCKS:
            brk()
        put(el.text)
        then = []
        for ch in el:
            then.append(ch)
            if ch.tail:
                then.append(ch.tail)
        if tag in BLOCKS:
            then.append(end)
        todo.extend(reversed(then))
    return "".join(out).strip("\n"), ids


def _unskipped(marks, text):
    """A section's marks and text without what its contents call only about the edition (SKIP). When those
    are all its entries and one starts it, the whole section goes; otherwise each such stretch goes up to the
    next entry, and the last one, which runs to the end of the file, only if it's an index or the like
    (SKIP_BACK), since a contents list is often followed by the text with no entry of its own. A stretch that
    another entry also starts stays. One file can hold a whole book, its title page and index too."""
    if not any(SKIP.match(label) for _at, label in marks):
        return marks, text
    if marks[0][0] == 0 and all(SKIP.match(label) for _at, label in marks):
        return [], ""
    starts = sorted({at for at, _label in marks} | {0})
    kept, pieces, size = [], [], 0
    for i, at in enumerate(starts):
        labels = [label for a, label in marks if a == at]
        last = i + 1 == len(starts)
        if labels and all((SKIP_BACK if last else SKIP).match(label) for label in labels):
            continue
        piece = text[at:starts[i + 1] if i + 1 < len(starts) else len(text)]
        if pieces and not pieces[-1].endswith("\n") and not piece.startswith("\n"):
            pieces.append("\n")
            size += 1
        kept.extend((size, label) for label in labels if not SKIP.match(label))
        pieces.append(piece)
        size += len(piece)
    return kept, "".join(pieces).rstrip("\n")


def epub(file):
    """[(chapter marks, text)] for the EPUB's sections in reading order: marks are [(offset, title)],
    from its contents. Sections that are only about the edition are left out."""
    from .audiomap import _toc, _xml
    z = zipfile.ZipFile(file)
    names = {i.filename for i in z.infolist()}
    cont = _xml(z.read("META-INF/container.xml"))
    opf_path = next(e.get("full-path") for e in cont.iter() if isinstance(e.tag, str) and etree.QName(e).localname == "rootfile")
    opf = _xml(z.read(opf_path))
    base = posixpath.dirname(opf_path)
    full = lambda href, rel=base: posixpath.normpath(posixpath.join(rel, urllib.parse.unquote(href))).lstrip("/")
    man = {it.get("id"): {"href": full(it.get("href") or ""), "type": it.get("media-type") or "", "props": it.get("properties") or ""}
           for it in opf.iter("{*}item")}
    spine = next(opf.iter("{*}spine"))
    toc = {}
    for label, href, _depth in _toc(z, man, spine, full):
        file_, _, frag = href.partition("#")
        label = re.sub(r"\s+", " ", label or "").strip()
        if label:
            toc.setdefault(file_, []).append((frag, label))
    out = []
    for ir in spine.iter("{*}itemref"):
        m = man.get(ir.get("idref"))
        if not m or (ir.get("linear") or "yes") == "no" or m["href"] not in names or "html" not in (m["type"] or "html"):
            continue
        text, ids = _lines(z.read(m["href"]))
        entries = toc.get(m["href"], [])
        marks = sorted(((0 if not frag else ids.get(frag, 0), label) for frag, label in entries), key=lambda m: m[0])
        marks, text = _unskipped(marks, text)
        if not text.strip() or (len(text) < 2500 and COPYRIGHT.search(text)):
            continue
        out.append((marks, text))
    return out


def pdf(file):
    """[(page number, [paragraphs], chapter)] for a PDF with words in it; NoText for a scan."""
    from pypdf import PdfReader
    from .pdfdoc import page_paragraphs
    r = PdfReader(str(file))
    raw, chars = [], 0
    for i, page in enumerate(r.pages):
        try:
            lines = (page.extract_text() or "").splitlines()
        except Exception:  # noqa: BLE001 - one bad page shouldn't lose the rest
            lines = []
        raw.append(lines)
        chars += sum(len(l.strip()) for l in lines)
        if i == 14 and chars < 300:
            raise NoText("no words in it (pictures of the pages)")
    if chars < 300:
        raise NoText("no words in it (pictures of the pages)")
    marks = []
    try:
        def walk(items, depth):
            for it in items:
                if isinstance(it, list):
                    if depth < 2:
                        walk(it, depth + 1)
                    continue
                try:
                    marks.append((r.get_destination_page_number(it) + 1, re.sub(r"\s+", " ", str(it.title or "")).strip()))
                except Exception:  # noqa: BLE001 - a bookmark that goes nowhere
                    pass
        walk(r.outline, 0)
    except Exception:  # noqa: BLE001 - no bookmarks, or broken ones: no chapters
        marks = []
    marks = sorted(m for m in marks if m[1])
    out = []
    for pg, paras in page_paragraphs(raw):
        ch = ""
        for at, title in marks:
            if at > pg:
                break
            ch = title
        out.append((pg, paras, ch))
    return out


def _cut(text):
    """A paragraph longer than LONG, in pieces that end at a sentence where one is near."""
    out = []
    while len(text) > LONG:
        cut = max(text.rfind(". ", 0, PART), text.rfind("? ", 0, PART), text.rfind("! ", 0, PART))
        cut = cut + 1 if cut > PART // 2 else (text.rfind(" ", 0, PART) if text.rfind(" ", 0, PART) > PART // 2 else PART)
        out.append(text[:cut].strip())
        text = text[cut:].strip()
    return out + ([text] if text else [])


def passages(lines):
    """(chapter, page, line) in reading order → [(chapter, page, text, inner)] of about PART characters,
    whole lines (paragraphs) where they can be. A passage's chapter and page are where it starts; inner
    says where either changes inside it, [(offset, chapter, page)] (a poem a chapter, a page turning)."""
    out, cur, at, size, inner, last = [], [], None, 0, [], None

    def flush():
        nonlocal cur, at, size, inner
        if cur:
            out.append((at[0], at[1], "\n".join(cur), inner))
        cur, at, size, inner = [], None, 0, []

    for chapter, page, line in lines:
        for piece in _cut(line.strip()):
            if not piece:
                continue
            if cur and (size + len(piece) > PART * 1.3 or (size >= PART * 0.6 and chapter != at[0])):
                flush()
            if not cur:
                at = last = (chapter, page)
            elif (chapter, page) != last:
                inner.append((size, chapter, page))
                last = (chapter, page)
            cur.append(piece)
            size += len(piece) + 1
            if size >= PART:
                flush()
    flush()
    return out


def read(fmt, file):
    """The book's passages: [(chapter, page, text, inner)]."""
    if fmt == "EPUB":
        lines, last = [], ""
        for marks, text in epub(file):
            pos = 0
            for line in text.split("\n"):
                for at, title in marks:
                    if at > pos:
                        break
                    last = title
                lines.append((last, None, line))
                pos += len(line) + 1
        return passages(lines)
    return passages([(ch, pg, p) for pg, paras, ch in pdf(file) for p in paras])


# ---- making the index ---------------------------------------------------------------------------

@contextmanager
def _limit(seconds):
    """At most this long for one book (only where a signal can stop it: the command line's own thread)."""
    if not seconds or threading.current_thread() is not threading.main_thread():
        yield
        return

    def up(*_a):
        raise TimeoutError(f"took longer than {seconds} seconds")
    old = signal.signal(signal.SIGALRM, up)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def _forget(c, book_id):
    row = c.execute("SELECT lo, hi FROM books WHERE id = ?", (book_id,)).fetchone()
    if row and row["lo"] is not None:
        c.execute("DELETE FROM words WHERE rowid BETWEEN ? AND ?", (row["lo"], row["hi"]))
    c.execute("DELETE FROM parts WHERE book = ?", (book_id,))
    c.execute("DELETE FROM books WHERE id = ?", (book_id,))


def _read_safely(fmt, file, timeout=True):
    """(passages, None) or ([], why not): a broken or wordless file is noted and passed over."""
    try:
        with _limit(TIMEOUT.get(fmt) if timeout else 0):
            parts = read(fmt, Path(file))
        return (parts, None) if parts else ([], "no words found in it")
    except NoText as e:
        return [], str(e)
    except (TimeoutError, MemoryError) as e:
        return [], str(e) or "too big to read"
    except Exception as e:  # noqa: BLE001
        return [], f"couldn't be read ({type(e).__name__}: {str(e)[:120]})"


def _store(c, book_id, fmt, file, parts, err):
    """A book's passages into the index, in place of what it had. → how many."""
    st = Path(file).stat()
    _forget(c, book_id)
    lo = hi = None
    chars = 0
    if parts:
        start = (c.execute("SELECT max(id) FROM parts").fetchone()[0] or 0) + 1
        rows = []
        for n, (chapter, page, text, inner) in enumerate(parts):
            rows.append((start + n, book_id, n, page, (chapter or "")[:300] or None, zlib.compress(text.encode(), 6),
                         json.dumps([[o, (ch or "")[:300], pg] for o, ch, pg in inner]) if inner else None))
            chars += len(text)
        c.executemany("INSERT INTO parts (id, book, n, page, chapter, z, inner) VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
        c.executemany("INSERT INTO words (rowid, text) VALUES (?, ?)", ((start + n, x[2]) for n, x in enumerate(parts)))
        lo, hi = start, start + len(parts) - 1
    c.execute("INSERT INTO books (id, fmt, size, mtime, lo, hi, parts, chars, err, done) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
              (book_id, fmt, st.st_size, int(st.st_mtime), lo, hi, len(parts), chars, err, time.time()))
    return len(parts)


def index_book(c, book_id, fmt, file, timeout=True):
    """One book into the index (its old passages out first). → how many passages it has."""
    parts, err = _read_safely(fmt, file, timeout)
    return _store(c, book_id, fmt, file, parts, err)


def _todo(c, files, only, again):
    have = {r["id"]: r for r in c.execute("SELECT id, fmt, size, mtime FROM books")}
    gone = [b for b in have if b not in files]
    todo = []
    for bid, (fmt, file) in files.items():
        if only and bid not in only:
            continue
        r = have.get(bid)
        try:
            st = file.stat()
        except OSError:
            continue
        if not again and r and r["fmt"] == fmt and r["size"] == st.st_size and r["mtime"] == int(st.st_mtime):
            continue
        todo.append((0 if fmt == "EPUB" else 1, bid, fmt, file))
    todo.sort()                                   # the EPUBs first: quick to read, and most of the library
    return todo, gone


def build(limit=None, only=None, again=False, say=print, workers=1):
    """Bring the index up to date with the library: new and changed books read, gone ones forgotten.
    → {read, failed, gone, kept}. `only`: these book ids; `again`: read them even if unchanged (all of
    them: from an empty index, much quicker to fill than one emptied book by book);
    `workers`: books read at once, each in its own process (this one writes them all)."""
    from . import otherlibrary
    p = path()
    if not p:
        raise ValueError("There's no other library on this server")
    p.parent.mkdir(parents=True, exist_ok=True)
    if again and not only and not limit:
        for x in (p, p.with_name(p.name + "-wal"), p.with_name(p.name + "-shm")):
            x.unlink(missing_ok=True)
    c = _connect(p, write=True)
    files = {b: (f, x) for b, (f, x) in otherlibrary.files().items() if _inside_library(x)}
    c.execute("INSERT OR REPLACE INTO meta (k, v) VALUES ('pid', ?), ('started', ?)", (str(os.getpid()), str(time.time())))
    c.commit()
    todo, gone = _todo(c, files, only, again)
    for b in gone:
        _forget(c, b)
    c.commit()
    if limit:
        todo = todo[:limit]
    done = failed = 0
    t0 = time.time()

    def stored(bid, fmt, file, parts, err):
        nonlocal done, failed
        try:
            n = _store(c, bid, fmt, file, parts, err)
        except sqlite3.Error:
            c.rollback()
            raise
        c.commit()
        done += 1
        failed += 0 if n else 1
        if say and (done % 50 == 0 or done == len(todo)):
            say(f"{done} of {len(todo)} read ({failed} without words), {time.time() - t0:.0f} s")

    if workers > 1 and len(todo) > 1:
        import multiprocessing
        from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
        # Forked: the readers need nothing but the code already here (the command line has no other threads).
        with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("fork")) as ex:
            queue, running = list(todo), {}
            while queue or running:
                while queue and len(running) < workers * 2:
                    _o, bid, fmt, file = queue.pop(0)
                    running[ex.submit(_read_safely, fmt, str(file))] = (bid, fmt, file)
                finished, _rest = wait(running, return_when=FIRST_COMPLETED)
                for f in finished:
                    bid, fmt, file = running.pop(f)
                    try:
                        parts, err = f.result()
                    except Exception as e:  # noqa: BLE001 - a worker that died on a book
                        parts, err = [], f"couldn't be read ({type(e).__name__})"
                    stored(bid, fmt, file, parts, err)
    else:
        for _o, bid, fmt, file in todo:
            stored(bid, fmt, file, *_read_safely(fmt, file))
    if done > 200:
        c.execute("INSERT INTO words (words) VALUES ('optimize')")     # many books in: the index in one piece again
    c.execute("INSERT OR REPLACE INTO meta (k, v) VALUES ('finished', ?)", (str(time.time()),))
    c.commit()
    c.close()
    return {"read": done, "failed": failed, "gone": len(gone), "kept": len(files) - len(todo)}


def _inside_library(file):
    try:
        return Path(file).resolve().is_relative_to(config.OTHER_LIBRARY.resolve())
    except (OSError, ValueError):
        return False


def book_state(book_id):
    """What the index has of one book: {passages, error}, or None when it hasn't read it (yet)."""
    c = _read()
    if not c:
        return None
    try:
        r = c.execute("SELECT parts, err FROM books WHERE id = ?", (book_id,)).fetchone()
    finally:
        c.close()
    return {"passages": r["parts"], "error": r["err"]} if r else None


def status():
    """{books: read into the index, words: with words found, total: books it could have, building}."""
    from . import otherlibrary
    total = len(otherlibrary.files()) if otherlibrary.name() else 0
    c = _read()
    if not c:
        return {"books": 0, "words": 0, "total": total, "building": False}
    try:
        n, w = c.execute("SELECT count(*), sum(parts > 0) FROM books").fetchone()
        meta = {r["k"]: r["v"] for r in c.execute("SELECT k, v FROM meta")}
    finally:
        c.close()
    building = False
    if float(meta.get("started") or 0) > float(meta.get("finished") or 0):
        try:
            os.kill(int(meta.get("pid") or 0), 0)
            building = True
        except (OSError, ValueError):
            building = False
    return {"books": n or 0, "words": w or 0, "total": total, "building": building}


# ---- searching ----------------------------------------------------------------------------------

def query(q):
    """What was typed → (an FTS5 query, [terms to mark]) or (None, []). A term is ("word", w),
    ("start", w) or ("phrase", [w, …]); the words folded as the index has them."""
    pos, neg, terms = [], [], []
    for m in re.finditer(r'(-?)"([^"]*)"?|(\S+)', (q or "")[:300]):
        minus = bool(m.group(1)) or bool(m.group(3) and m.group(3).startswith("-") and len(m.group(3)) > 1)
        raw = m.group(2) if m.group(3) is None else m.group(3).lstrip("-")
        star = m.group(3) is not None and raw.endswith("*")
        ws = WORD.findall(fold(raw))
        if not ws:
            continue
        if star and len(ws) == 1:
            fts, term = f'"{ws[0]}"*', ("start", ws[0])
        elif len(ws) == 1:
            fts, term = f'"{ws[0]}"', ("word", ws[0])
        else:
            fts, term = '"' + " ".join(ws) + '"', ("phrase", ws)
        (neg if minus else pos).append(fts)
        if not minus:
            terms.append(term)
    if not pos:
        return None, []
    return " ".join(pos) + "".join(f" NOT {n}" for n in neg), terms


def marks(text, terms):
    """Where the terms are in the text: [[start, end]]."""
    toks = [(m.start(), m.end(), fold(m.group(0))) for m in WORD.finditer(text)]
    out = []
    for kind, w in terms:
        if kind == "word":
            out += [[s, e] for s, e, t in toks if t == w]
        elif kind == "start":
            out += [[s, e] for s, e, t in toks if t.startswith(w)]
        else:
            k = len(w)
            out += [[toks[i][0], toks[i + k - 1][1]] for i in range(len(toks) - k + 1) if [t[2] for t in toks[i:i + k]] == w]
    out.sort()
    merged = []
    for s, e in out:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return merged


def snippet(text, terms, size=300):
    """The part of a passage where the terms are thickest: {text, marks} (lines run together)."""
    ms = marks(text, terms)
    if not ms:
        cut = text[:size]
        return {"text": cut.replace("\n", " ") + ("…" if len(text) > size else ""), "marks": []}
    best, most = 0, 0
    for i, (s, _e) in enumerate(ms):
        k = sum(1 for s2, e2 in ms[i:] if e2 - s <= size * 0.8)
        if k > most:
            best, most = i, k
    s0 = ms[best][0]
    start = max(0, s0 - size // 4)
    if start:
        sp = text.find(" ", start)
        start = sp + 1 if 0 <= sp < s0 else start
    end = min(len(text), start + size)
    if end < len(text):
        sp = text.rfind(" ", start, end)
        end = sp if sp > max(s0, start) else end
    pre, post = ("…" if start else ""), ("…" if end < len(text) else "")
    return {"text": pre + text[start:end].replace("\n", " ") + post,
            "marks": [[s - start + len(pre), e - start + len(pre)] for s, e in ms if s >= start and e <= end]}


def find_words(text, terms):
    """Words around the first match, from one line, for the reader to find the place by (book.js q:)."""
    ms = marks(text, terms)
    at = ms[0][0] if ms else 0
    ls = text.rfind("\n", 0, at) + 1
    le = text.find("\n", at)
    line = text[ls:le if le >= 0 else len(text)]
    words = list(re.finditer(r"\S+", line))
    if not words:
        return ""
    k = next((i for i, w in enumerate(words) if w.end() + ls > at), 0)
    lo = max(0, k - 5)
    return " ".join(w.group(0) for w in words[lo:lo + 12])


def _text(z):
    return zlib.decompress(z).decode()


def _brief(ids):
    from . import otherlibrary
    return otherlibrary.brief(ids)


def search(q, book=None, offset=0, n=20, per=3):
    """{q, count, more, books: [{…the book, found, hits: [{id, chapter, page, text, marks, find}]}]}.
    With `book`, that book alone and every passage that answers, in reading order."""
    fq, terms = query(q)
    out = {"q": q, "count": 0, "more": False, "books": [], "ready": True}
    if not fq:
        return out
    c = _read()
    if not c:
        out["ready"] = False
        return out
    try:
        if book is not None:
            r = c.execute("SELECT lo, hi FROM books WHERE id = ? AND lo IS NOT NULL", (book,)).fetchone()
            if not r:
                return out
            ids = [x[0] for x in c.execute("SELECT rowid FROM words WHERE words MATCH ? AND rowid BETWEEN ? AND ? ORDER BY rowid LIMIT 1000",
                                           (fq, r["lo"], r["hi"]))]
            out["count"] = len(ids)
            out["more"] = len(ids) >= 1000
            picked = ids[offset:offset + 200]
            rows = {x["id"]: x for x in c.execute(f"SELECT id, book, n, page, chapter, z, inner FROM parts WHERE id IN ({','.join('?' * len(picked))})", picked)} if picked else {}
            info = _brief([book]).get(book)
            if not info:
                return out
            out["books"] = [dict(info, found=len(ids), hits=[_hit(rows[i], terms) for i in picked if i in rows])]
            out["more"] = out["more"] or offset + 200 < len(ids)
            return out
        t0 = time.monotonic()
        c.set_progress_handler(lambda: 1 if time.monotonic() - t0 > SLOW else 0, 20000)
        try:
            ids = [x[0] for x in c.execute("SELECT rowid FROM words WHERE words MATCH ? ORDER BY rank LIMIT ?", (fq, FOUND))]
        except sqlite3.OperationalError as e:
            if "interrupt" not in str(e).lower():
                raise ValueError("That search couldn't be read; try other words") from e
            c.set_progress_handler(None, 0)
            ids = [x[0] for x in c.execute("SELECT rowid FROM words WHERE words MATCH ? LIMIT ?", (fq, FOUND))]
        c.set_progress_handler(None, 0)
        out["more"] = len(ids) >= FOUND
        if not ids:
            return out
        owner = {}
        for i in range(0, len(ids), 900):
            chunk = ids[i:i + 900]
            owner.update({x[0]: x[1] for x in c.execute(f"SELECT id, book FROM parts WHERE id IN ({','.join('?' * len(chunk))})", chunk)})
        order, by = [], {}
        for i in ids:
            b = owner.get(i)
            if b is None:
                continue
            if b not in by:
                by[b] = []
                order.append(b)
            by[b].append(i)
        out["count"] = len(ids)
        page = order[offset:offset + n]
        out["more_books"] = offset + n < len(order)
        info = _brief(page)
        want = [i for b in page for i in sorted(by[b][:per])]
        rows = {x["id"]: x for x in c.execute(f"SELECT id, book, n, page, chapter, z, inner FROM parts WHERE id IN ({','.join('?' * len(want))})", want)} if want else {}
        for b in page:
            if b in info:
                out["books"].append(dict(info[b], found=len(by[b]), hits=[_hit(rows[i], terms) for i in sorted(by[b][:per]) if i in rows]))
        return out
    finally:
        c.close()


def _at(row, offset):
    """The chapter and page at a place in a passage: its own, or the last change (inner) before the place."""
    ch, pg = row["chapter"] or "", row["page"]
    for o, c2, p2 in json.loads(row["inner"] or "[]"):
        if o > offset:
            break
        ch, pg = c2 or "", p2
    return ch, pg


def _hit(row, terms):
    text = _text(row["z"])
    s = snippet(text, terms)
    ms = marks(text, terms)
    ch, pg = _at(row, ms[0][0] if ms else 0)
    return {"id": row["id"], "n": row["n"], "chapter": ch, "page": pg, "text": s["text"], "marks": s["marks"], "find": find_words(text, terms)}


def passage(part, q="", before=1, after=1):
    """A passage with the ones around it in its book: {book, id, parts: [{id, n, chapter, page, text, marks}],
    prev, next, find, at}: prev and next are the passages just outside, to read on; at is the chapter and
    page where the words are (a PDF opens there), find a few of the words around them (an EPUB finds them)."""
    _fq, terms = query(q)
    c = _read()
    if not c:
        raise KeyError(part)
    try:
        r = c.execute("SELECT book, n FROM parts WHERE id = ?", (part,)).fetchone()
        if not r:
            raise KeyError(part)
        rows = list(c.execute("SELECT id, n, page, chapter, z, inner FROM parts WHERE book = ? AND n BETWEEN ? AND ? ORDER BY n",
                              (r["book"], r["n"] - before, r["n"] + after)))
        last = c.execute("SELECT max(n) FROM parts WHERE book = ?", (r["book"],)).fetchone()[0]
        lo, hi = rows[0]["n"], rows[-1]["n"]
        near = {x["n"]: x["id"] for x in c.execute("SELECT id, n FROM parts WHERE book = ? AND n IN (?, ?)", (r["book"], lo - 1, hi + 1))}
    finally:
        c.close()
    parts, find, at = [], "", None
    for x in rows:
        text = _text(x["z"])
        ms = marks(text, terms) if terms else []
        if x["id"] == part:
            find = find_words(text, terms)
            ch, pg = _at(x, ms[0][0] if ms else 0)
            at = {"chapter": ch, "page": pg}
        parts.append({"id": x["id"], "n": x["n"], "chapter": x["chapter"] or "", "page": x["page"], "text": text, "marks": ms})
    info = _brief([r["book"]]).get(r["book"]) or {"id": r["book"], "title": "", "author": ""}
    return {"book": info, "id": part, "parts": parts, "prev": near.get(lo - 1), "next": near.get(hi + 1),
            "of": (last or 0) + 1, "find": find, "at": at}
