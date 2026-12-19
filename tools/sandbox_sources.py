"""Manga sources for a sandbox (tools/sandbox.py): a made-up engine in place of the real one, so a test
never adds a repo, installs an extension, asks a real source, downloads a file or reaches AniList.

Adding any repo offers three made-up extensions (Lantern Press in English, Paper Kite for all
languages, Encre in French); each installed one is a source with twelve invented series of twelve
chapters, eight drawn pages each (one series a long strip with tall pages, and pages come without
their sizes, as the engine's do). Downloads take about three seconds and end in nothing but a flag.
What the routes are asked is printed, as the other stand-ins do."""
import io
import re
import threading
import time

from daf import msources as S

said = lambda what, *a: print(what + " (stand-in):", *a, flush=True)          # noqa: E731

REPO = {"name": "Sandbox Repo", "badge": "sandbox"}
EXTS = [
    {"pkg": "eu.kanade.tachiyomi.extension.en.lanternpress", "name": "Lantern Press", "lang": "en", "version": "1.4.12", "nsfw": False, "latest": True},
    {"pkg": "eu.kanade.tachiyomi.extension.all.paperkite", "name": "Paper Kite", "lang": "all", "version": "1.4.3", "nsfw": False, "latest": False},
    {"pkg": "eu.kanade.tachiyomi.extension.fr.encre", "name": "Encre", "lang": "fr", "version": "1.4.7", "nsfw": False, "latest": True},
]
TITLES = ["The Lighthouse Keeper's Cat", "Paper Moons", "Salt and Iron", "A Quiet Orbit", "The Ninth Lantern", "Rivers Without Names",
          "Clockwork Orchard", "Snow on the Rooftops", "The Last Ferry", "Glass Foxes", "Ember Street", "The Cartographer's Daughter"]
COLOURS = [(176, 141, 87), (88, 129, 163), (148, 92, 110), (96, 140, 110), (160, 120, 70), (110, 100, 150)]

st = {"repos": [], "installed": set(), "manga": {}, "queue": [], "autodl": False, "links": {}}
lock = threading.Lock()


def _source_id(pkg):
    return str(1000 + [e["pkg"] for e in EXTS].index(pkg))


def _make_manga(pkg):
    sid, k0 = _source_id(pkg), [e["pkg"] for e in EXTS].index(pkg)
    for k, title in enumerate(TITLES):
        mid = 100 + 20 * k0 + k
        if mid in st["manga"]:
            continue
        strip = k == 3
        st["manga"][mid] = {"id": mid, "title": title + ("" if k0 == 0 else " (" + EXTS[k0]["name"] + ")"), "author": "A. Sandbox",
                            "description": "A made-up series for Daf's tests: none of it is real.", "genre": ["Webtoon"] if strip else ["Adventure"],
                            "status": "ONGOING" if k % 3 else "COMPLETED", "source": sid, "pkg": pkg, "inLibrary": False, "strip": strip,
                            "chapters": [{"id": mid * 100 + c, "name": f"Chapter {c}", "chapterNumber": float(c), "sourceOrder": c, "isRead": False,
                                          "isDownloaded": False, "lastPageRead": 0, "pageCount": 8, "uploadDate": str((1764000000 + c * 604800) * 1000),
                                          "scanlator": "Sandbox Scans", "mangaId": mid, "isBookmarked": False,
                                          "realUrl": f"https://example.com/sandbox/{mid}/{c}"} for c in range(1, 13)]}


def _ext(e):
    return {"pkg": e["pkg"], "name": e["name"], "lang": e["lang"], "version": e["version"], "installed": e["pkg"] in st["installed"],
            "update": False, "obsolete": False, "nsfw": e["nsfw"], "repo": REPO["name"]}


def _manga(mid):
    m = st["manga"].get(int(mid))
    if not m:
        raise KeyError(mid)
    return m


def _chapter_of(cid):
    for m in st["manga"].values():
        for c in m["chapters"]:
            if c["id"] == int(cid):
                return m, c
    raise KeyError(cid)


def _src(m):
    e = next(e for e in EXTS if e["pkg"] == m["pkg"])
    return {"id": m["source"], "displayName": f"{e['name']} ({e['lang'].upper()})", "lang": e["lang"]}


# ---- what the routes ask ------------------------------------------------------------------------

def ready():
    return True


def repos():
    return [dict(r) for r in st["repos"]]


def add_repo(url):
    url = str(url or "").strip()
    if not re.match(r"^https?://\S+$", url):
        raise S.SourceError("That isn't a web address")
    said("MSRC ADD REPO", url)
    if not any(r["url"] == url for r in st["repos"]):
        st["repos"].append({**REPO, "url": url})
    return {"name": REPO["name"], "indexUrl": url}


def remove_repo(url):
    said("MSRC REMOVE REPO", url)
    st["repos"] = [r for r in st["repos"] if r["url"] != url]


def extensions(conn, refresh=False):
    p = S.prefs(conn)
    offered = EXTS if st["repos"] else [e for e in EXTS if e["pkg"] in st["installed"]]
    out = [_ext(e) for e in offered if e["pkg"] in st["installed"] or S._allowed(p, e["lang"], "NSFW" if e["nsfw"] else "SAFE")]
    out.sort(key=lambda e: (not e["installed"], e["name"].lower()))
    return {"extensions": out, "langs": sorted({e["lang"] for e in offered}), "prefs": p}


def extension(pkg, action):
    if action not in ("install", "update", "uninstall"):
        raise S.SourceError("Install, update or uninstall")
    e = next((e for e in EXTS if e["pkg"] == pkg), None)
    if not e:
        raise KeyError(pkg)
    said("MSRC EXTENSION", action, pkg)
    time.sleep(0.6)
    if action == "uninstall":
        st["installed"].discard(pkg)
    else:
        st["installed"].add(pkg)
        _make_manga(pkg)
    return {"pkgName": pkg}


def engine_settings():
    return {"autoDownloadNewChapters": st["autodl"], "excludeUnreadChapters": False, "excludeNotStarted": False, "excludeCompleted": False}


_real_set_prefs = S.set_prefs


def set_prefs(conn, body):
    if "autodl" in body:
        st["autodl"] = bool(body["autodl"])
        said("MSRC AUTODL", st["autodl"])
    return _real_set_prefs(conn, {k: v for k, v in body.items() if k != "autodl"})


def sources(conn):
    p = S.prefs(conn)
    out = [{"id": _source_id(e["pkg"]), "name": e["name"], "lang": e["lang"], "label": f"{e['name']} ({e['lang'].upper()})", "latest": e["latest"],
            "nsfw": e["nsfw"], "pkg": e["pkg"]} for e in EXTS if e["pkg"] in st["installed"] and S._allowed(p, e["lang"], "SAFE")]
    return sorted(out, key=lambda s: s["name"].lower())


def browse(source, kind="popular", page=1, q=""):
    if not re.fullmatch(r"\d{1,25}", str(source)):
        raise KeyError(source)
    ms = [m for m in st["manga"].values() if m["source"] == str(source)]
    if not ms:
        raise S.SourceError("No such source")
    if kind == "latest":
        ms = list(reversed(ms))
    if kind == "search":
        ms = [m for m in ms if (q or "").lower() in m["title"].lower()]
    per, page = 6, max(1, int(page))
    chunk = ms[(page - 1) * per:page * per]
    return {"items": [{"id": m["id"], "title": m["title"], "following": m["inLibrary"]} for m in chunk], "more": page * per < len(ms)}


def series(conn, mid, refresh=False):
    m = _manga(S._mid(mid))
    if refresh:
        said("MSRC CHECK SERIES", m["id"])
    chs = [S._chapter(c) for c in S._order(m["chapters"])]
    nxt = next((c for c in chs if not c["read"] and c["page"]), None) or S._after_last_read(chs)
    return {"id": m["id"], "title": m["title"], "author": m["author"], "summary": m["description"], "genres": m["genre"], "status": m["status"],
            "url": "https://example.com/sandbox/" + str(m["id"]), "following": m["inLibrary"], "source": _src(m), "direction": S.direction({**m, "source": _src(m)}),
            "chapters": chs, "next": nxt, "read": sum(1 for c in chs if c["read"]), "downloaded": sum(1 for c in chs if c["downloaded"]),
            "anilist": st["links"].get(m["id"])}


def follow(mid, on):
    said("MSRC FOLLOW", mid, on)
    _manga(S._mid(mid))["inLibrary"] = bool(on)


def following():
    out = []
    for m in st["manga"].values():
        if not m["inLibrary"]:
            continue
        unread = [c for c in S._order(m["chapters"]) if not c["isRead"]]
        nu = unread[0] if unread else None
        out.append({"id": m["id"], "title": m["title"], "unread": len(unread), "downloaded": sum(1 for c in m["chapters"] if c["isDownloaded"]),
                    "source": _src(m)["displayName"], "last": 0, "uploaded": 0,
                    "next": {"id": nu["id"], "name": nu["name"], "page": nu["lastPageRead"] + 1 if nu["lastPageRead"] > 0 else 0} if nu else None})
    return sorted(out, key=lambda m: m["title"].lower())


def check_new():
    said("MSRC CHECK NEW")


def mark(ids, read):
    said("MSRC MARK", ids, read)
    for i in ids:
        _, c = _chapter_of(i)
        c["isRead"] = bool(read)
        if not read:
            c["lastPageRead"] = 0


def bookmark(ids, on):
    said("MSRC BOOKMARK", ids, on)
    for i in ids:
        _chapter_of(i)[1]["isBookmarked"] = bool(on)


def book(bid):
    m, c = _chapter_of(S.chapter_id(bid))
    order = S._order(m["chapters"])
    i = order.index(c)
    prev = order[i - 1] if i > 0 else None
    nxt = order[i + 1] if i + 1 < len(order) else None
    return {"id": S.PREFIX + str(c["id"]), "name": c["name"], "unit": "chapter",
            "series": {"id": S.PREFIX + str(m["id"]), "name": m["title"], "direction": S.direction({**m, "source": _src(m)})},
            "page": (c["lastPageRead"] + 1) if c["lastPageRead"] > 0 else 0, "completed": c["isRead"],
            "pages": [{"w": 0, "h": 0} for _ in range(c["pageCount"])],
            "prev": S.PREFIX + str(prev["id"]) if prev else None, "prev_name": prev["name"] if prev else None,
            "next": S.PREFIX + str(nxt["id"]) if nxt else None, "next_name": nxt["name"] if nxt else None}


def _png(w, h, rgb, lines):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (w, h), (248, 245, 238))
    d = ImageDraw.Draw(img)
    d.rectangle([24, 24, w - 24, h - 24], outline=rgb, width=10)
    big, small = ImageFont.load_default(size=max(28, w // 8)), ImageFont.load_default(size=max(16, w // 22))
    y = h // 3
    for k, t in enumerate(lines):
        f = big if k == 0 else small
        tw = d.textlength(t, font=f)
        d.text(((w - tw) / 2, y), t, fill=rgb if k == 0 else (60, 60, 60), font=f)
        y += (w // 6 if k == 0 else w // 14)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def page_bytes(bid, n):
    m, c = _chapter_of(S.chapter_id(bid))
    if not 1 <= n <= c["pageCount"]:
        raise KeyError(n)
    rgb = COLOURS[m["id"] % len(COLOURS)]
    return _png(800, 2400 if m["strip"] else 1200, rgb, [str(n), c["name"], m["title"]]), "image/png"


def set_progress(bid, page, completed=False):
    m, c = _chapter_of(S.chapter_id(bid))
    said("MSRC PROGRESS", bid, page, completed)
    c["lastPageRead"] = max(0, int(page) - 1)
    if completed:
        c["isRead"] = True
    return True


def beat_info(bid):
    m, c = _chapter_of(S.chapter_id(bid))
    return S.PREFIX + str(m["id"]), m["title"], c["name"]


def thumb(mid):
    m = _manga(S._mid(mid))
    return _png(300, 450, COLOURS[m["id"] % len(COLOURS)], [m["title"][:1], m["title"][:22]]), "image/png"


def icon(pkg):
    e = next((e for e in EXTS if e["pkg"] == pkg), None)
    if not e:
        raise KeyError(pkg)
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (96, 96), COLOURS[EXTS.index(e)])
    d = ImageDraw.Draw(img)
    f = ImageFont.load_default(size=56)
    d.text(((96 - d.textlength(e["name"][0], font=f)) / 2, 14), e["name"][0], fill=(255, 255, 255), font=f)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue(), "image/png"


def _downloader():
    while True:
        time.sleep(0.5)
        with lock:
            if not st["queue"]:
                continue
            q = st["queue"][0]
            q["progress"] = min(1.0, q["progress"] + 0.2)
            q["state"] = "downloading"
            if q["progress"] >= 1:
                st["queue"].pop(0)
                try:
                    _chapter_of(q["id"])[1]["isDownloaded"] = True
                except KeyError:
                    pass


def download(ids):
    said("MSRC DOWNLOAD", ids)
    with lock:
        for i in ids:
            m, c = _chapter_of(i)
            if not c["isDownloaded"] and not any(q["id"] == c["id"] for q in st["queue"]):
                st["queue"].append({"id": c["id"], "name": c["name"], "series": m["title"], "manga": m["id"], "state": "queued", "progress": 0.0, "tries": 0})


def remove_downloads(ids):
    said("MSRC DELETE DOWNLOADS", ids)
    for i in ids:
        _chapter_of(i)[1]["isDownloaded"] = False


def queue():
    with lock:
        return {"running": bool(st["queue"]), "items": [dict(q) for q in st["queue"]]}


def stop_downloads(clear=False):
    said("MSRC STOP DOWNLOADS", clear)
    with lock:
        if clear:
            st["queue"].clear()


def set_link(conn, mid, value):
    m = _manga(S._mid(mid))
    hit = re.search(r"(?:anilist\.co/manga/)?(\d{1,9})\b", str(value or ""))
    said("MSRC ANILIST LINK", m["id"], value)
    st["links"][m["id"]] = {"id": int(hit.group(1)), "title": m["title"], "url": "https://anilist.co/manga/" + hit.group(1), "by": "hand"} if hit else None
    return st["links"][m["id"]]


def install():
    """Put the made-up engine in place of the real one."""
    for name in ("ready", "repos", "add_repo", "remove_repo", "extensions", "extension", "engine_settings", "set_prefs", "sources", "browse",
                 "series", "follow", "following", "check_new", "mark", "bookmark", "book", "page_bytes", "set_progress", "beat_info", "thumb", "icon",
                 "download", "remove_downloads", "queue", "stop_downloads", "set_link"):
        setattr(S, name, globals()[name])
    S.gql = lambda *a, **k: (_ for _ in ()).throw(S.SourceError("The sandbox has no sources engine"))
    S.get = lambda *a, **k: (_ for _ in ()).throw(S.SourceError("The sandbox has no sources engine"))
    S.push_later = lambda mid: said("MSRC ANILIST PUSH (never sent)", mid)
    S.to_anilist = lambda mid: None
    S.from_komga = lambda: 0
    threading.Thread(target=_downloader, daemon=True, name="sandbox-downloads").start()
