"""Something hopeful: one piece at the back of each day's Edition, and a few lines of the morning ride (ride.py).

When the day's candidates have real good news (a problem being solved, a recovery, people helping each other), the
model names one beside its pick (edition.pick_ai's "hopeful"), and that piece is it. Otherwise it's a moment from
this day in history: Wikipedia's On This Day (its chosen anniversaries, events and births, from the Wikimedia API)
gives the day's entries, the model picks the one where someone did something good, brave, generous or new, and
writes it as a short piece from that article's opening section only, so nothing in it is made up. With no model,
the entry is picked by its words and the piece is the article's own summary.

The piece becomes a Feed document ("hope:<day>"), so it opens, goes to the Kindle and is read aloud like any other.
Settings "edition.hopeful": 1 (the default) or 0.
"""
import json
import logging
import re
import time
import urllib.parse
import urllib.request

from . import config

log = logging.getLogger("daf.hopeful")

UA = "Daf/1.0 (personal reading app)"
FEED = "https://api.wikimedia.org/feed/v1/wikipedia/en/onthisday/all/{m:02d}/{d:02d}"
INTRO = ("https://en.wikipedia.org/w/api.php?action=query&prop=extracts&exintro=1&explaintext=1&redirects=1"
         "&format=json&formatversion=2&titles={t}")
CACHE = config.STATE / "hopeful"
SECTION = "Something hopeful"
SOURCE = "Wikipedia · On this day"
KINDS = ("selected", "events", "births")
GOOD = set("""abolished abolish freed freedom liberated rescued rescue saved discovered discovery invented first founded
opened established vaccine cure cured peace treaty independence suffrage vote voting rights equal equality pardoned
won award prize nobel launched landed flight completed built school library hospital university restored recovered
protected reserve park signed charter ended ceasefire reconciled reunited returned elected""".split())
BAD = set("""killed kill killing massacre murdered murder assassinated assassination bomb bombing bombed attack attacked war
battle invaded invasion earthquake tsunami flood hurricane famine disaster crash crashed explosion exploded sank sinking
died death executed execution terrorist terrorism genocide shot shooting riot fire burned plague epidemic hijacked""".split())
PICK_PROMPT = """Below are today's entries from Wikipedia's On This Day. Choose the one that would make the most hopeful
short piece for a morning paper: someone doing something good, brave, generous or new, a discovery that helped, a right
won, a rescue, a wrong put right. Prefer a person and what they did. Never a war, a disaster, a crime or a death, and
nothing still bitterly fought over.

One per line: number | year | kind | what happened | from its article
{lines}

JSON only: {{"pick": <the number>}}"""
WRITE_PROMPT = """Write the "Something hopeful" piece at the back of one reader's morning paper, about this moment from
this day in history:

{year}: {text}

Use ONLY the facts in the article's opening below. Don't add a fact, a number, a date, a quote or a feeling that isn't
there. 120 to 180 words in two or three short paragraphs: what happened, who did it and what it changed, told plainly
and warmly, the way a good columnist would. No moral at the end, and none of "inspiring", "reminds us" or "a testament".
A title of at most eight words.

The article ({title}):
{intro}

JSON only: {{"title": "...", "text": "paragraphs separated by a blank line"}}"""
NEWS_RULE = ('- Also name "hopeful": one other candidate (not among your pieces) that is genuinely hopeful news: a problem '
             'being solved, a recovery, a discovery that helps, people helping each other. Not fluff, not an advertisement, '
             'not a hopeful-sounding headline over bad news. null if none is. Its "why" in at most eight words, like the others.')
NEWS_ANSWER = ('{{"pieces": [{{"id": "...", "section": "...", "why": "..."}}], '
               '"hopeful": {{"id": "...", "why": "..."}} or null}}')


def _get(url, timeout=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
        return json.load(r)


def entries(day):
    """The day's On This Day entries ({kind, year, text, title, page, extract, url, thumb}), kept a month."""
    p = CACHE / f"{day.month:02d}-{day.day:02d}.json"
    try:
        if p.exists() and time.time() - p.stat().st_mtime < 30 * 86400:
            return json.loads(p.read_text())
    except ValueError:
        pass
    d = _get(FEED.format(m=day.month, d=day.day))
    out, seen = [], set()
    for kind in KINDS:
        for e in d.get(kind) or []:
            pages = [x for x in e.get("pages") or [] if x.get("title")]
            if not pages or not e.get("text"):
                continue
            pg = pages[0]
            if kind != "births":           # an event's first page is often the place or the institution: the one named first wins
                low = e["text"].lower()
                pg = min(pages, key=lambda x: (low.find((x.get("normalizedtitle") or x["title"]).lower()) % 10_000))
            if pg["title"] in seen:
                continue
            seen.add(pg["title"])
            out.append({"kind": kind, "year": e.get("year"), "text": re.sub(r"\s+", " ", e["text"]).strip(), "title": pg["title"],
                        "page": (pg.get("titles") or {}).get("normalized") or pg.get("normalizedtitle") or pg["title"].replace("_", " "),
                        "extract": re.sub(r"\s+", " ", pg.get("extract") or "").strip(),
                        "url": ((pg.get("content_urls") or {}).get("desktop") or {}).get("page") or "",
                        "thumb": (pg.get("thumbnail") or {}).get("source") or ""})
    CACHE.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False))
    return out


def score(e):
    """How hopeful an entry sounds by its words alone (the pick without the model)."""
    ws = set(re.findall(r"[a-z]+", (e["text"] + " " + e["extract"][:300]).lower()))
    if ws & BAD:
        return -1.0
    return len(ws & GOOD) + (0.5 if e["kind"] == "selected" else 0) + (0.3 if e["kind"] == "births" and ws & GOOD else 0)


def pick(es, use_ai=True):
    """The entry to write about, or None."""
    es = [e for e in es if e.get("url")]
    if not es:
        return None
    if use_ai:
        from . import ai
        short = [e for e in es if score(e) >= 0][:90]
        clean = lambda s: re.sub(r"[|\n]+", " ", s or "").strip()      # noqa: E731
        lines = "\n".join(f'{i} | {e["year"]} | {e["kind"]} | {clean(e["text"])[:220]} | {clean(e["extract"])[:200]}' for i, e in enumerate(short))
        try:
            out = ai.run(PICK_PROMPT.format(lines=lines), timeout=180)
            m = re.search(r"\{.*\}", out, re.S)
            i = int(json.loads(m.group(0) if m else out).get("pick"))
            if 0 <= i < len(short):
                return short[i]
        except Exception as ex:  # noqa: BLE001 - the words still pick one
            log.info("hopeful: picked by its words (%s)", ex)
    best = max(es, key=score)
    return best if score(best) > 0 else None


def intro(title):
    """The opening section of a Wikipedia article, as plain text."""
    d = _get(INTRO.format(t=urllib.parse.quote(title)))
    pages = (d.get("query") or {}).get("pages") or []
    return re.sub(r"\n{3,}", "\n\n", (pages[0].get("extract") if pages else "") or "").strip()[:5000]


def write(e, use_ai=True):
    """{title, paragraphs, how} for an entry: by the model from the article's opening, else its summary."""
    if use_ai:
        from . import ai
        try:
            text = intro(e["title"]) or e["extract"]
            out = ai.run(WRITE_PROMPT.format(year=e["year"], text=e["text"], title=e["page"], intro=text), timeout=240)
            m = re.search(r"\{.*\}", out, re.S)
            got = json.loads(m.group(0) if m else out)
            paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", str(got.get("text") or "")) if p.strip()]
            title = re.sub(r"\s+", " ", str(got.get("title") or "")).strip().strip('"')
            if paras and sum(len(p.split()) for p in paras) >= 60 and title:
                return {"title": title[:90], "paragraphs": paras[:5], "how": "model"}
        except Exception as ex:  # noqa: BLE001 - the article's own summary still makes one
            log.info("hopeful: the summary instead (%s)", ex)
    return {"title": e["page"], "paragraphs": [e["extract"]] if e["extract"] else [e["text"]], "how": "summary"}


def note(day, use_ai=True):
    """The day's moment from history as an Edition piece, or None (nothing hopeful enough, or Wikipedia not answering)."""
    try:
        e = pick(entries(day), use_ai)
    except Exception as ex:  # noqa: BLE001 - no piece today, the rest of the paper is still made
        log.warning("hopeful: On This Day didn't answer (%s)", ex)
        return None
    if not e:
        return None
    w = write(e, use_ai)
    words = sum(len(p.split()) for p in w["paragraphs"])
    return {"id": f"hope:{day.isoformat()}", "kind": "article", "origin": "hope", "section": SECTION,
            "why": (f"Born this day in {e['year']}" if e["kind"] == "births" else f"This day in {e['year']}") if e.get("year") else "This day in history",
            "title": w["title"], "source": SOURCE, "url": e["url"], "thumb": e["thumb"], "minutes": max(1, round(words / 220)),
            "summary": w["paragraphs"][0][:320], "published": int(time.time()), "score": 0.0, "paragraphs": w["paragraphs"],
            "how": w["how"], "entry": {k: e[k] for k in ("kind", "year", "text", "page")}}


def materialize(conn, c):
    """The piece as a Feed document with its text, the way an article from a feed is kept."""
    now = int(time.time())
    conn.execute(
        "INSERT INTO docs (id, kind, where_, status, title, author, source, url, published, added, summary, thumb, words) "
        "VALUES (?, 'article', 'feed', 'unseen', ?, NULL, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET title = excluded.title, "
        "url = excluded.url, summary = excluded.summary, thumb = excluded.thumb, words = excluded.words",
        (c["id"], c["title"], c["source"], c["url"], c["published"], now, c["summary"], c["thumb"] or None,
         sum(len(p.split()) for p in c["paragraphs"])))
    conn.execute("INSERT OR REPLACE INTO doc_content (id, blocks, fetched) VALUES (?, ?, ?)",
                 (c["id"], json.dumps([{"t": "p", "x": p} for p in c["paragraphs"]], ensure_ascii=False), now))


def from_news(c, why):
    """A candidate the model called hopeful news, as the day's piece."""
    c["section"] = SECTION
    c["why"] = re.sub(r"\s+", " ", why or "").strip().rstrip(".")[:80] or "Good news"
    return c


def text_of(conn, it):
    """What the ride's host tells: the piece's own words (the history piece's whole text, a news piece's opening)."""
    r = conn.execute("SELECT blocks FROM doc_content WHERE id = ?", (it.get("id"),)).fetchone()
    try:
        paras = [b.get("x") or "" for b in json.loads(r[0])] if r else []
    except ValueError:
        paras = []
    words = " ".join(" ".join(paras).split()[:260]) if paras else ""
    return words or (it.get("summary") or "")
