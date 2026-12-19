"""Manga sources: Mihon/Tachiyomi extensions, read and downloaded in Daf.

The extensions are small Android programs, so Daf can't run them itself. Suwayomi's server can (it
plays Android for them), so it runs beside Daf as an engine with no screens of its own: the
`suwayomi` container, on 127.0.0.1:4567 with a password (DAF_SUWAYOMI_PASSWORD_FILE). Daf does every
screen (web/msources.js) and talks to it over its GraphQL API:

- Repos are the extension lists you add by their address, as in Mihon. Daf comes with none.
- Extensions are installed, updated and removed from those lists; each gives one source a language.
- Browsing and searching ask the source through the engine; a series is the engine's manga, its
  chapters the engine's chapters (both numbered by the engine).
- A chapter is read in Daf's own manga reader (web/mreader.js) as the book `src-<chapter id>`: its
  pages come through here, shrunk and kept like Komga's (manga.page_image), and where you got to goes
  back to the engine (lastPageRead, isRead).
- Following a series is the engine's library: it looks for new chapters every 12 hours, and can
  download them by itself (Download new chapters).
- Downloads are CBZ files under /srv/media/manga-sources/mangas/<source>/<series>/, which Komga reads
  as its own "Sources" library, so the Kindle gets them over OPDS. Daf's Library shelf leaves that
  library out (the same series are under Sources), and a chapter finished there (on the Kindle) is
  marked read here on the next sync (from_komga).
- AniList: a series you follow is linked when its title is one of AniList's names for exactly one
  manga (or by hand); a chapter finished moves AniList's progress to that chapter's number, never back.
  A series you haven't followed (or linked by hand) never goes to AniList.
"""
import base64
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import config

URL = os.environ.get("DAF_SUWAYOMI_URL", "http://127.0.0.1:4567").rstrip("/")
PASSWORD_FILE = Path(os.environ.get("DAF_SUWAYOMI_PASSWORD_FILE", "/srv/docker/suwayomi/daf-password"))
USER = "daf"
PREFIX = "src-"                         # a chapter's book id, and a series' id, in the reader and the routes
THUMBS = config.STATE / "cache" / "manga" / "thumbs"


class SourceError(Exception):
    pass


def _auth():
    try:
        pw = PASSWORD_FILE.read_text().strip()
    except OSError as e:
        raise SourceError(f"The sources engine isn't set up for Daf ({PASSWORD_FILE}): {e.strerror}")
    return "Basic " + base64.b64encode(f"{USER}:{pw}".encode()).decode()


def gql(query, timeout=60, **variables):
    req = urllib.request.Request(URL + "/api/graphql", data=json.dumps({"query": query, "variables": variables}).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": _auth()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        raise SourceError(f"The sources engine said {e.code}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SourceError(f"The sources engine didn't answer: {getattr(e, 'reason', e)}") from e
    if d.get("errors"):
        raise SourceError(_tidy(d["errors"][0].get("message") or "The sources engine said no"))
    return d.get("data") or {}


def _tidy(msg):
    """The engine's error, without the Java around it: 'java.lang.Exception: HTTP error 403' -> 'HTTP error 403'."""
    msg = re.sub(r"^(?:[\w.]+(?:Exception|Error):\s*)+", "", str(msg).strip())
    return msg.splitlines()[0][:300] if msg else "The source said no"


def get(path, timeout=60):
    """(bytes, media type) of one of the engine's own addresses (pages, covers, icons)."""
    req = urllib.request.Request(URL + path, headers={"Authorization": _auth()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(), r.headers.get("Content-Type") or "application/octet-stream"
    except urllib.error.HTTPError as e:
        raise SourceError(f"The source sent no picture ({e.code})") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SourceError(f"The sources engine didn't answer: {getattr(e, 'reason', e)}") from e


def ready():
    try:
        return bool(gql("{ aboutServer { version } }", timeout=5).get("aboutServer"))
    except SourceError:
        return False


# ---- Daf's own choices: which languages, 18+ or not (kv msrc_prefs) ---------------------------

PREFS = {"langs": ["en", "all"], "nsfw": False}


def prefs(conn):
    r = conn.execute("SELECT v FROM kv WHERE k = 'msrc_prefs'").fetchone()
    try:
        d = json.loads(r[0]) if r else {}
    except ValueError:
        d = {}
    return {**PREFS, **{k: v for k, v in d.items() if k in PREFS}}


def set_prefs(conn, body):
    d = prefs(conn)
    if isinstance(body.get("langs"), list):
        d["langs"] = [str(x)[:12] for x in body["langs"] if x][:40]
    if "nsfw" in body:
        d["nsfw"] = bool(body["nsfw"])
    conn.execute("INSERT INTO kv (k, v) VALUES ('msrc_prefs', ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v", (json.dumps(d),))
    if "autodl" in body:
        on = bool(body["autodl"])
        # Downloading new chapters by itself means every followed series, read or not, so the engine's
        # "skip series with unread chapters" goes off with it.
        gql("mutation($s: PartialSettingsTypeInput!) { setSettings(input: {settings: $s}) { settings { autoDownloadNewChapters } } }",
            s={"autoDownloadNewChapters": on, "excludeEntryWithUnreadChapters": False})
    return {**d, "autodl": engine_settings().get("autoDownloadNewChapters", False)}


_settled = {"done": False}


def engine_settings():
    """The engine's settings Daf cares about. The first time, its library update is set to look at
    every followed series (by default it skips series not started or with chapters unread)."""
    s = gql("{ settings { autoDownloadNewChapters excludeUnreadChapters excludeNotStarted excludeCompleted } }").get("settings") or {}
    if not _settled["done"]:
        if s.get("excludeUnreadChapters") or s.get("excludeNotStarted"):
            gql("mutation($s: PartialSettingsTypeInput!) { setSettings(input: {settings: $s}) { settings { excludeNotStarted } } }",
                s={"excludeUnreadChapters": False, "excludeNotStarted": False})
        _settled["done"] = True
    return s


def _allowed(p, lang, warning):
    return (p["nsfw"] or warning != "NSFW") and (not p["langs"] or lang in p["langs"] or lang == "localsourcelang")


# ---- repos and extensions -----------------------------------------------------------------------

def repos():
    d = gql("{ extensionStores { nodes { name indexUrl badgeLabel isLegacy } } }")
    return [{"name": r["name"], "url": r["indexUrl"], "badge": r["badgeLabel"]} for r in d["extensionStores"]["nodes"]]


def add_repo(url):
    url = str(url or "").strip()
    if not re.match(r"^https?://\S+$", url):
        raise SourceError("That isn't a web address")
    r = gql("mutation($u: String!) { addExtensionStore(input: {indexUrl: $u}) { extensionStore { name indexUrl } } }", u=url)
    _ext["at"] = 0
    return r["addExtensionStore"]["extensionStore"]


def remove_repo(url):
    gql("mutation($u: String!) { removeExtensionStore(input: {indexUrl: $u}) { clientMutationId } }", u=str(url or ""))
    _ext["at"] = 0


EXT_FIELDS = "pkgName name lang versionName isInstalled hasUpdate isObsolete contentWarning iconUrl storeIndexUrl"
_ext = {"at": 0, "list": None}


def extensions(conn, refresh=False):
    """Every extension the repos offer (refreshed from them at most every 10 minutes unless asked),
    in the languages chosen; installed ones always."""
    if refresh or not _ext["list"] or time.time() - _ext["at"] > 600:
        _ext["list"] = gql("mutation { fetchExtensions(input: {}) { extensions { %s } } }" % EXT_FIELDS, timeout=120)["fetchExtensions"]["extensions"]
        _ext["at"] = time.time()
    p = prefs(conn)
    names = {r["url"]: r["name"] for r in repos()}
    out = []
    for e in _ext["list"]:
        if not e["isInstalled"] and not _allowed(p, e["lang"], e["contentWarning"]):
            continue
        out.append({"pkg": e["pkgName"], "name": re.sub(r"^Tachiyomi:\s*", "", e["name"]), "lang": e["lang"], "version": e["versionName"],
                    "installed": e["isInstalled"], "update": e["hasUpdate"], "obsolete": e["isObsolete"],
                    "nsfw": e["contentWarning"] == "NSFW", "repo": names.get(e.get("storeIndexUrl") or "", "")})
    out.sort(key=lambda e: (not e["installed"], not e["update"], e["name"].lower()))
    langs = sorted({e["lang"] for e in _ext["list"]})
    return {"extensions": out, "langs": langs, "prefs": p}


def extension(pkg, action):
    if action not in ("install", "update", "uninstall"):
        raise SourceError("Install, update or uninstall")
    if not re.fullmatch(r"[\w.]{3,200}", pkg or ""):
        raise KeyError(pkg)
    r = gql("mutation($id: String!, $p: UpdateExtensionPatchInput!) { updateExtension(input: {id: $id, patch: $p}) { extension { %s } } }" % EXT_FIELDS,
            id=pkg, p={action: True}, timeout=180)
    _ext["at"] = 0
    return r["updateExtension"]["extension"]


# ---- sources ------------------------------------------------------------------------------------

def sources(conn):
    """Installed sources in the chosen languages, by name."""
    p = prefs(conn)
    d = gql("{ sources { nodes { id name lang displayName supportsLatest isConfigurable contentWarning extension { pkgName } } } }")
    out = [{"id": s["id"], "name": s["name"], "lang": s["lang"], "label": s["displayName"], "latest": s["supportsLatest"],
            "nsfw": s["contentWarning"] == "NSFW", "pkg": (s.get("extension") or {}).get("pkgName")}
           for s in d["sources"]["nodes"] if s["id"] != "0" and _allowed(p, s["lang"], s["contentWarning"])]
    return sorted(out, key=lambda s: (s["name"].lower(), s["lang"]))


def _card(m):
    return {"id": m["id"], "title": m["title"], "following": m.get("inLibrary", False)}


def browse(source, kind="popular", page=1, q=""):
    if not re.fullmatch(r"\d{1,25}", str(source)):
        raise KeyError(source)
    kind = {"popular": "POPULAR", "latest": "LATEST", "search": "SEARCH"}.get(kind, "POPULAR")
    r = gql("mutation($s: LongString!, $t: FetchSourceMangaType!, $p: Int!, $q: String) { fetchSourceManga(input: "
            "{source: $s, type: $t, page: $p, query: $q}) { hasNextPage mangas { id title inLibrary } } }",
            s=str(source), t=kind, p=max(1, int(page)), q=(q or None) if kind == "SEARCH" else None, timeout=90)["fetchSourceManga"]
    return {"items": [_card(m) for m in r["mangas"]], "more": r["hasNextPage"]}


def search_all(conn, q, per=12):
    """One search through every installed source (in the chosen languages) at once: each source's
    first page, as they come; a source that fails or takes too long says so in its row."""
    q = str(q or "").strip()
    if not q:
        return []
    srcs = sources(conn)
    out = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(browse, s["id"], "search", 1, q): s for s in srcs}
        try:
            for f in as_completed(futs, timeout=45):
                s = futs[f]
                try:
                    out[s["id"]] = {"source": s, "items": f.result()["items"][:per]}
                except Exception as e:  # noqa: BLE001 - one source's trouble is that row's, not the search's
                    out[s["id"]] = {"source": s, "items": [], "error": _tidy(e)}
        except TimeoutError:
            pass
    for f, s in futs.items():
        out.setdefault(s["id"], {"source": s, "items": [], "error": "Took too long"})
    rows = [out[s["id"]] for s in srcs]
    return sorted(rows, key=lambda r: (not r["items"], bool(r.get("error"))))


# ---- a series and its chapters ------------------------------------------------------------------

MANGA_FIELDS = "id title author artist description genre status realUrl inLibrary initialized sourceId unreadCount downloadCount source { id displayName lang }"
CH_FIELDS = "id name chapterNumber sourceOrder isRead isDownloaded isBookmarked lastPageRead pageCount uploadDate scanlator mangaId realUrl"


def _mid(x):
    try:
        n = int(str(x).removeprefix(PREFIX))
    except ValueError:
        raise KeyError(x)
    if n < 0:
        raise KeyError(x)
    return n


def _chapter(c):
    return {"id": c["id"], "name": c["name"], "number": c["chapterNumber"], "read": c["isRead"], "downloaded": c["isDownloaded"],
            "page": (c["lastPageRead"] + 1) if c["lastPageRead"] > 0 else 0, "pages": max(0, c["pageCount"]),
            "date": int(int(c["uploadDate"] or 0) / 1000), "group": c.get("scanlator") or "",
            "bookmark": bool(c.get("isBookmarked")), "url": c.get("realUrl") or ""}


def _order(chs):
    return sorted(chs, key=lambda c: (c["sourceOrder"], c["id"]))


WEBTOON = re.compile(r"webtoon|long ?strip|manhwa|manhua|full ?colou?r|vertical", re.I)
COMIC = re.compile(r"\b(comic|western|american)\b", re.I)


def direction(m):
    g = " ".join((m.get("genre") or []) + [((m.get("source") or {}).get("displayName") or "")])
    return "WEBTOON" if WEBTOON.search(g) else "LEFT_TO_RIGHT" if COMIC.search(g) else ""


def series(conn, mid, refresh=False):
    mid = _mid(mid)
    d = gql("query($id: Int!) { manga(id: $id) { %s chapters { nodes { %s } } } }" % (MANGA_FIELDS, CH_FIELDS), id=mid)["manga"]
    if refresh or not d["initialized"] or not d["chapters"]["nodes"]:
        r = gql("mutation($id: Int!) { fetchMangaAndChapters(input: {id: $id, fetchManga: true, fetchChapters: true}) "
                "{ manga { %s } chapters { %s } } }" % (MANGA_FIELDS, CH_FIELDS), id=mid, timeout=120)["fetchMangaAndChapters"]
        d, chs = r["manga"], r["chapters"]
    else:
        chs = d["chapters"]["nodes"]
    chs = [_chapter(c) for c in _order(chs)]
    nxt = next((c for c in chs if not c["read"] and c["page"]), None) or _after_last_read(chs)
    link = anilist_link(conn, mid)
    return {"id": mid, "title": d["title"], "author": ", ".join(x for x in dict.fromkeys([d.get("author"), d.get("artist")]) if x),
            "summary": (d.get("description") or "").strip(), "genres": d.get("genre") or [], "status": d["status"],
            "url": d.get("realUrl"), "following": d["inLibrary"], "source": d.get("source") or {}, "direction": direction(d),
            "chapters": chs, "next": nxt, "read": sum(1 for c in chs if c["read"]), "downloaded": sum(1 for c in chs if c["downloaded"]),
            "anilist": link}


def _after_last_read(chs):
    last = max((i for i, c in enumerate(chs) if c["read"]), default=-1)
    return chs[last + 1] if last + 1 < len(chs) else (None if chs and last >= 0 else (chs[0] if chs else None))


def follow(mid, on):
    gql("mutation($id: Int!, $on: Boolean!) { updateManga(input: {id: $id, patch: {inLibrary: $on}}) { clientMutationId } }", id=_mid(mid), on=bool(on))


def following():
    """The series you follow, the ones with something new first, then by when you last read them."""
    d = gql("{ mangas(condition: {inLibrary: true}) { nodes { id title unreadCount downloadCount source { displayName } "
            "lastReadChapter { lastReadAt } latestUploadedChapter { uploadDate } firstUnreadChapter { id name lastPageRead } } } }")
    out = []
    for m in d["mangas"]["nodes"]:
        last = int((m.get("lastReadChapter") or {}).get("lastReadAt") or 0)
        nu = m.get("firstUnreadChapter") or None
        out.append({"id": m["id"], "title": m["title"], "unread": m["unreadCount"], "downloaded": m["downloadCount"],
                    "source": (m.get("source") or {}).get("displayName") or "", "last": last if last < 10 ** 11 else last // 1000,
                    "uploaded": int(int((m.get("latestUploadedChapter") or {}).get("uploadDate") or 0) / 1000),
                    "next": {"id": nu["id"], "name": nu["name"], "page": nu["lastPageRead"] + 1 if nu["lastPageRead"] > 0 else 0} if nu else None})
    return sorted(out, key=lambda m: (-m["last"], m["title"].lower()))


def check_new():
    """Ask every followed series' source for new chapters now (the engine also does it every 12 hours)."""
    gql("mutation { updateLibrary(input: {}) { clientMutationId } }")


def mark(ids, read):
    ids = [int(i) for i in ids][:2000]
    if not ids:
        return
    patch = {"isRead": bool(read)} if read else {"isRead": False, "lastPageRead": 0}
    gql("mutation($ids: [Int!]!, $p: UpdateChapterPatchInput!) { updateChapters(input: {ids: $ids, patch: $p}) { clientMutationId } }", ids=ids, p=patch)
    _to_komga(ids, read)


def _to_komga(ids, read):
    """The same chapters in Komga's Sources library (the downloaded ones) marked the same way, so the
    Kindle agrees, and a chapter marked unread here isn't marked read again from Komga on the next
    sync (from_komga)."""
    from . import manga
    try:
        d = gql("query($ids: [Int!]!) { chapters(filter: {id: {in: $ids}, isDownloaded: {equalTo: true}}) "
                "{ nodes { chapterNumber manga { title } } } }", ids=ids)
        want = {(_safe(c["manga"]["title"]), float(c["chapterNumber"])) for c in d["chapters"]["nodes"]}
        if not want:
            return
        lib = manga.library()
        bids = []
        for b in lib["books"].values():
            s = lib["series"].get(b["series"]) or {}
            try:
                hit = s.get("src") and (s["folder"], float(b["number"])) in want
            except (TypeError, ValueError):
                continue
            if hit and (not b["completed"] if read else (b["completed"] or b["page"])):
                bids.append(b["id"])
        manga.mark(bids, read)
    except (SourceError, manga.MangaError) as e:
        print(f"daf: manga sources: Komga's copy of the chapters not marked: {e}", flush=True)


def bookmark(ids, on):
    ids = [int(i) for i in ids][:2000]
    if ids:
        gql("mutation($ids: [Int!]!, $on: Boolean!) { updateChapters(input: {ids: $ids, patch: {isBookmarked: $on}}) { clientMutationId } }", ids=ids, on=bool(on))


# ---- one chapter, in the reader -------------------------------------------------------------------

_pages = {}                # chapter id -> (when, [the engine's page addresses])
_pages_lock = threading.Lock()


def _page_list(cid, fresh=False):
    with _pages_lock:
        hit = _pages.get(cid)
        if hit and not fresh and time.time() - hit[0] < 1800:
            return hit[1]
    r = gql("mutation($id: Int!) { fetchChapterPages(input: {chapterId: $id}) { pages } }", id=cid, timeout=120)["fetchChapterPages"]["pages"]
    with _pages_lock:
        _pages[cid] = (time.time(), r)
        for k in [k for k, v in _pages.items() if time.time() - v[0] > 3600]:
            _pages.pop(k, None)
    return r


def chapter_id(bid):
    if not str(bid).startswith(PREFIX):
        raise KeyError(bid)
    return _mid(bid)


def book(bid):
    """A chapter as the manga reader wants a book (manga.book's shape)."""
    cid = chapter_id(bid)
    c = gql("query($id: Int!) { chapter(id: $id) { %s manga { %s chapters { nodes { id name sourceOrder } } } } }" % (CH_FIELDS, MANGA_FIELDS), id=cid)["chapter"]
    m = c["manga"]
    pages = _page_list(cid)
    order = _order(m["chapters"]["nodes"])
    i = next((k for k, x in enumerate(order) if x["id"] == cid), 0)
    prev = order[i - 1] if i > 0 else None
    nxt = order[i + 1] if i + 1 < len(order) else None
    return {"id": PREFIX + str(cid), "name": c["name"], "unit": "chapter",
            "series": {"id": PREFIX + str(m["id"]), "name": m["title"], "direction": direction(m)},
            "page": (c["lastPageRead"] + 1) if c["lastPageRead"] > 0 else 0, "completed": c["isRead"],
            "pages": [{"w": 0, "h": 0} for _ in pages],
            "prev": PREFIX + str(prev["id"]) if prev else None, "prev_name": prev["name"] if prev else None,
            "next": PREFIX + str(nxt["id"]) if nxt else None, "next_name": nxt["name"] if nxt else None}


def page_bytes(bid, n):
    """Page n (from 1) of a chapter, as the source sends it: (bytes, media type)."""
    cid = chapter_id(bid)
    pages = _page_list(cid)
    if not 1 <= n <= len(pages):
        pages = _page_list(cid, fresh=True)
        if not 1 <= n <= len(pages):
            raise KeyError(n)
    return get(pages[n - 1], timeout=90)


def set_progress(bid, page, completed=False):
    cid = chapter_id(bid)
    patch = {"lastPageRead": max(0, int(page) - 1)}
    if completed:
        patch["isRead"] = True
    r = gql("mutation($id: Int!, $p: UpdateChapterPatchInput!) { updateChapter(input: {id: $id, patch: $p}) { chapter { mangaId chapterNumber } } }",
            id=cid, p=patch)["updateChapter"]["chapter"]
    if completed:
        push_later(r["mangaId"])
    return True


def beat_info(bid):
    """(series id, series name, chapter name) for a reading session."""
    cid = chapter_id(bid)
    c = gql("query($id: Int!) { chapter(id: $id) { name manga { id title } } }", id=cid)["chapter"]
    return PREFIX + str(c["manga"]["id"]), c["manga"]["title"], c["name"]


# ---- covers and icons ---------------------------------------------------------------------------

def thumb(mid):
    mid = _mid(mid)
    p = THUMBS / f"src-{mid}.img"
    if p.exists() and time.time() - p.stat().st_mtime < 7 * 86400:
        return p.read_bytes(), (p.with_suffix(".type").read_text() if p.with_suffix(".type").exists() else "image/jpeg")
    data, ctype = get(f"/api/v1/manga/{mid}/thumbnail")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    p.with_suffix(".type").write_text(ctype)
    return data, ctype


def icon(pkg):
    if not re.fullmatch(r"[\w.]{3,200}", pkg or ""):
        raise KeyError(pkg)
    p = THUMBS / f"ext-{pkg}.png"
    if p.exists() and time.time() - p.stat().st_mtime < 30 * 86400:
        return p.read_bytes(), "image/png"
    data, ctype = get(f"/api/v1/extension/icon/{urllib.parse.quote(pkg)}")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return data, ctype


# ---- downloads ----------------------------------------------------------------------------------

def download(ids):
    ids = [int(i) for i in ids][:2000]
    if ids:
        gql("mutation($ids: [Int!]!) { enqueueChapterDownloads(input: {ids: $ids}) { clientMutationId } }", ids=ids)
        gql("mutation { startDownloader(input: {}) { clientMutationId } }")


def remove_downloads(ids):
    ids = [int(i) for i in ids][:2000]
    if ids:
        gql("mutation($ids: [Int!]!) { deleteDownloadedChapters(input: {ids: $ids}) { clientMutationId } }", ids=ids)


def queue():
    d = gql("{ downloadStatus { state queue { state progress tries chapter { id name mangaId } manga { title } } } }")["downloadStatus"]
    return {"running": d["state"] == "STARTED",
            "items": [{"id": q["chapter"]["id"], "name": q["chapter"]["name"], "series": q["manga"]["title"], "manga": q["chapter"]["mangaId"],
                       "state": q["state"].lower(), "progress": round(q["progress"], 3), "tries": q["tries"]} for q in d["queue"]]}


def stop_downloads(clear=False):
    gql("mutation { %s(input: {}) { clientMutationId } }" % ("clearDownloader" if clear else "stopDownloader"))


# ---- AniList (anilist.py's sign-in) -----------------------------------------------------------------

def _norm(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def _links(conn):
    r = conn.execute("SELECT v FROM kv WHERE k = 'msrc_anilist'").fetchone()
    try:
        return json.loads(r[0]) if r else {}
    except ValueError:
        return {}


def _save_links(conn, d):
    conn.execute("INSERT INTO kv (k, v) VALUES ('msrc_anilist', ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v", (json.dumps(d),))


def anilist_link(conn, mid):
    v = _links(conn).get(str(mid))
    return v if v and v.get("id") else None


def _token():
    from . import anilist
    try:
        t = json.loads(anilist.TOKEN.read_text())
    except (OSError, ValueError):
        return None
    return None if t.get("expires_at") and t["expires_at"] < time.time() else t.get("access_token")


def find_on_anilist(title):
    """AniList's manga whose names include this title exactly, if there's just one."""
    from . import anilist
    tok = _token()
    if not tok:
        return None
    d = anilist._gql(tok, "query($q: String) { Page(perPage: 8) { media(search: $q, type: MANGA) { id siteUrl title { romaji english native } synonyms } } }",
                     {"q": title})
    want = _norm(title)
    hits = [m for m in d["Page"]["media"]
            if want and want in {_norm(x) for x in list((m.get("title") or {}).values()) + (m.get("synonyms") or []) if x}]
    if len(hits) != 1:
        return None
    m = hits[0]
    return {"id": m["id"], "title": m["title"].get("english") or m["title"].get("romaji"), "url": m["siteUrl"]}


def set_link(conn, mid, value):
    """Link a series to AniList by hand: an AniList address or id; empty unlinks it (and stops it
    being matched again)."""
    from . import anilist
    links = _links(conn)
    m = re.search(r"(?:anilist\.co/manga/)?(\d{1,9})\b", str(value or ""))
    if not m:
        links[str(_mid(mid))] = {"id": None}
        _save_links(conn, links)
        return None
    tok = _token()
    if not tok:
        raise SourceError("AniList isn't connected: Preferences → AniList")
    d = anilist._gql(tok, "query($id: Int) { Media(id: $id, type: MANGA) { id siteUrl title { romaji english } } }", {"id": int(m.group(1))})["Media"]
    links[str(_mid(mid))] = {"id": d["id"], "title": d["title"].get("english") or d["title"].get("romaji"), "url": d["siteUrl"], "by": "hand"}
    _save_links(conn, links)
    return links[str(_mid(mid))]


def push_later(mid):
    """to_anilist on a thread of its own: AniList can take seconds, and nothing waits for it."""
    threading.Thread(target=to_anilist, args=(mid,), daemon=True, name="msrc-anilist").start()


def to_anilist(mid):
    """The highest chapter read in this series, to AniList, when that's further than AniList has it.
    Only a series you follow, or one linked to AniList by hand: one you're only trying out stays off
    AniList. (Its own short database sessions: no write is held open while AniList answers.)"""
    from . import anilist, db
    tok = _token()
    if not tok:
        return None
    with db.session() as c:
        link = _links(c).get(str(mid))
    try:
        if not (link or {}).get("by") == "hand" and not gql("query($id: Int!) { manga(id: $id) { inLibrary } }", id=int(mid))["manga"]["inLibrary"]:
            return None
        if link is None:
            title = gql("query($id: Int!) { manga(id: $id) { title } }", id=int(mid))["manga"]["title"]
            link = find_on_anilist(title) or {"id": None}
            with db.session() as c:
                links = _links(c)
                links.setdefault(str(mid), link)
                _save_links(c, links)
        if not link.get("id"):
            return None
        chs = gql("query($id: Int!) { manga(id: $id) { chapters { nodes { chapterNumber isRead } } } }", id=int(mid))["manga"]["chapters"]["nodes"]
        top = int(max((c["chapterNumber"] for c in chs if c["isRead"] and c["chapterNumber"] > 0), default=0))
        if not top:
            return None
        me = anilist._gql(tok, "{ Viewer { id } }")["Viewer"]["id"]
        try:
            cur = anilist._gql(tok, "query($u: Int, $m: Int) { MediaList(userId: $u, mediaId: $m) { progress status } }", {"u": me, "m": link["id"]})["MediaList"]
        except ValueError:                                         # not on the list yet
            cur = None
        if cur and (cur.get("progress") or 0) >= top:
            return cur.get("progress")
        status = (cur or {}).get("status") or "CURRENT"
        if status in ("PLANNING", "PAUSED", "DROPPED"):
            status = "CURRENT"
        anilist._gql(tok, "mutation($m: Int, $p: Int, $s: MediaListStatus) { SaveMediaListEntry(mediaId: $m, progress: $p, status: $s) { progress } }",
                     {"m": link["id"], "p": top, "s": status})
        return top
    except (SourceError, ValueError, OSError, urllib.error.URLError) as e:
        print(f"daf: manga sources: AniList for series {mid}: {e}", flush=True)
        return None


# ---- the Kindle: chapters finished there (through Komga's Sources library) are read here -----------

def _safe(name):
    """A title the way the engine names its folder (characters a file name can't have become _)."""
    return re.sub(r'[\\/:*?"<>|]', "_", name or "").strip().rstrip(".")


def from_komga():
    """Chapters finished in Komga (on the Kindle) that the engine still has unread: marked read here
    (and so to AniList). Komga's series is the engine's series folder; its book number is the
    chapter's number (the CBZ's ComicInfo)."""
    from . import manga
    lib = manga.library()
    done = {}                                                        # series folder -> {chapter number}
    for b in lib["books"].values():
        s = lib["series"].get(b["series"]) or {}
        if s.get("src") and b["completed"]:
            try:
                done.setdefault(s["folder"], set()).add(float(b["number"]))
            except (TypeError, ValueError):
                continue
    if not done:
        return 0
    d = gql("{ chapters(condition: {isDownloaded: true, isRead: false}) { nodes { id chapterNumber manga { id title } } } }")
    hits, series_ids = [], set()
    for c in d["chapters"]["nodes"]:
        if c["chapterNumber"] in done.get(_safe(c["manga"]["title"]), ()):
            hits.append(c["id"])
            series_ids.add(c["manga"]["id"])
    if hits:
        mark(hits, True)
        for mid in series_ids:
            to_anilist(mid)
    return len(hits)


# ---- the routes (web/msources.js) -----------------------------------------------------------------

def router():
    from fastapi import APIRouter, Depends, HTTPException
    from fastapi.responses import Response

    from .app import conn, json_body, user

    r = APIRouter()

    def run(fn, *a, **k):
        try:
            return fn(*a, **k)
        except KeyError:
            raise HTTPException(404, "No such thing in the sources")
        except SourceError as e:
            raise HTTPException(502, str(e))

    @r.get("/api/msrc", dependencies=[Depends(user)])
    def get_home(c=Depends(conn)):
        """The Sources page: {ready, following, sources, queue}."""
        if not ready():
            return {"ready": False, "following": [], "sources": [], "queue": {"running": False, "items": []}, "prefs": prefs(c)}
        return {"ready": True, "following": run(following), "sources": run(sources, c), "queue": run(queue), "prefs": prefs(c)}

    @r.get("/api/msrc/repos", dependencies=[Depends(user)])
    def get_repos():
        return {"repos": run(repos)}

    @r.post("/api/msrc/repos", dependencies=[Depends(user)])
    def post_repo(b=Depends(json_body)):
        """{url}: an extension repo's address (its index.min.json), as in Mihon."""
        return run(add_repo, b.get("url"))

    @r.delete("/api/msrc/repos", dependencies=[Depends(user)])
    def delete_repo(url: str):
        run(remove_repo, url)
        return {"ok": True}

    @r.get("/api/msrc/extensions", dependencies=[Depends(user)])
    def get_extensions(refresh: int = 0, c=Depends(conn)):
        return run(extensions, c, bool(refresh))

    @r.post("/api/msrc/extensions/{pkg}", dependencies=[Depends(user)])
    def post_extension(pkg: str, b=Depends(json_body)):
        """{action: install | update | uninstall}."""
        return run(extension, pkg, str(b.get("action") or ""))

    @r.get("/api/msrc/prefs", dependencies=[Depends(user)])
    def get_prefs(c=Depends(conn)):
        return {**prefs(c), "autodl": run(engine_settings).get("autoDownloadNewChapters", False)}

    @r.put("/api/msrc/prefs", dependencies=[Depends(user)])
    def put_prefs(b=Depends(json_body), c=Depends(conn)):
        """{langs: [...], nsfw, autodl}."""
        return run(set_prefs, c, b if isinstance(b, dict) else {})

    @r.get("/api/msrc/sources/{sid}", dependencies=[Depends(user)])
    def get_browse(sid: str, kind: str = "popular", page: int = 1, q: str = ""):
        return run(browse, sid, kind, page, q)

    @r.get("/api/msrc/search", dependencies=[Depends(user)])
    def get_search(q: str = "", c=Depends(conn)):
        return {"rows": run(search_all, c, q)}

    @r.get("/api/msrc/series/{mid}", dependencies=[Depends(user)])
    def get_series(mid: str, refresh: int = 0, c=Depends(conn)):
        return run(series, c, mid, bool(refresh))

    @r.put("/api/msrc/series/{mid}", dependencies=[Depends(user)])
    def put_series(mid: str, b=Depends(json_body), c=Depends(conn)):
        """{follow: bool} and/or {anilist: an AniList address or id, or "" to unlink}."""
        if "follow" in b:
            run(follow, mid, bool(b["follow"]))
        if "anilist" in b:
            try:
                run(set_link, c, mid, b.get("anilist"))
            except ValueError as e:
                raise HTTPException(502, "AniList: " + str(e))
        return {"ok": True}

    @r.post("/api/msrc/check", dependencies=[Depends(user)])
    def post_check():
        run(check_new)
        return {"ok": True}

    @r.post("/api/msrc/chapters", dependencies=[Depends(user)])
    def post_chapters(b=Depends(json_body)):
        """{ids, read: bool} marks chapters read or unread; {ids, bookmark: bool} bookmarks them or takes it off;
        {ids, download: bool} downloads them or deletes the files."""
        try:
            ids = [int(i) for i in b.get("ids") or []]
        except (TypeError, ValueError):
            raise HTTPException(400, "ids: chapter numbers")
        if "read" in b:
            run(mark, ids, bool(b["read"]))
            if b["read"] and b.get("series"):
                push_later(run(_mid, b["series"]))
        if "bookmark" in b:
            run(bookmark, ids, bool(b["bookmark"]))
        if "download" in b:
            run(download if b["download"] else remove_downloads, ids)
        return {"ok": True}

    @r.get("/api/msrc/downloads", dependencies=[Depends(user)])
    def get_downloads():
        return run(queue)

    @r.delete("/api/msrc/downloads", dependencies=[Depends(user)])
    def delete_downloads():
        run(stop_downloads, True)
        return {"ok": True}

    @r.get("/api/msrc/thumb/{mid}", dependencies=[Depends(user)])
    def get_thumb(mid: str):
        data, ctype = run(thumb, mid)
        return Response(data, media_type=ctype, headers={"Cache-Control": "private, max-age=604800, stale-while-revalidate=2592000"})

    @r.get("/api/msrc/icon/{pkg}", dependencies=[Depends(user)])
    def get_icon(pkg: str):
        data, ctype = run(icon, pkg)
        return Response(data, media_type=ctype, headers={"Cache-Control": "private, max-age=2592000"})

    return r
