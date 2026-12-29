"""The HTTP API and the web app."""
import asyncio
import hashlib
import json
import logging
import re
import threading
import time
import uuid
import unicodedata
from urllib.parse import quote as _urlq
from datetime import date, datetime, timedelta

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from fastapi.responses import HTMLResponse, RedirectResponse

from . import ai, auth, catalog, config, db, digest, ebooks, feedback, goals, gpodder, hwrmodel, imports, jump, library, lookup, media, notes, outbound, paper_pages, phone, reader, review, sync, today as T, torah, vaultnotes
from .sources import checks, kindle, paper

log = logging.getLogger(__name__)

app = FastAPI(title="Daf", docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def headers(request: Request, call_next):
    """How long a device may keep each file (webcache.py): a fingerprinted script or style (?v=)
    for good; the readers' libraries for an hour, then still while it checks; fonts for a month; the
    page itself and unfingerprinted scripts are asked about each time. Plus the usual headers for a
    site on the open web."""
    resp = await call_next(request)
    path = request.url.path
    if path.endswith((".js", ".mjs", ".css", ".webmanifest")) and request.query_params.get("v") and resp.status_code == 200:
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif path.startswith("/vendor/"):
        resp.headers["Cache-Control"] = "public, max-age=3600, stale-while-revalidate=604800"
    elif path.startswith("/fonts/") and path.endswith(".woff2"):
        resp.headers["Cache-Control"] = "public, max-age=2592000, immutable"
    elif path.endswith((".js", ".css", ".webmanifest", ".html")) or path == "/":
        resp.headers["Cache-Control"] = "no-cache"
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    return resp


def _via_tunnel(request):
    """cloudflared runs on this host, so tunnel requests arrive from loopback with Cloudflare's headers."""
    host = request.client.host if request.client else ""
    return host in ("127.0.0.1", "::1") and bool(request.headers.get("cf-connecting-ip"))


def client_ip(request):
    if _via_tunnel(request):
        return request.headers["cf-connecting-ip"]
    return request.client.host if request.client else "?"


def is_https(request):
    return _via_tunnel(request) and (request.headers.get("x-forwarded-proto") == "https"
                                     or "https" in request.headers.get("cf-visitor", ""))


def set_session(r, request):
    r.set_cookie(auth.COOKIE, auth.make_cookie(), max_age=auth.COOKIE_DAYS * 86400, httponly=True,
                 samesite="lax", secure=is_https(request))
    return r


# Failed sign-ins: 5 from one address in 15 minutes locks that address for 15 minutes;
# 20 from anywhere in an hour pauses all sign-ins for 15 minutes. Signal says so (at most every 6 h).
_fails = {}
_paused_until = 0.0
_last_alert = 0.0


def _alert(text):
    global _last_alert
    import subprocess
    if time.time() - _last_alert < 6 * 3600:
        return
    _last_alert = time.time()
    try:
        if config.NOTIFY:
            subprocess.Popen([config.NOTIFY, "Daf", text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        log.warning("couldn't send the sign-in alert")


def _throttled(ip):
    now = time.time()
    recent = [t for t in _fails.get(ip, []) if now - t < 900]
    _fails[ip] = recent
    return now < _paused_until or len(recent) >= 5


def _failed(ip):
    global _paused_until
    now = time.time()
    _fails.setdefault(ip, []).append(now)
    everyone = sum(1 for ts in _fails.values() for t in ts if now - t < 3600)
    if len([t for t in _fails[ip] if now - t < 900]) == 5:
        log.warning("sign-in locked for %s", ip)
        _alert(f"Five wrong sign-ins to Daf from {ip}. That address waits 15 minutes.")
    if everyone >= 20 and now >= _paused_until:
        _paused_until = now + 900
        log.warning("all sign-ins paused")
        _alert(f"{everyone} wrong sign-ins to Daf in the last hour. Sign-in is paused for 15 minutes.")


def conn():
    c = db.connect()
    try:
        yield c
        c.commit()
    finally:
        c.close()


async def json_body(request: Request):
    """The request's JSON ({} when it isn't), read here so the route itself can be a plain def,
    which FastAPI runs on a worker thread: a route waiting on Karakeep, GitHub, Komga or the
    database's lock then holds up only itself, not every other request."""
    try:
        return await request.json()
    except ValueError:
        return {}


def user(request: Request):
    if not auth.check_cookie(request.cookies.get(auth.COOKIE)):
        raise HTTPException(401, "Sign in first")


def device(request: Request, c=Depends(conn)):
    h = request.headers.get("authorization", "")
    name = auth.check_device(c, h[7:].strip() if h.lower().startswith("bearer ") else None)
    if not name:
        raise HTTPException(401, "Unknown device")
    return name


def kindle_device(name=Depends(device)):
    """The Kindle's routes take the Kindle's own token (made on the server with `daf kindle-token kindle`),
    not every device's: they hand over its private books' md5s, highlights and Sketchbook pages."""
    if name != "kindle" and not name.startswith("kindle-"):
        raise HTTPException(403, "Only the Kindle's token")
    return name


OP_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


@app.middleware("http")
async def once_only(request: Request, call_next):
    """A write sent with X-Daf-Op (the pages' offline queue gives each one an id) is done once: sent
    again, after an answer that never arrived, it gets the first answer back instead of a second
    highlight, beat or review."""
    op = request.headers.get("x-daf-op")
    if not op or request.method not in ("POST", "PUT", "PATCH", "DELETE") or not request.url.path.startswith("/api/") or not OP_ID.match(op):
        return await call_next(request)
    if not (request.cookies.get(auth.COOKIE) or request.headers.get("authorization")):
        return await call_next(request)          # signed out: the route says so; nothing is replayed
    # The op is claimed (status 0) before the write runs, so a repeat that arrives while the first is
    # still running (the queue gives up after six seconds and sends again) waits for its answer
    # instead of doing the write twice. The database work runs off the event loop.
    r = await run_in_threadpool(_op_claim, op)
    for _ in range(40):
        if r != "busy":
            break
        await asyncio.sleep(0.5)
        r = await run_in_threadpool(_op_claim, op, False)
    if r == "busy":
        return JSONResponse({"detail": "Still working on it"}, status_code=503, headers={"Retry-After": "5"})
    if r:
        return Response(content=r["body"] or b"", status_code=r["status"], media_type=r["ctype"], headers={"X-Daf-Replay": "1"})
    try:
        resp = await call_next(request)
    except Exception:
        await run_in_threadpool(_op_release, op)
        raise
    if resp.status_code >= 500 or resp.status_code == 401:
        await run_in_threadpool(_op_release, op)    # it can run again when the queue retries
        return resp
    body = b"".join([chunk async for chunk in resp.body_iterator])
    await run_in_threadpool(_op_store, op, resp.status_code, resp.headers.get("content-type"), body)
    return Response(content=body, status_code=resp.status_code, headers={k: v for k, v in resp.headers.items() if k.lower() != "content-length"})


def _op_claim(op, claim=True):
    """The stored answer for an op, "busy" while another request is doing it, or None once this
    request has claimed it. A claim older than five minutes (a crash mid-write) is taken over."""
    c = db.connect()
    try:
        # The claim is one statement, so of several requests with the same op exactly one gets it.
        now = int(time.time())
        if c.execute("INSERT OR IGNORE INTO ops (id, at, status, ctype, body) VALUES (?, ?, 0, NULL, NULL)", (op, now)).rowcount:
            c.commit()
            return None
        if claim and c.execute("UPDATE ops SET at = ? WHERE id = ? AND status = 0 AND at < ?", (now, op, now - 300)).rowcount:
            c.commit()
            return None
        c.commit()
        r = c.execute("SELECT status, ctype, body FROM ops WHERE id = ?", (op,)).fetchone()
        return r if r and r["status"] else "busy"
    finally:
        c.close()


def _op_release(op):
    c = db.connect()
    try:
        c.execute("DELETE FROM ops WHERE id = ? AND status = 0", (op,))
        c.commit()
    finally:
        c.close()


def _op_store(op, status, ctype, body):
    c = db.connect()
    try:
        c.execute("UPDATE ops SET status = ?, ctype = ?, body = ?, at = ? WHERE id = ?", (status, ctype, body[:500_000], int(time.time()), op))
        c.commit()
    finally:
        c.close()


@app.get("/api/doc-tags", dependencies=[Depends(user)])
def get_doc_tags(c=Depends(conn)):
    """Preferences → Library tags: every document tag with how many use it, and the tidy-up."""
    from . import tagging
    return {"tags": [{"name": t, "n": k} for t, k in tagging.counts(c).items()], "tidy": tagging.proposal(c),
            "job": media.job_status(c, "tagtidy", "all")}


@app.post("/api/doc-tags/rename", dependencies=[Depends(user)])
def post_doc_tag_rename(b=Depends(json_body), c=Depends(conn)):
    """{from, to}: every document's tag renamed (merged, when to is in use already); to "" removes it."""
    from . import tagging
    old, new = str(b.get("from") or ""), str(b.get("to") or "")
    if not old:
        raise HTTPException(400, "Which tag?")
    return {"changed": tagging.rename(c, old, new)}


@app.post("/api/doc-tags/tidy", dependencies=[Depends(user)])
def post_doc_tag_tidy(c=Depends(conn)):
    """The model proposes a tidy-up of the whole list (a job: it takes a minute or two)."""
    media.queue(c, "tagtidy", "all")
    return {"job": media.job_status(c, "tagtidy", "all")}


@app.post("/api/doc-tags/apply", dependencies=[Depends(user)])
def post_doc_tag_apply(b=Depends(json_body), c=Depends(conn)):
    """{ids: [...]}: the proposed changes you ticked."""
    from . import tagging
    ids = [int(x) for x in b.get("ids") or [] if isinstance(x, int) or str(x).isdigit()]
    return {"changed": tagging.apply(c, ids), "tidy": tagging.proposal(c)}


def user_or_device(request: Request, c=Depends(conn)):
    """Signed in, or a device's token (the desk shows the Library's pictures too)."""
    if not auth.check_cookie(request.cookies.get(auth.COOKIE)):
        device(request, c)


# ---- reels: Daf's copy of the video, and the Instagram sign-in it's fetched with (social.py) ----

@app.get("/api/media/{doc_id}", dependencies=[Depends(user_or_device)])
def get_media(doc_id: str):
    """A reel's video, kept on the server. FileResponse answers Range requests, so it seeks."""
    from . import social
    p = social.media_path(doc_id)
    if not p.exists():
        raise HTTPException(404, "Daf doesn't have this video")
    return FileResponse(p, media_type="video/mp4", headers={"Cache-Control": "private, max-age=604800"})


# ---- lectures: a course's videos from a folder on this server (lectures.py) ----

@app.get("/api/lectures/{doc_id}/video")
def get_lecture_video(doc_id: str, request: Request, c=Depends(conn)):
    """A lecture's video, from its folder (only files under DAF_LECTURES), signed in or with an app's
    own token. FileResponse answers Range, so it seeks. Through the public proxy the reader plays
    Jellyfin's copy when there is one (lectures.player); this is the fallback there."""
    from . import lectures
    h = request.headers.get("authorization", "")
    if not (auth.check_cookie(request.cookies.get(auth.COOKIE))
            or (h.lower().startswith("bearer ") and auth.check_device(c, h[7:].strip()))):
        raise HTTPException(401, "Sign in first")
    p = lectures.path_of(c, doc_id)
    if not p:
        raise HTTPException(404, "No such lecture")
    kind = {".webm": "video/webm", ".mov": "video/quicktime"}.get(p.suffix.lower(), "video/mp4")
    return FileResponse(p, media_type=kind, headers={"Cache-Control": "private, no-store"})


@app.get("/api/lectures/{doc_id}/poster", dependencies=[Depends(user)])
def get_lecture_poster(doc_id: str, c=Depends(conn)):
    """The course's picture (folder.jpg beside the lecture), for the Library's rows."""
    from . import lectures
    p = lectures.poster_of(c, doc_id)
    if not p:
        raise HTTPException(404, "No picture")
    return FileResponse(p, headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/instagram", dependencies=[Depends(user)])
def get_instagram(c=Depends(conn)):
    from . import social
    return social.status(c)


@app.post("/api/instagram/cookies")
def post_instagram_cookies():
    """Daf keeps no Instagram sign-in (social.py): an older app's Sign in to Instagram gets told so."""
    from . import social
    raise HTTPException(410, social.OFF)


@app.delete("/api/instagram/cookies", dependencies=[Depends(user)])
def delete_instagram_cookies(c=Depends(conn)):
    from . import social
    return social.forget(c)


# ---- AniList: the sign-in manga-track.py sets manga progress with (anilist.py) ----

@app.get("/api/anilist", dependencies=[Depends(user)])
def get_anilist():
    from . import anilist
    return anilist.status() | {"authorize": anilist.authorize_url()}


@app.put("/api/anilist", dependencies=[Depends(user)])
async def put_anilist(request: Request):
    """{client_id}: the API client made on AniList for Daf."""
    from . import anilist
    b = await _body(request)
    cid = str(b.get("client_id") or "").strip()
    if cid and not cid.isdigit():
        raise HTTPException(400, "AniList's client ids are numbers")
    anilist.set_client_id(cid)
    return anilist.status() | {"authorize": anilist.authorize_url()}


@app.post("/api/anilist/token", dependencies=[Depends(user)])
async def post_anilist_token(request: Request):
    from . import anilist
    b = await _body(request)
    try:
        return await asyncio.to_thread(anilist.save_token, b.get("access_token"), b.get("expires_in"))
    except Exception as e:  # noqa: BLE001 - AniList said no, or didn't answer
        raise HTTPException(400, f"AniList didn't take it: {e}")


@app.delete("/api/anilist", dependencies=[Depends(user)])
def delete_anilist():
    from . import anilist
    return anilist.forget()


@app.get("/anilist")
def anilist_callback():
    from . import anilist
    return HTMLResponse(anilist.CALLBACK_PAGE, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@app.get("/api/thumb/{name}", dependencies=[Depends(user_or_device)])
def get_thumb(name: str):
    """A saved page's picture, kept on the server (pages.keep_thumb). The name is its content's hash."""
    from . import pages
    if not re.match(r"^[0-9a-f]{16}\.jpg$", name) or not (pages.THUMBS / name).is_file():
        raise HTTPException(404, "No such picture")
    return FileResponse(pages.THUMBS / name, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable"})


@app.get("/api/health")
def health():
    from . import webcache
    return {"ok": True, "version": webcache.version()}


_app_files = {"key": None, "out": None}


@app.get("/api/app-files")
def app_files():
    """The web app's files (web/) with their hashes, for the apps' own copy: they start and show
    Daf with no network at all. No sign-in: the files are public anyway. Hashed again only when a
    file's time or size changes."""
    root = config.WEB_DIR
    paths = sorted(p for p in root.rglob("*") if p.is_file() and not any(x.startswith(".") for x in p.relative_to(root).parts))
    key = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in paths)
    if _app_files["key"] != key:
        files = [{"path": "/" + p.relative_to(root).as_posix(), "sha1": hashlib.sha1(p.read_bytes()).hexdigest(), "size": p.stat().st_size}
                 for p in paths]
        # /sw.js is served with its version and file list filled in (webcache.py): the apps fetch it
        # by its path, so the list names what that path serves, and their copy matches the live site.
        from . import webcache
        sw = webcache.sw_js().encode()
        files = [dict(f, sha1=hashlib.sha1(sw).hexdigest(), size=len(sw)) if f["path"] == "/sw.js" else f for f in files]
        version = hashlib.sha1("".join(f["path"] + f["sha1"] for f in files).encode()).hexdigest()[:16]
        _app_files.update(key=key, out={"version": version, "files": files})
    return _app_files["out"]


@app.get("/api/me")
def me(request: Request):
    signed = auth.check_cookie(request.cookies.get(auth.COOKIE))
    return {"signed_in": signed, "has_password": auth.has_password(), **({"user": auth.username()} if signed else {})}


@app.post("/api/login")
async def login(request: Request):
    ip = client_ip(request)
    if _throttled(ip):
        raise HTTPException(429, "Too many tries. Wait 15 minutes and try again.")
    body = await _body(request)
    if not auth.check_login(str(body.get("user", "")), str(body.get("password", ""))):
        _failed(ip)
        raise HTTPException(401, "That username or password isn't right")
    _fails.pop(ip, None)
    return set_session(JSONResponse({"ok": True}), request)


@app.post("/api/logout")
def logout():
    r = JSONResponse({"ok": True})
    r.delete_cookie(auth.COOKIE)
    return r


@app.post("/api/account", dependencies=[Depends(user)])
async def change_account(request: Request):
    """Change the username and/or password. Needs the current password; a new password signs
    out every other browser (this one gets a fresh cookie)."""
    ip = client_ip(request)
    if _throttled(ip):
        raise HTTPException(429, "Too many tries. Wait 15 minutes and try again.")
    b = await _body(request)
    if not auth.check_password(str(b.get("current", ""))):
        _failed(ip)
        raise HTTPException(403, "Your current password isn't right")   # not 401: that means "signed out" to the app
    new_user = str(b.get("user") or "").strip().lower()
    new_pw = str(b.get("password") or "")
    if new_user and not re.fullmatch(r"[a-z0-9._@-]{2,40}", new_user):
        raise HTTPException(400, "Usernames are 2 to 40 letters, numbers, dots, dashes or @")
    if new_pw and len(new_pw) < 10:
        raise HTTPException(400, "Make the new password at least 10 characters")
    if new_pw:
        auth.set_password(new_pw, user=new_user or None, rotate=True)
    elif new_user:
        auth.set_user(new_user)
    return set_session(JSONResponse({"ok": True, "user": auth.username(), "signed_out_others": bool(new_pw)}), request)


@app.post("/api/account/signout-others", dependencies=[Depends(user)])
def signout_others(request: Request):
    auth.sign_out_everywhere()
    return set_session(JSONResponse({"ok": True}), request)


def _freshness(c):
    rows = c.execute("SELECT name, ok, checked, last_data, detail FROM source_status").fetchall()
    out = {r["name"]: {"ok": bool(r["ok"]), "checked": r["checked"], "last": r["last_data"], "detail": r["detail"]} for r in rows}
    out["kindle"] = {"last": kindle.newest_by_origin(c)}
    return out


@app.get("/api/today", dependencies=[Depends(user)])
def get_today(d: str | None = None, c=Depends(conn)):
    s = config.load_settings()
    day = date.fromisoformat(d) if d else T.today(s)
    out = T.day_summary(c, day, s)
    out["today"] = T.today(s).isoformat()
    out["week"] = T.week(c, s)
    try:
        from . import edition
        out["edition"] = edition.summary(c, T.today(s))
    except Exception:  # noqa: BLE001 - the Edition must never cost Today its page
        out["edition"] = None
    try:
        from . import otherlibrary
        out["other_library"] = otherlibrary.name()        # its shelf's name in the navigation (otherlib.js)
    except Exception:  # noqa: BLE001
        out["other_library"] = None
    out["year30"] = T.grid(c, config.YEAR30_START, s)
    out["shabbat"] = T.is_shabbat_window(s)
    out["settings"] = s
    out["labels"] = config.SOURCE_LABELS
    out["fresh"] = _freshness(c)
    r = review.day_items(c, s)
    out["review"] = {"done": r["done"], "total": r["total"], "first": r["items"][0] if r["items"] else None, "streak": r["streak"],
                     "books": list(dict.fromkeys(i["title"] for i in r["items"] if i.get("title")))[:3]}
    out["nightstand"] = [_book_card(b) for b in library.nightstand(c, s)]
    out["nightstand_suggested"] = [] if out["nightstand"] else [_book_card(b) for b in library.suggest_nightstand(c)]
    out["offstand"] = _offstand(c, s)
    from . import stats
    out["on_this_day"] = jump.add(c, stats.on_this_day(c, s, limit=2))
    from . import cards as _cards
    out["cards_due"] = len(_cards.due(c, s))
    try:
        from . import hardcover
        out["hc_finished"] = hardcover.finished_on_kindle(c, s) if c.execute("SELECT 1 FROM kv WHERE k = 'hardcover'").fetchone() else []
    except Exception:  # noqa: BLE001 - Hardcover down must not break Today
        out["hc_finished"] = []
    st = stats.streaks(c, s)
    out["streak"] = {"goal": st["goal"], "any": st["any"]}
    out["goals"] = goals.summary(c, s, day if day <= T.today(s) else None)
    out["main"] = goals.main_of(out["goals"])
    out["courses"] = []
    if day == T.today(s):
        try:
            from . import courses
            out["courses"] = courses.due(c)       # each paced course's lecture for today
        except Exception:  # noqa: BLE001 - a course must never cost Today its page
            logging.getLogger("daf").exception("courses.due")
    recent = (T.today(s) - timedelta(days=3)).isoformat()
    out["milestones_new"] = [m for m in goals.milestones(c, s) if m["reached"] and m["reached"] >= recent]
    return out


def _book_card(b):
    b = dict(b)
    return {k: b.get(k) for k in ("id", "title", "author", "progress", "progress_note", "last_read", "audio_pct",
                                  "audio_note", "vault_path", "status", "kind", "url")} | {"has_cover": bool(b.get("calibre_path")), "vault_name": config.VAULT.name}


def _offstand(c, s):
    """A book read on the Kindle in the last 3 days that isn't on the nightstand."""
    ids = set(s.get("nightstand") or [])
    if not ids:
        return None
    import time as _t
    for r in c.execute("SELECT * FROM books WHERE kind = 'book' AND private = 0 AND last_read > ? ORDER BY last_read DESC",
                       (int(_t.time()) - 3 * 86400,)):
        if r["id"] not in ids and r["id"] not in (s.get("not_nightstand") or []):
            return _book_card(r)
    return None


@app.get("/api/year/{which}", dependencies=[Depends(user)])
def get_year(which: int, c=Depends(conn)):
    if which not in (29, 30):
        raise HTTPException(404, "Year 29 or 30")
    s = config.load_settings()
    return T.grid(c, config.YEAR30_START if which == 30 else config.YEAR29_START, s)


def _int(v, default=None):
    try:
        return int(v) if v not in (None, "") else default
    except (TypeError, ValueError):
        return default


@app.post("/api/paper", dependencies=[Depends(user)])
def post_paper(body=Depends(json_body), c=Depends(conn)):
    """Paper minutes: a line in the vault's reading log, read back at once. Only the paper log is
    read again here (not a whole sync, which waits for the sync thread and reaches every service),
    so the answer comes quickly and a retry from the offline queue can't add the line twice.
    {minutes, pages, from, to, book, note, date | shabbat}: with a book (its Daf id) the line names it
    and the book gets a paper copy on the Reading list; from and to are where I started and stopped,
    and give the pages; minutes left out are the pages at my pace on paper (paperbooks.pace)."""
    from . import paperbooks
    a, z = _int(body.get("from")), _int(body.get("to"))
    if (a is None) != (z is None):
        raise HTTPException(400, "Both pages, from and to")
    if a is not None and not (0 <= a <= z <= 9999):
        raise HTTPException(400, "The last page should come after the first")
    pages = _int(body.get("pages"), 0)
    if a is not None and not pages:
        pages = z - a
    if not 0 <= pages <= 2000:
        raise HTTPException(400, "Pages should be between 0 and 2000")
    minutes = _int(body.get("minutes"), 0)
    if not minutes and pages:
        minutes = max(1, round(pages * paperbooks.pace(c)))
    if not 1 <= minutes <= 720:
        raise HTTPException(400, "Minutes should be between 1 and 720")
    book = None
    if body.get("book"):
        book = c.execute("SELECT * FROM books WHERE id = ?", (str(body["book"]),)).fetchone()
        if not book:
            raise HTTPException(404, "No such book")
    s = config.load_settings()
    if body.get("shabbat"):
        day = T.last_shabbat(s)
    elif body.get("date"):
        try:
            day = date.fromisoformat(str(body["date"]))
        except ValueError:
            raise HTTPException(400, "date: YYYY-MM-DD")
    else:
        day = T.today(s)
    path = paper.append(day, minutes, str(body.get("note") or ""), pages=pages,
                        book=paper.book_text(book) if book else None, page_from=a, page_to=z)
    if book:
        paperbooks.set_copy(c, book["id"], True, reading=True)
        if z is not None:
            c.execute("UPDATE paper_copies SET total = ? WHERE book_id = ? AND total IS NOT NULL AND total < ?", (z, book["id"], z))
    try:
        paper.import_entries(c, T.tz_of(s))
    except Exception as e:  # noqa: BLE001 - the line is in the vault; the next sync reads it
        log.warning("paper log after append: %s", e)
    return {"ok": True, "date": day.isoformat(), "note": str(path.relative_to(config.VAULT)), "minutes": minutes, "pages": pages,
            "paper": paperbooks.info(c, book["id"]) if book else None}


@app.get("/api/onpaper", dependencies=[Depends(user)])
def get_onpaper(private: int = 0, c=Depends(conn)):
    """On paper: the paper copies I'm reading now, with where I stopped, and the rest of them; my pace on paper."""
    from . import paperbooks
    paperbooks.seed(c)
    out = paperbooks.listing(c, _book_card)
    if not private:
        out["reading"] = [b for b in out["reading"] if not b["private"]]
        out["shelf"] = [b for b in out["shelf"] if not b["private"]]
    return out


@app.put("/api/books/{book_id}/paper", dependencies=[Depends(user)])
def put_book_paper(book_id: str, body=Depends(json_body), c=Depends(conn)):
    """A book's paper copy: {on, reading?, total?, finished?} → {paper: … | null}."""
    from . import paperbooks
    total = body.get("total")
    if total is not None:
        total = _int(total, -1)
        if not 0 <= total <= 9999:
            raise HTTPException(400, "Pages should be a number")
    try:
        return {"paper": paperbooks.set_copy(c, book_id, bool(body.get("on", True)),
                                             reading=body.get("reading"), total=total, finished=body.get("finished"))}
    except KeyError:
        raise HTTPException(404, "No such book")


@app.get("/api/recovery", dependencies=[Depends(user)])
def get_recovery(c=Depends(conn)):
    """The Recovery page: the Big Book by its chapters, the Step 10 and 11 readings, prayers, the other A.A. books."""
    from . import recovery
    return recovery.page(c, config.load_settings())


@app.get("/api/goals", dependencies=[Depends(user)])
def get_goals(c=Depends(conn)):
    s = config.load_settings()
    return _goals_out(c, s)


def _goals_out(c, s):
    t = T.today(s)
    every = goals.all_goals(s)
    cache = {}
    return {"today": t.isoformat(), "goals": [goals.progress(c, s, g, t, cache) | {"history": g["history"]} for g in every],
            "kinds": {k: {"label": v["label"], "unit": v["unit"], "periods": [{"id": p, "words": goals.period_words(p, t)[0]} for p in v["periods"]],
                          "default": v["default"], "range": v["range"]} for k, v in goals.KINDS.items()},
            "presets": goals.PRESETS, "pace": goals.pace(c, s), "milestones": goals.milestones(c, s),
            "minutes_day": goals.minutes_day(s, t)}


@app.put("/api/goals", dependencies=[Depends(user)])
async def put_goals(request: Request, c=Depends(conn)):
    body = await _body(request)
    s = config.load_settings()
    incoming = body.get("goals")
    if body.get("preset"):
        p = goals.PRESETS.get(body["preset"])
        if not p:
            raise HTTPException(400, "No such preset")
        first = next(iter(p["goals"]))
        incoming = [{"id": gid, **v, "main": gid == first} for gid, v in p["goals"].items()]
    if not isinstance(incoming, list):
        raise HTTPException(400, "goals: a list")
    _, saved = goals.save(s, incoming, T.today(s))
    s["goals"] = saved
    config.save_settings(s)
    return _goals_out(c, config.load_settings())


@app.get("/api/sources", dependencies=[Depends(user)])
def get_sources(c=Depends(conn)):
    return {"checks": checks.run_all(c)}


@app.post("/api/sync", dependencies=[Depends(user)])
def post_sync():
    return sync.run()


@app.get("/api/settings", dependencies=[Depends(user)])
def get_settings():
    return config.load_settings()


@app.put("/api/settings", dependencies=[Depends(user)])
async def put_settings(request: Request):
    body = await request.json()
    s = config.load_settings()
    if isinstance(body.get("home_tz"), str):
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo(body["home_tz"])
            s["home_tz"] = body["home_tz"]
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "Unknown time zone")
    for k, v in (body.get("count") or {}).items():
        if k in s["count"] and k != "podcast":
            s["count"][k] = bool(v)
    if isinstance(body.get("review_size"), int) and 1 <= body["review_size"] <= 20:
        s["review_size"] = body["review_size"]
    if isinstance(body.get("tts_voice"), str) and len(body["tts_voice"]) < 40:
        s["tts_voice"] = body["tts_voice"]
    if isinstance(body.get("tts_speed"), (int, float)) and 0.5 <= body["tts_speed"] <= 2:
        s["tts_speed"] = float(body["tts_speed"])
    if isinstance(body.get("feed_expire_days"), int) and 3 <= body["feed_expire_days"] <= 3650:
        s["feed_expire_days"] = body["feed_expire_days"]
    for k in ("hc_progress", "hc_autostart"):
        if isinstance(body.get(k), bool):
            s[k] = body[k]
    if isinstance(body.get("nav_pins"), list) and all(isinstance(x, str) and len(x) < 40 for x in body["nav_pins"]):
        s["nav_pins"] = body["nav_pins"][:20]                             # Preferences → Sidebar
    if isinstance(body.get("feed_pins"), list) and all(isinstance(x, str) and len(x) < 100 for x in body["feed_pins"]):
        s["feed_pins"] = list(dict.fromkeys(body["feed_pins"]))[:40]      # pinned under Feed: "folder:Name", "feed/12"
    if "feed_pins_hide_empty" in body:
        s["feed_pins_hide_empty"] = bool(body["feed_pins_hide_empty"])
    if isinstance(body.get("podcasts"), dict) and isinstance(body["podcasts"].get("transcribe"), bool):
        s["podcasts"] = {"transcribe": body["podcasts"]["transcribe"]}      # Preferences → Podcasts (episodes.py)
    if isinstance(body.get("cards_per_day"), int) and 0 <= body["cards_per_day"] <= 30:
        s["cards_per_day"] = body["cards_per_day"]
    if isinstance(body.get("appearance"), dict):
        s["appearance"] = config.clean_appearance(body["appearance"])
    config.save_settings(s)
    return s


# ---- Preferences: AI, the morning email, keys, feedback, imports ----------------

@app.get("/api/ai", dependencies=[Depends(user)])
def get_ai():
    return ai.public()


@app.put("/api/ai", dependencies=[Depends(user)])
async def put_ai(request: Request):
    """{auto_summary?, model?, prompts?: {name: text}, questions?, book_questions?}: a prompt left empty
    or the same as Daf's own goes back to Daf's own."""
    body = await _body(request)
    s = config.load_settings()
    cur = ai.settings(s)
    for k in ("auto_summary", "auto_tags", "model", "questions", "book_questions"):
        if k in body:
            cur[k] = body[k]
    if isinstance(body.get("prompts"), dict):
        cur["prompts"] = {**cur["prompts"], **body["prompts"]}
        cur["prompts"] = {k: v for k, v in cur["prompts"].items() if isinstance(v, str) and v.strip()}
    s["ai"] = ai.clean(cur)
    config.save_settings(s)
    return ai.public(s)


@app.get("/api/digest", dependencies=[Depends(user)])
def get_digest(c=Depends(conn)):
    s = config.load_settings()
    d = digest.build(c, s)
    return {"digest": digest.clean(s.get("digest")), "configured": digest.configured(), "last": digest.status(c),
            "now": {"new": len(d["new"]), "feed": d["feed"]["count"]}}


@app.put("/api/digest", dependencies=[Depends(user)])
async def put_digest(request: Request):
    body = await _body(request)
    s = config.load_settings()
    s["digest"] = digest.clean({**digest.clean(s.get("digest")), **{k: v for k, v in body.items() if k in ("on", "hour", "feed", "from")}})
    config.save_settings(s)
    return {"digest": s["digest"]}


@app.get("/api/digest/preview", dependencies=[Depends(user)])
def get_digest_preview(c=Depends(conn)):
    """The email as it would go now, to look at."""
    s = config.load_settings()
    subject, body, _ = digest.render(digest.build(c, s), s)
    import html as H
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>{H.escape(subject)}</title>"
                        f"<body style='margin:0'>{body}</body>")


@app.post("/api/digest/send", dependencies=[Depends(user)])
def post_digest_send(c=Depends(conn)):
    try:
        return digest.send(c, config.load_settings(), force=True)
    except Exception as e:  # noqa: BLE001 - the Bridge said no
        raise HTTPException(502, f"The email didn't go: {e}")


@app.get("/api/edition", dependencies=[Depends(user)])
def get_edition(day: str | None = None, c=Depends(conn)):
    """The Edition (edition.py): a day's pieces with what you've done with them, and the days that have one."""
    from . import edition
    s = config.load_settings()
    return edition.public(c, date.fromisoformat(day) if day else T.today(s))


@app.post("/api/edition/build", dependencies=[Depends(user)])
async def post_edition_build(request: Request):
    from . import edition
    body = await _body(request)
    day = date.fromisoformat(body["day"]) if body.get("day") else None
    return {"building": edition.build_now(day) or edition.is_building()}


@app.post("/api/edition/kindle", dependencies=[Depends(user)])
def post_edition_kindle(body=Depends(json_body)):
    from . import edition
    try:
        return edition.send_kindle(date.fromisoformat(body["day"]) if body.get("day") else None)
    except ValueError as e:
        raise HTTPException(400, str(e))


def listen_device(token: str, c=Depends(conn)):
    """The Edition's podcast feed and its files (edition_audio.py): the token in the address is the
    "listen" device's, so a podcast app needs no sign-in. Any other address simply isn't there."""
    from . import edition_audio
    if auth.check_device(c, token) != edition_audio.DEVICE:
        raise HTTPException(404, "Not here")
    return token


NO_STORE = {"Cache-Control": "private, no-store"}      # one listener's episodes: never kept by the tunnel's cache


@app.api_route("/api/edition/listen/{token}/feed.xml", methods=["GET", "HEAD"])
def get_listen_feed(token=Depends(listen_device)):
    from . import edition_audio
    return Response(edition_audio.feed(token), media_type="application/rss+xml; charset=utf-8", headers=NO_STORE)


@app.api_route("/api/edition/listen/{token}/{name}", methods=["GET", "HEAD"])
def get_listen_file(name: str, token=Depends(listen_device)):
    """An episode (<key>.mp3), its chapters (<key>.chapters.json) or its transcript (<key>.transcript.json)."""
    from . import edition_audio
    kind, x = edition_audio.file_for(name)
    if kind == "mp3":
        return FileResponse(x, media_type="audio/mpeg", headers=NO_STORE)
    if kind == "json":
        return JSONResponse(x, headers=NO_STORE)
    raise HTTPException(404, "Not here")


@app.post("/api/edition/vote", dependencies=[Depends(user)])
async def post_edition_vote(request: Request, c=Depends(conn)):
    from . import edition
    body = await _body(request)
    doc_id, v = str(body.get("id") or ""), body.get("vote")
    if not doc_id or v not in (-1, 0, 1):
        raise HTTPException(400, "id and vote (-1, 0 or 1)")
    edition.vote(c, doc_id, v)
    c.commit()
    return {"id": doc_id, "vote": v}


@app.get("/api/edition/taste", dependencies=[Depends(user)])
def get_edition_taste(c=Depends(conn)):
    from . import edition
    return edition.taste_page(c)


@app.put("/api/edition/settings", dependencies=[Depends(user)])
async def put_edition_settings(request: Request):
    """The Taste page's controls: the mix, a topic's or a source's more / less / mute, a topic added or removed."""
    from . import edition
    body = await _body(request)
    try:
        if isinstance(body.get("topic_add"), dict):       # {"name", "words"?}: one of your own; without words the model is asked for some
            await run_in_threadpool(edition.add_topic, body["topic_add"].get("name"), body["topic_add"].get("words"))
        if isinstance(body.get("topic_remove"), str):     # a name: off the list, and out of "Name them again"
            edition.remove_topic(body["topic_remove"])
    except ValueError as ex:
        raise HTTPException(400, str(ex))
    e = edition.settings()
    changes = {k: v for k, v in body.items() if k in edition.DEFAULTS and k not in edition.OWN}
    if isinstance(body.get("topic"), dict):           # {"name", "adj"}
        name, adj = str(body["topic"].get("name") or ""), body["topic"].get("adj") or ""
        if adj not in edition.ADJ:
            raise HTTPException(400, "adj")
        changes["topics"] = [dict(t, adj=adj) if t["name"] == name else t for t in e["topics"]]
    if isinstance(body.get("source"), dict):          # {"name", "adj"}; "" takes it back
        name, adj = str(body["source"].get("name") or "")[:200], body["source"].get("adj") or ""
        if not name or adj not in edition.ADJ:
            raise HTTPException(400, "source")
        src = dict(e["sources"])
        if adj:
            src[name] = adj
        else:
            src.pop(name, None)
        changes["sources"] = src
    if isinstance(body.get("desk"), dict):            # {"key", "at_least"}: a news desk's row in the Mix
        try:
            edition.set_desk(str(body["desk"].get("key") or ""), int(body["desk"].get("at_least", 1)))
        except (TypeError, ValueError):
            raise HTTPException(400, "desk")
    e = edition.save(changes)
    return {"settings": dict({k: v for k, v in e.items() if k not in edition.OWN}, desks=edition.desks_brief(e))}


@app.post("/api/edition/topics", dependencies=[Depends(user)])
def post_edition_topics():
    """Name the topics again from the taste as it is now (the model)."""
    from . import edition
    try:
        return {"topics": edition.seed_topics()}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, str(e)[:300])


KEY_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,29}$")


TIP_ID = re.compile(r"^[a-z0-9-]{1,48}$")


def _tips(s):
    """Preferences → Tips: which feature tips you've seen, the newest What's new item you've read,
    and whether tips show at all. Kept on the server, so a tip seen on the Mac doesn't come back on
    the phone."""
    t = s.get("tips") if isinstance(s.get("tips"), dict) else {}
    seen = t.get("seen") if isinstance(t.get("seen"), dict) else {}
    return {"off": t.get("off") is True,
            "seen": {k: v for k, v in seen.items() if TIP_ID.match(str(k)) and isinstance(v, int)},
            "news": t["news"] if isinstance(t.get("news"), str) and TIP_ID.match(t["news"]) else ""}


@app.get("/api/tips", dependencies=[Depends(user)])
def get_tips():
    return _tips(config.load_settings())


@app.post("/api/tips", dependencies=[Depends(user)])
def post_tips(body=Depends(json_body)):
    """{seen: id} a tip done with, {news: id} What's new read up to there, {off: bool}, {reset: true}."""
    s = config.load_settings()
    t = _tips(s)
    if isinstance(body.get("seen"), str) and TIP_ID.match(body["seen"]):
        t["seen"][body["seen"]] = int(time.time())
    if isinstance(body.get("news"), str) and TIP_ID.match(body["news"]):
        t["news"] = body["news"]
    if isinstance(body.get("off"), bool):
        t["off"] = body["off"]
    if body.get("reset") is True:
        t["seen"] = {}
    s["tips"] = t
    config.save_settings(s)
    return t


@app.put("/api/keys", dependencies=[Depends(user)])
async def put_keys(request: Request):
    """{keys: {scope: {action: key}}}: the shortcuts changed from Daf's (web/keys.js knows the rest).
    A key is what the browser calls it (e.key): "d", "D" for Shift D, "ArrowLeft"; "" turns one off."""
    body = await _body(request)
    keys = body.get("keys")
    if not isinstance(keys, dict):
        raise HTTPException(400, "keys: {scope: {action: key}}")
    out = {}
    for scope, acts in list(keys.items())[:12]:
        if KEY_NAME.match(str(scope)) and isinstance(acts, dict):
            out[scope] = {a: k for a, k in list(acts.items())[:60] if KEY_NAME.match(str(a)) and isinstance(k, str) and len(k) <= 16}
    s = config.load_settings()
    s["keys"] = {k: v for k, v in out.items() if v}
    config.save_settings(s)
    return {"keys": s["keys"]}


@app.post("/api/feedback", dependencies=[Depends(user)])
def post_feedback(body=Depends(json_body), c=Depends(conn)):
    """{text, ctx: {route, title, device, app, size, theme, online, errors}}. GitHub can take a while:
    a plain def, so it waits on a worker thread."""
    try:
        return feedback.send(c, body.get("text"), body.get("ctx"))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/feedback", dependencies=[Depends(user)])
def get_feedback(c=Depends(conn)):
    return {"feedback": feedback.recent(c)}


@app.post("/api/import", dependencies=[Depends(user)])
async def post_import(request: Request, name: str = "", c=Depends(conn)):
    """The export file as the body (?name= its file name). Answers what's in it; nothing happens
    until /start."""
    data = await request.body()
    try:
        return await run_in_threadpool(imports.create, c, name, data)     # a big export takes a moment to read
    except imports.NotAnExport as e:
        raise HTTPException(400, str(e))


@app.get("/api/imports", dependencies=[Depends(user)])
def get_imports(c=Depends(conn)):
    return {"imports": imports.listing(c), "labels": imports.LABELS}


@app.get("/api/import/{iid}", dependencies=[Depends(user)])
def get_import(iid: str, c=Depends(conn)):
    r = imports.get(c, iid)
    if not r:
        raise HTTPException(404, "Not found")
    return r


@app.post("/api/import/{iid}/start", dependencies=[Depends(user)])
async def post_import_start(iid: str, request: Request, c=Depends(conn)):
    """{archived: bring the read ones too, folders: feeds into their folders}."""
    try:
        imports.start(c, iid, await _body(request))
    except KeyError:
        raise HTTPException(404, "Not found")
    return imports.get(c, iid)


@app.post("/api/import/{iid}/stop", dependencies=[Depends(user)])
def post_import_stop(iid: str, c=Depends(conn)):
    imports.stop(c, iid)
    return imports.get(c, iid)


@app.delete("/api/import/{iid}", dependencies=[Depends(user)])
def delete_import(iid: str, c=Depends(conn)):
    c.execute("DELETE FROM imports WHERE id = ? AND state != 'running'", (iid,))
    return {"ok": True}


# ---- review, highlights, books, notes ------------------------------------------

@app.get("/api/review", dependencies=[Depends(user)])
def get_review(day: str = "", c=Depends(conn)):
    """Today's review, or (day=YYYY-MM-DD, up to a week ahead) a coming day's, built now so the apps
    can keep it for reading offline; that day then shows the same highlights."""
    s = config.load_settings()
    d = None
    if day:
        try:
            d = date.fromisoformat(day)
        except ValueError:
            raise HTTPException(400, "day: YYYY-MM-DD")
        t = T.today(s)
        if not (t - timedelta(days=7) <= d <= t + timedelta(days=7)):
            raise HTTPException(400, "Within a week of today")
    out = review.day_items(c, s, d)
    jump.add(c, out["items"])
    return out


@app.get("/api/review/themed", dependencies=[Depends(user)])
def get_review_themed(tag: str = "", fav: int = 0, source: str = "", color: str = "", q: str = "", n: int = 10, book: str = "", c=Depends(conn)):
    """A review of some highlights by theme (a tag, favorites, a color), apart from the daily five,
    like Readwise's themed reviews. Long enough to be worth reviewing, never private, shuffled."""
    import random
    where, args = _hl_filter(q, book, 0, source, color, tag, fav)
    rows = [r for r in _hl_rows(c, where + " AND length(h.text) >= 20 AND COALESCE(s.status, '') != 'never'", args)]
    random.shuffle(rows)
    items = [{"id": r["id"], "text": r["text"], "note": r["note"], "user_note": r["user_note"], "book_id": r["book_id"],
              "title": r["book_title"], "author": r["book_author"], "kind": r["kind"], "source": r["source"], "chapter": r["chapter"],
              "page": r["page"], "created": r["created"], "reviews": 0, "action": None, "color": r["color"], "pos": r["pos"],
              "tags": r["tags"], "fav": bool(r["fav"]), "open": r["open"]} for r in rows[:max(1, min(30, n))]]
    bt = c.execute("SELECT title FROM books WHERE id = ? AND private = 0", (book,)).fetchone() if book else None
    return {"items": items, "total": len(rows),
            "theme": ("#" + tag) if tag else "Favorites" if fav else color.capitalize() if color else bt[0].split(":")[0] if bt else "These highlights"}


@app.post("/api/review/{hl_id}", dependencies=[Depends(user)])
async def post_review(hl_id: str, request: Request, c=Depends(conn)):
    body = await request.json()
    action = body.get("action")
    if action not in ("keep", "less", "note", "later", "never", "back"):
        raise HTTPException(400, "Unknown action")
    s = config.load_settings()
    out = review.act(c, s, hl_id, action, note=body.get("note") if action == "note" else None, day=_day_of(body.get("at"), s))
    if action == "note":
        b = c.execute("SELECT book_id FROM highlights WHERE id = ?", (hl_id,)).fetchone()
        out["vault"] = vaultnotes.write_for(c, s, b[0]) if b and b[0] else "no book"
    return out


def _day_of(at, s):
    """The local day of `at` (epoch seconds) when it's within the last week: what was done offline
    counts on the day it was done."""
    try:
        at = int(at)
    except (TypeError, ValueError):
        return None
    if not (time.time() - 7 * 86400 <= at <= time.time() + 60):
        return None
    return datetime.fromtimestamp(at, T.tz_of(s)).date()


def _hl_rows(c, where="", args=(), order="COALESCE(h.created, 0) DESC"):
    return jump.add(c, [dict(r) for r in c.execute(
        "SELECT h.id, h.book_id, h.source, h.text, h.note, h.chapter, h.page, h.created, h.pos, h.color, s.user_note, s.status AS r_status, "
        "s.due, s.tags, s.fav, (SELECT COUNT(*) FROM cards c WHERE c.hl_id = h.id) AS cards, b.title AS book_title, b.author AS book_author, b.private, b.kind, b.vault_path, b.calibre_path "
        "FROM highlights h LEFT JOIN books b ON b.id = h.book_id LEFT JOIN review_state s ON s.hl_id = h.id "
        "WHERE h.deleted = 0 " + where + " ORDER BY " + order, args)])


HL_SOURCES = {"kindle": "h.source = 'kindle'", "daf": "h.source IN ('epub', 'daf')", "articles": "b.kind = 'article'",
              "audio": "h.source IN ('audiobookshelf', 'clip')", "paper": "h.source = 'paper'",
              "readwise": "h.source = 'readwise'", "calibre": "h.source = 'calibre'"}


def _hl_filter(q="", book="", private=0, source="", color="", tag="", fav=0):
    where, args = "", []
    if not private:
        where += " AND COALESCE(b.private, 0) = 0"
    if book:
        where += " AND h.book_id = ?"
        args.append(book)
    if source in HL_SOURCES:
        where += " AND " + HL_SOURCES[source]
    if color in reader.COLORS:
        where += " AND COALESCE(h.color, 'yellow') = ?"
        args.append(color)
    if tag:
        where += " AND s.tags LIKE ?"
        args.append('%"' + tag.replace('"', "") + '"%')
    if fav:
        where += " AND s.fav = 1"
    if q:
        where += " AND (h.text LIKE ? OR h.note LIKE ? OR s.user_note LIKE ? OR b.title LIKE ? OR b.author LIKE ? OR s.tags LIKE ?)"
        args += [f"%{q}%"] * 6
    return where, args


@app.get("/api/highlights", dependencies=[Depends(user)])
def get_highlights(q: str = "", book: str = "", private: int = 0, source: str = "", color: str = "", tag: str = "", fav: int = 0,
                   sort: str = "recent", c=Depends(conn)):
    where, args = _hl_filter(q, book, private, source, color, tag, fav)
    rows = _hl_rows(c, where, args, "COALESCE(h.created, 0) ASC" if sort == "oldest" else "COALESCE(h.created, 0) DESC")
    groups = {}
    for r in rows:
        g = groups.setdefault(r["book_id"], {"book_id": r["book_id"], "title": r["book_title"], "author": r["book_author"],
                                             "vault_path": r["vault_path"], "vault_name": config.VAULT.name, "kind": r["kind"], "has_cover": bool(r["calibre_path"]),
                                             "items": [], "latest": 0, "notes": 0})
        g["items"].append(r)
        g["latest"] = max(g["latest"], r["created"] or 0)
        g["notes"] += 1 if (r["user_note"] or r["note"]) else 0
    gl = list(groups.values())
    if sort == "book":
        gl.sort(key=lambda g: (g["title"] or "").lower())
        for g in gl:
            g["items"].sort(key=lambda r: r["order"])
    elif sort == "oldest":
        gl.sort(key=lambda g: min(r["created"] or 0 for r in g["items"]))
    else:
        gl.sort(key=lambda g: -g["latest"])
    return {"count": len(rows), "books": len(gl), "notes": sum(g["notes"] for g in gl), "groups": gl,
            "tags": review.all_tags(c), "sources": [k for k in HL_SOURCES]}


@app.get("/api/highlights/tags", dependencies=[Depends(user)])
def get_highlight_tags(c=Depends(conn)):
    return {"tags": review.all_tags(c)}


@app.get("/api/cards/export", dependencies=[Depends(user)])
def export_cards(c=Depends(conn)):
    """Every flashcard as an Anki import file: tab-separated, cloze cards as {{c1::…}},
    question-and-answer cards as front and back, the book in a third column and as a tag."""
    import io
    rows = c.execute("SELECT c.kind, c.front, c.back, b.title, b.private FROM cards c JOIN highlights h ON h.id = c.hl_id "
                     "LEFT JOIN books b ON b.id = h.book_id WHERE h.deleted = 0 ORDER BY c.created").fetchall()
    buf = io.StringIO()
    buf.write("#separator:tab\n#html:false\n#notetype column:1\n#tags column:5\n")
    clean = lambda x: " ".join(str(x or "").split())
    for kind, front, back, title, private in rows:
        source = "" if private else (title or "").split(":")[0]
        tag = "daf " + ("daf::" + re.sub(r"[^\w-]+", "_", source)[:60] if source else "")
        if kind == "cloze":
            n = [0]
            def cz(m):
                n[0] += 1
                return "{{c%d::%s}}" % (n[0], m.group(1))
            buf.write("\t".join(["Cloze", clean(re.sub(r"\{\{(.+?)\}\}", cz, front)), "", clean(source), tag.strip()]) + "\n")
        else:
            buf.write("\t".join(["Basic", clean(front), clean(back), clean(source), tag.strip()]) + "\n")
    name = "daf-flashcards-" + datetime.now().strftime("%Y-%m-%d") + ".txt"
    return Response(buf.getvalue(), media_type="text/plain; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/highlights/export", dependencies=[Depends(user)])
def export_highlights(fmt: str = "md", q: str = "", book: str = "", private: int = 0, source: str = "", color: str = "", tag: str = "",
                      fav: int = 0, c=Depends(conn)):
    """The filtered highlights as Markdown (grouped by book, in reading order), CSV or JSON."""
    import csv
    import io
    import json as _json
    where, args = _hl_filter(q, book, private, source, color, tag, fav)
    rows = _hl_rows(c, where, args)
    stamp = datetime.now().strftime("%Y-%m-%d")
    name = "daf-highlights-" + stamp
    if fmt == "json":
        keep = ("id", "book_title", "book_author", "text", "note", "user_note", "chapter", "page", "source", "color", "tags", "created")
        body = _json.dumps([{k: r.get(k) for k in keep} for r in rows], ensure_ascii=False, indent=1)
        media_type, ext = "application/json", "json"
    elif fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Highlight", "Title", "Author", "Note", "Chapter", "Page", "Source", "Color", "Tags", "Date"])
        for r in rows:
            w.writerow([r["text"], r["book_title"], r["book_author"], "\n".join(x for x in (r["note"], r["user_note"]) if x), r["chapter"] or "",
                        r["page"] or "", r["source"], r["color"] or "yellow", " ".join(r["tags"]),
                        datetime.fromtimestamp(r["created"]).strftime("%Y-%m-%d") if r["created"] else ""])
        body, media_type, ext = buf.getvalue(), "text/csv", "csv"
    else:
        by = {}
        for r in rows:
            by.setdefault(r["book_id"], []).append(r)
        out = []
        for _, items in sorted(by.items(), key=lambda kv: (kv[1][0]["book_title"] or "").lower()):
            items.sort(key=lambda r: r["order"])
            h = items[0]
            out += [f"## {h['book_title'] or 'Untitled'}" + (f" — {h['book_author']}" if h["book_author"] else ""), ""]
            chapter = None
            for r in items:
                if r["chapter"] and r["chapter"] != chapter:
                    chapter = r["chapter"]
                    out += [f"### {chapter}", ""]
                out += ["\n".join("> " + line for line in (r["text"] or "").strip().splitlines())]
                meta = [f"p. {r['page']}" if r["page"] else "", " ".join("#" + t for t in r["tags"])]
                if any(meta):
                    out += ["", " · ".join(m for m in meta if m)]
                for n in (r["note"], r["user_note"]):
                    if n:
                        out += ["", "**Note:** " + n.strip()]
                out += [""]
        body, media_type, ext = "\n".join(out), "text/markdown", "md"
        if book and rows:
            name = re.sub(r"[^\w\- ]+", "", rows[0]["book_title"] or "highlights")[:60].strip() + " highlights"
    return Response(body, media_type=media_type + "; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=\"daf-highlights.{ext}\"; filename*=UTF-8''{_urlq(name + '.' + ext)}"})


@app.put("/api/highlights/{hl_id}/tags", dependencies=[Depends(user)])
async def put_tags(hl_id: str, request: Request, c=Depends(conn)):
    b = await _body(request)
    tags = b.get("tags")
    if not isinstance(tags, list):
        raise HTTPException(400, "tags: a list")
    tags = review.set_tags(c, hl_id, tags)
    h = c.execute("SELECT book_id, source FROM highlights WHERE id = ?", (hl_id,)).fetchone()
    if h and h[0]:
        s = config.load_settings()
        try:
            vaultnotes.write_for(c, s, h[0])
        except Exception as e:  # noqa: BLE001
            log.warning("vault note after tags: %s", e)
    return {"tags": tags, "all": review.all_tags(c)}


@app.put("/api/highlights/{hl_id}/fav", dependencies=[Depends(user)])
async def put_fav(hl_id: str, request: Request, c=Depends(conn)):
    b = await _body(request)
    review.set_fav(c, hl_id, bool(b.get("fav")))
    return {"ok": True}


@app.put("/api/highlights/{hl_id}/note", dependencies=[Depends(user)])
async def put_note(hl_id: str, request: Request, c=Depends(conn)):
    body = await request.json()
    s = config.load_settings()
    review.set_note(c, hl_id, str(body.get("note") or ""))
    b = c.execute("SELECT book_id, source FROM highlights WHERE id = ?", (hl_id,)).fetchone()
    if not b or not b[0]:
        return {"ok": True, "vault": "no book"}
    return {"ok": True, "vault": vaultnotes.write_for(c, s, b[0])}


@app.get("/api/books", dependencies=[Depends(user)])
def get_books(private: int = 0, c=Depends(conn)):
    s = config.load_settings()
    stand = library.nightstand(c, s)
    ids = {b["id"] for b in stand}
    readable = ebooks.readable_ids(c)
    hl = {r[0]: r[1] for r in c.execute("SELECT book_id, COUNT(*) FROM highlights WHERE deleted = 0 GROUP BY book_id")}
    # Manga volumes read on the Kindle are on the Manga page, by series, not here one by one.
    reading = [dict(r) for r in c.execute(
        "SELECT * FROM books WHERE kind = 'book' AND (status = 'reading' OR last_read IS NOT NULL OR audio_pct IS NOT NULL) "
        "AND id NOT IN (SELECT book_id FROM manga_books) "
        + ("" if private else "AND private = 0 ") + "ORDER BY COALESCE(last_read, 0) DESC")]
    out = []
    for b in reading:
        if b["id"] in ids:
            continue
        card = _book_card(b)
        card["highlights"] = hl.get(b["id"], 0)
        out.append(card)
    stand_cards = []
    for b in stand:
        card = _book_card(b)
        card["highlights"] = hl.get(b["id"], 0)
        card["readable"] = b["id"] in readable
        stand_cards.append(card)
    for card in out:
        card["readable"] = card["id"] in readable
    from . import paperbooks
    paperbooks.seed(c)
    onp = paperbooks.listing(c, _book_card)
    return {"paper": [b for b in onp["reading"] if private or not b["private"]],
            "paper_count": len(onp["reading"]) + len(onp["shelf"]), "nightstand": stand_cards, "suggested": [] if stand else [_book_card(b) | {"readable": b["id"] in readable} for b in library.suggest_nightstand(c)],
            "others": out, "marked_reading": sum(1 for b in reading if b["status"] == "reading"),
            "manga": c.execute("SELECT COUNT(DISTINCT series) FROM manga_books").fetchone()[0]}


# ---- All books (#catalog): the Calibre library as a spreadsheet (catalog.py) ----------------
@app.get("/api/catalog", dependencies=[Depends(user)])
def get_catalog(q: str = "", sort: str = "added", desc: int = 1, private: int = 0, facets: int = 0, then: str = "", highlight: int = 0, c=Depends(conn)):
    """Every Calibre book with Daf's side (status, progress, highlights, shelves), searched the way
    Calibre searches (q), sorted by any column, then by others where those are the same (then=key:1,key:0).
    facets=1 adds the values to filter by, with counts."""
    return catalog.view(c, q, sort, bool(desc), bool(private), bool(facets), then, bool(highlight))


@app.get("/api/catalog/export", dependencies=[Depends(user)])
def export_catalog(q: str = "", sort: str = "added", desc: int = 1, private: int = 0, cols: str = "", then: str = "", c=Depends(conn)):
    """What the page shows, as CSV: its search, its order and its columns (cols=title,authors,…)."""
    r = catalog.view(c, q, sort, bool(desc), bool(private), then=then)
    if r["error"]:
        raise HTTPException(400, r["error"])
    import datetime as _dt
    name = f"daf-books-{_dt.date.today().isoformat()}.csv"
    return Response(catalog.to_csv(r, [k for k in cols.split(",") if k]), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.put("/api/catalog/views", dependencies=[Depends(user)])
def put_catalog_views(b=Depends(json_body)):
    """The saved views, all of them at once: [{name, q, sort, desc, cols, widths}]."""
    if not isinstance(b, dict) or not isinstance(b.get("views"), list):
        raise HTTPException(400, "views: a list")
    s = config.load_settings()
    s["catalog_views"] = catalog.clean_views(b["views"])
    config.save_settings(s)
    return {"views": s["catalog_views"]}


@app.put("/api/catalog/marks", dependencies=[Depends(user)])
def put_catalog_marks(b=Depends(json_body)):
    """Calibre's Mark books: {add: [ids], remove: [ids], clear: true}. Kept in Daf's settings, so the
    marks are the same on every device; marked:true finds them."""
    b = b if isinstance(b, dict) else {}
    s = config.load_settings()
    marks = [] if b.get("clear") else catalog.marked(s)
    rem = {int(i) for i in b.get("remove") or [] if str(i).isdigit()}
    marks = [i for i in marks if i not in rem]
    for i in b.get("add") or []:
        if str(i).isdigit() and int(i) not in marks:
            marks.append(int(i))
    s["catalog_marks"] = marks[-5000:]
    config.save_settings(s)
    return {"marks": s["catalog_marks"]}


# ---- Editing Calibre from Daf: every change goes through Calibre itself (calibrewrite.py) ----
BOOK_FORMATS = {"EPUB", "KEPUB", "AZW3", "AZW", "MOBI", "KFX", "PDF", "FB2", "CBZ", "CBR", "CB7", "TXT", "RTF", "DOCX", "HTML", "HTMLZ", "DJVU", "LIT", "ODT"}
CONVERT_TO = ["EPUB", "AZW3", "KEPUB", "MOBI", "PDF"]
CONVERT_FROM = ["EPUB", "AZW3", "MOBI", "KEPUB", "KFX", "FB2", "DOCX", "PDF"]     # a book's best file to convert from, in order


def _calibre(ops, timeout=120):
    from . import calibrewrite
    try:
        return calibrewrite.run(ops, timeout)
    except calibrewrite.CalibreError as e:
        raise HTTPException(400, str(e))


def _edit_fields(f, custom_keys):
    """What the Edit sheet sent → Calibre's fields, checked."""
    if not isinstance(f, dict):
        raise HTTPException(400, "fields: an object")
    out = {}
    for k, v in f.items():
        if k == "title":
            if not str(v or "").strip():
                raise HTTPException(400, "A book needs a title")
            out["title"] = str(v).strip()[:500]
        elif k == "authors":
            names = v if isinstance(v, list) else str(v or "").split("&")
            out["authors"] = [str(x).strip()[:200] for x in names if str(x).strip()][:30]
        elif k in ("tags", "languages"):
            vals = v if isinstance(v, list) else str(v or "").split(",")
            out[k] = list(dict.fromkeys(str(x).strip()[:200] for x in vals if str(x).strip()))[:200]
        elif k in ("series", "publisher"):
            out[k] = str(v or "").strip()[:300] or None
        elif k == "authors_flip":
            if v:
                out["authors_flip"] = True
        elif k in ("series_index", "series_number"):
            try:
                out[k] = float(v if v not in (None, "") else 1)
            except (TypeError, ValueError):
                raise HTTPException(400, "The number in the series isn't a number")
        elif k == "rating":
            try:
                out["rating"] = None if v in (None, "", 0) else max(0.5, min(5.0, round(float(v) * 2) / 2))
            except (TypeError, ValueError):
                raise HTTPException(400, "Rating: 0 to 5 stars")
        elif k == "published":
            if v and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v)):
                raise HTTPException(400, "Published: a date")
            out["pubdate"] = v or None
        elif k == "identifiers":
            if not isinstance(v, dict):
                raise HTTPException(400, "identifiers: an object")
            out["identifiers"] = {str(a).strip().lower()[:40]: str(b).strip()[:300] for a, b in v.items() if str(a).strip() and str(b or "").strip()}
        elif k == "comments":
            out["comments"] = catalog.comments_html(str(v or ""))[:100000] or None
        elif k == "comments_html":                   # the Edit sheet's description, with its bold, italics and lists
            out["comments"] = catalog.clean_html(str(v or ""))[:100000] or None
        elif k == "title_sort":
            if str(v or "").strip():
                out["sort"] = str(v).strip()[:500]
        elif k == "author_sort":
            if str(v or "").strip():
                out["author_sort"] = str(v).strip()[:500]
        elif k in custom_keys:
            out[k] = v if not isinstance(v, str) else (v.strip()[:2000] or None)
        else:
            raise HTTPException(400, f"Daf doesn't edit {k}")
    return out


def _custom_keys():
    _books, custom = catalog.calibre_rows()
    return {c["key"] for c in custom}


@app.get("/api/catalog/book/{cid}", dependencies=[Depends(user)])
def get_catalog_book(cid: int, c=Depends(conn)):
    d = catalog.details(c, cid)
    if not d:
        raise HTTPException(404, "Calibre has no such book")
    d["convert_to"] = CONVERT_TO
    return d


@app.put("/api/catalog/book/{cid}", dependencies=[Depends(user)])
def put_catalog_book(cid: int, b=Depends(json_body)):
    """The Edit sheet's changes to one book: {fields: {title, authors, series, series_index, tags,
    rating, publisher, published, languages, identifiers, comments, #custom…}}, only what changed."""
    fields = _edit_fields((b or {}).get("fields") or {}, _custom_keys())
    if fields:
        _calibre([{"op": "set", "ids": [cid], "fields": fields}])
    return {"ok": True}


@app.post("/api/catalog/bulk", dependencies=[Depends(user)])
def bulk_catalog(b=Depends(json_body)):
    """Several books at once: {ids, fields (the same for every book; series_number numbers them in
    the order given), add_tags, remove_tags}."""
    ids = [int(i) for i in (b or {}).get("ids") or [] if str(i).isdigit()][:1000]
    if not ids:
        raise HTTPException(400, "No books")
    fields = _edit_fields(b.get("fields") or {}, _custom_keys())
    ops = [{"op": "set", "ids": ids, "fields": fields}] if fields else []
    add = [str(t).strip() for t in b.get("add_tags") or [] if str(t).strip()]
    rem = [str(t).strip() for t in b.get("remove_tags") or [] if str(t).strip()]
    if add or rem:
        ops.append({"op": "tags", "ids": ids, "add": add, "remove": rem})
    if b.get("remove_covers") and not b.get("gencover"):      # Calibre's "Remove all covers"
        ops.append({"op": "remove_covers", "ids": ids})
    if b.get("gencover"):                           # Calibre's "Generate default cover", after the new titles and authors
        gen = {"op": "gencover", "ids": ids}
    else:
        gen = None
    each = b.get("each") or {}                      # find and replace: each book its own new values, after the rest
    if not isinstance(each, dict):
        raise HTTPException(400, "each: an object")
    keys = _custom_keys() if each else set()
    for cid, f in list(each.items())[:1000]:
        if str(cid).isdigit() and int(cid) in ids and isinstance(f, dict):
            got = _edit_fields({k: v for k, v in f.items() if k in ("title", "authors", "series", "tags", "publisher")}, keys)
            if got:
                ops.append({"op": "set", "ids": [int(cid)], "fields": got})
    if gen:
        ops.append(gen)
    if ops:
        _calibre(ops, timeout=600 + 5 * len(ids) * bool(gen))
    return {"ok": True, "books": len(ids)}


@app.get("/api/catalog/check", dependencies=[Depends(user)])
def get_catalog_check(c=Depends(conn)):
    """Check library (catalog.check_library): read only. With where Calibre's Read column and Daf disagree."""
    r = catalog.check_library()
    try:
        from . import calibrekeep
        r["read_differs"] = calibrekeep.read_plan(c, config.load_settings())[2]
    except Exception:  # noqa: BLE001
        r["read_differs"] = []
    return r


@app.post("/api/catalog/count-pages", dependencies=[Depends(user)])
def post_count_pages(b=Depends(json_body)):
    """The chosen books' pages counted again from their EPUBs (calibrekeep.py), as a job."""
    from . import calibrekeep, calibrewrite
    ids = [int(i) for i in (b or {}).get("ids") or [] if str(i).isdigit()][:500]
    if not ids:
        raise HTTPException(400, "No books")
    jid = calibrewrite.start_job(lambda: calibrekeep.write_pages(calibrekeep.pages_for(ids)))
    return {"job": calibrewrite.name(jid, "pages", "Count pages of {}", "Count pages of {} books", ids), "total": len(ids)}


@app.get("/api/catalog/job/{jid}", dependencies=[Depends(user)])
def get_catalog_job(jid: str):
    from . import calibrewrite
    j = calibrewrite.job(jid)
    if not j:
        raise HTTPException(404, "No such job")
    return j


def _convert_opts(b, to):
    """The Convert sheet's options ({opts: {…}}), checked for this output format; None when there are none."""
    from . import convertopts
    opts = (b or {}).get("opts")
    if opts is None:
        return None
    if not isinstance(opts, dict):
        raise HTTPException(400, "opts: an object")
    _check_regex(opts)
    return convertopts.clean(opts, to)


def _check_regex(opts):
    from . import convertopts
    bad = convertopts.bad_regex(opts)
    if bad is not None:
        raise HTTPException(400, f"Search & replace: “{bad[:80]}” isn't a regular expression")


@app.post("/api/catalog/convert-many", dependencies=[Depends(user)])
def post_convert_many(b=Depends(json_body)):
    """The chosen books into one format, one after another, each from its best file; a book that has
    the format already is left as it is, unless replace. opts: the Convert sheet's settings, the same
    for every book, and kept as each book's own in Calibre. → {job, total, have}."""
    from . import calibrewrite
    b = b if isinstance(b, dict) else {}
    to = str(b.get("to") or "").upper()
    if to not in CONVERT_TO:
        raise HTTPException(400, "Daf converts to " + ", ".join(CONVERT_TO))
    ids = list(dict.fromkeys(int(i) for i in b.get("ids") or [] if str(i).isdigit()))[:500]
    if not ids:
        raise HTTPException(400, "No books")
    opts = _convert_opts(b, to)
    replace = bool(b.get("replace"))
    todo, have = [], 0
    for cid in ids:
        fmts = catalog.formats_of(cid)
        if to in fmts and not replace:
            have += 1
            continue
        others = [f for f in fmts if f != to]
        src = next((f for f in CONVERT_FROM if f in others), others[0] if others else None)
        if src:
            todo.append((cid, src))
    job = calibrewrite.start_convert_many(todo, to, opts) if todo else None
    calibrewrite.name(job, "convert", "Convert {} to " + to, "Convert {} books to " + to, [cid for cid, _src in todo])
    return {"job": job, "total": len(todo), "have": have}


@app.get("/api/catalog/convert-opts", dependencies=[Depends(user)])
def get_convert_opts():
    """The Convert sheet: Daf's defaults (saved), Calibre's own (calibre: pipe, and out by format), the
    choices for the lists, the formats, and the order a book's file to convert from is picked in."""
    from . import convertopts
    return {"saved": convertopts.clean(config.load_settings().get("convert_opts") or {}), "calibre": convertopts.calibre_defaults(),
            "choices": convertopts.CHOICES, "formats": CONVERT_TO, "from_order": CONVERT_FROM}


@app.put("/api/catalog/convert-opts", dependencies=[Depends(user)])
def put_convert_opts(b=Depends(json_body)):
    """Daf's default conversion settings, for every device: {opts}. An empty one is Calibre's own."""
    from . import convertopts
    opts = (b or {}).get("opts") if isinstance(b, dict) else None
    if not isinstance(opts, dict):
        raise HTTPException(400, "opts: an object")
    _check_regex(opts)
    s = config.load_settings()
    s["convert_opts"] = convertopts.clean(opts)
    config.save_settings(s)
    return {"saved": s["convert_opts"]}


@app.get("/api/catalog/convert-fonts", dependencies=[Depends(user)])
def get_convert_fonts():
    """The font families Calibre can embed (the container's)."""
    from . import convertopts
    return {"fonts": convertopts.fonts()}


@app.get("/api/catalog/book/{cid}/convert-opts", dependencies=[Depends(user)])
def get_book_convert_opts(cid: int):
    """A book's own conversion settings, as Calibre keeps them, and the input format last used for it."""
    from . import convertopts
    opts, src = convertopts.book_opts(cid)
    return {"opts": opts, "input": src}


@app.get("/api/catalog/convert-many/{jid}", dependencies=[Depends(user)])
def get_convert_many(jid: str):
    from . import calibrewrite
    j = calibrewrite.job(jid)
    if not j:
        raise HTTPException(404, "No such job")
    return j


@app.get("/api/catalog/download", dependencies=[Depends(user)])
def get_catalog_download(ids: str = ""):
    """The chosen books' files: each book's EPUB, else its best other file; one book as itself,
    several in a zip."""
    import os
    import tempfile
    import zipfile
    cids = [int(i) for i in ids.split(",") if i.strip().isdigit()][:500]
    files = []
    for cid in cids:
        fmts = catalog.formats_of(cid)
        fmt = next((f for f in ("EPUB", "AZW3", "MOBI", "KEPUB", "PDF", "FB2", "CBZ") if f in fmts), fmts[0] if fmts else None)
        path = catalog.book_file(cid, fmt) if fmt else None
        if path and path.exists():
            files.append(path)
    if not files:
        raise HTTPException(404, "None of those books has a file")
    if len(files) == 1:
        return FileResponse(files[0], filename=files[0].name)
    tmp = tempfile.NamedTemporaryFile(prefix="daf-books-", suffix=".zip", delete=False, dir=str(config.STATE.parent))
    names = set()
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
        for f in files:
            n, k = f.name, 2
            while n in names:
                n, k = f"{f.stem} ({k}){f.suffix}", k + 1
            names.add(n)
            z.write(f, n)
    tmp.close()
    from starlette.background import BackgroundTask
    return FileResponse(tmp.name, filename=f"{len(files)} books.zip", media_type="application/zip",
                        background=BackgroundTask(lambda: os.unlink(tmp.name)))


# ---- Calibre's Send to device, for the Kindle (web/senddevice.js), and Save to disk (savetodisk.py) ----
def _cids(v, most=500):
    vals = v.split(",") if isinstance(v, str) else v if isinstance(v, list) else []
    return list(dict.fromkeys(int(i) for i in vals if str(i).strip().isdigit()))[:most]


def _daf_ids(c, cids):
    """{calibre id: Daf book id} for the books Daf has a row for."""
    if not cids:
        return {}
    q = f"SELECT calibre_id, id FROM books WHERE calibre_id IN ({','.join('?' * len(cids))})"
    return {r[0]: r[1] for r in c.execute(q, cids)}


@app.get("/api/catalog/kindle", dependencies=[Depends(user)])
def get_catalog_kindle(ids: str = "", c=Depends(conn)):
    """What the Send to Kindle sheet shows: the Kindle's shelves, and for each book the format that
    would go (the file Daf reads: EPUB first, as the queue picks it) and whether it's on the Kindle
    already or waiting for it ({state: Kindle | Waiting, shelf})."""
    from . import kindlequeue
    cids = _cids(ids)
    daf, dev = _daf_ids(c, cids), kindlequeue.on_device(c)
    books = []
    for cid in cids:
        fmts = catalog.formats_of(cid)
        fmt = next((f for f in ebooks.READABLE if f in fmts and catalog.book_file(cid, f)), None)
        books.append({"id": cid, "format": fmt, "kindle": dev.get(daf.get(cid) or f"cal:{cid}")})
    return {"shelves": kindlequeue.shelves(c), "books": books}


@app.post("/api/catalog/kindle", dependencies=[Depends(user)])
def post_catalog_kindle(b=Depends(json_body), c=Depends(conn)):
    """{ids, shelf}: the books to the Kindle on its next Wi-Fi sync, as a book's page sends one. A
    Calibre book Daf has no row for yet gets one first (importlist.add_daf_rows, as Import list
    does), so the queue has a book to point at. A book with no file is skipped."""
    from . import importlist, kindlequeue
    b = b if isinstance(b, dict) else {}
    cids = _cids(b.get("ids"))
    if not cids:
        raise HTTPException(400, "No books")
    shelf = str(b.get("shelf") or "").strip()[:180] or kindlequeue.DEFAULT_SHELF
    daf = _daf_ids(c, cids)
    cal = catalog.calibre_rows()[0]
    new = {cid: (cal[cid]["title"], cal[cid]["authors"]) for cid in cids if cid not in daf and cid in cal}
    if new:
        importlist.add_daf_rows(c, new, config.load_settings())
        daf.update(_daf_ids(c, list(new)))
    queued, skipped, there = {}, [], []
    for cid in cids:
        try:
            if cid not in daf:
                raise LookupError("not in Calibre")
            queued[cid] = kindlequeue.queue_book(c, daf[cid], shelf)
        except kindlequeue.OnKindle:
            there.append(cid)
        except (LookupError, OSError):
            skipped.append(cid)
    return {"queued": len(queued), "skipped": skipped, "there": there, "books": {str(k): v for k, v in queued.items()}}


@app.post("/api/catalog/save", dependencies=[Depends(user)])
def post_catalog_save(b=Depends(json_body)):
    """Save to disk, Calibre's way: {ids, template, formats ("all" or [EPUB, …]), cover, opf,
    underscores, ascii, lowercase, single}. Calibre names the folders and files (savetodisk.py) and
    Daf zips the books that way, as a job: GET /api/catalog/jobs/{job} has done = {file, name,
    books, skipped}, and GET /api/catalog/save/{file} is the zip."""
    from . import calibrewrite, savetodisk
    b = b if isinstance(b, dict) else {}
    cids = _cids(b.get("ids"))
    if not cids:
        raise HTTPException(400, "No books")
    opts = savetodisk.clean(b)
    return {"job": calibrewrite.name(calibrewrite.start_job(lambda: savetodisk.build(cids, opts)), "save", "Save {} to disk", "Save {} books to disk", cids)}


@app.get("/api/catalog/save/{token}", dependencies=[Depends(user)])
def get_catalog_save(token: str):
    from . import savetodisk
    from starlette.background import BackgroundTask
    p, name = savetodisk.ready(token)
    if not p:
        raise HTTPException(404, "Not there any more: save again")
    return FileResponse(p, filename=name, media_type="application/zip", background=BackgroundTask(savetodisk.forget, token))


def _image(data):
    if not data or len(data) > 15 * 1024 * 1024:
        raise HTTPException(400, "A cover is an image of 15 MB or less")
    if not (data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:4] == b"RIFF" and data[8:12] == b"WEBP" or data[:4] == b"GIF8"):
        raise HTTPException(400, "That isn't a JPEG, PNG, WebP or GIF")
    return data


def _remote_image(url):
    """A cover from the web, fetched by the server (never from Daf's own network)."""
    import ipaddress
    import socket
    import urllib.parse
    import urllib.request as _ur
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise HTTPException(400, "A cover's address starts with http")
    try:
        for info in socket.getaddrinfo(u.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip in ipaddress.ip_network("100.64.0.0/10"):
                raise HTTPException(400, "Not an address on the web")
    except socket.gaierror:
        raise HTTPException(400, "No such address")
    req = _ur.Request(url, headers={"User-Agent": "Mozilla/5.0 (Daf; Calibre covers)"})
    try:
        with _ur.urlopen(req, timeout=25) as r:
            data = r.read(16 * 1024 * 1024)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Couldn't get the cover: {e}")
    return _image(data)


@app.get("/api/catalog/coverproxy", dependencies=[Depends(user)])
def catalog_cover_proxy(u: str):
    """A cover Find details found, through the server, so the device never asks Amazon or Google itself."""
    data = _remote_image(u)
    kind = "image/png" if data[:4] == b"\x89PNG" else "image/webp" if data[8:12] == b"WEBP" else "image/gif" if data[:4] == b"GIF8" else "image/jpeg"
    return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=86400"})


@app.put("/api/catalog/book/{cid}/cover", dependencies=[Depends(user)])
async def put_catalog_cover(cid: int, request: Request):
    """A new cover: the image itself as the body, or {url} for one found online."""
    from . import calibrewrite
    if request.headers.get("content-type", "").startswith("application/json"):
        j = await request.json()
        url = str(j.get("url") or "")
        if j.get("found"):
            url = "found:" + str(j["found"])
        elif not re.match(r"^https?://", url):
            raise HTTPException(400, "A cover's address starts with http")
        data = await run_in_threadpool(_cover_data, url)
    else:
        data = await request.body()
    await run_in_threadpool(_calibre, [{"op": "cover", "id": cid, "data": calibrewrite.b64(_image(data))}])
    return {"ok": True}


# Calibre's Add your own columns: its column kinds, in its words, and what each is made as.
COLUMN_TYPES = [("text", "Text, column shown in the Tag browser"), ("*text", "Comma separated text, like tags, shown in the Tag browser"),
                ("comments", "Long text, like comments, not shown in the Tag browser"), ("series", "Text column for keeping series-like information"),
                ("enumeration", "Text, but with a fixed set of permitted values"), ("datetime", "Date"), ("float", "Floating point numbers"),
                ("int", "Integers"), ("rating", "Ratings, shown with stars"), ("bool", "Yes/No"),
                ("composite", "Column built from other columns"), ("*composite", "Column built from other columns, behaves like tags")]


@app.get("/api/catalog/columns", dependencies=[Depends(user)])
def get_catalog_columns():
    """My own Calibre columns ({key, label (its heading), dtype, multi, enum}) and the kinds a new one can be."""
    _books, custom = catalog.calibre_rows()
    comp = [{"key": c["key"], "label": c["label"], "dtype": "composite", "multi": c["multi"], "enum": None, "template": c["template"]} for c in catalog.composites()]
    return {"columns": sorted([{k: c.get(k) for k in ("key", "label", "dtype", "multi", "enum")} for c in custom] + comp, key=lambda c: c["key"]),
            "types": [{"key": k, "label": l} for k, l in COLUMN_TYPES]}


@app.post("/api/catalog/columns", dependencies=[Depends(user)])
def post_catalog_column(b=Depends(json_body)):
    """A new column of my own: {label (the lookup name, #label), heading, type, values (a fixed set's)}."""
    b = b if isinstance(b, dict) else {}
    label = str(b.get("label") or "").strip().lstrip("#").lower()
    heading = str(b.get("heading") or "").strip()[:100]
    typ = str(b.get("type") or "")
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", label):
        raise HTTPException(400, "A lookup name is lower-case letters, digits and _, and starts with a letter")
    if not heading:
        raise HTTPException(400, "A column needs a heading")
    if typ not in dict(COLUMN_TYPES):
        raise HTTPException(400, "Which kind of column")
    display = {}
    if typ == "enumeration":
        vals = list(dict.fromkeys(str(v).strip()[:100] for v in (b.get("values") or []) if str(v).strip()))[:200]
        if not vals:
            raise HTTPException(400, "A fixed set needs its values")
        display = {"enum_values": vals, "enum_colors": []}
    elif typ == "*text":
        display = {"is_names": False}
    elif typ == "comments":
        display = {"heading_position": "hide", "interpret_as": "html"}
    elif typ == "rating":
        display = {"allow_half_stars": True}
    elif typ in ("composite", "*composite"):
        tpl = str(b.get("template") or "").strip()[:5000]
        if not tpl:
            raise HTTPException(400, "A column built from other columns needs its template")
        display = {"composite_template": tpl, "composite_sort": "text", "make_category": typ == "*composite", "contains_html": False, "use_decorations": False}
    _calibre([{"op": "create_column", "label": label, "heading": heading, "datatype": typ.lstrip("*"), "multiple": typ in ("*text", "*composite"), "display": display}])
    return {"key": "#" + label}


@app.put("/api/catalog/columns/{label}", dependencies=[Depends(user)])
def put_catalog_column(label: str, b=Depends(json_body)):
    """A column of mine gets a new heading ({heading}), or, built from other columns, a new template ({template})."""
    b = b if isinstance(b, dict) else {}
    if "template" in b:
        tpl = str(b.get("template") or "").strip()[:5000]
        if not tpl:
            raise HTTPException(400, "A column built from other columns needs its template")
        _calibre([{"op": "column_template", "label": label.lstrip("#").lower(), "template": tpl}])
        return {"ok": True}
    heading = str(b.get("heading") or "").strip()[:100]
    if not heading:
        raise HTTPException(400, "A column needs a heading")
    _calibre([{"op": "column_heading", "label": label.lstrip("#").lower(), "heading": heading}])
    return {"ok": True}


@app.delete("/api/catalog/columns/{label}", dependencies=[Depends(user)])
def delete_catalog_column(label: str):
    """A column of mine, and what every book had in it, gone (Calibre's Delete column)."""
    _calibre([{"op": "delete_column", "label": label.lstrip("#").lower()}])
    return {"ok": True}


@app.post("/api/catalog/drop", dependencies=[Depends(user)])
def post_catalog_drop(b=Depends(json_body)):
    """Books dropped on a name in the Tag browser (Calibre's way): {ids, field, value}. A tag (or a name in
    a list column) is added, a series is set with each book the next number in it, an author becomes
    the books' author, a rating or a one-value column is set."""
    b = b if isinstance(b, dict) else {}
    ids = [int(i) for i in b.get("ids") or [] if str(i).isdigit()][:1000]
    field, value = str(b.get("field") or ""), b.get("value")
    if not ids:
        raise HTTPException(400, "No books")
    if field == "rating":
        try:
            value = max(0.5, min(5.0, float(value)))
        except (TypeError, ValueError):
            raise HTTPException(400, "Rating: 1 to 5 stars")
    else:
        field = _item_field(field)
        value = str(value or "").strip()[:300]
        if not value:
            raise HTTPException(400, "Drop on a name")
    _calibre([{"op": "drop", "ids": ids, "field": field, "value": value}], timeout=600)
    return {"ok": True}


@app.post("/api/catalog/book/{cid}/cover/trim", dependencies=[Depends(user)])
def trim_catalog_cover(cid: int):
    """Calibre's Trim: the cover's plain borders cut off."""
    _calibre([{"op": "trim_cover", "ids": [cid]}])
    return {"ok": True}


@app.get("/api/catalog/book/{cid}/filemeta", dependencies=[Depends(user)])
def get_catalog_filemeta(cid: int, fmt: str):
    """The details written inside one of the book's files, for the Edit sheet to take (Calibre's Set
    metadata from book file). Only reads the file."""
    from . import calibrefind, calibrewrite
    fmt = fmt.upper()
    p = catalog.book_file(cid, fmt)
    if not p or not p.exists():
        raise HTTPException(404, "No such file")
    rel = p.relative_to(config.CALIBRE_DBS[0].parent)
    try:
        return calibrefind.file_meta(str(calibrewrite.LIB.rstrip("/") + "/" + rel.as_posix()), fmt)
    except RuntimeError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/catalog/book/{cid}/cover", dependencies=[Depends(user)])
def delete_catalog_cover(cid: int):
    """Calibre's Remove cover: the book has none afterwards."""
    _calibre([{"op": "remove_covers", "ids": [cid]}])
    return {"ok": True}


@app.get("/api/catalog/book/{cid}/files/{fmt}", dependencies=[Depends(user)])
def get_catalog_file(cid: int, fmt: str):
    p = catalog.book_file(cid, fmt)
    if not p:
        raise HTTPException(404, "No such file")
    return FileResponse(p, filename=p.name)


@app.post("/api/catalog/book/{cid}/files", dependencies=[Depends(user)])
async def post_catalog_file(cid: int, request: Request, name: str = ""):
    """Another file for the book (the body, named by ?name=): a new format, or one that replaces it."""
    from . import calibrewrite
    fmt = name.rsplit(".", 1)[-1].upper() if "." in name else ""
    if fmt not in BOOK_FORMATS:
        raise HTTPException(400, "Calibre keeps " + ", ".join(sorted(BOOK_FORMATS)))
    data = await request.body()
    if not data or len(data) > 300 * 1024 * 1024:
        raise HTTPException(400, "A file of 300 MB or less")
    await run_in_threadpool(_calibre, [{"op": "add_format", "id": cid, "fmt": fmt, "data": calibrewrite.b64(data)}], 600)
    return {"ok": True, "format": fmt}


@app.delete("/api/catalog/book/{cid}/files/{fmt}", dependencies=[Depends(user)])
def delete_catalog_file(cid: int, fmt: str):
    _calibre([{"op": "remove_formats", "id": cid, "fmts": [fmt.upper()]}])
    return {"ok": True}


@app.post("/api/catalog/book/{cid}/convert", dependencies=[Depends(user)])
def convert_catalog_file(cid: int, b=Depends(json_body)):
    """Calibre converts one of the book's files to another format: {from, to, opts?}, opts the Convert
    sheet's settings, which the book then keeps in Calibre. GET /api/catalog/jobs/{job} says when."""
    from . import calibrewrite
    b = b if isinstance(b, dict) else {}
    src, to = str(b.get("from") or "").upper(), str(b.get("to") or "").upper()
    if to not in CONVERT_TO or not src or src == to:
        raise HTTPException(400, "Convert to " + ", ".join(CONVERT_TO))
    opts = _convert_opts(b, to)
    if not catalog.book_file(cid, src):
        raise HTTPException(400, f"The book has no {src} file")
    return {"job": calibrewrite.name(calibrewrite.start_convert(cid, src, to, opts), "convert", "Convert {} to " + to, "", [cid])}


@app.post("/api/catalog/epubmerge", dependencies=[Depends(user)])
def post_epubmerge(b=Depends(json_body)):
    """EpubMerge, the Calibre plugin: the books' EPUBs, in the order given, into one new book.
    {ids, title?, authors?, flatten?, descriptions?}; an empty title or authors is the plugin's own
    (the series, or the first title and "Anthology"; every book's authors). A job: GET
    /api/catalog/jobs/{job} has done = the new book's Calibre id."""
    from . import calibrewrite
    b = b if isinstance(b, dict) else {}
    ids = list(dict.fromkeys(int(i) for i in (b.get("ids") or []) if str(i).isdigit()))
    if not 2 <= len(ids) <= 200:
        raise HTTPException(400, "Two to 200 books")
    if any("EPUB" not in catalog.formats_of(i) for i in ids):
        raise HTTPException(400, "Every book needs an EPUB")
    authors = b.get("authors") if isinstance(b.get("authors"), list) else []
    op = {"op": "epubmerge", "ids": ids, "title": str(b.get("title") or "").strip()[:500],
          "authors": [str(a).strip()[:200] for a in authors if str(a).strip()][:20],
          "flatten": bool(b.get("flatten")), "descriptions": bool(b.get("descriptions"))}
    jid = calibrewrite.start_job(lambda: calibrewrite.run([op], timeout=1800)["added"][0])
    return {"job": calibrewrite.name(jid, "epubmerge", "EpubMerge {}", "EpubMerge {} books", ids)}


# Calibre's Polish books dialog: its actions, in its order; "metadata" and "do_cover" are its Update
# metadata and Update the cover, the rest are calibre.ebooks.oeb.polish.main's own names.
POLISH_ACTIONS = ("embed", "subset", "smarten_punctuation", "metadata", "do_cover", "jacket", "remove_jacket",
                  "remove_unused_css", "compress_images", "download_external_resources", "add_soft_hyphens",
                  "remove_soft_hyphens", "upgrade_book")
POLISH_FORMATS = ("EPUB", "AZW3", "KEPUB")


@app.post("/api/catalog/polish", dependencies=[Depends(user)])
def post_polish(b=Depends(json_body)):
    """Polish books, as Calibre's toolbar action does it: {ids, opts: {action: true}, keep_original}.
    Every EPUB, AZW3 and KEPUB a book has is polished (from its ORIGINAL_ when it has one), a book at
    a time; keep_original (on unless false) saves ORIGINAL_<format> first, as Calibre does. A book
    with none of those formats is skipped. → {job, total, skipped}; GET /api/catalog/jobs/{job} has
    {running, done, total, failed: [{id, error}]}."""
    from . import calibrewrite
    b = b if isinstance(b, dict) else {}
    ids = list(dict.fromkeys(int(i) for i in (b.get("ids") or []) if str(i).isdigit()))
    if not 1 <= len(ids) <= 500:
        raise HTTPException(400, "One to 500 books")
    o = b.get("opts") if isinstance(b.get("opts"), dict) else {}
    opts = {a: o.get(a) is True for a in POLISH_ACTIONS}
    if opts["jacket"]:
        opts["metadata"] = True                     # Calibre won't add a jacket without updating the details
    if not any(opts.values()):
        raise HTTPException(400, "Choose something to do")
    kinds = set(POLISH_FORMATS) | {"ORIGINAL_" + f for f in POLISH_FORMATS}
    todo = [i for i in ids if kinds & set(catalog.formats_of(i))]
    if not todo:
        raise HTTPException(400, "No EPUB, AZW3 or KEPUB to polish")
    job = calibrewrite.name(calibrewrite.start_polish_many(todo, opts, b.get("keep_original") is not False), "polish", "Polish {}", "Polish {} books", todo)
    return {"job": job, "total": len(todo), "skipped": len(ids) - len(todo)}


@app.post("/api/catalog/restore-original", dependencies=[Depends(user)])
def post_restore_original(b=Depends(json_body)):
    """Calibre's Restore the ORIGINAL_ format for {ids}: every ORIGINAL_<fmt> a book has goes back as
    <fmt> (the polished or converted file it replaces is gone) and the ORIGINAL_ is removed, a book at
    a time. → {job, total, skipped}; GET /api/catalog/jobs/{job} as for Polish books."""
    from . import calibrewrite
    b = b if isinstance(b, dict) else {}
    ids = list(dict.fromkeys(int(i) for i in (b.get("ids") or []) if str(i).isdigit()))
    if not 1 <= len(ids) <= 500:
        raise HTTPException(400, "One to 500 books")
    todo = [i for i in ids if any(f.startswith("ORIGINAL_") for f in catalog.formats_of(i))]
    if not todo:
        raise HTTPException(400, "No ORIGINAL_ file to restore")
    job = calibrewrite.name(calibrewrite.start_restore_many(todo), "restore", "Restore the originals of {}", "Restore the originals of {} books", todo)
    return {"job": job, "total": len(todo), "skipped": len(ids) - len(todo)}


@app.post("/api/catalog/book/{cid}/files/{fmt}/restore", dependencies=[Depends(user)])
def restore_catalog_file(cid: int, fmt: str):
    """One ORIGINAL_<fmt> file back as <fmt>, in place of the one the book has now (Calibre's
    Restore <fmt> from the original)."""
    fmt = fmt.upper()
    if not fmt.startswith("ORIGINAL_") or fmt not in catalog.formats_of(cid):
        raise HTTPException(400, "The book has no such ORIGINAL_ file")
    _calibre([{"op": "restore_original", "id": cid, "fmts": [fmt]}], timeout=600)
    return {"ok": True, "format": fmt[len("ORIGINAL_"):]}


@app.post("/api/catalog/book/{cid}/find", dependencies=[Depends(user)])
def find_catalog_book(cid: int, b=Depends(json_body), c=Depends(conn)):
    """Find details: Hardcover and Calibre's own sources, for {title, authors} (the book's own by
    default). GET /api/catalog/jobs/{job} has {results, errors} when it's done."""
    from . import calibrefind
    d = catalog.details(c, cid)
    if not d:
        raise HTTPException(404, "Calibre has no such book")
    b = b if isinstance(b, dict) else {}
    title = str(b.get("title") or d["title"])[:300]
    authors = b.get("authors") if isinstance(b.get("authors"), list) else d["authors"]
    ids = d["identifiers"] if not b.get("title") else {}
    authors = [str(a)[:200] for a in authors][:5]
    q = f"{title} {authors[0] if authors else ''}".strip() if b.get("title") else None
    return {"job": calibrefind.start(db.connect, cid, d["id"], title, authors, ids, q)}


@app.post("/api/catalog/book/{cid}/covers", dependencies=[Depends(user)])
def find_catalog_covers(cid: int, b=Depends(json_body), c=Depends(conn)):
    """Calibre's covers for {title, authors, identifiers} (an answer of Find details; the book's own by
    default), from every cover source, as a job: GET /api/catalog/jobs/{job} has {covers} when done."""
    from . import calibrefind
    d = catalog.details(c, cid)
    if not d:
        raise HTTPException(404, "Calibre has no such book")
    b = b if isinstance(b, dict) else {}
    title = str(b.get("title") or d["title"])[:300]
    authors = [str(a)[:200] for a in (b.get("authors") if isinstance(b.get("authors"), list) else d["authors"])][:5]
    ids = dict(d["identifiers"] or {})
    for k, v in (b.get("identifiers") or {}).items() if isinstance(b.get("identifiers"), dict) else []:
        if re.fullmatch(r"[a-z0-9_:-]{1,30}", str(k)) and v:
            ids[str(k)] = str(v)[:100]
    return {"job": calibrefind.covers_start(cid, title, authors, ids)}


@app.post("/api/catalog/book/{cid}/gencovers", dependencies=[Depends(user)])
def gen_catalog_covers(cid: int, c=Depends(conn)):
    """Calibre's Generate cover: one cover in each of its styles, in colours picked at random, made from
    the book's title, series and authors as a job (GET /api/catalog/jobs/{job} has {covers} when done).
    Nothing is saved: a cover is taken with PUT …/cover {found}."""
    from . import calibrefind
    d = catalog.details(c, cid)
    if not d:
        raise HTTPException(404, "Calibre has no such book")
    return {"job": calibrefind.gencovers_start(cid, {"title": d["title"], "authors": d["authors"], "series": d.get("series"),
                                                    "series_index": d.get("series_index"), "publisher": d.get("publisher")})}


@app.get("/api/catalog/found/{jid}/{name}", dependencies=[Depends(user)])
def get_found_cover(jid: str, name: str, thumb: int = 0):
    """A cover Calibre found (calibrefind.found_file), small for the list or as it came."""
    from . import calibrefind
    f = calibrefind.found_file(f"{jid}/{name}", thumb=bool(thumb))
    if not f:
        raise HTTPException(404, "No such cover")
    return FileResponse(f, headers={"Cache-Control": "private, max-age=86400"})


def _cover_data(u):
    """A cover to take: one Calibre found ('found:jid/name') or an address."""
    if str(u).startswith("found:"):
        from . import calibrefind
        f = calibrefind.found_file(str(u)[6:])
        if not f:
            raise HTTPException(400, "That cover is gone: find it again")
        return f.read_bytes()
    return _remote_image(str(u))


def _after_removal(moves):
    """Books Calibre no longer has: what pointed at a merged-away book (highlights, shelves, place,
    notes) points at the one kept, then Daf's book list is built again, away from the request."""
    s = config.load_settings()
    c = db.connect()
    try:
        for old, new in moves.items():
            library.rekey(c, s, old, new)
        c.commit()
    finally:
        c.close()

    def rebuild():
        from . import sync
        with sync._lock:
            c2 = db.connect()
            try:
                library.rebuild(c2, config.load_settings())
                c2.commit()
            except Exception:  # noqa: BLE001
                logging.getLogger("daf").exception("rebuild after a Calibre removal")
            finally:
                c2.close()
    threading.Thread(target=rebuild, daemon=True).start()


@app.post("/api/catalog/remove", dependencies=[Depends(user)])
def remove_catalog_books(b=Depends(json_body)):
    """Books out of Calibre, into Calibre's own trash (it keeps them for 14 days)."""
    ids = [int(i) for i in (b or {}).get("ids") or [] if str(i).isdigit()][:500]
    if not ids:
        raise HTTPException(400, "No books")
    _calibre([{"op": "remove_books", "ids": ids}], timeout=300)
    _after_removal({})
    return {"ok": True, "removed": len(ids)}


@app.post("/api/catalog/merge", dependencies=[Depends(user)])
def merge_catalog_books(b=Depends(json_body)):
    """Several copies of one book into one, the way Calibre merges: {keep, ids}. The kept book takes
    the others' files it doesn't have, their tags and identifiers, and anything it's missing; the
    others go to Calibre's trash, and in Daf their highlights, shelves and places move to the kept one."""
    b = b if isinstance(b, dict) else {}
    ids = [int(i) for i in b.get("ids") or [] if str(i).isdigit()][:50]
    keep = int(b["keep"]) if str(b.get("keep", "")).isdigit() else None
    if keep is None or keep not in ids or len(ids) < 2:
        raise HTTPException(400, "Two books or more, and which one to keep")
    _calibre([{"op": "merge", "ids": ids, "keep": keep}], timeout=600)
    _after_removal({f"cal:{i}": f"cal:{keep}" for i in ids if i != keep})
    return {"ok": True, "kept": keep}


@app.get("/api/catalog/trash", dependencies=[Depends(user)])
def get_catalog_trash(private: int = 0):
    """What's in Calibre's trash, newest first (private titles only with private=1)."""
    s = config.load_settings()
    items = (_calibre([{"op": "trash"}]) or {}).get("trash") or []
    items = [x for x in items if private or not library.is_private(x["title"], s)]
    return {"books": sorted(items, key=lambda x: -x["removed"])}


@app.post("/api/catalog/trash/restore", dependencies=[Depends(user)])
def restore_catalog_books(b=Depends(json_body)):
    """Books back from Calibre's trash, as they were."""
    ids = [int(i) for i in (b or {}).get("ids") or [] if str(i).isdigit()][:200]
    if not ids:
        raise HTTPException(400, "No books")
    _calibre([{"op": "restore", "trash_ids": ids}], timeout=300)
    _after_removal({})
    return {"ok": True, "restored": len(ids)}


# ---- Tags, authors and series across the library; Find details for many books; details into files ----
def _item_field(field):
    if field not in {f["key"] for f in catalog.item_fields()}:
        raise HTTPException(400, f"Daf doesn't manage {field}")
    return field


@app.get("/api/catalog/items", dependencies=[Depends(user)])
def get_catalog_items(field: str = "tags"):
    """Every name a field has (tags, authors, series, publishers, my own name columns), with how many
    books have it, and the ones that are probably the same name written differently (alike)."""
    return catalog.items(_item_field(field)) | {"fields": catalog.item_fields()}


@app.post("/api/catalog/items/rename", dependencies=[Depends(user)])
def rename_catalog_items(b=Depends(json_body)):
    """{field, from: [names], to}: each name becomes `to` on every book; names that become one are
    combined (Calibre's rename). Authors' books move to the new name's folder."""
    b = b if isinstance(b, dict) else {}
    field, to = _item_field(str(b.get("field") or "")), str(b.get("to") or "").strip()[:300]
    names = [str(n) for n in b.get("from") or [] if str(n).strip()][:200]
    if not to or not names:
        raise HTTPException(400, "Which names, and what to call them")
    _calibre([{"op": "rename_items", "field": field, "renames": {n: to for n in names}}], timeout=600)
    return {"ok": True}


@app.post("/api/catalog/items/author", dependencies=[Depends(user)])
def post_catalog_author(b=Depends(json_body)):
    """Calibre's Manage authors: {name, sort?, link?}. An empty sort is Calibre's own for the name; the
    link is an address (http or https) or nothing."""
    b = b if isinstance(b, dict) else {}
    name = str(b.get("name") or "").strip()[:300]
    if not name:
        raise HTTPException(400, "Which author")
    op = {"op": "author_meta", "name": name}
    if "sort" in b:
        op["sort"] = str(b.get("sort") or "").strip()[:300]
    if "link" in b:
        link = str(b.get("link") or "").strip()[:1000]
        if link and not re.match(r"^https?://\S+$", link):
            raise HTTPException(400, "A link starts with http")
        op["link"] = link
    if len(op) == 2:
        raise HTTPException(400, "Nothing to change")
    _calibre([op], timeout=300)
    return {"ok": True}


@app.post("/api/catalog/items/delete", dependencies=[Depends(user)])
def delete_catalog_items(b=Depends(json_body)):
    """{field, names}: the names off every book that has them (not authors: every book needs one)."""
    b = b if isinstance(b, dict) else {}
    field = _item_field(str(b.get("field") or ""))
    if field == "authors":
        raise HTTPException(400, "An author can be renamed, not deleted")
    names = [str(n) for n in b.get("names") or [] if str(n).strip()][:500]
    if not names:
        raise HTTPException(400, "No names")
    _calibre([{"op": "remove_items", "field": field, "names": names}], timeout=600)
    return {"ok": True}


@app.get("/api/catalog/download-prefs", dependencies=[Depends(user)])
def get_download_prefs():
    """Calibre's Preferences → Metadata download for Daf's Calibre (calibreprefs.py): {sources, fields,
    prefs, defaults, labels}, read by Calibre."""
    from . import calibreprefs
    try:
        return calibreprefs.read()
    except calibreprefs.PrefsError as e:
        raise HTTPException(502, str(e))


@app.put("/api/catalog/download-prefs", dependencies=[Depends(user)])
def put_download_prefs(b=Depends(json_body)):
    """The Metadata download sheet's changes: {prefs: {txt_comments, swap_author_names, append_comments,
    keep_dups, fewer_tags, max_tags, wait_after_first_identify_result, wait_after_first_cover_result,
    ignore_fields, tag_map_rules}, sources: {name: {enabled, priority}}}, only what changed, checked and
    written by Calibre. → the new state, as GET."""
    from . import calibreprefs
    if not isinstance(b, dict) or not isinstance(b.get("prefs", {}), dict) or not isinstance(b.get("sources", {}), dict):
        raise HTTPException(400, "prefs and sources: objects")
    try:
        return calibreprefs.write(b)
    except calibreprefs.PrefsError as e:
        raise HTTPException(400, str(e))


@app.post("/api/catalog/fill", dependencies=[Depends(user)])
def fill_catalog_books(b=Depends(json_body)):
    """Find details for many books: {ids, fields}. A job (GET /api/catalog/jobs/{job}: done, total,
    books [{id, title, fill {field: value}, from {field: source}, found}]) that only proposes; nothing
    changes until /api/catalog/fill/apply."""
    from . import calibrefind
    b = b if isinstance(b, dict) else {}
    ids = [int(i) for i in b.get("ids") or [] if str(i).isdigit()][:300]
    fields = [f for f in b.get("fields") or calibrefind.FILL_FIELDS if f in calibrefind.FILL_FIELDS]
    if not ids or not fields:
        raise HTTPException(400, "Which books, and what to fill in")
    from . import calibrewrite
    return {"job": calibrewrite.name(calibrefind.fill_start(ids, fields), "fill", "Find details for {}", "Find details for {} books", ids)}


def fill_ops(cid, fill, have, custom_keys):
    """Find details' proposals for one book ({field: value}, cover included) → calibrewrite ops.
    `have` is catalog.brief's, for the identifiers the book has already."""
    from . import calibrewrite
    f = {}
    for k, v in fill.items():
        if k in ("publisher", "series", "series_index", "published", "tags", "languages") or (k in custom_keys and k == "#pages"):
            f[k] = v
        elif k == "comments":
            f["comments"] = str(v or "")
        elif k == "identifiers" and isinstance(v, dict):
            f["identifiers"] = {**(have.get(cid, {}).get("identifiers_map") or {}), **v}
    ops = []
    f = _edit_fields(f, custom_keys)
    if f:
        ops.append({"op": "set", "ids": [cid], "fields": f})
    if fill.get("cover"):
        ops.append({"op": "cover", "id": cid, "data": calibrewrite.b64(_image(_cover_data(fill["cover"])))})
    return ops


@app.post("/api/catalog/fill/apply", dependencies=[Depends(user)])
def apply_catalog_fill(b=Depends(json_body)):
    """The proposals chosen: {books: [{id, fill: {field: value}}]}, written by Calibre ten books at a time
    (a job), covers fetched by the server first."""
    from . import calibrewrite
    books = [x for x in (b or {}).get("books") or [] if isinstance(x, dict) and str(x.get("id", "")).isdigit() and isinstance(x.get("fill"), dict)][:300]
    if not books:
        raise HTTPException(400, "Nothing to fill in")
    have, custom_keys = catalog.brief([int(x["id"]) for x in books])
    jid = uuid.uuid4().hex[:12]
    job = calibrewrite._jobs[jid] = {"state": "running", "started": time.time(), "kind": "apply", "done": 0, "total": len(books), "failed": []}
    calibrewrite.name(jid, "apply", "Fill in details for {}", "Fill in details for {} books", [int(x["id"]) for x in books])

    def work():
        for i in range(0, len(books), 10):
            ops, batch = [], books[i:i + 10]
            for x in batch:
                cid = int(x["id"])
                try:
                    ops += fill_ops(cid, x["fill"], have, custom_keys)
                except Exception as e:  # noqa: BLE001 - one book's cover or field mustn't stop the rest
                    job["failed"].append({"id": cid, "error": getattr(e, "detail", None) or str(e)})
            try:
                if ops:
                    calibrewrite.run(ops, timeout=600)
            except Exception as e:  # noqa: BLE001
                job["failed"] += [{"id": int(x["id"]), "error": str(e)} for x in batch]
            job["done"] += len(batch)
        job["state"] = "done"
        calibrewrite.finished(jid)
    threading.Thread(target=work, daemon=True).start()
    return {"job": jid}


@app.get("/api/catalog/embed", dependencies=[Depends(user)])
def get_catalog_embed():
    """How many books' files are still waiting for their details."""
    from . import calibrewrite
    return calibrewrite.embed_status()


@app.post("/api/catalog/embed", dependencies=[Depends(user)])
def post_catalog_embed(b=Depends(json_body)):
    """Write the details into the files of {ids}, or {all: true} of every book."""
    from . import calibrewrite
    b = b if isinstance(b, dict) else {}
    ids = list(catalog.calibre_rows()[0]) if b.get("all") else [int(i) for i in b.get("ids") or [] if str(i).isdigit()]
    if not ids:
        raise HTTPException(400, "No books")
    calibrewrite.embed_later(ids)
    return calibrewrite.embed_status()


@app.get("/api/catalog/jobs", dependencies=[Depends(user)])
def get_catalog_jobs():
    """Calibre's Jobs list: the named jobs, running first, then the last 30 finished (a day at most),
    each with its label, state, progress and errors (calibrewrite.jobs_list). → {jobs, running}."""
    from . import calibrewrite

    def titles(ids):
        books = catalog.calibre_rows()[0]
        return {i: books[i]["title"] for i in ids if i in books}
    jobs = calibrewrite.jobs_list(titles)
    return {"jobs": jobs, "running": sum(1 for j in jobs if j["state"] == "running")}


@app.post("/api/catalog/jobs/{jid}/stop", dependencies=[Depends(user)])
def post_catalog_job_stop(jid: str):
    """Stop a job that goes a book at a time, after the book it's on (the rest are left)."""
    from . import calibrewrite
    if not calibrewrite.job(jid):
        raise HTTPException(404, "No such job")
    if not calibrewrite.stop(jid):
        raise HTTPException(400, "That job can't be stopped")
    return {"ok": True}


@app.get("/api/catalog/jobs/{jid}", dependencies=[Depends(user)])
def get_catalog_job(jid: str):
    from . import calibrewrite
    j = calibrewrite.job(jid)
    if not j:
        raise HTTPException(404, "No such job")
    return j


# ---- Add from ISBN (isbnadd.py, web/isbnadd.js): Calibre's Add books › Add from ISBN ----
@app.post("/api/catalog/isbn/lookup", dependencies=[Depends(user)])
def post_isbn_lookup(b=Depends(json_body)):
    """{text} with ISBNs → a job looking each up with Calibre's own sources; GET /api/catalog/jobs/{job}:
    {state, done, total, items [{token, isbn, state: wait|found|have|missing|bad, found, calibre_id, title}]}."""
    from . import isbnadd
    text = str(b.get("text") or "")[:20000] if isinstance(b, dict) else ""
    if not any(it["isbn"] for it in isbnadd.parse(text)):
        raise HTTPException(400, "No ISBNs")
    from . import calibrewrite
    n = sum(1 for it in isbnadd.parse(text) if it["isbn"])
    return {"job": calibrewrite.name(isbnadd.lookup_start(text), "isbn", "Look up an ISBN", "Look up {} ISBNs", n=n)}


@app.post("/api/catalog/isbn/add", dependencies=[Depends(user)])
def post_isbn_add(b=Depends(json_body)):
    """{books: [found books, with isbn and cover], tags} → a job adding them to Calibre as books without
    a file, each with what was found and its cover; done = the new books' ids."""
    from . import calibrewrite, isbnadd
    b = b if isinstance(b, dict) else {}
    tags = [str(t).strip()[:100] for t in (b.get("tags") or []) if str(t).strip()][:20] if isinstance(b.get("tags"), list) else []
    raw = b.get("books")[:200] if isinstance(b.get("books"), list) else []
    try:
        books = [isbnadd.clean_book(x, tags) for x in raw]
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not books:
        raise HTTPException(400, "No books")
    covers = [str(x.get("cover") or "") for x in raw]

    def work():
        added = calibrewrite.run([{"op": "add_empty", "books": books}], timeout=600)["added"]
        for cid, u in zip(added, covers):
            if re.match(r"^(https?://|found:[0-9a-f]{12}/[A-Za-z0-9_-]{1,40}$)", u):
                try:
                    calibrewrite.run([{"op": "cover", "id": cid, "data": calibrewrite.b64(_image(_cover_data(u)))}], timeout=120)
                except Exception:  # noqa: BLE001 - a book without its cover is still added
                    pass
        return added
    return {"job": calibrewrite.name(calibrewrite.start_job(work), "isbnadd", "Add a book from its ISBN", "Add {} books from ISBNs", n=len(books))}


# ---- Import list (importlist.py, web/importlist.js): a list of books from elsewhere, matched against Calibre ----
def _il(fn, *a):
    from . import hardcover, importlist
    try:
        return fn(*a)
    except importlist.ListError as e:
        raise HTTPException(400, str(e))
    except hardcover.HardcoverError as e:
        raise HTTPException(502, f"Hardcover: {e}")


def _il_books():
    return list(catalog.calibre_rows()[0].values())


@app.get("/api/catalog/importlist", dependencies=[Depends(user)])
def get_importlist(c=Depends(conn)):
    """What the sheet offers: the predefined web pages, my Hardcover lists and shelves (null without
    Hardcover), Calibre's Read column with its To read choice (null without one), Daf's shelves (not the Kindle's)."""
    from . import hardcover, importlist
    try:
        hc = importlist.hardcover_sources() if hardcover._key() else None
    except Exception:  # noqa: BLE001 - the other ways in still work
        hc = None
    shelves = [{"id": s["id"], "name": s["name"], "hardcover": s["hardcover"]} for s in _shelf_list(c) if s["kindle"] is None]
    return {"sites": importlist.sites(), "hardcover": hc, "read": importlist.read_column(config.load_settings()), "shelves": shelves}


@app.post("/api/catalog/importlist/read", dependencies=[Depends(user)])
def post_importlist_read(b=Depends(json_body)):
    """The list in: {source: text {text, form, pattern} | table {data (base64) or text, delimiter,
    columns, headings} | web {url, config, xpaths} | hardcover {list}} → {rows, each matched} or
    {table} (a table without columns yet: its first rows and a guess)."""
    from . import importlist
    r = _il(importlist.read, b)
    if "rows" in r:
        r["rows"] = _il(importlist.prepare, r["rows"], _il_books())
    return r


@app.post("/api/catalog/importlist/match", dependencies=[Depends(user)])
def post_importlist_match(b=Depends(json_body)):
    """Rows changed by hand, matched again: {rows} → {rows}."""
    from . import importlist
    return {"rows": importlist.match(importlist.clean_rows((b or {}).get("rows")), _il_books())}


@app.get("/api/catalog/importlist/search", dependencies=[Depends(user)])
def get_importlist_search(q: str = ""):
    """A row's book picked by hand: the library's books with every word in the title, authors or series."""
    from . import importlist
    s = config.load_settings()
    return {"books": [x for x in importlist.search(_il_books(), q[:200], 60) if not library.is_private(x["title"], s)][:30]}


IMPORT_BATCH = 10                                   # Import list's empty books per Calibre run (Stop comes between)


@app.post("/api/catalog/importlist/apply", dependencies=[Depends(user)])
def post_importlist_apply(b=Depends(json_body), c=Depends(conn)):
    """The list's books, all at once, as a job (GET /api/catalog/job/{job}): {add: [rows] → empty books
    with add_tag and add_read (the Read column's To read choice), have: [calibre ids] with have_tag;
    add_shelf and have_shelf put them on a Daf shelf}. Its done: {added: [ids], tagged, shelved, failed}."""
    from . import calibrewrite, importlist
    b = b if isinstance(b, dict) else {}
    add = importlist.clean_rows(b.get("add"))[:1000]
    have = list(dict.fromkeys(int(i) for i in b.get("have") or [] if str(i).isdigit()))[:2000]
    add_tags, have_tags = importlist.tags_from(b.get("add_tag")), importlist.tags_from(b.get("have_tag"))
    read = None
    if b.get("add_read") and add:
        rc = importlist.read_column(config.load_settings())
        if not rc:
            raise HTTPException(400, "Calibre has no Read column with a To read choice")
        read = {rc["key"]: rc["choice"]}
    shelves = {}
    for k in ("add_shelf", "have_shelf"):
        sid = str(b.get(k) or "") or None
        if sid and not c.execute("SELECT 1 FROM shelves WHERE id = ? AND kindle IS NULL", (sid,)).fetchone():
            raise HTTPException(400, "No such shelf")
        shelves[k] = sid
    if not have_tags and not shelves["have_shelf"]:
        have = []
    if not add and not have:
        raise HTTPException(400, "Nothing to do")
    names = {cid: (x.get("title"), x.get("authors") or []) for cid, x in catalog.calibre_rows()[0].items() if cid in set(have)}

    def work(stop):
        # The empty books ten at a time, so Stop (Jobs) can come between them: the ones added stay,
        # and get their tags, Daf rows and shelves like the rest
        res, added, empty = {}, [], importlist.empty_books(add, add_tags, read) if add else []
        if have and have_tags:
            res.update(calibrewrite.run([{"op": "tags", "ids": have, "add": have_tags}], timeout=900))
        for i in range(0, len(empty), IMPORT_BATCH):
            if stop():
                break
            r = calibrewrite.run([{"op": "add_empty", "books": empty[i:i + IMPORT_BATCH]}], timeout=900)
            added += r.pop("added", None) or []
            res.update(r)
        out = {"added": added, "tagged": len(have) if have_tags else 0, "shelved": 0, "failed": []}
        c2 = db.connect()
        try:
            importlist.add_daf_rows(c2, {i: (res[i]["title"], res[i]["authors"]) for i in added if res.get(i)} | names, config.load_settings())
            c2.commit()
            for sid, ids in ((shelves["add_shelf"], added), (shelves["have_shelf"], have)):
                for cid in ids if sid else []:
                    try:
                        _shelf_put(c2, sid, f"cal:{cid}")
                        out["shelved"] += 1
                    except HTTPException as e:
                        out["failed"].append({"id": cid, "error": e.detail})
                    c2.commit()
        finally:
            c2.close()
        if added:
            _after_removal({})                  # Daf's book list built again, away from here (as after a restore)
        return out
    return {"job": calibrewrite.name(calibrewrite.start_job(work, stoppable=True), "import", "Import a list of one book", "Import a list of {} books", n=len(add) + len(have))}


# ---- Edit book: a Calibre book's insides, on a working copy (ebookedit.py, web/ebookedit.js) ----
# Calibre's slow parts (opening, the checker, the contents, Polish's tools, Save) are jobs:
# {job}, then GET /api/catalog/jobs/{job} → {running, done, error}.
def _ebx(fn, *a):
    from . import ebookedit
    try:
        return fn(*a)
    except ebookedit.EditError as e:
        raise HTTPException(400, str(e))


def _ebx_job(fn, *a):
    from . import calibrewrite
    return {"job": calibrewrite.start_job(lambda: fn(*a))}


@app.get("/api/ebookedit/{cid}", dependencies=[Depends(user)])
def get_ebookedit(cid: int, c=Depends(conn)):
    """{title, formats it can open, copy (its meta) | None, stale, daf_id}."""
    from . import ebookedit
    r = _ebx(ebookedit.status, cid)
    row = c.execute("SELECT id FROM books WHERE calibre_id = ?", (cid,)).fetchone()
    r["daf_id"] = row[0] if row else None
    return r


@app.post("/api/ebookedit/{cid}/open", dependencies=[Depends(user)])
def post_ebookedit_open(cid: int, b=Depends(json_body)):
    from . import ebookedit
    return _ebx_job(ebookedit.open_copy, cid, str((b or {}).get("fmt") or "") or None)


@app.get("/api/ebookedit/{cid}/files", dependencies=[Depends(user)])
def get_ebookedit_files(cid: int):
    from . import ebookedit
    r = _ebx(ebookedit.files, cid)
    r["meta"], r["checkpoints"] = ebookedit.meta(cid), ebookedit.checkpoints(cid)
    return r


@app.get("/api/ebookedit/{cid}/text", dependencies=[Depends(user)])
def get_ebookedit_text(cid: int, name: str):
    from . import ebookedit
    return {"name": name, "text": _ebx(ebookedit.read_text, cid, name)}


@app.put("/api/ebookedit/{cid}/text", dependencies=[Depends(user)])
def put_ebookedit_text(cid: int, b=Depends(json_body)):
    from . import ebookedit
    b = b if isinstance(b, dict) else {}
    return {"changed": _ebx(ebookedit.write_text, cid, str(b.get("name") or ""), b.get("text"))}


@app.get("/api/ebookedit/{cid}/raw/{name:path}", dependencies=[Depends(user)])
def get_ebookedit_raw(cid: int, name: str):
    """A file of the working copy as itself, for the preview (its CSS and pictures come the same way).
    The book's own scripts never run: the preview's frame is sandboxed, and so is this answer."""
    from . import ebookedit
    p, mt = _ebx(ebookedit.raw, cid, name)
    return FileResponse(p, media_type=mt, headers={"Cache-Control": "no-store",
                                                   "Content-Security-Policy": "sandbox allow-same-origin; script-src 'none'; object-src 'none'"})


@app.get("/api/ebookedit/{cid}/ids", dependencies=[Depends(user)])
def get_ebookedit_ids(cid: int, name: str):
    from . import ebookedit
    return {"ids": _ebx(ebookedit.ids, cid, name)}


@app.post("/api/ebookedit/{cid}/find", dependencies=[Depends(user)])
def post_ebookedit_find(cid: int, b=Depends(json_body)):
    """{find, regex, case, where: file | text | styles, name} → {total, files, matches}."""
    from . import ebookedit
    return _ebx(ebookedit.find, cid, b if isinstance(b, dict) else {})


@app.post("/api/ebookedit/{cid}/replace", dependencies=[Depends(user)])
def post_ebookedit_replace(cid: int, b=Depends(json_body)):
    """The same, with {replace}: every match, or with {at} the one match starting there."""
    from . import ebookedit
    return _ebx(ebookedit.replace, cid, b if isinstance(b, dict) else {})


@app.post("/api/ebookedit/{cid}/calibre", dependencies=[Depends(user)])
def post_ebookedit_calibre(cid: int, b=Depends(json_body)):
    """One of Calibre's tools on the copy, as a job: {op: check | fix | toc | toc_generate {kind} |
    toc_save {toc, title} | polish {tool} | remove {names} | rename {map}}."""
    from . import ebookedit
    b = dict(b) if isinstance(b, dict) else {}
    op = str(b.pop("op", ""))
    _ebx(ebookedit._need, cid)
    return _ebx_job(ebookedit.tool, cid, op, b)


@app.post("/api/ebookedit/{cid}/add", dependencies=[Depends(user)])
async def post_ebookedit_add(cid: int, request: Request, name: str = ""):
    """A file for the book (the body, named by ?name=), as a job."""
    from . import ebookedit
    data = await request.body()
    await run_in_threadpool(_ebx, ebookedit._need, cid)
    return _ebx_job(ebookedit.add_file, cid, name, data)


@app.get("/api/ebookedit/{cid}/checkpoints", dependencies=[Depends(user)])
def get_ebookedit_checkpoints(cid: int):
    from . import ebookedit
    return {"checkpoints": ebookedit.checkpoints(cid)}


@app.post("/api/ebookedit/{cid}/checkpoints/{n}", dependencies=[Depends(user)])
def post_ebookedit_restore(cid: int, n: int):
    from . import ebookedit
    return _ebx(ebookedit.restore, cid, n)


@app.post("/api/ebookedit/{cid}/save", dependencies=[Depends(user)])
def post_ebookedit_save(cid: int):
    """The copy, built again by Calibre, in place of the book's file in Calibre (a job)."""
    from . import ebookedit
    _ebx(ebookedit._need, cid)
    return _ebx_job(ebookedit.save, cid)


@app.post("/api/ebookedit/{cid}/close", dependencies=[Depends(user)])
def post_ebookedit_close(cid: int):
    from . import ebookedit
    return ebookedit.close(cid)


@app.delete("/api/ebookedit/{cid}", dependencies=[Depends(user)])
def delete_ebookedit(cid: int):
    """Discard: the working copy goes, and Calibre's book stays as it was."""
    from . import ebookedit
    ebookedit.discard(cid)
    return {"ok": True}


# ---- Edit book's Check spelling and Reports (ebooktools.py, web/ebooktools.js): Calibre's, on the copy ----
@app.post("/api/ebookedit/{cid}/spell", dependencies=[Depends(user)])
def post_ebookedit_spell(cid: int):
    """Check spelling: every word with its language and count, as a job (GET /api/catalog/jobs/{job}: done)."""
    from . import ebooktools
    _ebx(ebooktools.E._need, cid)
    return _ebx_job(ebooktools.spell, cid)


@app.post("/api/ebookedit/{cid}/spell/suggest", dependencies=[Depends(user)])
def post_ebookedit_suggest(cid: int, b=Depends(json_body)):
    """{word, lang} → {suggestions, dictionary}."""
    from . import ebooktools
    b = b if isinstance(b, dict) else {}
    return _ebx(ebooktools.suggest, cid, b.get("word"), b.get("lang"))


@app.post("/api/ebookedit/{cid}/spell/add", dependencies=[Depends(user)])
def post_ebookedit_add_word(cid: int, b=Depends(json_body)):
    """{word, lang} into Calibre's user dictionary."""
    from . import ebooktools
    b = b if isinstance(b, dict) else {}
    return _ebx(ebooktools.add_word, cid, b.get("word"), b.get("lang"))


@app.post("/api/ebookedit/{cid}/spell/change", dependencies=[Depends(user)])
def post_ebookedit_change_all(cid: int, b=Depends(json_body)):
    """Change all: {word, to, lang}, a checkpoint first, as a job (done: {changed, recognized, checkpoint})."""
    from . import ebooktools
    b = b if isinstance(b, dict) else {}
    word, to, lang = (_ebx(ebooktools._word, b.get("word")), _ebx(ebooktools._word, b.get("to")), _ebx(ebooktools._lang, b.get("lang")))
    _ebx(ebooktools.E._need, cid)
    return _ebx_job(ebooktools.change_all, cid, word, to, lang)


@app.post("/api/ebookedit/{cid}/reports", dependencies=[Depends(user)])
def post_ebookedit_reports(cid: int):
    """Reports: {files, words, images, links, chars, css}, as a job."""
    from . import ebooktools
    _ebx(ebooktools.E._need, cid)
    return _ebx_job(ebooktools.reports, cid)


# ---- Edit book's other tools (ebookmore.py): Split, Merge, Beautify, Check external links, the character map ----
def _ebt_name(b):
    n = (b or {}).get("name") if isinstance(b, dict) else None
    return str(n) if isinstance(n, str) and n else None


@app.post("/api/ebookedit/{cid}/split", dependencies=[Depends(user)])
def post_ebookedit_split(cid: int, b=Depends(json_body)):
    """Calibre's split of an HTML file before the element at the cursor: {name, at (characters into
    the file's text)}. A job: done = {bottom (the new file), checkpoint}."""
    from . import ebookedit, ebookmore
    _ebx(ebookedit._need, cid)
    name, at = _ebt_name(b), (b or {}).get("at") if isinstance(b, dict) else None
    if not name or not isinstance(at, int) or isinstance(at, bool):
        raise HTTPException(400, "Which file, and where")
    return _ebx_job(ebookmore.split, cid, name, at)


@app.post("/api/ebookedit/{cid}/merge", dependencies=[Depends(user)])
def post_ebookedit_merge(cid: int, b=Depends(json_body)):
    """Calibre's merge: {category: text | styles, names, master}. A job: done = {master, checkpoint}."""
    from . import ebookedit, ebookmore
    _ebx(ebookedit._need, cid)
    b = b if isinstance(b, dict) else {}
    names = b.get("names") if isinstance(b.get("names"), list) else []
    return _ebx_job(ebookmore.merge, cid, str(b.get("category") or ""), names[:500], str(b.get("master") or ""))


@app.post("/api/ebookedit/{cid}/beautify", dependencies=[Depends(user)])
def post_ebookedit_beautify(cid: int, b=Depends(json_body)):
    """Calibre's Beautify: {name} for one file, {} for all of them. A job: done = {checkpoint}."""
    from . import ebookedit, ebookmore
    _ebx(ebookedit._need, cid)
    return _ebx_job(ebookmore.beautify, cid, _ebt_name(b))


@app.post("/api/ebookedit/{cid}/extlinks", dependencies=[Depends(user)])
def post_ebookedit_extlinks(cid: int):
    """Check external links, as a job: done = {links: [{href, at: [[name, line, col]], status: ok |
    redirected | broken | skipped, code, error, url}], more (links past the first 400)}."""
    from . import ebookedit, ebookmore
    _ebx(ebookedit._need, cid)
    return _ebx_job(ebookmore.external_links, cid)


@app.get("/api/charmap", dependencies=[Depends(user)])
def get_charmap(q: str | None = None, first: int | None = None, last: int | None = None):
    """Insert special character: {categories, favorites}, or ?q= the characters by name, or
    ?first=&last= a category's. Each character [code point, name]."""
    from . import ebookmore
    return ebookmore.chars(q, first, last)


@app.put("/api/nightstand", dependencies=[Depends(user)])
async def put_nightstand(request: Request, c=Depends(conn)):
    body = await request.json()
    ids = [i for i in body.get("ids", []) if isinstance(i, str)]
    if len(ids) > 3:
        raise HTTPException(400, "Three books at most. Take one off first.")
    known = {r[0] for r in c.execute(f"SELECT id FROM books WHERE id IN ({','.join('?' * len(ids))})", ids)} if ids else set()
    s = config.load_settings()
    s["nightstand"] = [i for i in ids if i in known]
    if body.get("not_nightstand"):
        s["not_nightstand"] = list({*(s.get("not_nightstand") or []), body["not_nightstand"]})[-20:]
    config.save_settings(s)
    return {"nightstand": s["nightstand"]}


def _folded(s):
    """Text to search in: lower case, without accents or Hebrew points."""
    return "".join(ch for ch in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(ch)).casefold()


@app.get("/api/books/search", dependencies=[Depends(user)])
def search_book_list(q: str = "", c=Depends(conn)):
    """The Books page's search: every word somewhere in a book's title, its author, its series in
    Calibre or the name of a shelf it's on. The books whose title has the whole search come first,
    then the ones read last."""
    words = _folded(q).split()[:12]
    if not words:
        return {"books": []}
    series = ebooks.all_series()
    shelves = {}
    for book_id, name in c.execute("SELECT sb.book_id, s.name FROM shelf_books sb JOIN shelves s ON s.id = sb.shelf_id ORDER BY s.name"):
        shelves.setdefault(book_id, []).append(name)
    whole, out = " ".join(words), []
    for r in c.execute("SELECT * FROM books WHERE kind = 'book' AND private = 0 AND id NOT IN (SELECT book_id FROM manga_books) "
                       "ORDER BY COALESCE(last_read, 0) DESC, title"):
        ser = series.get(r["calibre_id"]) if r["calibre_id"] else None
        hay = _folded(" ".join([r["title"] or "", r["author"] or "", ser[0] if ser else "", *shelves.get(r["id"], [])]))
        if all(w in hay for w in words):
            out.append((r, ser))
    out.sort(key=lambda x: whole not in _folded(x[0]["title"]))         # stable: read last stays first within each
    readable = ebooks.readable_ids(c) if out else set()
    hl = {r[0]: r[1] for r in c.execute("SELECT book_id, COUNT(*) FROM highlights WHERE deleted = 0 GROUP BY book_id")} if out else {}
    return {"books": [_book_card(r) | {"readable": r["id"] in readable, "highlights": hl.get(r["id"], 0), "shelves": shelves.get(r["id"], []),
                                        "series": {"name": ser[0], "index": ser[1]} if ser else None} for r, ser in out[:150]],
            "count": len(out)}


# ---- adding a book: Hardcover's catalog, then its file into Calibre (hardcover.add_book, bookfiles.py) ----

@app.get("/api/books/find", dependencies=[Depends(user)])
def find_books(q: str = "", c=Depends(conn)):
    """Books on Hardcover for a title, author or ISBN, with what Daf and Hardcover have of each."""
    from . import hardcover
    try:
        return {"hits": hardcover.find_books(c, q)}
    except hardcover.HardcoverError as e:
        raise HTTPException(502, str(e))


@app.post("/api/books/add", dependencies=[Depends(user)])
async def add_book(request: Request, c=Depends(conn)):
    """{hc_book_id, status: 1 Want to read | 2 Reading | 0 just Daf, kindle_shelf?}: the book in Daf now."""
    from . import hardcover
    b = await _body(request)
    try:
        hid = int(b.get("hc_book_id"))
    except (TypeError, ValueError):
        raise HTTPException(400, "Which book?")
    status = int(b.get("status") if b.get("status") is not None else 1)
    shelf = str(b.get("kindle_shelf") or "").strip()[:80] or None
    try:
        book_id = await asyncio.to_thread(hardcover.add_book, c, config.load_settings(), hid, status if status in (1, 2) else None, shelf)
    except hardcover.HardcoverError as e:
        raise HTTPException(502, str(e))
    return {"book_id": book_id}


@app.post("/api/books/{book_id}/file", dependencies=[Depends(user)])
async def post_book_file(book_id: str, request: Request, c=Depends(conn)):
    """The book's file (multipart: file, kindle_shelf?, force?), to Calibre through Daf's import folder."""
    from . import bookfiles
    form = await request.form()
    f = form.get("file")
    if f is None or not getattr(f, "filename", None):
        raise HTTPException(400, "No file")
    data = await f.read(bookfiles.MAX_BYTES + 1)
    try:
        name = bookfiles.attach(c, book_id, f.filename, data, str(form.get("kindle_shelf") or "").strip()[:80] or None,
                                force=str(form.get("force") or "") in ("1", "true"))
    except bookfiles.Exists as e:
        return JSONResponse({"detail": str(e), "book_id": e.book_id}, status_code=409)
    except KeyError:
        raise HTTPException(404, "No such book")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"name": name, "file": bookfiles.pending(c, book_id)}


# ---- the Kindle's downloads (kindlequeue.py): its plugin fetches what's waiting on Wi-Fi ----

@app.get("/api/kindle/inbox")
def kindle_inbox(name=Depends(kindle_device), c=Depends(conn)):
    from . import courses, kindlequeue
    try:
        courses.kindle_readings(c)              # a course's readings, the day before their lecture
    except Exception:  # noqa: BLE001 - the Kindle's own downloads come first
        logging.getLogger("daf").exception("courses.kindle_readings")
    return {"files": kindlequeue.inbox(c)}


@app.get("/api/kindle/inbox/{qid}/file")
def kindle_inbox_file(qid: str, name=Depends(kindle_device), c=Depends(conn)):
    from . import kindlequeue
    p, fname = kindlequeue.file_for(c, qid)
    if not p:
        raise HTTPException(404, "Not waiting any more")
    return FileResponse(p, media_type="application/epub+zip" if p.suffix == ".epub" else "application/octet-stream")


@app.post("/api/kindle/inbox/{qid}/done")
async def kindle_inbox_done(qid: str, request: Request, name=Depends(kindle_device), c=Depends(conn)):
    """{error?}: the plugin has the file in its shelf (or couldn't)."""
    from . import kindlequeue
    b = await _body(request)
    return {"ok": kindlequeue.done(c, qid, error=b.get("error"))}


@app.post("/api/kindle/shelves")
async def kindle_shelves_report(request: Request, name=Depends(kindle_device), c=Depends(conn)):
    """{shelves: [folder names in the Kindle's home folder], files: [{path, md5}]}, from the plugin.
    With files, Daf's Kindle shelves follow it, and the answer has the moves Daf asks of it."""
    from . import kindlequeue, kindleshelves
    b = await _body(request)
    out = {"shelves": kindlequeue.set_shelves(c, b.get("shelves") or [])}
    if isinstance(b.get("files"), list):
        out["moves"] = kindleshelves.report(c, b.get("folders") or b.get("shelves") or [], b["files"][:5000])
    return out


@app.post("/api/kindle/moves/{move_id}/done")
async def kindle_move_done(move_id: int, request: Request, name=Depends(kindle_device), c=Depends(conn)):
    """{path} where the book is now, or {error}: a move Daf asked for, made by the plugin (or not)."""
    from . import kindleshelves
    b = await _body(request)
    if not kindleshelves.done(c, move_id, b.get("error"), b.get("path")):
        raise HTTPException(404, "No such move")
    return {"ok": True}


# ---- Get books on the Kindle (kindlefetch.py): Daf's books that aren't on it, and Add a book's searches ----
@app.get("/api/kindle/library")
def kindle_library(q: str = "", name=Depends(kindle_device), c=Depends(conn)):
    from . import kindlefetch
    return {"results": kindlefetch.library(c, q)}


@app.get("/api/kindle/find")
def kindle_find(src: str = "hc", q: str = "", name=Depends(kindle_device), c=Depends(conn)):
    """src: hc (Hardcover), free (Standard Ebooks and Gutenberg) or sm (Shelfmark)."""
    from . import kindlefetch, shelfmark
    try:
        return kindlefetch.find(c, src, q)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except shelfmark.Unavailable as e:
        return {"results": [], "failed": [str(e)]}


@app.get("/api/kindle/releases")
def kindle_releases(provider: str = "", id: str = "", title: str = "", author: str = "", name=Depends(kindle_device)):
    from . import kindlefetch, shelfmark
    try:
        return kindlefetch.releases(provider, id, title, author)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except shelfmark.Unavailable as e:
        return {"results": [], "failed": [str(e)]}


@app.get("/api/kindle/details")
def kindle_details(since: str = "", name=Depends(kindle_device), c=Depends(conn)):
    """Each book on the Kindle as Daf has it now (kindlefetch.details), for the plugin to follow Daf's
    edits; {same: true} when nothing has changed since the answer whose `sig` it sends."""
    from . import kindlefetch
    books = kindlefetch.details(c)
    sig = hashlib.sha1(json.dumps(books, sort_keys=True).encode()).hexdigest()[:16]
    return {"sig": sig, "same": True} if since == sig else {"sig": sig, "books": books}


@app.post("/api/kindle/get")
def kindle_get(b=Depends(json_body), name=Depends(kindle_device), c=Depends(conn)):
    """{do, shelf}: what a tap on Get books does (kindlefetch.get) → {when: now | later | want}."""
    from . import freebooks, hardcover, kindlefetch, shelfmark
    b = b if isinstance(b, dict) else {}
    try:
        return kindlefetch.get(c, b.get("do"), b.get("shelf"))
    except KeyError:
        raise HTTPException(410, "That file has gone stale. Search again")
    except LookupError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except (hardcover.HardcoverError, shelfmark.Unavailable) as e:
        raise HTTPException(502, str(e))
    except OSError as e:
        raise HTTPException(502, f"The download didn't work: {e}")


@app.get("/api/kindle/shelves", dependencies=[Depends(user)])
def kindle_shelves(c=Depends(conn)):
    from . import kindlequeue
    return {"shelves": kindlequeue.shelves(c)}


@app.post("/api/books/{book_id}/kindle", dependencies=[Depends(user)])
async def put_on_kindle(book_id: str, request: Request, c=Depends(conn)):
    """{shelf}: the book to the Kindle on its next Wi-Fi sync; one still waiting for its file goes once Calibre has it."""
    from . import kindlequeue
    shelf = str((await _body(request)).get("shelf") or "").strip() or kindlequeue.DEFAULT_SHELF
    try:
        return {"kindle": kindlequeue.queue_book(c, book_id, shelf)}
    except kindlequeue.OnKindle as e:                  # one copy is enough: moved to that shelf instead, if it's another
        want = kindlequeue._shelf(shelf)
        if e.shelf == want:
            return {"there": e.shelf}
        from . import kindleshelves
        kindleshelves.move_to(c, want, book_id)
        return {"moved": want}
    except LookupError:
        b = c.execute("SELECT hc_id FROM books WHERE id = ?", (book_id,)).fetchone()
        if not b:
            raise HTTPException(404, "No such book")
        n = c.execute("UPDATE book_files SET kindle_shelf = ? WHERE book_id = ? AND cal_id IS NULL AND error IS NULL", (shelf, book_id)).rowcount
        if b["hc_id"]:
            n += c.execute("UPDATE book_adds SET kindle_shelf = ? WHERE hc_id = ?", (shelf, b["hc_id"])).rowcount
        if not n:
            raise HTTPException(409, "Daf doesn't have this book's file. Add it first, and it can go to the Kindle.")
        return {"kindle": {"shelf": shelf, "after_file": True}}


@app.delete("/api/books/{book_id}/kindle", dependencies=[Depends(user)])
def cancel_kindle(book_id: str, c=Depends(conn)):
    from . import kindlequeue
    kindlequeue.cancel(c, book_id)
    b = c.execute("SELECT hc_id FROM books WHERE id = ?", (book_id,)).fetchone()
    c.execute("UPDATE book_files SET kindle_shelf = NULL WHERE book_id = ?", (book_id,))
    if b and b["hc_id"]:
        c.execute("UPDATE book_adds SET kindle_shelf = NULL WHERE hc_id = ?", (b["hc_id"],))
    return {"ok": True}


@app.get("/api/books/{book_id}/excerpt", dependencies=[Depends(user)])
def get_book_excerpt(book_id: str, c=Depends(conn)):
    """The lines where you left off (excerpt.py), for the new look's Today: {text}, empty when there are none."""
    from . import excerpt
    try:
        t = excerpt.at(c, book_id)
    except Exception:  # noqa: BLE001 - a book Daf can't read here just has no lines
        logging.getLogger(__name__).exception("excerpt for %s", book_id)
        t = None
    return {"text": t or ""}


@app.get("/api/books/{book_id}", dependencies=[Depends(user)])
def get_book(book_id: str, c=Depends(conn)):
    b = c.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
    if not b:
        raise HTTPException(404, "No such book")
    secs = c.execute("SELECT source, SUM(seconds) FROM sessions s JOIN book_keys k ON k.key = 'md5:' || s.item "
                     "WHERE k.book_id = ? GROUP BY source", (book_id,)).fetchall()
    card = _book_card(b)
    card["private"] = bool(b["private"])
    card["minutes_kindle"] = round(sum(r[1] for r in secs) / 60) if secs else 0
    if re.match(r"^cal:\d+$", book_id):
        try:
            card["details"] = catalog.card_details(c, int(book_id[4:]))
        except Exception:  # noqa: BLE001 - Calibre unreadable must not break the book's page
            card["details"] = None
    card["highlights"] = _hl_rows(c, " AND h.book_id = ?", (book_id,))
    card["notes"] = [dict(r) for r in c.execute("SELECT * FROM reading_notes WHERE book_id = ? ORDER BY created DESC", (book_id,))]
    card["bookmarks"] = [dict(r) for r in c.execute("SELECT * FROM audio_bookmarks WHERE book_id = ? ORDER BY at", (book_id,))]
    from . import absapi
    card["audiobooks"] = absapi.audiobooks_of(c, book_id)      # the audiobooks that are this book (an abs: book: itself)
    card["on_nightstand"] = book_id in (config.load_settings().get("nightstand") or [])
    card["readable"] = ebooks.book_file(c, book_id)[0] is not None
    pos = c.execute("SELECT fraction, chapter, updated FROM book_positions WHERE book_id = ?", (book_id,)).fetchone()
    card["daf_position"] = dict(pos) if pos else None
    from . import bookstats
    card["stats"] = bookstats.stats(c, config.load_settings(), book_id, b["progress"], pos["fraction"] if pos else None)
    f = c.execute("SELECT freq FROM book_review WHERE book_id = ?", (book_id,)).fetchone()
    card["review_freq"] = f[0] if f else "normal"
    card["shelves"] = [r[0] for r in c.execute("SELECT shelf_id FROM shelf_books WHERE book_id = ?", (book_id,))]
    from . import bookfiles
    card["hc_id"] = b["hc_id"]
    card["file"] = bookfiles.pending(c, book_id)          # a file sent to Calibre from Daf, and how it went
    card["has_file"] = bool(b["calibre_id"])
    from . import kindlequeue
    card["kindle"] = kindlequeue.state(c, book_id)
    there = kindlequeue.on_kindle(c, book_id)
    card["on_kindle"] = {"path": there[0], "shelf": there[1]} if there else None
    if not card["kindle"]:                                  # waiting for its file, then the Kindle
        w = c.execute("SELECT kindle_shelf FROM book_files WHERE book_id = ? AND kindle_shelf IS NOT NULL AND cal_id IS NULL AND error IS NULL", (book_id,)).fetchone() \
            or (c.execute("SELECT kindle_shelf FROM book_adds WHERE hc_id = ? AND kindle_shelf IS NOT NULL", (b["hc_id"],)).fetchone() if b["hc_id"] else None)
        if w:
            card["kindle"] = {"shelf": w[0], "after_file": True}
    if not card["has_cover"] and b["hc_id"] and c.execute("SELECT cover FROM book_adds WHERE hc_id = ? AND cover IS NOT NULL", (b["hc_id"],)).fetchone():
        card["has_cover"] = True
    from . import shortlist
    card["starred"] = shortlist.is_on(c, "book", book_id)
    from . import paperbooks
    card["paper"] = paperbooks.info(c, book_id)
    return card


# ---- shelves ------------------------------------------------------------------------

def _shelf_list(c):
    out = []
    for r in c.execute("SELECT id, name, created, hc_list, kindle FROM shelves ORDER BY kindle IS NULL, lower(name)"):
        ids = [x for (x,) in c.execute("SELECT book_id FROM shelf_books WHERE shelf_id = ? ORDER BY added DESC", (r["id"],))]
        out.append({"id": r["id"], "name": r["name"], "count": len(ids), "covers": ids[:4], "hardcover": bool(r["hc_list"]),
                    "kindle": r["kindle"]})        # the Kindle's folder it is (kindleshelves.py), or None
    return out


# ---- Learn's areas (areas.py, web/learn.js) -------------------------------------------------

def _area_err(fn, *a):
    from . import areas
    try:
        return fn(*a)
    except KeyError:
        raise HTTPException(404, "No such area")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/areas", dependencies=[Depends(user)])
def get_areas(ref: list[str] = Query([]), c=Depends(conn)):
    """The areas; with ref (one or more), also the areas that has (or all of them have) in."""
    from . import areas
    return {"areas": areas.list_areas(c), "in": areas.areas_of(c, ref) if ref else [], "courses": bool(config.LECTURES)}


@app.post("/api/areas", dependencies=[Depends(user)])
def post_area(b=Depends(json_body), c=Depends(conn)):
    from . import areas
    aid = _area_err(areas.create, c, b.get("name"), b.get("goal") or "", b.get("color"), b.get("suggest", True) is not False)
    if b.get("suggest", True) is not False:
        areas.suggest_start(aid)
    return {"id": aid, "areas": areas.list_areas(c)}


@app.get("/api/courses", dependencies=[Depends(user)])
def get_courses(c=Depends(conn)):
    """The course folders under the lectures folder, each with its area when it's a course in Learn already (courses.py)."""
    from . import courses
    return {"folders": courses.folders(c)}


@app.post("/api/courses", dependencies=[Depends(user)])
def post_course(b=Depends(json_body), c=Depends(conn)):
    """A course folder into Learn: {folder}. Its lectures into the Library, and an area for it (made, or brought up to date)."""
    from . import areas, courses
    try:
        r = courses.add(c, str((b if isinstance(b, dict) else {}).get("folder") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return dict(r, areas=areas.list_areas(c))


@app.get("/api/areas/{aid}/class", dependencies=[Depends(user)])
def get_class(aid: str, c=Depends(conn)):
    """A course's classroom at a glance (classroom.summary): each lecture's work, the totals, the papers and the final."""
    from . import classroom
    try:
        a, k = classroom.course(c, aid)
    except KeyError:
        raise HTTPException(404, "No such course")
    return classroom.summary(c, aid, k)


@app.get("/api/areas/{aid}/class/{key}", dependencies=[Depends(user)])
def get_class_work(aid: str, key: str, c=Depends(conn)):
    """One thing made for a course (classroom.py: L<n>:notes, L<n>:homework, paper:1|2, final, listen:<n>, timeline,
    compare:<a>-<b>), with my answers;
    for a lecture, also my highlights and notes on it and whether it has a transcript."""
    from . import classroom
    try:
        classroom.check_key(key)
        a, k = classroom.course(c, aid)
        out = {"work": classroom.get(c, aid, key)}
        m = classroom.KEY.match(key)
        if m.group(2):
            lec = classroom.lecture(k, int(m.group(2)))
            out.update(lecture=lec, mine=classroom.mine(c, lec["id"]), transcript=bool(classroom.transcript(c, lec["id"], words=20)))
    except KeyError:
        raise HTTPException(404, "Not found")
    w = out["work"]
    if w and not w["busy"] and w["state"] == "making":          # (a making that was cut off by a restart)
        w["state"], w["error"] = "error", "Stopped: Again"
    return out


@app.post("/api/areas/{aid}/class/{key}", dependencies=[Depends(user)])
def post_class_work(aid: str, key: str, b=Depends(json_body), c=Depends(conn)):
    """{make: true} makes it (again) in the background; {quiz: i, choice: n} answers a quiz question; {answer: i, text}
    keeps an answer (or a paper, i 0) and checks it in the background; {new_quiz: true} a lecture's quiz again;
    {cards: true} a lecture's terms as flashcards."""
    from . import classroom
    b = b if isinstance(b, dict) else {}
    try:
        classroom.check_key(key)
        if b.get("make"):
            return {"work": classroom.make_start(c, aid, key)}
        if b.get("quiz") is not None:
            return classroom.choose(c, aid, key, int(b["quiz"]), int(b.get("choice", -1)))
        if b.get("answer") is not None:
            return {"work": classroom.answer(c, aid, key, int(b["answer"]), str(b.get("text") or ""))}
        if b.get("new_quiz"):
            return {"work": classroom.new_quiz(c, aid, key)}
        if b.get("cards"):
            m = classroom.KEY.match(key)
            if not m.group(2):
                raise ValueError("Cards come from a lecture")
            return {"made": classroom.cards(c, config.load_settings(), aid, int(m.group(2)))}
    except KeyError:
        raise HTTPException(404, "Not found")
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))
    raise HTTPException(400, "What to do?")


@app.get("/api/areas/{aid}/class/{key}/audio", dependencies=[Depends(user)])
def get_class_audio(aid: str, key: str, c=Depends(conn)):
    """A course's spoken recap (classroom.py, listen:<n>) as its MP3; FileResponse answers Range requests, so it seeks."""
    from . import classroom
    try:
        return FileResponse(classroom.audio_of(c, aid, key), media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=86400"})
    except KeyError:
        raise HTTPException(404, "Not found")


@app.get("/api/areas/{aid}/class-free", dependencies=[Depends(user)])
def get_class_free(aid: str, c=Depends(conn)):
    """The course's readings that Standard Ebooks or Gutenberg have (classroom.free)."""
    from . import classroom
    try:
        return {"free": classroom.free(c, aid)}
    except KeyError:
        raise HTTPException(404, "No such course")


@app.put("/api/areas/{aid}/pace", dependencies=[Depends(user)])
def put_course_pace(aid: str, b=Depends(json_body), c=Depends(conn)):
    """A course's pace: {days: [0 Sunday … 6], per, finish?} or {clear: true} (courses.set_pace)."""
    from . import courses
    try:
        courses.set_pace(c, aid, b if isinstance(b, dict) else {})
    except KeyError:
        raise HTTPException(404, "No such course")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.put("/api/areas/{aid}/kindle", dependencies=[Depends(user)])
def put_course_kindle(aid: str, b=Depends(json_body), c=Depends(conn)):
    """A course's To the Kindle switch: {on} (courses.set_kindle) → the readings it sent at once."""
    from . import courses
    try:
        sent = courses.set_kindle(c, aid, bool((b or {}).get("on")))
    except KeyError:
        raise HTTPException(404, "No such course")
    return {"ok": True, "sent": len(sent)}


@app.put("/api/areas/order", dependencies=[Depends(user)])
def put_area_order(b=Depends(json_body), c=Depends(conn)):
    from . import areas
    areas.reorder(c, [str(x) for x in b.get("ids") or []])
    return {"areas": areas.list_areas(c)}


@app.get("/api/areas/{aid}", dependencies=[Depends(user)])
def get_area(aid: str, c=Depends(conn)):
    from . import areas
    from . import areaagent
    p = _area_err(areas.page, c, aid)
    p["error"] = areas.error(aid)
    p.update(areaagent.extra(c, aid, p))
    return p


@app.put("/api/areas/{aid}", dependencies=[Depends(user)])
def put_area(aid: str, b=Depends(json_body), c=Depends(conn)):
    from . import areas
    _area_err(areas.update, c, aid, b)
    return {"areas": areas.list_areas(c)}


@app.delete("/api/areas/{aid}", dependencies=[Depends(user)])
def delete_area(aid: str, c=Depends(conn)):
    from . import areas
    areas.delete(c, aid)
    return {"areas": areas.list_areas(c)}


@app.post("/api/areas/{aid}/items", dependencies=[Depends(user)])
def post_area_item(aid: str, b=Depends(json_body), c=Depends(conn)):
    """Add to an area: a ref (book:, doc:, feed:), or a link, which is saved to the Library first (so is a Feed
    item given as doc:); gives the ref it's kept as."""
    from . import areas
    ref = str(b.get("ref") or "")
    url = str(b.get("url") or "").strip()
    feed = str(b.get("feed") or "").strip()
    if feed:                                            # a site or feed: followed (or found among the followed), then in the area
        if not re.match(r"^https?://\S+$", feed):
            raise HTTPException(400, "A link starting with http:// or https://, please")
        try:
            ref = "feed:" + areas._follow(c, feed)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(502, str(e)[:200])
    elif url:
        if not re.match(r"^https?://\S+$", url):
            raise HTTPException(400, "A link starting with http:// or https://, please")
        did = areas._save_link(c, url, str(b.get("title") or "").strip() or None)
        ref = ("doc:" + did) if did else ("url:" + url)
    try:
        ref = _area_err(areas.add, c, aid, ref)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001 - a Feed item that couldn't be saved to the Library
        raise HTTPException(502, str(e)[:200])
    return {"ref": ref}


@app.delete("/api/areas/{aid}/items", dependencies=[Depends(user)])
def delete_area_item(aid: str, ref: str, bad: int = 0, c=Depends(conn)):
    """Out of the area; with bad=1, not a good source (the helper won't suggest it again)."""
    from . import areas
    return {"ok": True, "skip": areas.remove(c, aid, ref, bool(bad))}


@app.put("/api/areas/{aid}/items/order", dependencies=[Depends(user)])
def put_area_items_order(aid: str, b=Depends(json_body), c=Depends(conn)):
    from . import areas
    areas.order_items(c, aid, [str(x) for x in b.get("refs") or []])
    return {"ok": True}


@app.post("/api/areas/{aid}/suggest", dependencies=[Depends(user)])
def post_area_suggest(aid: str, c=Depends(conn)):
    from . import areas
    if not c.execute("SELECT 1 FROM areas WHERE id = ?", (aid,)).fetchone():
        raise HTTPException(404, "No such area")
    return {"looking": areas.suggest_start(aid) or True}


# Areas home's Ask (areaagent.py, area ALL): across every area's things
@app.get("/api/learn/ask", dependencies=[Depends(user)])
def get_learn_ask(c=Depends(conn)):
    from . import areaagent
    return areaagent.home(c)


@app.post("/api/learn/ask", dependencies=[Depends(user)])
def post_learn_ask(b=Depends(json_body), c=Depends(conn)):
    from . import areaagent
    only = [str(x) for x in b.get("areas") or []] or None
    return {"id": _area_err(areaagent.ask_start, c, areaagent.ALL, b.get("q"), bool(b.get("anywhere")), only)}


@app.delete("/api/learn/ask/{cid}", dependencies=[Depends(user)])
def delete_learn_ask(cid: str, c=Depends(conn)):
    from . import areaagent
    areaagent.forget(c, areaagent.ALL, cid)
    return {"ok": True}


# an area's agent (areaagent.py): Ask, the plan, the Overview's layout; each answer comes in the background
@app.post("/api/areas/{aid}/ask", dependencies=[Depends(user)])
def post_area_ask(aid: str, b=Depends(json_body), c=Depends(conn)):
    from . import areaagent
    only = [str(x) for x in b.get("refs") or []] or None
    return {"id": _area_err(areaagent.ask_start, c, aid, b.get("q"), bool(b.get("anywhere")), only)}


@app.delete("/api/areas/{aid}/ask/{cid}", dependencies=[Depends(user)])
def delete_area_ask(aid: str, cid: str, c=Depends(conn)):
    from . import areaagent
    areaagent.forget(c, aid, cid)
    return {"ok": True}


@app.post("/api/areas/{aid}/plan", dependencies=[Depends(user)])
def post_area_plan(aid: str, b=Depends(json_body), c=Depends(conn)):
    from . import areaagent
    try:
        mins, weeks = int(b.get("mins") or 30), int(b.get("weeks") or 4)
    except (TypeError, ValueError):
        raise HTTPException(400, "Minutes and weeks, please")
    return {"working": _area_err(areaagent.plan_start, c, aid, mins, weeks) or True}


@app.put("/api/areas/{aid}/plan", dependencies=[Depends(user)])
def put_area_plan(aid: str, b=Depends(json_body), c=Depends(conn)):
    from . import areaagent
    try:
        _area_err(areaagent.plan_change, c, aid, b)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001 - a step's link that couldn't be saved
        raise HTTPException(502, str(e)[:200])
    return {"ok": True}


@app.post("/api/areas/{aid}/layout", dependencies=[Depends(user)])
def post_area_layout(aid: str, b=Depends(json_body), c=Depends(conn)):
    from . import areaagent
    return {"working": _area_err(areaagent.layout_start, c, aid, str(b.get("how") or "")) or True}


@app.put("/api/areas/{aid}/layout", dependencies=[Depends(user)])
def put_area_layout(aid: str, b=Depends(json_body), c=Depends(conn)):
    from . import areaagent
    _area_err(areaagent.layout_change, c, aid, b)
    return {"ok": True}


@app.post("/api/areas/suggestions/{sid}", dependencies=[Depends(user)])
def post_area_suggestion(sid: str, b=Depends(json_body), c=Depends(conn)):
    """A suggestion: add it (Add) or set it aside (skip)."""
    from . import areas
    if b.get("skip"):
        areas.skip(c, sid)
        return {"ok": True}
    if b.get("unskip"):
        areas.unskip(c, sid)
        return {"ok": True}
    try:
        return {"ref": areas.take(c, sid)}
    except KeyError:
        raise HTTPException(404, "No such suggestion")
    except Exception as e:  # noqa: BLE001 - a feed that won't follow, a page that won't save
        raise HTTPException(502, str(e)[:200])


@app.get("/api/shelves", dependencies=[Depends(user)])
def get_shelves(c=Depends(conn)):
    return {"shelves": _shelf_list(c)}


@app.post("/api/shelves", dependencies=[Depends(user)])
async def post_shelf(request: Request, c=Depends(conn)):
    b = await _body(request)
    name = " ".join(str(b.get("name") or "").split())[:60]
    if not name:
        raise HTTPException(400, "A name, please")
    if c.execute("SELECT 1 FROM shelves WHERE lower(name) = lower(?)", (name,)).fetchone():
        raise HTTPException(400, "There's a shelf by that name")
    sid = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "shelf"
    while c.execute("SELECT 1 FROM shelves WHERE id = ?", (sid,)).fetchone():
        sid += "-" + hashlib.sha1(f"{name}{time.time()}".encode()).hexdigest()[:4]
    c.execute("INSERT INTO shelves (id, name, created) VALUES (?, ?, ?)", (sid, name, int(time.time())))
    book = b.get("book")
    if isinstance(book, str) and c.execute("SELECT 1 FROM books WHERE id = ?", (book,)).fetchone():
        c.execute("INSERT OR IGNORE INTO shelf_books (shelf_id, book_id, added) VALUES (?, ?, ?)", (sid, book, int(time.time())))
    return {"id": sid, "shelves": _shelf_list(c)}


@app.get("/api/shelves/{shelf_id}", dependencies=[Depends(user)])
def get_shelf(shelf_id: str, c=Depends(conn)):
    sh = c.execute("SELECT id, name, hc_list, kindle FROM shelves WHERE id = ?", (shelf_id,)).fetchone()
    if not sh:
        raise HTTPException(404, "No such shelf")
    from . import hardcover
    readable = ebooks.readable_ids(c)
    hl = {r[0]: r[1] for r in c.execute("SELECT book_id, COUNT(*) FROM highlights WHERE deleted = 0 GROUP BY book_id")}
    books = [_book_card(r) | {"readable": r["id"] in readable, "highlights": hl.get(r["id"], 0)} for r in c.execute(
        "SELECT b.* FROM shelf_books s JOIN books b ON b.id = s.book_id WHERE s.shelf_id = ? ORDER BY s.added DESC", (shelf_id,))]
    return {"id": sh["id"], "name": sh["name"], "books": books, "hardcover": bool(sh["hc_list"]), "kindle": sh["kindle"],
            "hardcover_url": hardcover.list_url(c, sh["hc_list"]) if sh["hc_list"] else None}


@app.put("/api/shelves/{shelf_id}", dependencies=[Depends(user)])
async def put_shelf(shelf_id: str, request: Request, c=Depends(conn)):
    name = " ".join(str((await _body(request)).get("name") or "").split())[:60]
    if not name:
        raise HTTPException(400, "A name, please")
    if c.execute("SELECT 1 FROM shelves WHERE id = ? AND kindle IS NOT NULL", (shelf_id,)).fetchone():
        raise HTTPException(400, "This shelf is a folder on the Kindle. Rename it there, and it's renamed here on the next sync")
    from . import hardcover
    try:
        hardcover.list_rename(c, shelf_id, name)      # a Hardcover list is renamed there too
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Hardcover didn't rename the list: {e}")
    c.execute("UPDATE shelves SET name = ? WHERE id = ?", (name, shelf_id))
    return {"shelves": _shelf_list(c)}


@app.delete("/api/shelves/{shelf_id}", dependencies=[Depends(user)])
def delete_shelf(shelf_id: str, c=Depends(conn)):
    if c.execute("SELECT 1 FROM shelves WHERE id = ? AND kindle IS NOT NULL", (shelf_id,)).fetchone():
        raise HTTPException(400, "This shelf is a folder on the Kindle. Remove it there, and it goes from here on the next sync")
    if c.execute("SELECT 1 FROM shelves WHERE id = ? AND hc_list IS NOT NULL", (shelf_id,)).fetchone():
        raise HTTPException(400, "This shelf is one of your Hardcover lists. Delete the list on Hardcover and the shelf stays here as an ordinary one")
    c.execute("DELETE FROM shelf_books WHERE shelf_id = ?", (shelf_id,))
    c.execute("DELETE FROM shelves WHERE id = ?", (shelf_id,))
    return {"shelves": _shelf_list(c)}


@app.put("/api/shelves/{shelf_id}/books/{book_id}", dependencies=[Depends(user)])
def put_shelf_book(shelf_id: str, book_id: str, c=Depends(conn)):
    return _shelf_put(c, shelf_id, book_id)


@app.post("/api/shelves/{shelf_id}/books", dependencies=[Depends(user)])
def post_shelf_books(shelf_id: str, b=Depends(json_body), c=Depends(conn)):
    """Several books on a shelf at once, or off it ({ids, remove}): what dragging books onto a shelf
    and All books' Shelves list do. Each book as one would be put on alone (Hardcover lists and the
    Kindle's shelves change too); one that can't be says why, the rest go on."""
    b = b if isinstance(b, dict) else {}
    ids = [str(i) for i in b.get("ids") or [] if isinstance(i, str)][:500]
    if not ids:
        raise HTTPException(400, "No books")
    done, failed, kindle = 0, [], []
    for bid in ids:
        try:
            r = _shelf_take(c, shelf_id, bid) if b.get("remove") else _shelf_put(c, shelf_id, bid)
            done += 1
            if r.get("kindle"):
                kindle.append(r["kindle"])
        except HTTPException as e:
            failed.append({"id": bid, "error": e.detail})
        c.commit()
    return {"ok": True, "done": done, "failed": failed, "kindle": kindle}


def _shelf_put(c, shelf_id, book_id):
    sh = c.execute("SELECT kindle FROM shelves WHERE id = ?", (shelf_id,)).fetchone()
    if not sh or not c.execute("SELECT 1 FROM books WHERE id = ?", (book_id,)).fetchone():
        raise HTTPException(404, "No such shelf or book")
    if sh["kindle"] is not None:                   # the Kindle's: the book moves there on it, or goes to it
        from . import kindleshelves
        try:
            return {"ok": True, "kindle": kindleshelves.put(c, shelf_id, sh["kindle"], book_id)}
        except LookupError:
            raise HTTPException(409, "Daf doesn't have this book's file to send to the Kindle")
    from . import hardcover
    try:
        hardcover.list_add(c, shelf_id, book_id)
    except hardcover.HardcoverError as e:
        raise HTTPException(400, str(e))
    c.execute("INSERT OR IGNORE INTO shelf_books (shelf_id, book_id, added) VALUES (?, ?, ?)", (shelf_id, book_id, int(time.time())))
    return {"ok": True}


@app.delete("/api/shelves/{shelf_id}/books/{book_id}", dependencies=[Depends(user)])
def delete_shelf_book(shelf_id: str, book_id: str, c=Depends(conn)):
    return _shelf_take(c, shelf_id, book_id)


def _shelf_take(c, shelf_id, book_id):
    if c.execute("SELECT 1 FROM shelves WHERE id = ? AND kindle IS NOT NULL", (shelf_id,)).fetchone():
        from . import kindleshelves
        kindleshelves.take_off(c, shelf_id, book_id)        # to the Kindle's home folder
        return {"ok": True}
    from . import hardcover
    try:
        hardcover.list_remove(c, shelf_id, book_id)
    except hardcover.HardcoverError as e:
        raise HTTPException(502, f"Hardcover didn't take it off the list: {e}")
    c.execute("DELETE FROM shelf_books WHERE shelf_id = ? AND book_id = ?", (shelf_id, book_id))
    return {"ok": True}


@app.put("/api/books/{book_id}/review", dependencies=[Depends(user)])
async def put_book_review(book_id: str, request: Request, c=Depends(conn)):
    """How often this book comes up in the daily review: more, normal, less or never."""
    f = (await _body(request)).get("freq")
    if f not in ("more", "normal", "less", "never"):
        raise HTTPException(400, "more, normal, less or never")
    if not c.execute("SELECT 1 FROM books WHERE id = ?", (book_id,)).fetchone():
        raise HTTPException(404, "No such book")
    if f == "normal":
        c.execute("DELETE FROM book_review WHERE book_id = ?", (book_id,))
    else:
        c.execute("INSERT INTO book_review (book_id, freq) VALUES (?, ?) ON CONFLICT(book_id) DO UPDATE SET freq = excluded.freq", (book_id, f))
    return {"freq": f}


@app.get("/api/cover/{book_id}", dependencies=[Depends(user_or_device)])     # the widgets show covers too
def get_cover(book_id: str, c=Depends(conn)):
    p = library.cover_path(c, book_id)
    if not p:
        # A book added from Hardcover, without its file yet: Hardcover's cover, kept here like a page's picture.
        from . import pages
        r = c.execute("SELECT a.hc_id, a.cover FROM books b JOIN book_adds a ON a.hc_id = b.hc_id WHERE b.id = ?", (book_id,)).fetchone()
        if r and r["cover"]:
            if not r["cover"].startswith("/api/thumb/"):
                kept = pages.keep_thumb(r["cover"])
                if kept:
                    c.execute("UPDATE book_adds SET cover = ? WHERE hc_id = ?", (kept, r["hc_id"]))
                r = {"cover": kept}
            if r["cover"] and r["cover"].startswith("/api/thumb/"):
                p = pages.THUMBS / r["cover"].rsplit("/", 1)[1]
    from pathlib import Path
    if not p or not Path(str(p)).exists():
        raise HTTPException(404, "No cover")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=604800, stale-while-revalidate=2592000"})


@app.post("/api/notes", dependencies=[Depends(user)])
async def post_note(request: Request, c=Depends(conn)):
    body = await request.json()
    text = str(body.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "Empty note")
    s = config.load_settings()
    book_id = body.get("book_id")
    if not book_id:
        cur = library.current_kindle_book(c)
        if not cur or not cur["book"]:
            raise HTTPException(400, "No book to file it under")
        book_id, page, total = cur["book"]["id"], cur["page"], cur["total"]
    else:
        page, total = body.get("page"), None
    _nid, res = notes.add_reading_note(c, s, book_id, text, page, total, "text")
    return {"ok": True, "vault": res}


# ---- the reader -----------------------------------------------------------------

@app.get("/api/docs", dependencies=[Depends(user)])
def get_docs(where: str = "feed", tab: str = "", kind: str = "", cat: str = "", feed: str = "", limit: int = 100, offset: int = 0,
             sort: str = "new", source: str = "", author: str = "", minlen: float = 0, maxlen: float = 0, since: int = 0,
             hl: int = 0, fresh: int = 0, q: str = "", every: int = 0, c=Depends(conn)):
    """A list. `q` searches it (reader._search) and says how many it finds in each tab (`found`);
    `every` widens a search from the kind, folder or feed to the whole Library or Feed."""
    s = config.load_settings()
    if where not in ("feed", "library"):
        raise HTTPException(400, "feed or library")
    if every:
        kind, cat, feed = "", "", ""
    flt = {"source": source, "author": author, "minlen": minlen, "maxlen": maxlen, "since": since, "hl": hl, "fresh": fresh}
    items = reader.list_docs(c, s, where, tab or ("unseen" if where == "feed" else "inbox"), kind or None, cat or None,
                             min(max(limit, 1), 300), max(offset, 0), sort, feed or None, flt, q)
    out = {"items": items, "counts": reader.counts(c, s)}
    if q.strip():
        out["found"] = reader.found_tabs(c, s, where, kind or None, cat or None, feed or None, flt, q)
    return out


@app.get("/api/docs/counts", dependencies=[Depends(user)])
def get_doc_counts(c=Depends(conn)):
    return reader.counts(c, config.load_settings())


VIEW_KEYS = {"name": 60, "where": 10, "arg": 120, "tab": 10, "tag": 60, "sort": 12}


@app.get("/api/views", dependencies=[Depends(user)])
def get_views():
    return {"views": config.load_settings().get("views") or []}


@app.put("/api/views", dependencies=[Depends(user)])
async def put_views(request: Request):
    """Saved views: [{id, name, where (library|feed), arg (a kind or a feed folder), tab, tag, sort}]."""
    body = await _body(request)
    out = []
    for v in (body.get("views") or [])[:30]:
        if not isinstance(v, dict) or v.get("where") not in ("library", "feed") or not str(v.get("name") or "").strip():
            continue
        x = {k: str(v.get(k) or "")[:n] for k, n in VIEW_KEYS.items()}
        x["name"] = " ".join(x["name"].split())
        f = v.get("filter") if isinstance(v.get("filter"), dict) else {}
        x["filter"] = {k: f[k] for k in ("source", "author", "minlen", "maxlen", "since", "hl", "fresh")
                       if k in f and isinstance(f[k], (str, int, float, bool)) and f[k] not in ("", 0, False, None)}
        x["id"] = re.sub(r"[^a-z0-9-]", "", str(v.get("id") or "").lower())[:24] or hashlib.sha1(json.dumps(x, sort_keys=True).encode()).hexdigest()[:10]
        out.append(x)
    s = config.load_settings()
    s["views"] = out
    config.save_settings(s)
    return {"views": out}


@app.get("/api/docs/tags", dependencies=[Depends(user)])
def get_doc_tags(c=Depends(conn)):
    return {"tags": reader.all_doc_tags(c)}


@app.get("/api/recents", dependencies=[Depends(user)])
def get_recents(before: str | None = None, n: int = 7, c=Depends(conn)):
    """What was read, watched, listened to or opened, newest first (recents.py)."""
    from . import recents
    try:
        return recents.days(c, config.load_settings(), before=before, n=max(1, min(n, 31)))
    except ValueError:
        raise HTTPException(400, "before: a day, YYYY-MM-DD")


@app.get("/api/docs/{doc_id}", dependencies=[Depends(user)])
def get_doc(doc_id: str, request: Request, prefetch: int = 0, c=Depends(conn)):
    d = reader.get_doc(c, doc_id, prefetch=bool(prefetch))
    if not d:
        raise HTTPException(404, "Not found")
    if d.get("media_jf"):
        from . import lectures
        if not lectures.proxied(request):            # on Daf's own network its own copy is nearer
            d.pop("media_jf")
    from . import kindlesend
    d["kindle_sent"] = kindlesend.sent(c, doc_id)
    d["questions"] = ai.questions()
    d["in_library"] = reader.library_copy(c, d)          # saved already: the reader opens that copy
    if doc_id.startswith("sef:"):
        from . import sefaria
        d["sefaria"] = sefaria.meta(c, doc_id)         # its ref, book and the chapters on either side
    if d.get("kind") in ("video", "podcast") or d.get("reel"):
        r = c.execute("SELECT v FROM kv WHERE k = ?", ("vidat:" + doc_id,)).fetchone()
        d["video_at"] = float(r[0]) if r and r[0] else 0      # where it was stopped (reader.js keepAt)
    return d


@app.post("/api/kindle/send", dependencies=[Depends(user)])
def post_kindle_send(b=Depends(json_body), c=Depends(conn)):
    """Articles to the Kindle: one EPUB (a digest for several) into the Syncthing folder it shares."""
    from . import kindlesend
    ids = [i for i in ((b if isinstance(b, dict) else {}).get("ids") or []) if isinstance(i, str)][:50]
    if not ids:
        raise HTTPException(400, "Which documents?")
    try:
        return kindlesend.make_epub(c, ids)
    except ValueError as e:
        raise HTTPException(400, str(e))


async def _body(request):
    try:
        return await request.json()
    except ValueError:
        return {}


@app.post("/api/docs/{doc_id}/status", dependencies=[Depends(user)])
def post_doc_status(doc_id: str, body=Depends(json_body), c=Depends(conn)):
    try:
        reader.set_status(c, doc_id, body.get("status"))
    except KeyError:
        raise HTTPException(404, "Not found")
    except ValueError:
        raise HTTPException(400, "Unknown status")
    except Exception as e:  # noqa: BLE001 - FreshRSS or Karakeep said no
        raise HTTPException(502, str(e))
    return {"ok": True}


@app.put("/api/docs/{doc_id}/tags", dependencies=[Depends(user)])
def put_doc_tags(doc_id: str, body=Depends(json_body), c=Depends(conn)):
    try:
        tags = reader.set_doc_tags(c, doc_id, body.get("tags") or [])
    except KeyError:
        raise HTTPException(404, "Not found")
    except Exception as e:  # noqa: BLE001 - Karakeep said no
        raise HTTPException(502, str(e))
    return {"tags": tags, "all": reader.all_doc_tags(c)}


@app.post("/api/docs/bulk", dependencies=[Depends(user)])
def post_docs_bulk(body=Depends(json_body), c=Depends(conn)):
    """Many documents at once: {"ids": [...], "status": "archive" | "later" | "inbox" | "seen" | "unseen" | "deleted"}.
    Each one goes through the same path as a single change; the ones that fail are listed (one
    that's gone from Karakeep, say, when an Undo puts a batch back)."""
    ids = [i for i in (body.get("ids") or []) if isinstance(i, str)][:500]
    status = body.get("status")
    if status not in ("archive", "later", "inbox", "seen", "unseen", "deleted"):
        raise HTTPException(400, "Unknown status")
    done, failed = [], []
    for i in ids:
        try:
            reader.set_status(c, i, status)
            done.append(i)
        except Exception as e:  # noqa: BLE001 - one refusal must not stop the rest
            failed.append({"id": i, "error": str(e)[:200]})
    return {"done": done, "failed": failed}


@app.post("/api/docs/{doc_id}/full", dependencies=[Depends(user)])
def post_doc_full(doc_id: str, c=Depends(conn)):
    """The whole article from the item's page, for a feed that sends a summary."""
    from . import fulltext
    try:
        before, now = fulltext.load(c, doc_id)
    except KeyError:
        raise HTTPException(404, "Not found")
    except fulltext.FullTextError as e:
        raise HTTPException(422, str(e))
    return {"before": before, "words": now}


@app.post("/api/docs/{doc_id}/save", dependencies=[Depends(user)])
def post_doc_save(doc_id: str, c=Depends(conn)):
    try:
        return {"id": reader.save_to_library(c, doc_id)}
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, str(e))


@app.post("/api/add/link", dependencies=[Depends(user)])
def add_link(b=Depends(json_body), c=Depends(conn)):
    """A link typed or pasted into Daf: straight to Karakeep, then into the Library (its row is made
    now, as the extension's are, instead of reading all of Karakeep again)."""
    from . import pages
    url = str(b.get("url") or "").strip()
    if not re.match(r"^https?://\S+$", url):
        raise HTTPException(400, "A link starting with http:// or https://, please")
    try:
        doc_id, _ = pages.save_page(c, url, (b.get("title") or "").strip() or None)
    except Exception:  # noqa: BLE001 - Karakeep down: keep it in the inbox for the next sync
        phone.save_shared(c, url, str(b.get("title") or ""), "")
        return {"where": "inbox", "id": None}
    return {"where": "library", "id": doc_id}


# ---- Hardcover ----------------------------------------------------------------------

def _hc(fn, *a, **kw):
    from . import hardcover
    try:
        return fn(*a, **kw)
    except hardcover.HardcoverError as e:
        raise HTTPException(502, str(e))


@app.get("/api/hardcover", dependencies=[Depends(user)])
def hc_info(c=Depends(conn)):
    from . import hardcover
    if not hardcover._key():
        return {"connected": False}
    d = _hc(hardcover.fetch, c)
    counts = {}
    for ub in d["books"]:
        counts[hardcover.STATUS.get(ub["status_id"], "?")] = counts.get(hardcover.STATUS.get(ub["status_id"], "?"), 0) + 1
    last = c.execute("SELECT v FROM kv WHERE k = 'hc_last'").fetchone()
    return {"connected": True, "user": d["user"], "at": d["at"], "counts": counts, "linked": len(hardcover.hc_map(c)),
            "last": json.loads(last[0]) if last else None}


@app.get("/api/hardcover/shelf", dependencies=[Depends(user)])
def hc_shelf(status: int = 1, c=Depends(conn)):
    from . import hardcover
    return {"books": _hc(hardcover.shelf, c, status)}


@app.get("/api/hardcover/book/{book_id}", dependencies=[Depends(user)])
def hc_book(book_id: str, c=Depends(conn)):
    from . import hardcover
    return _hc(hardcover.book_status, c, book_id)


@app.put("/api/hardcover/book/{book_id}", dependencies=[Depends(user)])
async def hc_book_put(book_id: str, request: Request, c=Depends(conn)):
    from . import hardcover
    b = await _body(request)
    return _hc(hardcover.set_status, c, book_id, int(b["status_id"]) if b.get("status_id") else None,
               b.get("rating") if "rating" in b else None)


@app.post("/api/hardcover/book/{book_id}/finish", dependencies=[Depends(user)])
async def hc_book_finish(book_id: str, request: Request, c=Depends(conn)):
    from . import hardcover
    b = await _body(request)
    out = _hc(hardcover.finish, c, book_id, b.get("rating"), b.get("date"))
    hardcover.dismiss_finish(c, book_id)
    return out


@app.post("/api/hardcover/book/{book_id}/notyet", dependencies=[Depends(user)])
def hc_book_notyet(book_id: str, c=Depends(conn)):
    from . import hardcover
    hardcover.dismiss_finish(c, book_id)
    return {"ok": True}


@app.get("/api/hardcover/search", dependencies=[Depends(user)])
def hc_search(book_id: str = "", q: str = "", c=Depends(conn)):
    from . import hardcover
    return {"hits": _hc(hardcover.search, c, book_id or None, q or None)}


@app.post("/api/hardcover/book/{book_id}/link", dependencies=[Depends(user)])
async def hc_book_link(book_id: str, request: Request, c=Depends(conn)):
    from . import hardcover
    b = await _body(request)
    if not str(b.get("hc_book_id") or "").isdigit():
        raise HTTPException(400, "Which Hardcover book?")
    hardcover.link(c, book_id, int(b["hc_book_id"]))
    if b.get("status_id"):
        return _hc(hardcover.set_status, c, book_id, int(b["status_id"]))
    return _hc(hardcover.book_status, c, book_id)


# ---- flashcards ------------------------------------------------------------------------

@app.get("/api/cards/due", dependencies=[Depends(user)])
def cards_due(c=Depends(conn)):
    from . import cards
    items = cards.due(c, config.load_settings())
    for x in items:
        x["open"] = jump.href({"id": x["hl_id"], "book_id": x["book_id"]}, ebooks.readable_ids(c), set()) if x.get("book_id") else None
    return {"items": items}


@app.get("/api/highlights/{hl_id}/cards", dependencies=[Depends(user)])
def hl_cards(hl_id: str, c=Depends(conn)):
    from . import cards
    return {"cards": cards.for_highlight(c, hl_id)}


@app.post("/api/highlights/{hl_id}/cards", dependencies=[Depends(user)])
async def hl_card_save(hl_id: str, request: Request, c=Depends(conn)):
    from . import cards
    b = await _body(request)
    try:
        cid = cards.save(c, hl_id, b.get("kind"), b.get("front"), b.get("back"), b.get("id"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"id": cid, "cards": cards.for_highlight(c, hl_id)}


@app.post("/api/highlights/{hl_id}/cards/suggest", dependencies=[Depends(user)])
async def hl_card_suggest(hl_id: str, c=Depends(conn)):
    from . import cards
    import asyncio
    try:
        return await asyncio.to_thread(cards.suggest, c, hl_id)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, str(e))


@app.delete("/api/cards/{card_id}", dependencies=[Depends(user)])
def card_delete(card_id: str, c=Depends(conn)):
    from . import cards
    cards.delete(c, card_id)
    return {"ok": True}


@app.post("/api/cards/{card_id}/grade", dependencies=[Depends(user)])
async def card_grade(card_id: str, request: Request, c=Depends(conn)):
    from . import cards
    b = await _body(request)
    try:
        return cards.grade(c, config.load_settings(), card_id, b.get("grade"))
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---- newsletters ------------------------------------------------------------------------

@app.get("/api/newsletters", dependencies=[Depends(user)])
def get_newsletters(c=Depends(conn)):
    from .sources import newsletters
    if not newsletters.configured():
        return {"configured": False}
    s = config.load_settings()
    row = c.execute("SELECT v FROM kv WHERE k = 'nl_senders'").fetchone()
    cached = json.loads(row[0]) if row else None
    if not cached or time.time() - cached["at"] > 86400:
        try:
            cached = {"at": int(time.time()), "senders": newsletters.scan(c)}
        except Exception as e:  # noqa: BLE001
            raise HTTPException(502, f"Proton Mail Bridge didn't answer: {e}")
    return {"configured": True, "at": cached["at"], "senders": newsletters.ranked(c, s, cached["senders"]), "chosen": s["newsletters"],
            "count": c.execute("SELECT COUNT(*) FROM docs WHERE id LIKE 'nl:%'").fetchone()[0]}


@app.post("/api/newsletters/scan", dependencies=[Depends(user)])
def scan_newsletters(c=Depends(conn)):
    from .sources import newsletters
    try:
        out = newsletters.scan(c)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Proton Mail Bridge didn't answer: {e}")
    return {"senders": newsletters.ranked(c, config.load_settings(), out)}


@app.put("/api/newsletters", dependencies=[Depends(user)])
async def put_newsletters(request: Request, c=Depends(conn)):
    from .sources import newsletters
    import asyncio
    b = await _body(request)
    chosen = [str(x).lower() for x in (b.get("chosen") or []) if isinstance(x, str) and "@" in x][:200]
    s = config.load_settings()
    s["newsletters"] = chosen
    config.save_settings(s)
    try:
        n = await asyncio.to_thread(newsletters.sync, c, s)
    except Exception as e:  # noqa: BLE001
        return {"chosen": chosen, "imported": 0, "error": str(e)}
    return {"chosen": chosen, "imported": n}


@app.get("/api/feed/folders", dependencies=[Depends(user)])
def feed_folders(hidden: int = 0, c=Depends(conn)):
    """The Feed's folders (with hidden=1, the hidden ones too, for Follow a site in Daf; never for reader apps)."""
    from .sources import feedsrc
    try:
        return {"folders": feedsrc.get().folders(conn=c, **({"hidden": True} if hidden and feedsrc.daf() else {}))}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"{feedsrc.name()} didn't answer: {e}")


@app.get("/api/feed/sources", dependencies=[Depends(user)])
def get_feed_sources(c=Depends(conn)):
    """Folders and feeds with their unseen counts, for the Feed's source picker."""
    return reader.feed_sources(c, config.load_settings())


@app.get("/api/feed/manage", dependencies=[Depends(user)])
def get_feed_manage(c=Depends(conn)):
    """The Feeds page: every folder and feed, the hidden ones too, with its Show, pin, Edition dial, posts a
    week (the last four weeks), what's unseen, when it last had something new and whether it's failing."""
    from .sources import feedsrc, rss
    if not feedsrc.daf():
        raise HTTPException(409, "The Feeds page needs Daf to read the feeds itself")
    s = config.load_settings()
    exp, now = reader.expired_before(s), int(time.time())
    eff, fshow = rss.shows(c), rss.folder_shows(c)
    pins = set(s["feed_pins"]) if "feed_pins" in s else {"folder:" + f for f in rss.folders(c)}
    src = ((s.get("edition") or {}).get("sources") or {})
    # posts a week, by the posts' own dates: the Feed keeps four weeks of them, the pool (hidden) five days
    wk = {f: n / 4 for f, n in c.execute("SELECT feed, COUNT(*) FROM docs WHERE where_ = 'feed' AND feed IS NOT NULL AND COALESCE(published, added) >= ? "
                                         "GROUP BY feed", (now - 28 * 86400,))}
    for f, n in c.execute("SELECT feed, COUNT(*) FROM docs WHERE where_ = 'pool' AND feed IS NOT NULL AND COALESCE(published, added) >= ? GROUP BY feed",
                          (now - 5 * 86400,)):
        wk[f] = wk.get(f, 0) + n * 7 / 5
    last = {f: max(a or 0, b or 0) for f, a, b in c.execute("SELECT feed, MAX(published), MAX(added) FROM docs WHERE feed IS NOT NULL AND where_ IN ('feed', 'pool') "
                                                            "GROUP BY feed")}
    unseen = dict(c.execute("SELECT feed, COUNT(*) FROM docs WHERE where_ = 'feed' AND status = 'unseen' AND added >= ? AND feed IS NOT NULL "
                            "GROUP BY feed", (exp,)).fetchall())
    folders = {}
    for r in c.execute("SELECT * FROM feeds ORDER BY lower(title)"):
        name = r["folder"] or ""
        f = folders.setdefault(name, {"name": name, "show": fshow.get(name, "all"), "pinned": "folder:" + name in pins,
                                      "edition": src.get("folder:" + name, ""), "feeds": [], "week": 0, "unseen": 0})
        h = r["icon"] or ""
        x = {"id": r["id"], "title": r["title"] or r["url"], "url": r["url"], "site": r["site"] or "",
             "icon": h if h and any(rss.ICONS.glob(h + ".*")) else "", "own_show": r["show"], "show": eff.get(r["id"], "all"),
             "pinned": r["id"] in pins, "edition": src.get(r["title"] or "", ""), "week": round(wk.get(r["id"], 0), 1),
             "unseen": unseen.get(r["id"], 0), "last": last.get(r["id"]), "error": r["error"] if (r["errors"] or 0) >= 3 else None,
             "full": r["id"] in (s.get("feed_full") or []), "notify": r["id"] in (s.get("feed_notify") or [])}
        f["feeds"].append(x)
        f["week"] = round(f["week"] + x["week"], 1)
        f["unseen"] += x["unseen"]
    out = sorted(folders.values(), key=lambda f: (f["show"] == "hidden", f["name"] == "", f["name"].casefold()))
    return {"folders": out, "pins": [p for p in (s.get("feed_pins") if "feed_pins" in s else sorted(pins))], "hide_empty": bool(s.get("feed_pins_hide_empty"))}


@app.put("/api/feed/show", dependencies=[Depends(user)])
def put_feed_show(b=Depends(json_body), c=Depends(conn)):
    """{keys: ["folder:Name" | "feed/12", ...], show: "all" | "folder" | "hidden" | null (a feed: like its folder)}."""
    from .sources import rss
    keys = [k for k in (b.get("keys") or []) if isinstance(k, str) and (k.startswith("folder:") or re.fullmatch(r"feed/\d+", k))][:500]
    if not keys:
        raise HTTPException(400, "keys")
    try:
        moved = rss.set_show(c, keys, b.get("show"))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True, "moved": moved}


@app.get("/api/feed/icon/{h}", dependencies=[Depends(user)])
def get_feed_icon(h: str):
    from .sources import feedsrc
    if not re.fullmatch(r"[0-9a-f]{4,40}", h):
        raise HTTPException(404, "No such icon")
    try:
        data, kind = feedsrc.get().icon(h)
    except Exception:  # noqa: BLE001
        raise HTTPException(404, "No icon")
    # A site's SVG icon is the site's own file: opened by itself from Daf's address, it may not run anything.
    return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=604800",
                                                    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox"})


@app.post("/api/feed/seen", dependencies=[Depends(user)])
async def post_feed_seen(request: Request, c=Depends(conn)):
    """Mark all seen: {"cat"?: a folder, "feed"?: "feed/12", "older"?: seconds}. Returns the ids, so it can be undone."""
    b = await _body(request)
    try:
        ids = reader.mark_feed_seen(c, config.load_settings(), str(b.get("cat") or "") or None, str(b.get("feed") or "") or None,
                                    int(b["older"]) if str(b.get("older") or "").isdigit() else None)
    except Exception as e:  # noqa: BLE001 - FreshRSS said no
        from .sources import feedsrc
        raise HTTPException(502, f"{feedsrc.name()} didn't take it: {e}")
    return {"ids": ids}


@app.post("/api/feed/refresh", dependencies=[Depends(user)])
def post_feed_refresh(c=Depends(conn)):
    """Pull to refresh: what's new now, without waiting for the five-minute sync (from FreshRSS, or
    every feed read again when Daf reads them itself)."""
    from .sources import feedsrc
    if not sync._lock.acquire(timeout=45):
        return {"new": 0, "busy": True}
    try:
        src = feedsrc.get()
        new, total = src.sync(c, config.load_settings(), force=True) if feedsrc.daf() else src.sync(c, config.load_settings())
        reader.apply_edits(c)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"{feedsrc.name()} didn't answer: {e}")
    finally:
        sync._lock.release()
    return {"new": new, "counts": reader.counts(c, config.load_settings())}


@app.put("/api/feed/sources", dependencies=[Depends(user)])
async def put_feed_source(request: Request, c=Depends(conn)):
    """Rename a feed or move it: {"feed": "feed/12", "title"?: ..., "folder"?: ...}."""
    b = await _body(request)
    try:
        return reader.edit_feed(c, str(b.get("feed") or ""), b.get("title"), b.get("folder") if "folder" in b else None,
                                bool(b["full"]) if "full" in b else None, bool(b["notify"]) if "notify" in b else None)
    except KeyError:
        raise HTTPException(404, "Daf doesn't know that feed")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"FreshRSS didn't take it: {e}")


@app.delete("/api/feed/sources", dependencies=[Depends(user)])
def delete_feed_source(feed: str, c=Depends(conn)):
    """Unfollow a feed."""
    try:
        reader.unfollow_feed(c, feed)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"FreshRSS didn't take it: {e}")
    return {"ok": True}


@app.post("/api/add/feed", dependencies=[Depends(user)])
async def add_feed(request: Request, c=Depends(conn)):
    """Follow a site or feed (in FreshRSS, or Daf itself), in a folder; new posts show up in the Feed."""
    from .sources import feedsrc
    import asyncio
    b = await _body(request)
    url = str(b.get("url") or "").strip()
    if not re.match(r"^https?://\S+$", url):
        raise HTTPException(400, "A link starting with http:// or https://, please")
    try:
        name = await asyncio.to_thread(feedsrc.get().subscribe, url, str(b.get("folder") or "").strip() or None, conn=c)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"{feedsrc.name()} didn't take it: {e}")
    return {"name": name}


BOOK_EXTS = {".epub", ".kepub", ".mobi", ".azw3", ".azw", ".fb2", ".cbz"}


@app.get("/api/free/search", dependencies=[Depends(user)])
def get_free_search(q: str = "", site: str | None = None):
    """Standard Ebooks' and Project Gutenberg's searches (freebooks.py): site=se or pg for one."""
    from . import freebooks
    return freebooks.search(q, site)


@app.post("/api/free/add", dependencies=[Depends(user)])
def post_free_add(b=Depends(json_body), c=Depends(conn)):
    """A public-domain book into Calibre: {source: se|pg, id, title, author, force}."""
    from . import freebooks
    b = b or {}
    try:
        name = freebooks.add(c, str(b.get("source") or ""), str(b.get("id") or ""), str(b.get("title") or ""),
                             str(b.get("author") or ""), force=bool(b.get("force")))
    except freebooks.Exists as e:
        return JSONResponse({"detail": str(e), "book": e.book_id}, status_code=409)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except OSError as e:
        raise HTTPException(502, f"The download didn't work: {e}")
    return {"name": name}


@app.get("/api/otherlibrary", dependencies=[Depends(user)])
def get_otherlibrary(q: str = ""):
    """The other Calibre library (otherlibrary.py): its name, and what `q` finds there."""
    from . import otherlibrary
    nm = otherlibrary.name()
    return {"name": nm, "results": otherlibrary.search(q)["results"] if nm and q.strip() else []}


@app.get("/api/otherlibrary/cover/{book_id}", dependencies=[Depends(user)])
def get_otherlibrary_cover(book_id: int, w: int = 0):
    """The cover, or with ?w= a smaller copy (made once, kept in Daf's cache) for the shelf's rows."""
    from . import otherlibrary
    try:
        p = otherlibrary.cover(book_id, w or None)
    except ValueError:
        p = None
    if not p:
        raise HTTPException(404, "No cover")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=604800"})


def _otherlib():
    from . import otherlibrary
    if not otherlibrary.name():
        raise HTTPException(404, "There's no other library on this server")
    return otherlibrary


@app.get("/api/otherlibrary/shelf", dependencies=[Depends(user)])
def get_otherlibrary_shelf():
    """Its shelf (web/otherlib.js): {name, total, groups, tags, inside: how far search inside has read}."""
    from . import booktext
    return dict(_otherlib().shelf(), inside=booktext.status())


@app.get("/api/otherlibrary/books", dependencies=[Depends(user)])
def get_otherlibrary_books(tag: str = "", q: str = "", sort: str = "author", offset: int = 0, n: int = 60):
    """The books under a tag (or all of them), with `q` the ones whose title, authors or tags have the words."""
    return _otherlib().books(tag, q, sort, offset, n)


@app.get("/api/otherlibrary/book/{book_id}", dependencies=[Depends(user)])
def get_otherlibrary_book(book_id: int):
    try:
        return _otherlib().book(book_id)
    except KeyError:
        raise HTTPException(404, "That book isn't in the library")


@app.get("/api/otherlibrary/inside", dependencies=[Depends(user)])
def get_otherlibrary_inside(q: str = "", book: int | None = None, offset: int = 0):
    """Search inside its books (booktext.py): the books whose passages answer best, a few passages each;
    with `book`, every passage in that one, in order."""
    from . import booktext
    _otherlib()
    try:
        r = booktext.search(q, book=book, offset=max(0, offset))
    except ValueError as e:
        raise HTTPException(400, str(e))
    r["inside"] = booktext.status()
    return r


@app.get("/api/otherlibrary/passage/{part}", dependencies=[Depends(user)])
def get_otherlibrary_passage(part: int, q: str = "", before: int = 1, after: int = 1):
    """A passage and the ones around it (`before`, `after`: how many), the words of `q` marked."""
    from . import booktext
    _otherlib()
    try:
        return booktext.passage(part, q, max(0, min(5, before)), max(0, min(5, after)))
    except KeyError:
        raise HTTPException(404, "That passage isn't in the index any more")


@app.post("/api/otherlibrary/add", dependencies=[Depends(user)])
def post_otherlibrary_add(b=Depends(json_body), c=Depends(conn)):
    """One of its books into Daf's own library: {id, force}."""
    from . import freebooks, otherlibrary
    b = b if isinstance(b, dict) else {}
    try:
        return {"name": otherlibrary.add(c, int(b.get("id") or 0), force=bool(b.get("force")))}
    except freebooks.Exists as e:
        return JSONResponse({"detail": str(e), "book": e.book_id}, status_code=409)
    except (TypeError, ValueError) as e:
        raise HTTPException(400, str(e))
    except OSError:
        raise HTTPException(502, "That book's file couldn't be read")


@app.get("/api/shelfmark/search", dependencies=[Depends(user)])
def get_shelfmark_search(q: str = ""):
    """Shelfmark's book metadata search, for Add a book → Shelfmark."""
    from . import shelfmark
    try:
        return shelfmark.search(q)
    except shelfmark.Unavailable as e:
        raise HTTPException(502, str(e))


@app.get("/api/shelfmark/releases", dependencies=[Depends(user)])
def get_shelfmark_releases(provider: str = "", book_id: str = "", title: str = "", author: str = ""):
    """The releases Shelfmark can get for one book; their source URLs stay on the server."""
    from . import shelfmark
    try:
        return shelfmark.releases(provider, book_id, title, author)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except shelfmark.Unavailable as e:
        raise HTTPException(502, str(e))


@app.post("/api/shelfmark/download", dependencies=[Depends(user)])
def post_shelfmark_download(b=Depends(json_body)):
    """Queue a release Shelfmark returned: {id}. It downloads into Daf's import folder, and the import takes it from there."""
    from . import shelfmark
    try:
        return shelfmark.download(str((b or {}).get("id") or ""))
    except KeyError:
        raise HTTPException(404, "Those releases are out of date; find the book again")
    except shelfmark.Unavailable as e:
        raise HTTPException(502, str(e))


@app.get("/api/catalog/imports", dependencies=[Depends(user)])
def get_book_imports(c=Depends(conn)):
    """Daf's import folder (importer.py): {need: held and failed files, waiting, done: the last added}."""
    from . import importer
    return importer.listing(c)


@app.post("/api/catalog/imports/{iid}", dependencies=[Depends(user)])
def post_book_import(iid: int, b=Depends(json_body), c=Depends(conn)):
    """A held or failed file: {do: add | format | retry | drop}. add, format and retry run in the background."""
    from . import importer
    try:
        importer.decide(c, iid, str((b if isinstance(b, dict) else {}).get("do") or ""))
    except KeyError:
        raise HTTPException(404, "Nothing waiting under that number")
    except FileNotFoundError:
        raise HTTPException(410, "The file isn't there any more")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return importer.listing(c)


@app.post("/api/add/file", dependencies=[Depends(user)])
async def add_file(request: Request, c=Depends(conn)):
    """A file dropped on Daf. Books go to Calibre through Daf's import folder (importer.py; then
    Books, readable in Daf); PDFs go to Karakeep (then the Library's PDFs)."""
    form = await request.form()
    f = form.get("file")
    if f is None or not getattr(f, "filename", None):
        raise HTTPException(400, "No file")
    name = re.sub(r"[\\/:*?\"<>|\x00-\x1f]+", " ", f.filename).strip()[:150] or "book"
    ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    data = await f.read(200_000_001)
    if len(data) > 200_000_000:
        raise HTTPException(413, "Over 200 MB")
    if ext in BOOK_EXTS:
        from . import importer
        return {"where": "books", "name": importer.queue(c, name, data, "drop")}
    if ext == ".pdf":
        from .sources import karakeep
        import asyncio
        if not karakeep.writes():
            # Daf keeps the Library: the PDF is kept on the server (pdfdoc's folder) and read there
            from . import media, pages, pdfdoc
            if not data.startswith(b"%PDF"):
                raise HTTPException(400, "That isn't a PDF")
            new_id = pages.make_id()
            pdfdoc.DIR.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(pdfdoc.path_for(new_id).write_bytes, data)
            title = " ".join(str(form.get("title") or name.rsplit(".", 1)[0]).split())[:300]
            c.execute("INSERT INTO docs (id, kind, where_, status, title, author, source, category, url, added) "
                      "VALUES (?, 'pdf', 'library', 'inbox', ?, '', 'PDF', '', NULL, ?)", (new_id, title, int(time.time())))
            media.queue(c, "pdf", new_id)
            return {"where": "library", "id": new_id}
        try:
            bm = await asyncio.to_thread(karakeep.upload_pdf, name, data, form.get("title") or None)
            await asyncio.to_thread(karakeep.sync, c)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(502, f"Karakeep didn't take it: {e}")
        return {"where": "library", "id": "kk:" + bm["id"] if bm.get("id") else None}
    raise HTTPException(400, "Daf takes links, EPUB, MOBI, AZW3, FB2, CBZ and PDF")


@app.put("/api/docs/{doc_id}/star", dependencies=[Depends(user)])
def put_doc_star(doc_id: str, b=Depends(json_body), c=Depends(conn)):
    try:
        reader.set_starred(c, doc_id, bool(b.get("starred")))
    except KeyError:
        raise HTTPException(404, "No such document")
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Karakeep didn't answer: {e}")
    return {"ok": True}


@app.post("/api/docs/{doc_id}/summary", dependencies=[Depends(user)])
async def post_doc_summary(doc_id: str, c=Depends(conn)):
    """Summarize one document now (the Feed's aren't done ahead of time)."""
    import asyncio
    try:
        out = await asyncio.to_thread(reader.summarize, c, doc_id)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, str(e))
    if not out:
        raise HTTPException(400, "Too short to summarize")
    return {"ai_summary": out}


@app.put("/api/docs/{doc_id}/meta", dependencies=[Depends(user)])
async def put_doc_meta(doc_id: str, request: Request, c=Depends(conn)):
    b = await _body(request)
    try:
        reader.edit_meta(c, doc_id, b.get("title"), b.get("author"))
    except KeyError:
        raise HTTPException(404, "No such document")
    d = c.execute("SELECT title, author FROM docs WHERE id = ?", (doc_id,)).fetchone()
    return {"title": d["title"], "author": d["author"]}


@app.post("/api/docs/{doc_id}/highlights", dependencies=[Depends(user)])
def post_doc_highlight(doc_id: str, b=Depends(json_body), c=Depends(conn)):
    try:
        # A highlight made on a PDF's page may have no place in the text view (b is null); it keeps its page.
        nob = b.get("b") is None and isinstance(b.get("pdf"), dict)
        at = int(b["at"]) if b.get("at") is not None and time.time() - 30 * 86400 < int(b["at"]) <= time.time() + 60 else None   # made offline
        hid = reader.add_highlight(c, config.load_settings(), doc_id, None if nob else int(b["b"]), None if nob else int(b["s"]),
                                   None if nob else int(b["e"]), str(b["text"]), b.get("note"),
                                   float(b["t"]) if b.get("t") is not None else None, b.get("color"),
                                   int(b["be"]) if b.get("be") is not None else None, b.get("replaces"), b.get("pdf"), created=at,
                                   img=str(b["img"]) if b.get("img") else None)
    except (KeyError, ValueError, TypeError):
        raise HTTPException(400, "Bad highlight")
    # A Feed item you highlight is one you want to keep: it goes to the Library, as in Readwise.
    d = c.execute("SELECT where_ FROM docs WHERE id = ?", (doc_id,)).fetchone()
    if d and d["where_"] == "feed":
        try:
            return {"id": hid, "saved_as": reader.save_to_library(c, doc_id)}
        except Exception as e:  # noqa: BLE001 - the highlight stands on the Feed item
            log.warning("save on highlight: %s", e)
            return {"id": hid, "save_error": str(e)}
    return {"id": hid}


@app.post("/api/docs/{doc_id}/ink", dependencies=[Depends(user)])
def post_doc_ink(doc_id: str, b=Depends(json_body), c=Depends(conn)):
    """Strokes written with a pen (add) and erased (remove: their ids), in one go (web/ink.js)."""
    from . import ink
    if not c.execute("SELECT 1 FROM docs WHERE id = ?", (doc_id,)).fetchone():
        raise HTTPException(404, "Not found")
    if not isinstance(b, dict):
        raise HTTPException(400, "Bad stroke")
    try:
        added, removed = ink.change(c, doc_id, b.get("add") or [], b.get("remove") or [], b.get("at"))
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e) or "Bad stroke")
    out = {"added": added, "removed": removed}
    # Written on in the Feed: kept, as a highlight keeps it.
    d = c.execute("SELECT where_ FROM docs WHERE id = ?", (doc_id,)).fetchone()
    if added and d["where_"] == "feed":
        try:
            out["saved_as"] = reader.save_to_library(c, doc_id)
        except Exception as e:  # noqa: BLE001 - the ink stands on the Feed item
            log.warning("save on ink: %s", e)
            out["save_error"] = str(e)
    return out


@app.put("/api/highlights/{hl_id}/color", dependencies=[Depends(user)])
async def put_highlight_color(hl_id: str, request: Request, c=Depends(conn)):
    b = await _body(request)
    color = b.get("color")
    if color not in reader.COLORS:
        raise HTTPException(400, "yellow, green, blue, pink or purple")
    c.execute("UPDATE highlights SET color = ? WHERE id = ?", (None if color == "yellow" else color, hl_id))
    return {"ok": True}


@app.post("/api/highlights/{hl_id}/restore", dependencies=[Depends(user)])
def restore_highlight(hl_id: str, c=Depends(conn)):
    try:
        reader.restore_highlight(c, config.load_settings(), hl_id)
    except ValueError as e:
        raise HTTPException(404, str(e))
    return {"ok": True}


# ---- books read in Daf (EPUB and friends, from Calibre) -----------------------------

@app.get("/api/stats", dependencies=[Depends(user)])
def get_stats(c=Depends(conn)):
    from . import stats
    return stats.stats(c, config.load_settings())


@app.get("/api/home", dependencies=[Depends(user)])
def get_home(c=Depends(conn)):
    from . import home
    return home.shelves(c, config.load_settings())


@app.get("/api/ebooks", dependencies=[Depends(user)])
def list_ebooks(q: str = "", c=Depends(conn)):
    ids = ebooks.readable_ids(c)
    pos = {r[0]: r[1] for r in c.execute("SELECT book_id, fraction FROM book_positions")}
    rows = [dict(r) for r in c.execute("SELECT * FROM books WHERE kind = 'book' AND private = 0 ORDER BY COALESCE(last_read, 0) DESC, title")
            if r["id"] in ids]
    if q.strip():
        ql = q.strip().lower()
        rows = [r for r in rows if ql in (r["title"] or "").lower() or ql in (r["author"] or "").lower()]
    return {"books": [_book_card(r) | {"daf_fraction": pos.get(r["id"])} for r in rows]}


@app.get("/api/ebooks/{book_id}", dependencies=[Depends(user)])
def get_ebook(book_id: str, c=Depends(conn)):
    d = ebooks.details(c, book_id)
    if not d or not d["format"]:
        raise HTTPException(404, "No readable file for this book in Calibre")
    d["questions"] = ai.questions(book=True)
    from . import ink
    d["ink"] = ink.strokes(c, book_id)
    return d


@app.post("/api/ebooks/{book_id}/ink", dependencies=[Depends(user)])
def post_ebook_ink(book_id: str, b=Depends(json_body), c=Depends(conn)):
    """Strokes written with a pen on a book's pages (add) and erased (remove: their ids), in one go (web/book.js)."""
    from . import ink
    if not isinstance(b, dict):
        raise HTTPException(400, "Bad stroke")
    try:
        added, removed = ink.change(c, book_id, b.get("add") or [], b.get("remove") or [], b.get("at"))
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e) or "Bad stroke")
    return {"added": added, "removed": removed}


@app.get("/api/ebooks/{book_id}/file", dependencies=[Depends(user)])
def get_ebook_file(book_id: str, c=Depends(conn)):
    p, fmt = ebooks.book_file(c, book_id)
    if not p:
        raise HTTPException(404, "No readable file for this book in Calibre")
    return FileResponse(p, media_type=ebooks.MIME.get(fmt, "application/octet-stream"),
                        headers={"Cache-Control": "private, max-age=86400"})


@app.delete("/api/ebooks/{book_id}/position", dependencies=[Depends(user)])
def delete_ebook_position(book_id: str, c=Depends(conn)):
    """Forget my place in Daf: the book opens at its start (or where the Kindle is) next time."""
    c.execute("DELETE FROM book_positions WHERE book_id = ?", (book_id,))
    c.execute("INSERT OR REPLACE INTO book_forgets (book_id, at) VALUES (?, ?)", (book_id, int(time.time())))
    return {"ok": True}


@app.put("/api/ebooks/{book_id}/position", dependencies=[Depends(user)])
async def put_ebook_position(book_id: str, request: Request, c=Depends(conn)):
    b = await _body(request)
    if not b.get("cfi"):
        raise HTTPException(400, "No position")
    kept = ebooks.save_position(c, book_id, str(b["cfi"])[:2000], b.get("fraction"), b.get("chapter"), b.get("at"))
    pages = [str(p)[:40] for p in (b.get("pages") or []) if isinstance(p, (str, int))][:200]
    if pages:                                   # pages shown for 5 seconds or more, for page goals, on the day they were
        day = datetime.fromtimestamp(ebooks.when(b.get("at")), T.tz_of(config.load_settings())).date().isoformat()
        c.executemany("INSERT OR IGNORE INTO ebook_pages (book_id, day, page) VALUES (?, ?, ?)", [(book_id, day, p) for p in pages])
    return {"ok": True, "kept": kept}


@app.post("/api/ebooks/{book_id}/bookmarks", dependencies=[Depends(user)])
async def post_ebook_bookmark(book_id: str, request: Request, c=Depends(conn)):
    b = await _body(request)
    try:
        mid = ebooks.add_bookmark(c, book_id, str(b.get("cfi") or "")[:2000], b.get("fraction"), b.get("chapter"), b.get("excerpt"), b.get("at"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"id": mid}


@app.delete("/api/ebooks/{book_id}/bookmarks/{mark_id}", dependencies=[Depends(user)])
def delete_ebook_bookmark(book_id: str, mark_id: str, c=Depends(conn)):
    r = c.execute("SELECT calibre FROM book_marks WHERE id = ? AND book_id = ?", (mark_id, book_id)).fetchone()
    if r and r[0]:                              # one made in Calibre's viewer: the next sync leaves it out
        from .sources import calibrehl
        calibrehl.bookmark_taken_out(c, r[0])
    c.execute("DELETE FROM book_marks WHERE id = ? AND book_id = ?", (mark_id, book_id))
    return {"ok": True}


@app.post("/api/ebooks/{book_id}/highlights", dependencies=[Depends(user)])
async def post_ebook_highlight(book_id: str, request: Request, c=Depends(conn)):
    b = await _body(request)
    try:
        hid = ebooks.add_highlight(c, config.load_settings(), book_id, str(b.get("cfi") or ""), str(b.get("text") or "")[:5000],
                                   b.get("chapter"), b.get("fraction"), b.get("note"), b.get("color"), b.get("replaces"), b.get("at"),
                                   b.get("pdf") if isinstance(b.get("pdf"), dict) else None)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"id": hid}


@app.post("/api/ebooks/{book_id}/ask", dependencies=[Depends(user)])
async def post_ebook_ask(book_id: str, request: Request, c=Depends(conn)):
    import asyncio
    b = await _body(request)
    q = str(b.get("q") or "").strip()
    if not q:
        raise HTTPException(400, "Ask something")
    try:
        a = await asyncio.to_thread(ebooks.ask, c, book_id, q, b.get("quote"), b.get("context"))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, str(e))
    return {"a": a}


@app.delete("/api/highlights/{hl_id}", dependencies=[Depends(user)])
def delete_highlight(hl_id: str, c=Depends(conn)):
    try:
        reader.remove_highlight(c, config.load_settings(), hl_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.post("/api/docs/{doc_id}/video-at", dependencies=[Depends(user)])
async def post_video_at(doc_id: str, request: Request, c=Depends(conn)):
    """Where a video was stopped, in seconds (POST, so a page going away can send it as a beacon)."""
    b = await _body(request)
    try:
        at = max(0.0, float(b.get("at") or 0))
    except (TypeError, ValueError):
        raise HTTPException(400, "at: seconds")
    c.execute("INSERT INTO kv (k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v", ("vidat:" + doc_id, str(at)))
    return {"ok": True}


@app.delete("/api/docs/{doc_id}/progress", dependencies=[Depends(user)])
def reset_doc_progress(doc_id: str, c=Depends(conn)):
    c.execute("UPDATE docs SET progress = 0 WHERE id = ?", (doc_id,))
    c.execute("DELETE FROM kv WHERE k = ?", ("vidat:" + doc_id,))
    return {"ok": True}


@app.put("/api/docs/{doc_id}/progress", dependencies=[Depends(user)])
async def put_doc_progress(doc_id: str, request: Request, c=Depends(conn)):
    b = await _body(request)
    reader.set_progress(c, doc_id, b.get("pct", 0))
    try:
        if doc_id.startswith("lec:") and float(b.get("pct") or 0) >= 95:      # a lecture watched to the end: when, for its course's pace (courses.py)
            c.execute("INSERT OR IGNORE INTO kv (k, v) VALUES (?, ?)", ("lecdone:" + doc_id, str(int(time.time()))))
    except (TypeError, ValueError):
        pass
    return {"ok": True}


@app.put("/api/docs/{doc_id}/note", dependencies=[Depends(user)])
async def put_doc_note(doc_id: str, request: Request, c=Depends(conn)):
    b = await _body(request)
    reader.set_note(c, config.load_settings(), doc_id, str(b.get("note") or ""))
    return {"ok": True}


@app.post("/api/read/beat", dependencies=[Depends(user)])
def post_beat(b=Depends(json_body), c=Depends(conn)):
    if b.get("book_id"):
        ebooks.beat(c, config.load_settings(), str(b["book_id"]), b.get("seconds") or 0, b.get("at"))
    else:
        reader.beat(c, config.load_settings(), str(b.get("doc_id") or ""), b.get("seconds") or 0, b.get("at"))
    return {"ok": True}


@app.post("/api/docs/{doc_id}/ask", dependencies=[Depends(user)])
async def post_ask(doc_id: str, request: Request):
    b = await _body(request)
    q = str(b.get("q") or "").strip()
    if not q:
        raise HTTPException(400, "Ask something")
    import asyncio

    def run():
        c = db.connect()
        try:
            a = reader.ask(c, doc_id, q, (b.get("quote") or None))
            c.commit()
            return a
        finally:
            c.close()
    try:
        return {"a": await asyncio.to_thread(run)}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Ask failed: {e}")


@app.post("/api/tts/text", dependencies=[Depends(user)])
async def post_tts_text(request: Request):
    """Speech for a paragraph of a book (the book reader sends the text itself)."""
    import asyncio
    b = await _body(request)
    text = re.sub(r"\s+", " ", str(b.get("text") or "")).strip()[:4000]
    if not text:
        raise HTTPException(400, "Nothing to read")
    s = config.load_settings()
    try:
        path = await asyncio.to_thread(reader.tts, text, str(b.get("voice") or s.get("tts_voice") or "af_heart"),
                                       float(b.get("speed") or s.get("tts_speed") or 1.0))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Kokoro didn't answer: {e}")
    return FileResponse(path, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=604800"})


@app.get("/api/tts", dependencies=[Depends(user)])
def get_tts(doc: str, b: int, voice: str = "", c=Depends(conn)):
    row = c.execute("SELECT blocks FROM doc_content WHERE id = ?", (doc,)).fetchone()
    if not row:
        raise HTTPException(404, "No text")
    import json as _json
    blocks = _json.loads(row[0])
    if not 0 <= b < len(blocks) or blocks[b].get("t") == "img":
        raise HTTPException(404, "No such paragraph")
    s = config.load_settings()
    try:
        path = reader.tts(blocks[b]["x"], voice or s.get("tts_voice") or "af_heart", float(s.get("tts_speed") or 1.0))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Kokoro: {e}")
    return FileResponse(path, media_type="audio/mpeg", headers={"Cache-Control": "max-age=604800"})


@app.get("/api/voices", dependencies=[Depends(user)])
def get_voices():
    return {"voices": reader.voices()}


@app.post("/api/feed/expire", dependencies=[Depends(user)])
def post_feed_expire(c=Depends(conn)):
    try:
        return {"before": reader.expire_in_freshrss(c, config.load_settings())}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, str(e))


@app.get("/api/search", dependencies=[Depends(user)])
def get_search(q: str = "", c=Depends(conn)):
    q = q.strip()
    if len(q) < 2:
        return {"docs": [], "highlights": [], "books": []}
    like = f"%{q}%"
    docs = [dict(r) for r in c.execute(
        "SELECT id, title, source, kind, where_ FROM docs WHERE (title LIKE ? OR source LIKE ? OR author LIKE ?) AND status != 'deleted' "
        "ORDER BY added DESC LIMIT 12", (like, like, like))]
    books = [dict(r) for r in c.execute(
        "SELECT id, title, author FROM books WHERE kind = 'book' AND private = 0 AND (title LIKE ? OR author LIKE ?) "
        "ORDER BY COALESCE(last_read, 0) DESC LIMIT 8", (like, like))]
    hls = [dict(r) for r in c.execute(
        "SELECT h.id, h.text, h.book_id, b.title FROM highlights h LEFT JOIN books b ON b.id = h.book_id "
        "LEFT JOIN review_state s ON s.hl_id = h.id WHERE h.deleted = 0 AND COALESCE(b.private, 0) = 0 "
        "AND (h.text LIKE ? OR s.user_note LIKE ?) LIMIT 10", (like, like))]
    # Inside the text of saved articles, emails and feed items (FTS5); the last word as a prefix.
    match = reader.fts_match(q)
    text = []
    if match:
        have = {d["id"] for d in docs}
        try:
            for r in c.execute("SELECT f.id, snippet(docs_fts, 2, char(2), char(3), '…', 14) AS snip, d.title, d.source, d.where_ "
                               "FROM docs_fts f JOIN docs d ON d.id = f.id WHERE docs_fts MATCH ? AND d.status != 'deleted' ORDER BY bm25(docs_fts) LIMIT 15", (match,)):
                if r["id"] not in have:
                    text.append(dict(r))
        except Exception:  # noqa: BLE001 - an odd query must not break search
            pass
    from . import vaultsearch
    vault = vaultsearch.search(q, config.load_settings()) if len(q) >= 3 else []
    return {"docs": docs, "highlights": hls, "books": books, "vault": vault, "text": text[:10]}


# ---- videos, podcasts, clips (Phase 5) --------------------------------------------

@app.post("/api/docs/{doc_id}/transcript", dependencies=[Depends(user)])
async def post_transcript(doc_id: str, request: Request, c=Depends(conn)):
    b = await _body(request)
    media.queue(c, "whisper" if b.get("whisper") else "captions", doc_id)
    return {"ok": True}


@app.get("/api/docs/{doc_id}/transcript", dependencies=[Depends(user)])
def get_transcript_status(doc_id: str, c=Depends(conn)):
    d = c.execute("SELECT kind, enclosure FROM docs WHERE id = ?", (doc_id,)).fetchone()
    if d and d["kind"] == "podcast" and d["enclosure"]:      # an episode's transcript (episodes.py), apart from its show notes
        from . import episodes
        st = episodes.status(c, d["enclosure"])
        return {"podtr": st, "ready": st["status"] == "done"}
    row = c.execute("SELECT blocks FROM doc_content WHERE id = ?", (doc_id,)).fetchone()
    return {"captions": media.job_status(c, "captions", doc_id), "whisper": media.job_status(c, "whisper", doc_id),
            "pdf": media.job_status(c, "pdf", doc_id), "page": media.job_status(c, "page", doc_id),
            "reel": media.job_status(c, "reel", doc_id), "ready": bool(row and row[0] not in ("[]", ""))}


@app.get("/api/docs/{doc_id}/pdf", dependencies=[Depends(user)])
def get_doc_pdf(doc_id: str, c=Depends(conn)):
    from . import pdfdoc
    p = pdfdoc.path_for(doc_id)
    if not p.exists():
        try:
            p = pdfdoc.download(c, doc_id)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(404, f"No PDF: {e}")
    return FileResponse(p, media_type="application/pdf", headers={"Content-Disposition": "inline"})


@app.get("/api/podcasts", dependencies=[Depends(user)])
def get_podcasts(c=Depends(conn)):
    o = gpodder.overview(c)
    o["device"] = bool(c.execute("SELECT 1 FROM devices WHERE name = 'antennapod'").fetchone())
    return o


# ---- an episode's page (episodes.py): open one, where you are, its transcript, a clip, a show ----

def _episode_doc(c, doc_id):
    d = c.execute("SELECT * FROM docs WHERE id = ?", (doc_id,)).fetchone()
    if not d or d["kind"] != "podcast" or not d["enclosure"]:
        raise HTTPException(404, "Not an episode")
    return dict(d)


@app.post("/api/podcasts/open", dependencies=[Depends(user)])
def post_podcast_open(b=Depends(json_body), c=Depends(conn)):
    """{audio, found?}: the episode's page, made if it has none yet → {id}."""
    from . import episodes, podcasts
    audio = str(b.get("audio") or "").strip()
    if not re.match(r"^https?://", audio):
        raise HTTPException(400, "An episode's audio address")
    if isinstance(b.get("found"), dict):          # one from the directory: what it said of it, until its feed is read
        try:
            podcasts.found(c, {**b["found"], "audio": audio})
        except ValueError as e:
            raise HTTPException(400, str(e))
        c.commit()                                # doc_for reads its feed next: not with the write lock held
    return {"id": episodes.doc_for(c, audio)}


@app.post("/api/podcasts/position", dependencies=[Depends(user)])
def post_podcast_position(b=Depends(json_body), c=Depends(conn)):
    """{doc, started, position, total}: a stretch played in Daf (for AntennaPod, and listening time)."""
    from . import episodes
    d = _episode_doc(c, str(b.get("doc") or ""))
    try:
        started, pos = float(b["started"]), float(b["position"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, "started and position, in seconds")
    if not 0 <= started <= pos < 24 * 3600:
        raise HTTPException(400, "started and position, in seconds")
    episodes.played(c, d, started, pos, b.get("total"))
    return {"ok": True}


@app.post("/api/podcasts/transcribe", dependencies=[Depends(user)])
def post_podcast_transcribe(b=Depends(json_body), c=Depends(conn)):
    from . import episodes
    d = _episode_doc(c, str(b.get("doc") or ""))
    return {"status": episodes.want(c, d["enclosure"], "ask")}


@app.post("/api/podcasts/clip", dependencies=[Depends(user)])
def post_podcast_clip(b=Depends(json_body), c=Depends(conn)):
    """{doc, t, sec}: Clip on an episode with no transcript yet; the job makes the highlight."""
    from . import episodes
    d = _episode_doc(c, str(b.get("doc") or ""))
    try:
        t, sec = float(b["t"]), int(b.get("sec") or 30)
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, "t, in seconds")
    episodes.clip(c, d, t, max(10, min(sec, 120)))
    return {"queued": True}


@app.get("/api/podcasts/show", dependencies=[Depends(user)])
def get_podcast_show(feed: str, known: int = 0, c=Depends(conn)):
    """A show's page: what its feed says of it, Follow, and every episode, with where you are in each.
    known: only what Daf already has, without reading the feed (the page draws that first)."""
    from . import podcasts
    if not re.match(r"^https?://", feed or ""):
        raise HTTPException(400, "A feed's address")
    return podcasts.show(c, feed, read=not known)


# ---- the Podcasts tab (podcasts.py): listening, shows, episodes, the search, Follow ----------

@app.get("/api/podcasts/listening", dependencies=[Depends(user)])
def get_podcasts_listening(c=Depends(conn)):
    from . import podcasts
    return podcasts.listening(c)


@app.get("/api/podcasts/shows", dependencies=[Depends(user)])
def get_podcasts_shows(c=Depends(conn)):
    from . import podcasts
    return {"shows": podcasts.shows(c)}


@app.get("/api/podcasts/episodes", dependencies=[Depends(user)])
def get_podcasts_episodes(feed: str = "", filter: str = "", sort: str = "newest", limit: int = 60, offset: int = 0, q: str = "", c=Depends(conn)):
    from . import podcasts
    return podcasts.episode_list(c, feed or None, filter, sort, max(1, min(limit, 500)), max(0, offset), q.strip())


@app.get("/api/podcasts/search", dependencies=[Depends(user)])
def get_podcasts_search(q: str = "", c=Depends(conn)):
    """Your shows and episodes: titles, show notes, and what was said where Daf has the transcript."""
    from . import podcasts
    return podcasts.search_mine(c, q.strip())


@app.get("/api/podcasts/directory", dependencies=[Depends(user)])
def get_podcasts_directory(q: str = "", kind: str = "shows"):
    """Apple's podcast directory: shows to follow, episodes to play."""
    from . import podcasts
    if len(q.strip()) < 2:
        return {"results": []}
    try:
        return {"results": podcasts.directory(q, "episodes" if kind == "episodes" else "shows")}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"The podcast directory didn't answer: {e}")


@app.post("/api/podcasts/follow", dependencies=[Depends(user)])
def post_podcasts_follow(b=Depends(json_body), c=Depends(conn)):
    """{feed, follow}: into the subscriptions AntennaPod syncs (it picks a change up at its next sync)."""
    from . import podcasts
    feed = str(b.get("feed") or "").strip()
    if not re.match(r"^https?://", feed):
        raise HTTPException(400, "A feed's address")
    return podcasts.follow(c, feed, b.get("follow", True) is not False)


@app.post("/api/podcasts/played", dependencies=[Depends(user)])
def post_podcasts_played(b=Depends(json_body), c=Depends(conn)):
    """{feed}: Mark all played (AntennaPod gets it at its next sync)."""
    from . import podcasts
    feed = str(b.get("feed") or "").strip()
    if not re.match(r"^https?://", feed):
        raise HTTPException(400, "A feed's address")
    return podcasts.mark_played(c, feed)


# ---- downloads (downloads.py): a show's choice, one episode kept or let go, the kept file ----

@app.post("/api/podcasts/download", dependencies=[Depends(user)])
def post_podcasts_download(b=Depends(json_body), c=Depends(conn)):
    """{feed, mode}: what Daf keeps of a show: off, new (what comes from now on) or all."""
    from . import downloads
    feed = str(b.get("feed") or "").strip()
    if not re.match(r"^https?://", feed):
        raise HTTPException(400, "A feed's address")
    try:
        return downloads.set_mode(c, feed, str(b.get("mode") or ""))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/podcasts/keep", dependencies=[Depends(user)])
def post_podcasts_keep(b=Depends(json_body), c=Depends(conn)):
    """{audio, keep}: keep one episode on the server, or let go of it (its file, or its place in the line)."""
    from . import downloads
    audio = str(b.get("audio") or "").strip()
    if not re.match(r"^https?://", audio) or not (c.execute("SELECT 1 FROM gp_episodes WHERE url = ?", (audio,)).fetchone()
                                                 or c.execute("SELECT 1 FROM ep_files WHERE audio = ?", (audio,)).fetchone()):
        raise HTTPException(404, "Not an episode Daf knows")
    return {"kept": downloads.want(c, audio) if b.get("keep", True) is not False else downloads.drop(c, audio)}


@app.get("/api/podcasts/kept", dependencies=[Depends(user)])
def get_podcasts_kept(u: str, c=Depends(conn)):
    """An episode Daf keeps, from its own copy (FileResponse answers Range, so it seeks)."""
    from . import downloads
    k = downloads.kept(c, u)
    if not k:
        raise HTTPException(404, "Daf doesn't keep this episode")
    return FileResponse(k[0], media_type=k[1], headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/podcasts/play", dependencies=[Depends(user)])
def get_podcasts_play(audio: str, c=Depends(conn)):
    """An episode for the player straight from a list: its page's doc and what the page would know."""
    from . import episodes
    if not re.match(r"^https?://", audio or ""):
        raise HTTPException(400, "An episode's audio address")
    did = episodes.doc_for(c, audio)
    d = dict(c.execute("SELECT * FROM docs WHERE id = ?", (did,)).fetchone())
    return {"id": did, "title": d["title"], "source": d["source"], "episode": episodes.state(c, d, opening=False)}


@app.get("/api/podcasts/audio", dependencies=[Depends(user)])
def get_podcast_audio(u: str, request: Request, c=Depends(conn)):
    """An episode whose feed gives a plain-http address, through Daf (an https page can't play it).
    Only episodes Daf knows, and Range passes through so it seeks."""
    import urllib.request
    from fastapi.responses import StreamingResponse
    if not u.startswith("http://") or not (c.execute("SELECT 1 FROM gp_episodes WHERE url = ?", (u,)).fetchone()
                                          or c.execute("SELECT 1 FROM docs WHERE enclosure = ?", (u,)).fetchone()):
        raise HTTPException(404, "Not an episode Daf knows")
    h = {"User-Agent": "Daf/1.0 (personal reading app)"}
    if request.headers.get("range"):
        h["Range"] = request.headers["range"]
    try:
        r = outbound.open_public(urllib.request.Request(u, headers=h), timeout=30)    # the feed chose it
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"The podcast's server didn't answer: {e}")
    out = {k: r.headers[k] for k in ("Content-Length", "Content-Range", "Accept-Ranges") if r.headers.get(k)}
    # The podcast's server picks what it sends, so it never gets to be a page on Daf's address:
    # only sound or video types pass, and the answer can't run anything if a browser opens it.
    kind = r.headers.get_content_type() or "audio/mpeg"
    if not (kind.startswith(("audio/", "video/")) or kind == "application/ogg"):
        kind = "audio/mpeg"
    out["Content-Security-Policy"] = "default-src 'none'; sandbox"

    def body():
        try:
            while True:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                yield chunk
        finally:
            r.close()
    return StreamingResponse(body(), status_code=r.status, media_type=kind, headers=out)


@app.post("/api/podcasts/token", dependencies=[Depends(user)])
def post_podcast_token(c=Depends(conn)):
    c.execute("DELETE FROM devices WHERE name = 'antennapod'")
    return {"token": auth.new_device_token(c, "antennapod")}


def _gp_auth(request: Request, c):
    import base64
    h = request.headers.get("authorization", "")
    if h.lower().startswith("basic "):
        try:
            _u, _, pw = base64.b64decode(h[6:]).decode().partition(":")
        except ValueError:
            pw = ""
        if auth.check_device(c, pw) == "antennapod":
            return
    if request.cookies.get("daf_gp") and auth.check_device(c, request.cookies.get("daf_gp")) == "antennapod":
        return
    raise HTTPException(401, "gpodder login needed", headers={"WWW-Authenticate": 'Basic realm="Daf"'})


@app.post("/api/2/auth/{username}/login.json")
def gp_login(username: str, request: Request, c=Depends(conn)):
    """AntennaPod sends Basic auth only here, then relies on the session cookie."""
    import base64
    _gp_auth(request, c)
    pw = base64.b64decode(request.headers.get("authorization", "")[6:] or b"").decode(errors="ignore").partition(":")[2]
    r = JSONResponse({})
    if pw:
        r.set_cookie("daf_gp", pw, max_age=400 * 86400, httponly=True, samesite="lax", secure=is_https(request))
    return r


@app.post("/api/2/auth/{username}/logout.json")
def gp_logout(username: str):
    r = JSONResponse({})
    r.delete_cookie("daf_gp")
    return r


@app.get("/api/2/devices/{username}.json")
def gp_devices(username: str, request: Request, c=Depends(conn)):
    _gp_auth(request, c)
    n = c.execute("SELECT COUNT(*) FROM gp_subs WHERE removed IS NULL").fetchone()[0]
    return [{"id": "antennapod", "caption": "AntennaPod", "type": "mobile", "subscriptions": n}]


@app.post("/api/2/devices/{username}/{device}.json")
def gp_device_update(username: str, device: str, request: Request, c=Depends(conn)):
    _gp_auth(request, c)
    return JSONResponse({})


@app.get("/api/2/subscriptions/{username}/{device}.json")
def gp_subs_get(username: str, device: str, request: Request, since: int = 0, c=Depends(conn)):
    _gp_auth(request, c)
    return gpodder.subs_changes(c, since)


@app.post("/api/2/subscriptions/{username}/{device}.json")
async def gp_subs_post(username: str, device: str, request: Request, c=Depends(conn)):
    _gp_auth(request, c)
    return gpodder.subs_upload(c, await _body(request))


@app.put("/subscriptions/{username}/{device}.json")
async def gp_subs_put(username: str, device: str, request: Request, c=Depends(conn)):
    _gp_auth(request, c)
    body = await _body(request)
    gpodder.subs_replace(c, body if isinstance(body, list) else [])
    return JSONResponse({})


@app.get("/api/2/episodes/{username}.json")
def gp_episodes_get(username: str, request: Request, since: int = 0, c=Depends(conn)):
    _gp_auth(request, c)
    return gpodder.actions_since(c, since)


@app.post("/api/2/episodes/{username}.json")
async def gp_episodes_post(username: str, request: Request, c=Depends(conn)):
    _gp_auth(request, c)
    body = await _body(request)
    actions = body if isinstance(body, list) else body.get("actions", [])
    out = gpodder.actions_upload(c, actions)
    from . import episodes
    episodes.on_actions(c, actions)               # what you're listening to gets its transcript
    return out


# ---- Audiobookshelf (absapi.py): its audiobooks and podcast libraries in Daf's player, and a book's
# audiobook beside it (audiomap.py) ----------------------------------------------------------

def _abs(f, *a):
    from . import absapi
    try:
        return f(*a)
    except absapi.Unavailable as e:
        raise HTTPException(503, str(e))
    except KeyError:
        raise HTTPException(404, "Not in Audiobookshelf")


@app.get("/api/abs", dependencies=[Depends(user)])
def get_abs(c=Depends(conn)):
    """The podcast libraries (each its own category), the audiobooks, and what you're in the middle of."""
    from . import absapi
    try:
        out = {"recordings": absapi.recordings(), "audiobooks": absapi.audiobooks(c), "going": absapi.going()}
    except (absapi.Unavailable, OSError) as e:
        return {"recordings": [], "audiobooks": [], "going": [], "collections": [], "error": str(e)}
    try:
        out["collections"] = absapi.collections()          # the Audiobooks page's Collections
    except Exception:  # noqa: BLE001 - the books come all the same
        out["collections"] = []
    return out


@app.get("/api/abs/show/{item_id}", dependencies=[Depends(user)])
def get_abs_show(item_id: str, c=Depends(conn)):
    """A recording's show and its episodes, each with what Daf has of it: its transcript and its page's
    highlights (episodes.py, by "abs:<item>/<episode>")."""
    from . import absapi
    x = _abs(absapi.show, item_id)
    pre = f"abs:{item_id}/"
    have = {r[0][len(pre):] for r in c.execute("SELECT audio FROM episode_text WHERE substr(audio, 1, ?) = ?", (len(pre), pre))}
    n = {r[0][len(pre):]: r[1] for r in c.execute(
        "SELECT d.enclosure, COUNT(*) FROM highlights h JOIN docs d ON d.id = h.book_id WHERE d.kind = 'podcast' AND h.deleted = 0 "
        "AND substr(d.enclosure, 1, ?) = ? GROUP BY d.enclosure", (len(pre), pre))}
    for e in x["episodes"]:
        e["transcript"], e["clips"] = e["id"] in have, n.get(e["id"], 0)
    return x


@app.post("/api/abs/open", dependencies=[Depends(user)])
def post_abs_open(b=Depends(json_body), c=Depends(conn)):
    """{item, episode}: a recording's page (episodes.abs_doc), made if it has none yet → {id}."""
    from . import episodes
    item, ep = str(b.get("item") or ""), str(b.get("episode") or "")
    if not re.match(r"^[\w-]+$", item) or not re.match(r"^[\w-]+$", ep):
        raise HTTPException(400, "A recording")
    return {"id": _abs(episodes.abs_doc, c, item, ep)}


# ---- the Shortlist's books and audiobooks (shortlist.py; a document's star is /api/docs/<id>/star) ----

@app.get("/api/shortlist", dependencies=[Depends(user)])
def get_shortlist(c=Depends(conn)):
    from . import shortlist
    return {"things": shortlist.things(c)}


@app.put("/api/shortlist", dependencies=[Depends(user)])
def put_shortlist(b=Depends(json_body), c=Depends(conn)):
    """{kind: book | audiobook, id, on} → {on}."""
    from . import absapi, shortlist
    kind, ref = str(b.get("kind") or ""), str(b.get("id") or "")
    if not ref or len(ref) > 200 or (kind == "audiobook" and not re.match(r"^[\w-]+$", ref)):
        raise HTTPException(400, "A book or an audiobook")
    try:
        return {"on": shortlist.set_on(c, kind, ref, bool(b.get("on")))}
    except ValueError as e:
        raise HTTPException(400, str(e))
    except KeyError:
        raise HTTPException(404, "No such book" if kind == "book" else "Not in Audiobookshelf")
    except absapi.Unavailable as e:
        raise HTTPException(503, str(e))


# ---- an audiobook's page: chapters, bookmarks, details, files, collections, its week ----------

def _abs_id(x):
    x = str(x or "")
    if not re.match(r"^[\w-]+$", x):
        raise HTTPException(400, "An Audiobookshelf item")
    return x


def _abs_write(f, *a):
    """A write to ABS: what it says when it won't, as it says it."""
    import urllib.error
    try:
        return _abs(f, *a)
    except urllib.error.HTTPError as e:
        raise HTTPException(502, f"Audiobookshelf said no ({e.code})")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/abs/book/{item_id}/page", dependencies=[Depends(user)])
def get_abs_book_page(item_id: str, c=Depends(conn)):
    from . import absapi
    return _abs(absapi.book_page, c, _abs_id(item_id))


@app.post("/api/abs/book/{item_id}/bookmark", dependencies=[Depends(user)])
def post_abs_bookmark(item_id: str, b=Depends(json_body)):
    """{t, title, op}: op "add" (the default), "edit" (the title of the one at t) or "drop"."""
    from . import absapi
    item_id = _abs_id(item_id)
    try:
        t = float(b["t"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, "t, in seconds")
    title, op = str(b.get("title") or "")[:300], str(b.get("op") or "add")
    f = {"add": absapi.bookmark_add, "edit": absapi.bookmark_edit}.get(op)
    if op == "drop":
        _abs_write(absapi.bookmark_drop, item_id, t)
    elif f:
        _abs_write(f, item_id, t, title)
    else:
        raise HTTPException(400, "add, edit or drop")
    return {"bookmarks": [x for x in absapi.book_page_marks(item_id)]}


@app.post("/api/abs/book/{item_id}/collection", dependencies=[Depends(user)])
def post_abs_collection(item_id: str, b=Depends(json_body)):
    """{id, on}: in or out of one of your collections; or {name}: a new collection with this book in it."""
    from . import absapi
    item_id = _abs_id(item_id)
    if b.get("name"):
        name = str(b["name"]).strip()[:120]
        if not name:
            raise HTTPException(400, "A name")
        made = _abs_write(absapi.collection_new, item_id, name)
    else:
        _abs_write(absapi.collection_set, item_id, _abs_id(b.get("id")), b.get("on", True) is not False)
        made = None
    lib = _abs(absapi.item, item_id).get("libraryId")
    return {"made": made, "collections": [{"id": x["id"], "name": x["name"], "on": item_id in x["books"]}
                                          for x in _abs(absapi.collections) if x["library"] == lib]}


@app.post("/api/abs/book/{item_id}/finished", dependencies=[Depends(user)])
def post_abs_finished(item_id: str, b=Depends(json_body)):
    from . import absapi
    _abs_write(absapi.finished, _abs_id(item_id), b.get("on", True) is not False)
    return {"done": b.get("on", True) is not False}


@app.get("/api/abs/providers", dependencies=[Depends(user)])
def get_abs_providers():
    from . import absapi
    return {"providers": _abs(absapi.providers)}


@app.get("/api/abs/book/{item_id}/find", dependencies=[Depends(user)])
def get_abs_find(item_id: str, provider: str = "audible", title: str = "", author: str = ""):
    """Find details: candidates from one of ABS's own match providers."""
    from . import absapi
    import urllib.error
    if not re.match(r"^[\w.-]+$", provider):
        raise HTTPException(400, "A provider")
    try:
        return {"results": _abs(absapi.find_details, _abs_id(item_id), provider, title.strip() or None, author.strip() if author else None)}
    except urllib.error.HTTPError as e:
        raise HTTPException(502, f"Audiobookshelf didn't find it ({e.code})")


@app.post("/api/abs/book/{item_id}/use", dependencies=[Depends(user)])
def post_abs_use(item_id: str, b=Depends(json_body), c=Depends(conn)):
    """{candidate}: Use: its details become the audiobook's in ABS."""
    from . import absapi
    item_id = _abs_id(item_id)
    if not isinstance(b.get("candidate"), dict):
        raise HTTPException(400, "A candidate")
    used = _abs_write(absapi.use_details, item_id, b["candidate"])
    return {"used": used, "page": _abs(absapi.book_page, c, item_id)}


@app.post("/api/abs/book/{item_id}/pair", dependencies=[Depends(user)])
def post_abs_pair(item_id: str, b=Depends(json_body), c=Depends(conn)):
    """{book}: The same book as…: this audiobook is that Daf book (bookpairs.py); {book: null}: Not the same
    book, a book of its own; {auto: true}: back to the automatic match. The library is built again at once,
    and the audiobook's bookmarks go with it → {book: the Daf book it is now}."""
    from . import absapi, bookpairs
    from .sources import highlights as hl_source
    item_id = _abs_id(item_id)
    before = absapi.book_of(c, item_id)
    if not before:
        raise HTTPException(404, "Not in Audiobookshelf")
    try:
        if b.get("auto"):
            bookpairs.forget(c, item_id)
        else:
            target = b.get("book")
            bookpairs.pair(c, item_id, str(target) if target else None)
    except KeyError:
        raise HTTPException(404, "No such book")
    except ValueError as e:
        raise HTTPException(400, str(e))
    s = config.load_settings()
    library.rebuild(c, s)
    hl_source.audiobook_bookmarks(c)
    now = absapi.book_of(c, item_id)
    for bid in {before, now} - {None}:          # its bookmarks leave the one note and come into the other
        try:
            vaultnotes.write_for(c, s, bid)
        except Exception:  # noqa: BLE001 - the pairing stands; the next sync writes the notes
            log.exception("vault notes after pairing %s", item_id)
    return {"book": now}


@app.get("/api/abs/play/{item_id}", dependencies=[Depends(user)])
def get_abs_play(item_id: str, episode: str = "", c=Depends(conn)):
    """An audiobook (its files as one track) or a recording, for the player."""
    from . import absapi
    absapi.forget("progress")
    p = _abs(absapi.playable, item_id, episode or None)
    r = c.execute("SELECT book_id FROM book_keys WHERE key = ?", ("abs:" + item_id,)).fetchone()
    p["book"] = r[0] if r and not episode else None
    return p


@app.post("/api/abs/progress", dependencies=[Depends(user)])
def post_abs_progress(b=Depends(json_body), c=Depends(conn)):
    """{item, episode, at, listened, duration, end}: where you are, to ABS (its playback session)."""
    from . import absapi
    try:
        at, listened = float(b["at"]), float(b.get("listened") or 0)
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, "at, in seconds")
    item = str(b.get("item") or "")
    if not re.match(r"^[\w-]+$", item) or (b.get("episode") and not re.match(r"^[\w-]+$", str(b["episode"]))):
        raise HTTPException(400, "An Audiobookshelf item")
    try:
        absapi.played(item, str(b.get("episode") or "") or None, at, listened, b.get("duration"), end=bool(b.get("end")))
    except Exception as e:  # noqa: BLE001 - ABS away: the place is kept on the device and sent again
        raise HTTPException(502, f"Audiobookshelf didn't take it: {e}")
    if b.get("episode"):                          # a recording played in Daf gets its transcript (episodes.want)
        from . import episodes
        try:
            episodes.want(c, episodes.abs_key(item, str(b["episode"])), "auto")
        except Exception:  # noqa: BLE001
            log.exception("transcript for a recording")
    return {"ok": True}


@app.get("/api/abs/audio/{item_id}/{ino}", dependencies=[Depends(user_or_device)])
def get_abs_audio(item_id: str, ino: str, request: Request):
    """One of an item's audio files: from this disk when ABS's folder is here (FileResponse answers
    Range requests), else from ABS with Daf's key, Range passed on."""
    from fastapi.responses import StreamingResponse
    from . import absapi
    local, path, mime = _abs(absapi.audio_file, item_id, ino)
    if local:
        return FileResponse(local, media_type=mime, headers={"Cache-Control": "private, max-age=86400"})
    h = {"Range": request.headers["range"]} if request.headers.get("range") else {}
    try:
        r = absapi.stream(path, h)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Audiobookshelf didn't answer: {e}")
    out = {k: r.headers[k] for k in ("Content-Length", "Content-Range", "Accept-Ranges") if r.headers.get(k)}

    def body():
        try:
            while chunk := r.read(256 * 1024):
                yield chunk
        finally:
            r.close()
    return StreamingResponse(body(), status_code=r.status, media_type=r.headers.get_content_type() or mime, headers=out)


@app.get("/api/abs/cover/{item_id}", dependencies=[Depends(user_or_device)])
def get_abs_cover(item_id: str):
    from . import absapi
    if not re.match(r"^[\w-]+$", item_id):
        raise HTTPException(404, "No cover")
    try:
        with absapi.stream(f"/api/items/{item_id}/cover?width=480") as r:
            data, kind = r.read(), r.headers.get_content_type()
    except Exception:  # noqa: BLE001
        raise HTTPException(404, "No cover")
    return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=604800"})


@app.get("/api/abs/search", dependencies=[Depends(user)])
def get_abs_search(q: str = ""):
    """The audiobooks and recordings whose title, author or episode has the words (ABS's own search)."""
    from . import absapi
    try:
        return absapi.search(q.strip())
    except (absapi.Unavailable, OSError) as e:
        return {"audiobooks": [], "recordings": [], "episodes": [], "error": str(e)}


@app.get("/api/abs/book/{book_id}", dependencies=[Depends(user)])
def get_abs_book(book_id: str, offer: int = 0, since: int = 0, fraction: float = -1, c=Depends(conn)):
    """A book's audiobook: where you are in it, and with `offer`, the same place in the book when the
    audiobook was played after `since` (the book's own place, which is at `fraction`)."""
    from . import absapi, audiomap
    item = absapi.for_book(c, book_id)
    if not item:
        return {"item": None}
    p = _abs(absapi.playable, item)
    from . import readalong
    out = {"item": item, "title": p["title"], "duration": p["duration"], "at": p["at"], "done": p["done"], "last": p["last"],
           "chapter": audiomap.audio_chapter([{"start": x["t"], "title": x["title"]} for x in p["chapters"]], p["at"] or 0),
           "reading": audiomap.reading_place(c, book_id), "along": readalong.status(c, book_id)}
    if offer and p["at"] and p["at"] > 30 and not p["done"] and (p["last"] or 0) > since:
        try:
            m = audiomap.to_book(c, book_id, p["at"], exact=True)
        except Exception:  # noqa: BLE001
            log.exception("audiobook place for %s", book_id)
            m = None
        if m and (fraction < 0 or abs(m["fraction"] - fraction) > 0.004):
            out["offer"] = m
    return out


@app.get("/api/abs/book/{book_id}/along", dependencies=[Depends(user)])
def get_abs_book_along(book_id: str, status: int = 0, c=Depends(conn)):
    """The whole audiobook matched to the book (readalong.py), for the reader to follow by: {item, duration,
    secs, t, w}. 404 until it's been prepared. With `status`, how far preparing it is: {state, done}."""
    from . import readalong
    if status:
        return readalong.status(c, book_id) or {"state": None}
    r = readalong.for_reader(c, book_id)
    if not r:
        raise HTTPException(404, "The audiobook isn't prepared for this book")
    return r


@app.post("/api/abs/book/{book_id}/along", dependencies=[Depends(user)])
def post_abs_book_along(book_id: str, c=Depends(conn)):
    """Prepare the audiobook: the job that hears all of it and finds it in the book. → its status."""
    from . import readalong
    s = readalong.status(c, book_id)
    if not s:
        raise HTTPException(404, "No audiobook and EPUB for this book")
    if s["state"] in ("none", "failed"):
        media.queue(c, "bookmap", book_id)
        s = readalong.status(c, book_id)
    return s


@app.get("/api/abs/book/{book_id}/place", dependencies=[Depends(user)])
def get_abs_book_place(book_id: str, t: float, exact: int = 1, c=Depends(conn)):
    """The place in the book for a second of its audiobook: {words, fraction, chapter, how}."""
    from . import audiomap
    r = audiomap.to_book(c, book_id, t, exact=bool(exact))
    if not r:
        raise HTTPException(404, "No audiobook and EPUB for this book")
    return r


@app.post("/api/abs/book/{book_id}/start", dependencies=[Depends(user)])
def post_abs_book_start(book_id: str, b=Depends(json_body), c=Depends(conn)):
    """{cfi, fraction, text, exact}: where in the audiobook a place in the book is (the reader's page;
    without one, where I'm reading it: Daf's place or the Kindle's, whichever is newer) → {t, chapter, how}."""
    from . import audiomap
    place = {k: b.get(k) for k in ("cfi", "fraction", "text") if b.get(k) is not None}
    if not place:
        pos = audiomap.reading_place(c, book_id)
        place = {k: pos[k] for k in ("cfi", "fraction", "text") if pos and pos.get(k) is not None}
        if not place:
            raise HTTPException(404, "No place in this book yet")
    r = audiomap.from_book(c, book_id, place, exact=b.get("exact", True) is not False)
    if not r:
        raise HTTPException(404, "No audiobook and EPUB for this book")
    return r


# ---- paper pages (Phase 7) -------------------------------------------------------

def _page_out(c, row):
    d = paper_pages.to_json(row)
    b = c.execute("SELECT id, title, author FROM books WHERE id = ?", (d["book_id"],)).fetchone() if d["book_id"] else None
    d["book"] = dict(b) if b else None
    d["job"] = media.job_status(c, "ocr", d["id"])
    return d


@app.get("/api/paper/pages", dependencies=[Depends(user)])
def get_paper_pages(c=Depends(conn)):
    return {"pages": [_page_out(c, r) for r in c.execute("SELECT * FROM paper_pages ORDER BY created DESC LIMIT 200")]}


@app.post("/api/paper/pages", dependencies=[Depends(user)])
async def post_paper_page(request: Request, caption: str = "", c=Depends(conn)):
    """The raw photo as the body (no multipart), from the web app's file picker or the share target."""
    import tempfile
    data = await request.body()
    if len(data) < 1000 or len(data) > 25_000_000:
        raise HTTPException(400, "That doesn't look like a photo")
    with tempfile.NamedTemporaryFile(suffix=".img") as f:
        f.write(data)
        f.flush()
        pid = paper_pages.add_photo(c, f.name, caption)
    media.queue(c, "ocr", pid)
    return {"id": pid}


@app.get("/api/paper/pages/{pid}", dependencies=[Depends(user)])
def get_paper_page(pid: str, c=Depends(conn)):
    r = c.execute("SELECT * FROM paper_pages WHERE id = ?", (pid,)).fetchone()
    if not r:
        raise HTTPException(404, "No such page")
    return _page_out(c, r)


@app.get("/api/paper/pages/{pid}/photo", dependencies=[Depends(user)])
def get_paper_photo(pid: str, c=Depends(conn)):
    r = c.execute("SELECT photo FROM paper_pages WHERE id = ?", (pid,)).fetchone()
    if not r or not (paper_pages.PAGES / r[0]).exists():
        raise HTTPException(404, "No photo")
    return FileResponse(paper_pages.PAGES / r[0], headers={"Cache-Control": "max-age=604800"})


@app.post("/api/paper/pages/{pid}", dependencies=[Depends(user)])
async def save_paper_page(pid: str, request: Request, c=Depends(conn)):
    b = await _body(request)
    if not c.execute("SELECT 1 FROM paper_pages WHERE id = ?", (pid,)).fetchone():
        raise HTTPException(404, "No such page")
    book = b.get("book_id")
    if not book and b.get("new_title"):
        book = library.add_paper_book(c, str(b["new_title"]), b.get("new_author"))
    if not book or not c.execute("SELECT 1 FROM books WHERE id = ?", (book,)).fetchone():
        raise HTTPException(400, "Choose the book first")
    page = int(b["page"]) if str(b.get("page") or "").isdigit() else None
    made, res = paper_pages.save(c, config.load_settings(), pid, [i for i in b.get("chosen", []) if isinstance(i, int)], book, page)
    return {"ok": True, "highlights": len(made), "vault": res.get(book)}


@app.post("/api/paper/pages/{pid}/read", dependencies=[Depends(user)])
def reread_paper_page(pid: str, c=Depends(conn)):
    media.queue(c, "ocr", pid)
    return {"ok": True}


@app.delete("/api/paper/pages/{pid}", dependencies=[Depends(user)])
def delete_paper_page(pid: str, c=Depends(conn)):
    r = c.execute("SELECT * FROM paper_pages WHERE id = ?", (pid,)).fetchone()
    if not r:
        raise HTTPException(404, "No such page")
    paper_pages.save(c, config.load_settings(), pid, [], r["book_id"], r["page"]) if r["book_id"] and r["lines"] else None
    c.execute("DELETE FROM paper_pages WHERE id = ?", (pid,))
    (paper_pages.PAGES / r["photo"]).unlink(missing_ok=True)
    return {"ok": True}


@app.get("/api/booksearch", dependencies=[Depends(user)])
def search_books(q: str = "", c=Depends(conn)):
    q = q.strip()
    if not q:
        rows = c.execute("SELECT id, title, author FROM books WHERE kind = 'book' AND private = 0 "
                         "ORDER BY COALESCE(last_read, 0) DESC, title LIMIT 12").fetchall()
    else:
        rows = c.execute("SELECT id, title, author FROM books WHERE kind = 'book' AND private = 0 AND (title LIKE ? OR author LIKE ?) "
                         "ORDER BY COALESCE(last_read, 0) DESC, title LIMIT 12", (f"%{q}%", f"%{q}%")).fetchall()
    return {"books": [dict(r) for r in rows]}


# ---- the Torah shelf and lookup (Phase 7) -----------------------------------------

@app.get("/api/torah", dependencies=[Depends(user)])
def get_torah(c=Depends(conn)):
    return torah.shelf(c)


# Sefaria's library (sefaria.py): all GETs, since opening a text only fetches and keeps it.
def _sefaria(fn, *a):
    from . import sefaria
    try:
        return fn(*a)
    except sefaria.NotFound as e:
        raise HTTPException(404, str(e) or "Not on Sefaria")
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        log.warning("sefaria: %s", e)
        raise HTTPException(502, "Sefaria didn't answer")


@app.get("/api/sefaria/toc", dependencies=[Depends(user)])
def get_sefaria_toc(path: str = "", c=Depends(conn)):
    from . import sefaria
    return _sefaria(sefaria.shelf, c, [p for p in path.split("/") if p])


@app.get("/api/sefaria/book", dependencies=[Depends(user)])
def get_sefaria_book(title: str = "", c=Depends(conn)):
    from . import sefaria
    return _sefaria(sefaria.book, c, title)


@app.get("/api/sefaria/open", dependencies=[Depends(user)])
def get_sefaria_open(ref: str = "", c=Depends(conn)):
    from . import sefaria
    return _sefaria(sefaria.open_ref, c, ref)


@app.get("/api/sefaria/find", dependencies=[Depends(user)])
def get_sefaria_find(q: str = "", c=Depends(conn)):
    from . import sefaria
    return _sefaria(sefaria.find, c, q)


@app.get("/api/sefaria/go", dependencies=[Depends(user)])
def get_sefaria_go(ref: str = "", c=Depends(conn)):
    from . import sefaria
    return _sefaria(sefaria.go, c, ref)


@app.get("/api/sefaria/links", dependencies=[Depends(user)])
def get_sefaria_links(ref: str = "", c=Depends(conn)):
    from . import sefaria
    return _sefaria(sefaria.links, c, ref)


@app.get("/api/sefaria/text", dependencies=[Depends(user)])
def get_sefaria_text(ref: str = "", c=Depends(conn)):
    from . import sefaria
    return _sefaria(sefaria.snippet, c, ref)


@app.post("/api/torah/essay", dependencies=[Depends(user)])
async def post_torah_essay(request: Request, c=Depends(conn)):
    b = await _body(request)
    try:
        return {"id": torah.open_essay(c, str(b.get("path") or ""))}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/lookup", dependencies=[Depends(user)])
def get_lookup(q: str = "", c=Depends(conn)):
    try:
        return lookup.lookup(c, q)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"The dictionary didn't answer: {e}")


@app.post("/api/lookup/context", dependencies=[Depends(user)])
async def post_lookup_context(request: Request):
    import asyncio
    b = await _body(request)
    word, sentence = str(b.get("word") or "").strip(), str(b.get("sentence") or "").strip()[:1500]
    if not word:
        raise HTTPException(400, "Which word?")
    try:
        return await asyncio.to_thread(lookup.in_context, word, sentence)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, str(e))


# ---- the phone ------------------------------------------------------------------

@app.get("/api/phone/nudge")
def phone_nudge(app_name: str = "", force: int = 0, name=Depends(device), c=Depends(conn)):
    return phone.nudge(c, config.load_settings(), app_name, bool(force))


@app.get("/api/phone/widget")
def phone_widget(name=Depends(device), c=Depends(conn)):
    return phone.widget(c, config.load_settings())


@app.get("/api/phone/widgets")
def phone_widgets(name=Depends(device), c=Depends(conn)):
    """Everything the home-screen widgets show but a Feed widget's headlines: Keep reading, the
    Edition, Spotlight, highlights, Listen, and the Feed's folders and feeds to pick from."""
    return phone.widgets(c, config.load_settings())


@app.get("/api/phone/widget-feed")
def phone_widget_feed(src: str = "", limit: int = 20, name=Depends(device), c=Depends(conn)):
    """A Feed widget's headlines: the whole Feed, "folder:Name" or "feed:id"."""
    return phone.widget_feed(c, config.load_settings(), src, limit)


@app.get("/api/phone/feed-news")
def phone_feed_news(cursor: int = -1, name=Depends(device), c=Depends(conn)):
    """New posts in the feeds set to notify, for the apps' notifications. The cursor is Daf's own
    order of arrival (a doc's rowid), so an item that reaches Daf late is still new; the first ask
    (no cursor) only learns where things stand, so the backlog never rings."""
    s = config.load_settings()
    feeds = [f for f in s.get("feed_notify") or [] if isinstance(f, str)]
    top = c.execute("SELECT COALESCE(MAX(rowid), 0) FROM docs WHERE where_ = 'feed'").fetchone()[0]
    if cursor < 0 or not feeds:
        return {"cursor": top, "feeds": len(feeds), "items": []}
    rows = c.execute(f"SELECT rowid AS n, id, title, source, author, feed FROM docs WHERE where_ = 'feed' AND status = 'unseen' AND rowid > ? "
                     f"AND feed IN ({','.join('?' * len(feeds))}) ORDER BY rowid LIMIT 20", (cursor, *feeds)).fetchall()
    rows = [r for r in rows if phone.shown(dict(r), s)]
    return {"cursor": top, "feeds": len(feeds),
            "items": [{"id": r["id"], "title": r["title"], "source": r["source"], "route": "#read/" + _urlq(r["id"], safe="")} for r in rows]}


@app.post("/api/save")
async def device_save(request: Request, name=Depends(device), c=Depends(conn)):
    """Save a link to the Library from a device (the Mac's share menu, a Shortcut): {url, title?, text?}."""
    b = await _body(request)
    url = str(b.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(400, "A link, please")
    saved = phone.save_shared(c, url, str(b.get("title") or ""), str(b.get("text") or ""))
    from .sources import karakeep
    if not karakeep.writes():                    # Daf keeps the Library: in it now, not at the next sync (a reel starts downloading)
        try:
            reader.push_inbox(c)
        except Exception:  # noqa: BLE001 - the sync tries again
            log.exception("push_inbox")
    return {"ok": True, "saved": saved}


# ---- local tools on the server (the desk, the office agent): the Library with a device token ----
# They used to ask Karakeep. A private title never leaves through here.

def _tool_item(r, base):
    return {"id": r["id"], "kind": r["kind"], "title": (r["title"] or r["url"] or "untitled").strip(), "url": r["url"] or "",
            "source": r["source"] or "", "author": r["author"] or "", "note": (r["note"] or "").strip(),
            "summary": (r["ai_summary"] or r["summary"] or "").strip(), "tags": json.loads(r["tags"]) if r["tags"] else [],
            "added": r["added"], "starred": bool(r["starred"]), "archived": r["status"] == "archive", "later": r["status"] == "later",
            "thumb": r["thumb"] if (r["thumb"] or "").startswith("/api/thumb/") else "", "open": base + "/#read/" + _urlq(r["id"], safe="")}


@app.get("/api/tools/library")
def tools_library(view: str = "inbox", limit: int = 40, days: int = 0, name=Depends(device), c=Depends(conn)):
    """What's in the Library, newest first: view inbox (Inbox and Later) | starred | archive;
    days limits it to what was saved lately. {items, counts}."""
    where = {"inbox": "status IN ('inbox', 'later')", "starred": "starred = 1 AND status != 'deleted'",
             "archive": "status = 'archive'"}.get(view)
    if not where:
        raise HTTPException(400, "view: inbox, starred or archive")
    args = [int(time.time()) - days * 86400] if days > 0 else []
    rows = c.execute(f"SELECT * FROM docs WHERE where_ = 'library' AND {where}" + (" AND added >= ?" if args else "") +
                     " ORDER BY added DESC LIMIT ?", (*args, max(1, min(200, limit)))).fetchall()
    s = config.load_settings()
    base = config.public_url(s).rstrip("/")
    priv = lambda r: library.is_private(f"{r['title'] or ''} {r['source'] or ''} {r['author'] or ''}", s)
    counts = {k: c.execute(f"SELECT COUNT(*) FROM docs WHERE where_ = 'library' AND {w}").fetchone()[0]
              for k, w in (("inbox", "status IN ('inbox', 'later')"), ("starred", "starred = 1 AND status != 'deleted'"))}
    return {"items": [_tool_item(r, base) for r in rows if not priv(r)], "counts": counts, "open": base + "/#library"}


@app.post("/api/tools/save")
def tools_save(b=Depends(json_body), name=Depends(device), c=Depends(conn)):
    """{url, title?, note?}: into the Library now (Daf reads the page). {id, already}."""
    from . import pages
    url = str(b.get("url") or "").strip()
    if not re.match(r"^https?://\S+$", url) or len(url) > 2000:
        raise HTTPException(400, "A link, please")
    doc_id, saved = pages.save_page(c, url, str(b.get("title") or "")[:300] or None)
    note = " ".join(str(b.get("note") or "").split())[:1000]
    if note:
        c.execute("UPDATE docs SET note = CASE WHEN COALESCE(note, '') = '' THEN ? ELSE note || char(10) || ? END WHERE id = ?", (note, note, doc_id))
    return {"id": doc_id, "already": not saved}


@app.post("/api/tools/docs/{doc_id}")
def tools_doc(doc_id: str, b=Depends(json_body), name=Depends(device), c=Depends(conn)):
    """{archived?, starred?} on a Library item."""
    d = c.execute("SELECT status, where_ FROM docs WHERE id = ?", (doc_id,)).fetchone()
    if not d or d["where_"] != "library":
        raise HTTPException(404, "Not in the Library")
    try:
        if "archived" in b:
            want = "archive" if b["archived"] else ("inbox" if d["status"] == "archive" else d["status"])
            if want != d["status"]:
                reader.set_status(c, doc_id, want)
        if "starred" in b:
            reader.set_starred(c, doc_id, bool(b["starred"]))
    except ValueError as e:
        raise HTTPException(400, str(e))
    r = c.execute("SELECT status, starred FROM docs WHERE id = ?", (doc_id,)).fetchone()
    return {"id": doc_id, "archived": r["status"] == "archive", "starred": bool(r["starred"])}


# The Feed for local tools (the desk, the office agent; FreshRSS's own API until 2026-11-01).

@app.get("/api/tools/feed")
def tools_feed(folder: str = "", limit: int = 60, days: int = 0, name=Depends(device), c=Depends(conn)):
    """What's unseen in the Feed, newest first, in one folder or all of them; days limits it to what
    came lately. {folders: [{name, unread}], items, unread, feeds, read_24h, open}."""
    s = config.load_settings()
    base = config.public_url(s).rstrip("/")
    since = max(reader.expired_before(s), int(time.time()) - days * 86400 if days > 0 else 0)
    unseen = "where_ = 'feed' AND status = 'unseen' AND added >= ?"
    folders = [{"name": r[0], "unread": r[1]} for r in c.execute(
        f"SELECT category, COUNT(*) n FROM docs WHERE {unseen} AND COALESCE(category, '') != '' GROUP BY category ORDER BY n DESC", (since,))]
    from .sources import rss
    rows = c.execute(f"SELECT * FROM docs WHERE {unseen}" + (" AND category = ?" if folder else f" AND {rss.IN_ALL}") +
                     " ORDER BY COALESCE(published, added) DESC LIMIT ?", (since, *([folder] if folder else []), max(1, min(500, limit)))).fetchall()
    priv = lambda r: library.is_private(f"{r['title'] or ''} {r['source'] or ''} {r['author'] or ''}", s)
    items = [{"id": r["id"], "folder": r["category"] or "", "feed": r["source"] or "", "feed_id": r["feed"] or "",
              "title": (r["title"] or r["url"] or "untitled").strip(), "url": r["url"] or "", "author": r["author"] or "",
              "summary": (r["summary"] or "").strip(), "published": r["published"] or r["added"], "kind": r["kind"],
              "open": base + "/#read/" + _urlq(r["id"], safe="")} for r in rows if not priv(r)]
    from .sources import feedsrc
    return {"folders": folders, "items": items, "unread": c.execute(f"SELECT COUNT(*) FROM docs WHERE {unseen} AND {rss.IN_ALL}", (since,)).fetchone()[0],
            "feeds": len(feedsrc.get().subscriptions(conn=c)) if feedsrc.daf() else len(json.loads((c.execute("SELECT v FROM kv WHERE k = 'feed_subs'").fetchone() or ["[]"])[0])),
            "read_24h": c.execute("SELECT COUNT(*) FROM docs WHERE where_ = 'feed' AND status = 'seen' AND COALESCE(published, added) >= ?",
                                  (int(time.time()) - 86400,)).fetchone()[0],
            "open": base + "/#feed"}


@app.post("/api/tools/feed/mark")
def tools_feed_mark(b=Depends(json_body), name=Depends(device), c=Depends(conn)):
    """{ids, state}: Feed items seen ("read"), unseen again ("unread"), or saved to the Library ("save"). {marked, saved?}."""
    ids = [str(i) for i in (b.get("ids") or ([b["id"]] if b.get("id") else []))][:200]
    state = b.get("state", "read")
    if state not in ("read", "unread", "save"):
        raise HTTPException(400, "state: read, unread or save")
    done, saved = 0, {}
    for i in ids:
        d = c.execute("SELECT where_ FROM docs WHERE id = ?", (i,)).fetchone()
        if not d or d["where_"] != "feed":
            continue
        try:
            if state == "save":
                saved[i] = reader.save_to_library(c, i)
            else:
                reader.set_status(c, i, "seen" if state == "read" else "unseen")
        except ValueError as e:
            raise HTTPException(400, str(e))
        done += 1
    return {"marked": done, **({"saved": saved} if state == "save" else {})}


@app.post("/api/tools/feed/mark-folder")
def tools_feed_mark_folder(b=Depends(json_body), name=Depends(device), c=Depends(conn)):
    """{folder}: everything unseen in a folder seen, as Mark All Seen does. {ids}."""
    folder = str(b.get("folder") or "")
    if not folder:
        raise HTTPException(400, "Which folder?")
    return {"ids": reader.mark_feed_seen(c, config.load_settings(), folder, None, None)}


@app.get("/api/tools/kindle")
def tools_kindle(days: int = 30, name=Depends(device), c=Depends(conn)):
    """The Kindle's reading for local tools (the desk's Trends, the homepage tile; KoInsight's job
    until 2026-10-20): pages and minutes per day for the last `days` days in the home time zone,
    and today, the last 7 days and the last 30."""
    from datetime import datetime, timedelta
    tz = T.tz_of(config.load_settings())
    days = max(1, min(3660, days))
    today = datetime.now(tz).date()
    first = today - timedelta(days=max(days, 30) - 1)
    start = int(datetime.combine(first, datetime.min.time(), tz).timestamp())
    per = {}
    for ts, dur in c.execute("SELECT start, duration FROM pages WHERE start >= ?", (start,)):
        k = datetime.fromtimestamp(ts, tz).date()
        r = per.setdefault(k, [0, 0.0])
        r[0] += 1
        r[1] += (dur or 0) / 60
    def span(n):
        ds = [today - timedelta(days=i) for i in range(n)]
        return {"pages": sum(per.get(d, [0, 0])[0] for d in ds), "min": round(sum(per.get(d, [0, 0])[1] for d in ds))}
    out = [{"date": (today - timedelta(days=i)).isoformat(), "pages": per.get(today - timedelta(days=i), [0, 0])[0],
            "min": round(per.get(today - timedelta(days=i), [0, 0])[1])} for i in range(days - 1, -1, -1)]
    return {"days": out, "today": span(1), "week": span(7), "month": span(30)}


@app.get("/api/phone", dependencies=[Depends(user)])
def phone_info(c=Depends(conn)):
    devs = [dict(r) for r in c.execute("SELECT name, created, last_seen FROM devices ORDER BY created")]
    return {"devices": devs, "nudges": phone.nudge_stats(c),
            "inbox": [dict(r) for r in c.execute("SELECT * FROM inbox ORDER BY created DESC LIMIT 20")]}


@app.post("/api/phone/token", dependencies=[Depends(user)])
def phone_token(c=Depends(conn)):
    """A new token for the phone (Tasker and the widget). Shown once."""
    c.execute("DELETE FROM devices WHERE name = 'phone'")
    return {"token": auth.new_device_token(c, "phone")}


DEVICE_NAME = re.compile(r"^[a-z0-9-]{1,24}$")


@app.post("/api/devices", dependencies=[Depends(user)])
async def make_device(request: Request, c=Depends(conn)):
    """A token for a named device (the Mac app, the Android app), asked for by a signed-in window.
    A new one replaces that device's old token. Shown once. The Kindle's is made on the server."""
    b = await _body(request)
    name = str(b.get("name") or "").strip().lower()
    if not DEVICE_NAME.match(name):
        raise HTTPException(400, "A name of 1 to 24 lower-case letters, digits or dashes")
    if name == "kindle" or name.startswith("kindle-"):
        raise HTTPException(400, "The Kindle's token is made on the server: daf kindle-token kindle")
    c.execute("DELETE FROM devices WHERE name = ?", (name,))
    if name.startswith("android-"):
        # each Android device has its own name now (android-<model>); the old shared "android" goes,
        # and a device still holding it makes its own on its next 401
        c.execute("DELETE FROM devices WHERE name = 'android'")
    return {"name": name, "token": auth.new_device_token(c, name)}


@app.delete("/api/devices/{name}", dependencies=[Depends(user)])
def delete_device(name: str, c=Depends(conn)):
    n = c.execute("DELETE FROM devices WHERE name = ?", (name,)).rowcount
    if not n:
        raise HTTPException(404, "No device by that name")
    return {"ok": True}


SHARED_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Saved to Daf</title><link rel="stylesheet" href="/style.css"></head><body><div class="login"><div style="display:flex;flex-direction:column;gap:14px;max-width:360px">
<h1 style="margin:0">Saved to Daf</h1><p class="mute" style="margin:0">{what}</p><a class="btn primary" href="/#today">Open Daf</a></div></div></body></html>"""


@app.get("/share", response_class=HTMLResponse)
def share(request: Request, url: str = "", title: str = "", text: str = "", c=Depends(conn)):
    if not auth.check_cookie(request.cookies.get(auth.COOKIE)):
        return RedirectResponse("/#today")
    import html
    # A link on some other site could point here with your cookie along (a top-level GET carries it):
    # from anywhere but the share menu or Daf itself, ask first, with a form that posts.
    if request.headers.get("sec-fetch-site", "none") not in ("none", "same-origin"):
        fields = "".join(f'<input type="hidden" name="{k}" value="{html.escape(v)}">' for k, v in (("url", url), ("title", title), ("text", text)))
        return HTMLResponse(SHARED_PAGE.replace(">Saved to Daf<", ">Save to Daf?<").replace("{what}", "Save <b>" + html.escape(title or url or text[:120] or "this link") + "</b> to Daf?"
                                                 '<form method="post" action="/share" style="margin-top:16px">' + fields +
                                                 '<button type="submit" style="font:inherit;padding:8px 18px">Save it</button></form>'))
    saved = phone.save_shared(c, url, title, text)
    what = html.escape(title or saved or text[:120] or "the link")
    return HTMLResponse(SHARED_PAGE.replace("{what}", what + "<br>It goes to your Library on the next sync."))


@app.post("/share")
async def share_post(request: Request, c=Depends(conn)):
    """The share target since Phase 7: a link (to the Library) or a photo (a paper page)."""
    if not auth.check_cookie(request.cookies.get(auth.COOKIE)):
        return RedirectResponse("/#today", status_code=303)
    form = await request.form()
    photo = form.get("photo")
    if photo is not None and hasattr(photo, "read"):
        import tempfile
        data = await photo.read()
        if len(data) > 1000:
            with tempfile.NamedTemporaryFile(suffix=".img") as f:
                f.write(data)
                f.flush()
                pid = paper_pages.add_photo(c, f.name, str(form.get("text") or ""))
            media.queue(c, "ocr", pid)
            return RedirectResponse(f"/#paper/{pid}", status_code=303)
    url, title, text = (str(form.get(k) or "") for k in ("url", "title", "text"))
    saved = phone.save_shared(c, url, title, text)
    import html
    what = html.escape(title or saved or text[:120] or "the link")
    return HTMLResponse(SHARED_PAGE.replace("{what}", what + "<br>It goes to your Library on the next sync."))


# ---- the Kindle plugin --------------------------------------------------------

@app.post("/api/kindle/pages")
async def kindle_pages(request: Request, name=Depends(kindle_device), c=Depends(conn)):
    body = await request.json()
    added = kindle.ingest_plugin(c, body.get("books"), body.get("pages"))
    if added:
        kindle.rebuild_sessions(c)
    return {"ok": True, "added": added}


@app.post("/api/kindle/annotations")
def kindle_annotations(b=Depends(json_body), name=Depends(kindle_device), c=Depends(conn)):
    """{books: [{md5, file, title, authors, annotations: [...]}]}: each book's KOReader highlights and
    notes, as the Daf plugin read them from its notes file. Kept per book (the newest replaces the
    last) and read on the next sync like a Syncthing copy (library.sidecars), within minutes. Since KoInsight went
    and Syncthing is off on the Kindle, this is how Kindle highlights reach Daf."""
    books = b.get("books")
    if not isinstance(books, list):
        raise HTTPException(400, "books: [...]")
    n = 0
    for x in books[:200]:
        md5 = str((x or {}).get("md5") or "")
        anns = x.get("annotations") if isinstance(x, dict) else None
        if not re.fullmatch(r"[0-9a-f]{32}", md5) or not isinstance(anns, (list, dict)):
            continue
        data = {"partial_md5_checksum": md5, "annotations": anns,
                "doc_props": {"title": str(x.get("title") or "")[:500], "authors": str(x.get("authors") or "")[:500]}}
        c.execute("INSERT OR REPLACE INTO kindle_sidecars (md5, file, data, received) VALUES (?, ?, ?, ?)",
                  (md5, str(x.get("file") or "")[:1000], json.dumps(data, ensure_ascii=False), int(time.time())))
        n += 1
    return {"ok": True, "books": n}             # the next sync (a few minutes) reads them into highlights


@app.get("/api/kindle/today")
def kindle_today(name=Depends(kindle_device), c=Depends(conn)):
    """What the Kindle needs for its sleep screen. The Kindle adds its own minutes
    (fresher than ours) to `other`, the counted minutes from every other source."""
    s = config.load_settings()
    day = T.today(s)
    summary = T.day_summary(c, day, s)
    y = T.grid(c, config.YEAR30_START, s)
    other = summary["counted"] - (summary["minutes"]["kindle"] if s["count"]["kindle"] else 0)
    offset = int(datetime.now(T.tz_of(s)).utcoffset().total_seconds())
    gl = goals.summary(c, s)
    m = goals.main_of(gl)
    # `goal` stays the day's minutes target: the Kindle adds its own fresher minutes to `other`.
    # `main` is the main goal, for the screen to show when it isn't minutes a day.
    try:
        from . import edition
        wake = edition.kindle_wake(c, s)       # when to wake by itself for the morning's Edition (the plugin sets the alarm)
    except Exception:  # noqa: BLE001
        wake = None
    return {"date": day.isoformat(), "tz_offset": offset, "goal": summary["goal"], "wake": wake,
            "counted": summary["counted"], "kindle": summary["minutes"]["kindle"], "other": round(other, 1),
            "year_day": (y["today_index"] or 0) + 1, "year_hours": y["total_hours"], "days_goal": y["days_goal"],
            "main": m and {k: m[k] for k in ("id", "kind", "period", "label", "text", "done", "target", "unit", "met")}}


@app.get("/api/kindle/home")
def kindle_home(name=Depends(kindle_device), c=Depends(conn)):
    """Everything the Daf screen on the Kindle shows: today, the review, the nightstand.
    The plugin keeps the last answer, so the screen works with Wi-Fi off."""
    out = kindle_today(name, c)
    s = config.load_settings()
    from . import stats
    st = stats.streaks(c, s)
    out["streak_goal"], out["streak_any"] = st["goal"], st["any"]
    r = review.day_items(c, s)
    out["review"] = [{"id": i["id"], "text": reader.plain(i["text"]), "note": i["user_note"] or i["note"], "title": i["title"],
                      "author": i["author"], "chapter": i["chapter"], "page": i["page"], "action": i["action"]}
                     for i in r["items"]]
    chosen = library.nightstand(c, s)
    out["nightstand_chosen"] = bool(chosen)
    out["nightstand"] = []
    for b in chosen or library.suggest_nightstand(c):
        md5s = [k[4:] for (k,) in c.execute("SELECT key FROM book_keys WHERE book_id = ? AND key LIKE 'md5:%'", (b["id"],))]
        last = c.execute(f"SELECT page, total, start FROM pages WHERE md5 IN ({','.join('?' * len(md5s))}) ORDER BY start DESC LIMIT 1",
                         md5s).fetchone() if md5s else None
        private = bool(b.get("private"))          # still opens by its md5; its name stays in Daf
        out["nightstand"].append({"id": b["id"], "title": "A private book" if private else b["title"], "author": None if private else b["author"], "md5s": md5s,
                                  "page": last["page"] if last else None, "total": last["total"] if last else None,
                                  "last": last["start"] if last else None})
    # For the plugin's Home: today's Hebrew date and this week's parasha, and which books stay off
    # Home (their md5s: Home lists books from KOReader's own history).
    try:
        hd = torah.hebrew_date(c)
        out["hebrew_date"] = hd["text"] if hd else None
    except Exception:  # noqa: BLE001
        out["hebrew_date"] = None
    try:
        out["parasha"] = (torah.calendar(c).get("Parashat Hashavua") or {}).get("name")
    except Exception:  # noqa: BLE001
        out["parasha"] = None
    out["date"] = T.today(s).isoformat()
    priv = [r[0] for r in c.execute("SELECT id FROM books WHERE private = 1")]
    priv += [r[0] for r in c.execute("SELECT id, title, author FROM books WHERE private = 0") if library.is_private(f"{r[1] or ''} {r[2] or ''}", s)]
    out["private_md5s"] = sorted({k[4:] for b in priv for (k,) in c.execute("SELECT key FROM book_keys WHERE book_id = ? AND key LIKE 'md5:%'", (b,))})
    return out


@app.get("/api/kindle/book")
def kindle_book(md5: str = "", name=Depends(kindle_device), c=Depends(conn)):
    """For the book just opened on the Kindle: where Daf has you in it, and the highlights made in
    Daf that the Kindle doesn't have yet (the plugin adds them to KOReader)."""
    bid = library.book_for_md5(c, md5.strip().lower())
    if not bid:
        return {"known": False}
    b = c.execute("SELECT title, author, private FROM books WHERE id = ?", (bid,)).fetchone()
    # a private book's name stays in Daf, as on the nightstand (the plugin never shows this title)
    hidden = not b or bool(b["private"]) or library.is_private(f"{b['title'] or ''} {b['author'] or ''}", config.load_settings())
    pos = c.execute("SELECT fraction, chapter, updated FROM book_positions WHERE book_id = ?", (bid,)).fetchone()
    hls = [dict(r) for r in c.execute(
        "SELECT h.id, h.text, h.chapter, h.color, s.user_note AS note FROM highlights h LEFT JOIN review_state s ON s.hl_id = h.id "
        "WHERE h.book_id = ? AND h.source = 'epub' AND h.deleted = 0 AND h.id NOT IN (SELECT hl_id FROM kindle_pushed) "
        "ORDER BY h.created", (bid,))]
    from . import absapi, sketchbook           # its Sketchbook's pages, as bookmarks with a note (acked at /api/sketchbook/kindle/ack)
    return {"known": True, "book_id": bid, "title": None if hidden else b["title"],
            "daf": dict(pos) if pos else None, "highlights": hls, "sketchbook": sketchbook.for_kindle(c, bid),
            "audio": bool(absapi.for_book(c, bid)), "follow": sketchbook.following(c, bid)}


@app.get("/api/kindle/follow")
def kindle_follow(md5: str = "", name=Depends(kindle_device), c=Depends(conn)):
    """Is the book open on the Kindle followed by its Notebook somewhere (sketchbook.following)? The plugin
    asks when the Kindle wakes in a book; while it is, it sends its page as it turns."""
    from . import sketchbook
    bid = library.book_for_md5(c, md5.strip().lower())
    return {"follow": bool(bid) and sketchbook.following(c, bid)}


@app.get("/api/kindle/audio")
def kindle_audio(md5: str = "", since: int = 0, name=Depends(kindle_device), c=Depends(conn)):
    """For the book just opened on the Kindle, when it has an audiobook: where the audiobook is, as a
    place in the book, if it was played after `since` (the Kindle's last page turn in it, or Daf's place
    if that's newer). {offer: {words, fraction, chapter, at, last}}, {pending: true} while Daf hears it
    (ask again in a few seconds), or {}."""
    from . import audiomap
    bid = library.book_for_md5(c, md5.strip().lower())
    if not bid:
        return {}
    try:
        return audiomap.kindle_offer(c, bid, since)
    except Exception as e:  # noqa: BLE001 - ABS away, or no EPUB: nothing to offer
        log.info("kindle audio %s: %s", bid, e)
        return {}


@app.post("/api/kindle/highlights/ack")
async def kindle_highlights_ack(request: Request, name=Depends(kindle_device), c=Depends(conn)):
    b = await _body(request)
    ids = [i for i in (b.get("ids") or []) if isinstance(i, str)]
    c.executemany("INSERT OR REPLACE INTO kindle_pushed (hl_id, device, at) VALUES (?, ?, ?)", [(i, name, int(time.time())) for i in ids])
    return {"ok": True, "acked": len(ids)}


@app.post("/api/kindle/review")
async def kindle_review(request: Request, name=Depends(kindle_device), c=Depends(conn)):
    """Keep / Less / Later from the Kindle, one or a queued batch: {"actions": [{"id", "action"}]}."""
    body = await _body(request)
    s = config.load_settings()
    done = 0
    for a in (body.get("actions") if isinstance(body.get("actions"), list) else [body]):
        if isinstance(a, dict) and a.get("action") in ("keep", "less", "later") and \
                c.execute("SELECT 1 FROM highlights WHERE id = ?", (a.get("id"),)).fetchone():
            review.act(c, s, a["id"], a["action"])
            done += 1
    return {"ok": True, "done": done}


# ---- your own typefaces (a font you own, like Bookerly from the Kindle), for the reading views ---

FONT_MAGIC = {b"\x00\x01\x00\x00": "ttf", b"true": "ttf", b"OTTO": "otf", b"wOFF": "woff", b"wOF2": "woff2"}
FONT_TYPES = {"ttf": "font/ttf", "otf": "font/otf", "woff": "font/woff", "woff2": "font/woff2"}


def _font_dir():
    d = config.STATE / "fonts"
    d.mkdir(parents=True, exist_ok=True)
    return d


@app.get("/api/hwr/model", dependencies=[Depends(user)])
def get_hwr_model(request: Request):
    """The handwriting model learned from your own writing (hwrmodel.py); 404 when there is none."""
    return hwrmodel.response(request.headers.get("if-none-match"))


@app.get("/api/fonts", dependencies=[Depends(user)])
def get_fonts():
    return {"fonts": config.load_settings().get("fonts", [])}


@app.post("/api/fonts", dependencies=[Depends(user)])
async def post_font(request: Request, name: str = ""):
    """The font file as the body; `name` its file name, which gives the family and the style
    ("Bookerly-BoldItalic.ttf" → Bookerly, bold, italic). Kept in STATE/fonts, for your devices only."""
    data = await request.body()
    kind = FONT_MAGIC.get(data[:4])
    if not kind or not (1000 < len(data) <= 8_000_000):
        raise HTTPException(400, "That isn't a font file Daf can use (TTF, OTF, WOFF or WOFF2, up to 8 MB)")
    stem = re.sub(r"\.(ttf|otf|woff2?)$", "", name.strip(), flags=re.I) or "Font"
    family = re.split(r"[-_ ](?=(?:Regular|Bold|Italic|Light|Medium|Semi|Book|Black|Oblique|Thin|Heavy|Roman))", stem, maxsplit=1, flags=re.I)[0]
    family = re.sub(r"[^\w .'-]", "", family.replace("_", " ")).strip()[:40] or "My font"
    weight = 700 if re.search(r"bold|black|heavy", stem, re.I) else 300 if re.search(r"light|thin", stem, re.I) else 400
    style = "italic" if re.search(r"italic|oblique", stem, re.I) else "normal"
    file = re.sub(r"[^A-Za-z0-9._-]", "-", stem)[:60] + "." + kind
    (_font_dir() / file).write_bytes(data)
    s = config.load_settings()
    fonts = [f for f in s.get("fonts", []) if f.get("file") != file] + [{"file": file, "family": family, "weight": weight, "style": style}]
    s["fonts"] = fonts[-30:]
    config.save_settings(s)
    return {"fonts": s["fonts"], "family": family}


@app.get("/api/fonts/{file}", dependencies=[Depends(user)])
def get_font(file: str):
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,70}\.(ttf|otf|woff2?)", file):
        raise HTTPException(404, "No such font")
    p = _font_dir() / file
    if not p.exists():
        raise HTTPException(404, "No such font")
    return FileResponse(p, media_type=FONT_TYPES[file.rsplit(".", 1)[1]], headers={"Cache-Control": "private, max-age=2592000"})


@app.delete("/api/fonts/{file}", dependencies=[Depends(user)])
def delete_font(file: str):
    s = config.load_settings()
    s["fonts"] = [f for f in s.get("fonts", []) if f.get("file") != file]
    config.save_settings(s)
    if re.fullmatch(r"[A-Za-z0-9._-]{1,70}\.(ttf|otf|woff2?)", file):
        (_font_dir() / file).unlink(missing_ok=True)
    return {"fonts": s["fonts"]}


# ---- offline: what the apps keep on the device ------------------------------------------------

@app.get("/api/offline/plan")
def offline_plan(request: Request, c=Depends(conn)):
    """What Daf for Android (and Mac) fetch ahead to read with no network: {urls} to GET and keep (the
    pages' own requests: a list's order and filters are the device's, so a list should also answer
    for its where/tab/kind/cat with any order), {docs} to keep with their images, {ebooks} to keep
    (their files), {images}. Signed in, or with a device token."""
    h = request.headers.get("authorization", "")
    if not auth.check_cookie(request.cookies.get(auth.COOKIE)) and not auth.check_device(c, h[7:].strip() if h.lower().startswith("bearer ") else None):
        raise HTTPException(401, "Sign in first")
    s = config.load_settings()
    t = T.today(s)
    # Character for character as the pages ask (the apps match on path and query).
    urls = ["/api/me", "/api/settings", "/api/today", "/api/home", "/api/books", "/api/highlights?sort=recent", "/api/stats", "/api/goals",
            "/api/docs/counts", "/api/torah", "/api/recovery", "/api/manga", "/api/manga/prefs", "/api/feed/sources"]
    urls += [f"/api/review?day={(t + timedelta(days=k)).isoformat()}" for k in range(0, 4)]
    lists = [("library", tab, f"&kind={k}") for tab in ("inbox", "later") for k in ("article", "video", "tweet", "pdf", "email")]
    lists += [("library", "inbox", "&kind=starred"), ("feed", "unseen", "&cat=")]
    urls += [f"/api/docs?where={w}&tab={tab}{q}&sort=new&limit=200" for w, tab, q in lists]
    docs = [r[0] for r in c.execute("SELECT id FROM docs WHERE where_ = 'library' AND status IN ('inbox', 'later') AND kind IN ('article', 'tweet', 'email', 'pdf') "
                                    "ORDER BY COALESCE(starred, 0) DESC, added DESC LIMIT 80")]
    docs += [r[0] for r in c.execute("SELECT id FROM docs WHERE where_ = 'feed' AND status = 'unseen' ORDER BY added DESC LIMIT 40")]
    readable = ebooks.readable_ids(c)
    stand = [b["id"] for b in (library.nightstand(c, s) or library.suggest_nightstand(c))]
    recent = [r[0] for r in c.execute("SELECT book_id FROM book_positions ORDER BY updated DESC LIMIT 6")]
    books = [b for b in dict.fromkeys(stand + recent) if b in readable]
    urls += [f"/api/ebooks/{b}" for b in books] + [f"/api/books/{b}" for b in stand]
    urls += ["/api/fonts"] + [f"/api/fonts/{f['file']}" for f in s.get("fonts", []) if f.get("file")]   # your own typefaces
    images = [f"/api/cover/{b}" for b in dict.fromkeys(stand + recent)]
    return {"version": 1, "day": t.isoformat(), "urls": urls, "docs": docs, "ebooks": books, "images": images}


# ---- manga (manga.py): Komga is the library, Daf is where it's read ---------------------------

KOMGA_ID = re.compile(r"^(?:[0-9A-Za-z]{6,40}|src-\d{1,12})$")     # a Komga id, or a source's chapter (msources.py)


def _kid(x):
    if not KOMGA_ID.match(x or ""):
        raise HTTPException(404, "No such manga")
    return x


def _manga(fn, *a, **k):
    from . import manga, msources
    try:
        return fn(*a, **k)
    except KeyError:
        raise HTTPException(404, "Komga doesn't have that")
    except (manga.MangaError, msources.SourceError) as e:
        raise HTTPException(502, str(e))


@app.get("/api/manga", dependencies=[Depends(user)])
def get_manga():
    from . import manga
    return _manga(manga.shelf)


@app.get("/api/manga/series/{sid}", dependencies=[Depends(user)])
def get_manga_series(sid: str):
    from . import manga
    return _manga(manga.series, _kid(sid))


@app.get("/api/manga/books/{bid}", dependencies=[Depends(user)])
def get_manga_book(bid: str, c=Depends(conn)):
    from . import ink, manga, msources
    d = _manga(msources.book if bid.startswith(msources.PREFIX) else manga.book, _kid(bid))
    d["ink"] = ink.strokes(c, "manga:" + bid)          # what's drawn on its pages with a pen (web/mink.js)
    return d


@app.post("/api/manga/books/{bid}/ink", dependencies=[Depends(user)])
def post_manga_ink(bid: str, b=Depends(json_body), c=Depends(conn)):
    """Strokes drawn with a pen on a volume's pages (add) and erased (remove: their ids), in one go (web/mink.js)."""
    from . import ink
    if not isinstance(b, dict):
        raise HTTPException(400, "Bad stroke")
    try:
        added, removed = ink.change(c, "manga:" + _kid(bid), b.get("add") or [], b.get("remove") or [], b.get("at"))
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e) or "Bad stroke")
    return {"added": added, "removed": removed}


@app.get("/api/manga/books/{bid}/crop/{n}", dependencies=[Depends(user)])
def get_manga_crop(bid: str, n: int):
    """Where page n's cropped picture sits on the whole page (fractions: left, top, right, bottom),
    so what's drawn on a page stays on its drawing with Crop borders on or off (web/mink.js)."""
    from . import manga
    return {"box": _manga(manga.crop_box, _kid(bid), max(1, n))}


@app.get("/api/manga/books/{bid}/pages/{n}", dependencies=[Depends(user)])
def get_manga_page(bid: str, n: int, size: int = 1800, crop: int = 0):
    from . import manga
    data, ctype = _manga(manga.page_image, _kid(bid), max(1, n), size, bool(crop))
    return Response(data, media_type=ctype, headers={"Cache-Control": "private, max-age=2592000, immutable"})


@app.get("/api/manga/prefs", dependencies=[Depends(user)])
def get_manga_prefs(c=Depends(conn)):
    from . import manga
    return manga.prefs(c)


@app.put("/api/manga/prefs", dependencies=[Depends(user)])
async def put_manga_prefs(request: Request, c=Depends(conn)):
    from . import manga
    b = await _body(request)
    return _manga(manga.set_prefs, c, b.get("defaults"), b.get("series"))


@app.get("/api/manga/thumb/{kind}/{kid}", dependencies=[Depends(user)])
def get_manga_thumb(kind: str, kid: str):
    from . import manga
    if kind not in ("s", "b"):
        raise HTTPException(404, "No such cover")
    data, ctype = _manga(manga.thumb, kind, _kid(kid))
    return Response(data, media_type=ctype, headers={"Cache-Control": "private, max-age=604800, stale-while-revalidate=2592000"})


@app.put("/api/manga/books/{bid}/progress", dependencies=[Depends(user)])
def put_manga_progress(bid: str, b=Depends(json_body)):
    from . import manga, msources
    try:
        page = int(b.get("page") or 1)
    except (TypeError, ValueError):
        raise HTTPException(400, "page: a number")
    try:
        at = int(b["at"]) if b.get("at") is not None else None
    except (TypeError, ValueError):
        at = None
    if bid.startswith(msources.PREFIX):              # a source's chapter: its place is the engine's
        return {"ok": True, "sent": _manga(msources.set_progress, _kid(bid), page, bool(b.get("completed")))}
    sent = _manga(manga.set_progress, _kid(bid), page, bool(b.get("completed")), at)
    return {"ok": True, "sent": sent}


@app.post("/api/manga/read", dependencies=[Depends(user)])
def post_manga_read(b=Depends(json_body)):
    """Volumes marked read or unread by hand: {ids, read: bool}."""
    from . import manga
    ids = [_kid(str(i)) for i in (b or {}).get("ids") or []]
    if not ids or any(i.startswith("src-") for i in ids):
        raise HTTPException(400, "No volumes")
    return {"ok": True, "n": _manga(manga.mark, ids, bool(b.get("read")))}


@app.post("/api/manga/beat", dependencies=[Depends(user)])
def post_manga_beat(b=Depends(json_body), c=Depends(conn)):
    from . import manga
    try:
        _manga(manga.beat, c, config.load_settings(), _kid(str(b.get("book") or "")), int(b.get("seconds") or 0), b.get("at"))
    except (TypeError, ValueError):
        raise HTTPException(400, "Bad beat")
    return {"ok": True}


from . import webapi  # noqa: E402 - the browser extension's routes (/api/web); it uses conn and device from above
app.include_router(webapi.router)
from . import sketchbook  # noqa: E402 - the Sketchbook beside the readers (/api/sketchbook)
app.include_router(sketchbook.router())
from . import greader  # noqa: E402 - the reader apps' Google Reader API (/api/greader.php) and its card (/api/greader)
app.include_router(greader.router())
from . import soundscape  # noqa: E402 - Sound: the scene's sounds under the book, in Daf and from the Kindle's page
app.include_router(soundscape.router())
from . import music  # noqa: E402 - Music: your own quiet music under the page, beside Sound (/api/music)
app.include_router(music.router())
from . import msources  # noqa: E402 - manga sources: Mihon extensions through the engine (/api/msrc)
app.include_router(msources.router())


@app.get("/api/extension/{name}", dependencies=[Depends(user)])
def get_extension(name: str):
    """The browser extension, packed by extension/build.sh: daf-extension.zip (Chrome, Arc) or .xpi (Firefox, Zen)."""
    if name not in ("daf-extension.zip", "daf-extension.xpi"):
        raise HTTPException(404, "No such file")
    root = config.WEB_DIR.parent / "extension"
    p = root / "dist" / name
    def ver(f):                                  # "…-0.3.0.xpi" → (0, 3, 0): the newest version, not the newest file
        m = re.search(r"-(\d+(?:\.\d+)*)\.xpi$", f.name)
        return tuple(int(x) for x in m.group(1).split(".")) if m else ()
    signed = sorted((root / "signed").glob("*.xpi"), key=ver) if name.endswith(".xpi") else []
    if signed:                                   # Mozilla's signed build, which Zen keeps for good
        p = signed[-1]
    if not p.exists():
        raise HTTPException(404, "Not packed yet: run extension/build.sh on the server")
    return FileResponse(p, media_type="application/zip" if name.endswith(".zip") else "application/x-xpinstall",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})


# The extension updates itself in Firefox and Zen: its manifest names /extension/updates.json
# (gecko.update_url), which they check about once a day, and a newer version there is installed
# without asking. Only Mozilla's signed builds (extension/signed/, from extension/sign.sh) are
# offered, since nothing else installs. Both routes are open, with no sign-in: they're signed builds
# of the extension's code, which is public, and nothing of anyone's.
def _signed_builds():
    root = config.WEB_DIR.parent / "extension"
    out = []
    for f in (root / "signed").glob("*.xpi"):
        m = re.search(r"-(\d+(?:\.\d+)+)\.xpi$", f.name)
        if m:
            out.append((tuple(int(x) for x in m.group(1).split(".")), m.group(1), f))
    return sorted(out)


@app.get("/extension/updates.json")
def extension_updates():
    root = config.WEB_DIR.parent / "extension"
    addon = json.loads((root / "manifest.json").read_text())["browser_specific_settings"]["gecko"]["id"]
    updates = []
    builds = _signed_builds()
    if builds:
        _, version, f = builds[-1]
        updates.append({"version": version,
                        "update_link": f"{config.public_url()}/extension/daf-{version}.xpi",
                        "update_hash": "sha256:" + hashlib.sha256(f.read_bytes()).hexdigest()})
    return JSONResponse({"addons": {addon: {"updates": updates}}}, headers={"Cache-Control": "private, no-cache"})


@app.get("/extension/daf-{version}.xpi")
def extension_build(version: str):
    for _, v, f in _signed_builds():
        if v == version:
            return FileResponse(f, media_type="application/x-xpinstall")
    raise HTTPException(404, "No such version")


# ---- the web app ----------------------------------------------------------------

@app.get("/")
def index():
    """The page, with its scripts and styles fingerprinted (webcache.py)."""
    from . import webcache
    return HTMLResponse(webcache.index_html(), headers={"Cache-Control": "no-cache"})


@app.get("/sw.js")
def service_worker():
    """The service worker, with this version's files and fingerprint filled in."""
    from . import webcache
    return Response(webcache.sw_js(), media_type="text/javascript", headers={"Cache-Control": "no-cache"})


app.mount("/", StaticFiles(directory=config.WEB_DIR), name="web")


def start_sync_thread():
    stop = threading.Event()
    t = threading.Thread(target=sync.loop, args=(stop,), name="daf-sync", daemon=True)
    t.start()
    from . import importer
    importer.start(stop)                  # the import folder, every few seconds
    return stop
