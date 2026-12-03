"""Lectures from a folder on this server: a course kept the way a Lectures library keeps it,
`<provider>/<lecturer>/<course>/NN Title.mp4`, each video with its `.nfo` (title, plot, lecturer, date,
the course's page) and its subtitles (`.en.srt`), the chapters inside the video, and the course's
`folder.jpg` beside them.

`scan(folder)` makes each video a video doc in the Library (id `lec:<hash of its path>`), with its
subtitles as the timed transcript (paragraphs that light up as it plays, the chapters as headings),
so it's found by search, read along with, highlighted and noted like any video. The reader plays
Daf's own file in a <video> (`player()`), through `GET /api/lectures/<id>/video`, which serves only
files under DAF_LECTURES, and the course's picture through `/poster`. Nothing is ever written into
the folders: they belong to the media library.

A course whose folder has no .nfo files or reading list (one bought or downloaded without them) can
have them kept by Daf instead, in DAF_COURSE_EXTRA (`<state>/courses`) under the same folders:
`course.json` {title, code, url, about, subjects, exam, lectures: [{n, title, about}], readings: [lines]}
and `poster.jpg` (`extra`, `extra_picture`). A video's own .nfo wins over it.

Through the public proxy (Cloudflare, which isn't for streaming video), the reader plays the same file
from Jellyfin instead, when Daf has a Jellyfin login (DAF_JELLYFIN_URL, DAF_JELLYFIN_PUBLIC, and the
DAF_JELLYFIN_USER / DAF_JELLYFIN_TOKEN of a user that sees only the lectures library): `jellyfin_id`
finds the item whose path there ends in the lecture's own folders and name. Daf's own copy stays the
fallback, and it's what plays on Daf's own network.
"""
import hashlib
import html
import json
import os
import re
import subprocess
import time
import xml.etree.ElementTree as ET
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import config

VIDEO = (".mp4", ".m4v", ".mov", ".webm")
POSTERS = ("folder.jpg", "poster.jpg", "cover.jpg", "folder.png")
JF_KEEP = 600            # seconds Jellyfin's list of the lectures is kept before it's asked for again


# ---- where they are, and nowhere else ---------------------------------------------------------

def root():
    """The lectures folder, resolved, or None when Daf has none."""
    return Path(os.path.realpath(config.LECTURES)) if config.LECTURES else None


def inside(p):
    """p resolved (links followed) when it's in the lectures folder, else None."""
    r = root()
    if not r:
        return None
    real = Path(os.path.realpath(p))
    return real if real == r or r in real.parents else None


def order_key(name):
    """Lectures in their order: by the number a name starts with (2 before 10), then by the name."""
    m = re.match(r"^\s*(\d+)", name)
    return (int(m.group(1)) if m else 10 ** 9, name.casefold())


def doc_id(rel):
    return "lec:" + hashlib.sha1(Path(rel).as_posix().encode()).hexdigest()[:16]


def path_of(conn, did):
    """A lecture doc's video file, checked to be in the lectures folder; None otherwise."""
    r = root()
    row = conn.execute("SELECT ext_id FROM docs WHERE id = ? AND id LIKE 'lec:%'", (did,)).fetchone()
    if not r or not row or not row[0]:
        return None
    p = inside(r / row[0])
    return p if p and p.suffix.lower() in VIDEO and p.is_file() else None


def poster_of(conn, did):
    p = path_of(conn, did)
    if not p:
        return None
    for name in POSTERS:
        q = inside(p.parent / name)
        if q and q.is_file():
            return q
    return extra_picture(p.parent.relative_to(root()).as_posix())


# ---- what Daf keeps about a course, outside its folder ------------------------------------------

def _extra_dir(rel):
    base = Path(config.COURSE_EXTRA).resolve()
    d = (base / rel).resolve()
    return d if base in d.parents else None


def extra(rel):
    """The course.json Daf keeps for the course in folder `rel` (relative to the lectures folder), or {}."""
    d = _extra_dir(rel)
    try:
        x = json.loads((d / "course.json").read_text(encoding="utf-8")) if d else {}
    except (OSError, ValueError):
        return {}
    return x if isinstance(x, dict) else {}


def extra_picture(rel, names=POSTERS):
    d = _extra_dir(rel)
    for name in names if d else ():
        if (d / name).is_file():
            return d / name
    return None


# ---- what's beside each video -----------------------------------------------------------------

def nfo(path):
    """A Kodi/Jellyfin .nfo's few fields: {title, plot, director, studio, set, premiered, website, sorttitle}."""
    try:
        data = Path(path).read_bytes()[:200_000]
        if b"<!ENTITY" in data or b"<!DOCTYPE" in data:      # (an .nfo has no business defining entities)
            return {}
        x = ET.fromstring(data)
    except (OSError, ET.ParseError):
        return {}
    out = {}
    for k in ("title", "plot", "outline", "director", "studio", "set", "premiered", "website", "sorttitle"):
        el = x.find(k)
        if el is not None and (el.text or "").strip():
            out[k] = el.text.strip()
    if "set" not in out:
        s = x.find("set/name")
        if s is not None and (s.text or "").strip():
            out["set"] = s.text.strip()
    return out


def probe(path):
    """(chapters [{start_time, title}], duration in seconds) from the video itself."""
    try:
        r = subprocess.run(["ffprobe", "-v", "quiet", "-show_chapters", "-show_entries", "format=duration", "-of", "json", str(path)],
                           capture_output=True, text=True, timeout=60)
        j = json.loads(r.stdout or "{}")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return [], None
    chs = [{"start_time": float(c.get("start_time") or 0), "title": (c.get("tags") or {}).get("title") or ""} for c in j.get("chapters") or []]
    try:
        dur = int(float((j.get("format") or {}).get("duration")))
    except (TypeError, ValueError):
        dur = None
    return chs, dur


_TIME = re.compile(r"(\d+):(\d\d):(\d\d)[,.](\d{1,3})\s*-->")
_ALONE = re.compile(r"^([A-Z][\w.'’-]*(?:\s+[A-Z][\w.'’-]*){0,4}):$")                      # "Professor Shelly Kagan:" on a line by itself
_INLINE = re.compile(r"^(Students?|Audience|Questioner|Professor(?:\s+[A-Z][\w.'’-]*){1,2}):\s*(.*)$")   # "Student: But..."


def _cues(text):
    for chunk in re.split(r"\n\s*\n", text.replace("\r", "").replace("﻿", "").strip()):
        ls = chunk.split("\n")
        for i, l in enumerate(ls):
            m = _TIME.match(l.strip())
            if m:
                h, mi, s = int(m.group(1)), int(m.group(2)), int(m.group(3))
                yield h * 3600 + mi * 60 + s, [re.sub(r"<[^>]+>|\{\\[^}]*\}", "", x).strip() for x in ls[i + 1:] if x.strip()]
                break


def srt_lines(text, gap=15, longest=420):
    """Subtitles as the reader's paragraphs [{ts, spk, x}]: a new one for each speaker, and otherwise at
    the last sentence end once one has run 15 seconds or 420 characters (a cue is a few words; a
    paragraph is something to read, and the one being said lights up)."""
    lines, cur = [], None

    def close():
        nonlocal cur
        if cur and cur["x"].strip():
            cur["x"] = re.sub(r"\s+", " ", cur["x"]).strip()
            lines.append(cur)
        cur = None

    for sec, body in _cues(text):
        for raw in body:
            m = _ALONE.match(raw) or _INLINE.match(raw)
            if m:
                close()
                cur = {"ts": sec, "spk": m.group(1), "x": m.group(2) if m.re is _INLINE else ""}
                continue
            if cur is None:
                cur = {"ts": sec, "spk": None, "x": raw}
            else:
                cur["x"] = (cur["x"] + " " + raw).strip()
            if sec - cur["ts"] >= gap or len(cur["x"]) > longest:
                ends = [e.end() for e in re.finditer(r"[.?!][\"”’)]?(?=\s|$)", cur["x"])]
                if ends and ends[-1] > len(cur["x"]) // 3:
                    rest, spk = cur["x"][ends[-1]:].strip(), cur["spk"]
                    cur["x"] = cur["x"][:ends[-1]]
                    close()
                    if rest:
                        cur = {"ts": sec, "spk": None, "x": rest}
                elif len(cur["x"]) > longest * 2:
                    close()
    close()
    return lines


def blocks(srt_text, chapters):
    """The transcript's blocks as a video's are (media.py): the chapters as headings, the paragraphs as cues."""
    from . import media
    lines = srt_lines(srt_text) if srt_text else []
    if lines:
        return media._blocks_from_lines(lines, chapters)
    return [{"t": "h3", "x": c["title"], "h": html.escape(c["title"]), "ts": int(c["start_time"])} for c in chapters if c.get("title")]


def _subtitles(video):
    """The subtitles beside the video, else the transcript Daf keeps for it (tools/lecture_whisper.py
    writes `<COURSE_EXTRA>/<folder>/<name>.en.srt` for a course that came without any)."""
    stem = video.with_suffix("")
    for cand in (Path(str(stem) + ".en.srt"), Path(str(stem) + ".srt"), Path(str(stem) + ".eng.srt")):
        q = inside(cand)
        if q and q.is_file():
            try:
                return q.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return ""
    r = root()
    d = _extra_dir(video.parent.relative_to(r).as_posix()) if r else None
    q = d / (video.stem + ".en.srt") if d else None
    try:
        return q.read_text(encoding="utf-8", errors="replace") if q and q.is_file() else ""
    except OSError:
        return ""


def kept_srt(video):
    """Where Daf keeps a transcript it made for this video (see _subtitles), or None."""
    r = root()
    d = _extra_dir(Path(video).parent.relative_to(r).as_posix()) if r else None
    return d / (Path(video).stem + ".en.srt") if d else None


def _when(s):
    try:
        return int(datetime.strptime(s[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
    except (TypeError, ValueError):
        return None


# ---- a course into the Library ----------------------------------------------------------------

def scan(conn, folder):
    """Every video in a course folder (under DAF_LECTURES) as a video doc in Library › Later, with its
    transcript. A doc already there keeps where it is (Later, Archive…), how far along and its note; its
    details and transcript are read again. → {"course", "added", "updated", "lectures": [ids]}."""
    r = root()
    if not r:
        raise ValueError("Daf has no lectures folder (DAF_LECTURES)")
    d = inside(folder if Path(folder).is_absolute() else r / folder)
    if not d or not d.is_dir():
        raise ValueError("Not a folder in the lectures folder")
    videos = sorted((p for p in d.iterdir() if p.suffix.lower() in VIDEO and p.is_file() and inside(p)), key=lambda p: order_key(p.name))
    now, added, updated, ids, course = int(time.time()), 0, 0, [], None
    ex = extra(d.relative_to(r).as_posix())          # (what Daf keeps about the course, when its folder doesn't say)
    kept = {int(x["n"]): x for x in ex.get("lectures") or [] if isinstance(x, dict) and str(x.get("n", "")).isdigit()}
    for i, v in enumerate(videos):
        rel = v.relative_to(r).as_posix()
        did = doc_id(rel)
        meta = nfo(v.with_suffix(".nfo"))
        chs, dur = probe(v)
        bl = blocks(_subtitles(v), chs)
        num = re.match(r"^(\d+)\s*", v.stem)
        mine = kept.get(int(num.group(1)) if num else i + 1) or {}
        title = meta.get("title") or mine.get("title") or re.sub(r"^\d+\s*[-.]?\s*", "", v.stem) or v.stem
        if num and not title.startswith(num.group(1)):
            title = f"{int(num.group(1))}. {title}"
        course = course or meta.get("set") or ex.get("title") or d.name
        row = {"title": title[:500], "author": meta.get("director") or d.parent.name, "source": meta.get("set") or ex.get("title") or d.name,
               "category": meta.get("studio") or (d.parent.parent.name if d.parent.parent != r.parent else None),
               "url": meta.get("website") or ex.get("url") or None, "published": _when(meta.get("premiered")),
               "summary": (meta.get("plot") or meta.get("outline") or mine.get("about") or "")[:2000] or None,
               "thumb": "/api/lectures/" + did + "/poster", "ext_id": rel, "duration": dur,
               "words": sum(len(b["x"].split()) for b in bl if b.get("t") == "cue")}
        if conn.execute("SELECT 1 FROM docs WHERE id = ?", (did,)).fetchone():
            conn.execute("UPDATE docs SET " + ", ".join(k + " = ?" for k in row) + " WHERE id = ?", (*row.values(), did))
            updated += 1
        else:
            # newest first in the Library: the first lecture is the newest, so the course reads down in order
            conn.execute("INSERT INTO docs (id, kind, where_, status, added, " + ", ".join(row) + ") VALUES (?, 'video', 'library', 'later', ?, "
                         + ", ".join("?" * len(row)) + ")", (did, now - i, *row.values()))
            added += 1
        conn.execute("INSERT OR REPLACE INTO doc_content (id, blocks, fetched) VALUES (?, ?, ?)", (did, json.dumps(bl), now))
        ids.append(did)
    return {"course": course, "added": added, "updated": updated, "lectures": ids}


# ---- playing it ---------------------------------------------------------------------------------

def _jf_login():
    """(Jellyfin's address from here, its address for the browser, the user, the token), or None."""
    url, user, tok = config.JELLYFIN.rstrip("/"), config.setting("DAF_JELLYFIN_USER"), config.setting("DAF_JELLYFIN_TOKEN")
    if not (url and user and tok):
        return None
    return url, (config.JELLYFIN_PUBLIC or url).rstrip("/"), user, tok


_jf = {"at": 0.0, "paths": {}}


def _jf_paths(login, fresh=False):
    """{path in Jellyfin: item id} for every video the user sees, kept JF_KEEP seconds."""
    if not fresh and time.time() - _jf["at"] < JF_KEEP:
        return _jf["paths"]
    url, _, user, tok = login
    q = urllib.parse.urlencode({"userId": user, "Recursive": "true", "IncludeItemTypes": "Video", "Fields": "Path", "Limit": 10000})
    try:
        r = urllib.request.urlopen(urllib.request.Request(f"{url}/Items?{q}", headers={
            "Authorization": f'MediaBrowser Token="{tok}"', "User-Agent": "Daf"}), timeout=5)
        paths = {i["Path"]: i["Id"] for i in json.load(r).get("Items") or [] if i.get("Path") and i.get("Id")}
    except (OSError, ValueError):
        paths = _jf["paths"]
    _jf.update(at=time.time(), paths=paths)
    return paths


def jellyfin_id(rel):
    """The Jellyfin item that is this lecture's file: its path there ends in the same folders and name."""
    login = _jf_login()
    if not login or not rel:
        return None
    tail = "/" + Path(rel).as_posix()
    for fresh in (False, True):
        for p, iid in _jf_paths(login, fresh).items():
            if p.endswith(tail):
                return iid
        if time.time() - _jf["at"] < 60:          # just asked: it isn't there yet
            break
    return None


def player(did, rel=None):
    """What the reader needs to play a lecture: Daf's own address for it, and, when Jellyfin has the
    same file, Jellyfin's (`media_jf`), which the page plays when it came through the public proxy."""
    out = {"lecture": True, "media": "/api/lectures/" + urllib.parse.quote(did, safe="") + "/video"}
    iid = jellyfin_id(rel)
    if iid:
        _, public, _, tok = _jf_login()
        out["media_jf"] = f"{public}/Videos/{urllib.parse.quote(iid)}/stream?" + urllib.parse.urlencode({"static": "true", "api_key": tok})
    return out


def proxied(request):
    """The request came through the public proxy (Cloudflare marks every request it passes on)."""
    return bool(request.headers.get("cf-ray") or request.headers.get("cf-connecting-ip"))
