"""The morning ride: about forty minutes for the ear, made each morning after the Edition. Real news bulletins in the
newsrooms' own voices, clips cut from podcasts (one from a show you name, and one from a podcast you follow that the
day's paper points to), songs from your own music between them, and short lines from one synthetic host: the date, the
weather, what's next and a few of the paper's headlines. The host links; it never comments on the news.

It goes into the Edition's private podcast feed (edition_audio.py: the same address and key) as "Morning ride, <day>",
a chapter for each part, so a podcast app's skip button moves from one to the next.

Settings "edition.ride" (see DEFAULTS; no place, station or show is built in):
  on        make one each morning the Edition is made
  after     "HH:MM": not before this time (a bulletin that comes out later in the morning), else as soon as the Edition is there
  host      {name, voice, speed}: the one voice that links it (a Kokoro voice)
  weather   {lat, lon, name}: where the weather is for (Open-Meteo)
  quiet     the paper's sections the host never reads out
  sources   {key: source}, a source being one of
              {"kind": "bulletin", "feed": url, "label": "...", "language": "he"}  the newest episode, whole; with a language,
                  only the stretch in that language (for a podcast host that wraps it in advertisements in another)
              {"kind": "clip", "feed": url, "label": "...", "minutes": [4, 6], "brief": "what to look for"}  the newest day
                  of one show: the model picks the episode and the stretch
              {"kind": "clip", "from": "subscriptions", "label": "...", "minutes": [6, 8], "skip": [show names]}  a new
                  episode of a podcast you follow (Daf's gpodder list) that sits beside the day's paper, then the stretch
  program   the order: "song", "open", a source's key, "paper" (the host's few headlines), "hopeful" (the paper's something
            hopeful, told by the host: hopeful.py), "close"
  songs     {"energy": [3], "seconds": [150, 280]}: from the music catalogue (music.py), none again within a week

Each step that fails (a feed down, nothing in its language, the model not answering) is left out and the rest still
plays; with no model the host's lines are made from the facts. `daf ride` makes today's now.
"""
import calendar
import datetime
import hashlib
import json
import logging
import random
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from . import config, db, today as T

log = logging.getLogger("daf.ride")

SR = 44100
WORK = config.STATE / "edition-audio" / "ride-work"
SONGS_PLAYED = config.STATE / "edition-audio" / "ride-songs.json"
SPAN = Path(__file__).resolve().parent.parent / "tools" / "language_span.py"
DEFAULTS = {"on": False, "after": "", "host": {"name": "", "voice": "am_michael", "speed": 1.2}, "weather": {}, "quiet": [],
            "sources": {}, "program": [], "songs": {"energy": [3], "seconds": [150, 280]}}
STEPS = ("song", "open", "paper", "hopeful", "close")
CLIP_MAX = 40 * 60          # seconds of an episode transcribed to find a clip in
NEWEST_DAY = 30 * 3600      # a show's "newest day": its episodes within this of its newest
SONG_REST = 7               # days before a song comes back
GAP = {"song": 0.8, "host": 0.5, "audio": 0.8}
_making = threading.Lock()


# ---- settings -------------------------------------------------------------------------------------

def _source(k, v):
    if not isinstance(v, dict) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,23}", k or ""):
        return None
    kind = v.get("kind")
    out = {"kind": kind, "label": " ".join(str(v.get("label") or k).split())[:80]}
    feed = str(v.get("feed") or "")
    if kind == "bulletin":
        if not re.match(r"https?://", feed):
            return None
        out["feed"] = feed
        if re.fullmatch(r"[a-z]{2}", str(v.get("language") or "")):
            out["language"] = v["language"]
    elif kind == "clip":
        if v.get("from") == "subscriptions":
            out["from"] = "subscriptions"
            out["skip"] = [str(x) for x in v.get("skip") or [] if x][:50]
            out["only"] = [str(x) for x in v.get("only") or [] if x][:50]
            try:
                out["shortest"] = max(3, min(int(v.get("shortest") or 15), 120))
            except (TypeError, ValueError):
                out["shortest"] = 15
        elif re.match(r"https?://", feed):
            out["feed"] = feed
        else:
            return None
        try:
            lo, hi = (int(x) for x in v.get("minutes") or [4, 7])
        except (TypeError, ValueError):
            lo, hi = 4, 7
        out["minutes"] = [max(1, min(lo, 20)), max(max(1, min(lo, 20)), min(hi, 20))]
        out["brief"] = " ".join(str(v.get("brief") or "").split())[:400]
    else:
        return None
    return out


def settings(s=None):
    from . import edition
    s = s if s is not None else config.load_settings()
    e = edition.settings(s)
    r = e.get("ride") if isinstance(e.get("ride"), dict) else {}
    out = json.loads(json.dumps(DEFAULTS))
    out["on"] = r.get("on") is True
    out["after"] = r["after"] if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(r.get("after") or "")) else ""
    h = r.get("host") if isinstance(r.get("host"), dict) else {}
    if re.fullmatch(r"[a-z]{2}_[a-z0-9]+", str(h.get("voice") or "")):
        out["host"]["voice"] = h["voice"]
    try:
        out["host"]["speed"] = max(0.5, min(2.0, float(h.get("speed") or out["host"]["speed"])))
    except (TypeError, ValueError):
        pass
    out["host"]["name"] = " ".join(str(h.get("name") or "").split())[:24]
    w = r.get("weather") if isinstance(r.get("weather"), dict) else {}
    try:
        out["weather"] = {"lat": float(w["lat"]), "lon": float(w["lon"]), "name": " ".join(str(w.get("name") or "").split())[:40]}
    except (KeyError, TypeError, ValueError):
        out["weather"] = {}
    out["quiet"] = [str(x) for x in r.get("quiet") or [] if isinstance(x, str)][:20]
    out["sources"] = {k: v for k, v in ((k, _source(k, v)) for k, v in (r.get("sources") or {}).items()) if v}
    out["program"] = [p for p in r.get("program") or [] if p in STEPS or p in out["sources"]][:30]
    sg = r.get("songs") if isinstance(r.get("songs"), dict) else {}
    out["songs"]["energy"] = [int(x) for x in sg.get("energy") or [3] if str(x) in ("1", "2", "3")] or [3]
    try:
        lo, hi = (int(x) for x in sg.get("seconds") or [150, 280])
        out["songs"]["seconds"] = [max(30, lo), max(max(30, lo), hi)]
    except (TypeError, ValueError):
        pass
    out["on"] = out["on"] and bool(out["program"])
    return out


# ---- the paper and the day ------------------------------------------------------------------------

def paper(conn, day, quiet):
    """(the day of the newest edition up to `day`, its pieces the host may read from)."""
    r = conn.execute("SELECT day, items FROM editions WHERE day <= ? ORDER BY day DESC LIMIT 1", (day.isoformat(),)).fetchone()
    if not r:
        return None, []
    return r[0], [it for it in json.loads(r[1] or "[]") if it.get("section") not in quiet]


def weather(w):
    """The day's weather where the settings say, as facts for the host, or None."""
    if not w:
        return None
    u = (f"https://api.open-meteo.com/v1/forecast?latitude={w['lat']}&longitude={w['lon']}&timezone=auto&forecast_days=1"
         "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise"
         "&hourly=temperature_2m,wind_speed_10m,wind_direction_10m&temperature_unit=fahrenheit&wind_speed_unit=mph")
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Daf/1.0 (personal reading app)"}), timeout=20) as r:
            d = json.load(r)
        day, h = d["daily"], d["hourly"]
        at = {t[-5:]: i for i, t in enumerate(h["time"])}
        early = at.get("06:00", 6)
        return {"where": w.get("name") or "", "high_f": round(day["temperature_2m_max"][0]), "low_f": round(day["temperature_2m_min"][0]),
                "rain_chance": day["precipitation_probability_max"][0], "sunrise": day["sunrise"][0][-5:],
                "at_6am_f": round(h["temperature_2m"][early]), "wind_6am_mph": round(h["wind_speed_10m"][early]),
                "wind_from_degrees": round(h["wind_direction_10m"][early]), "at_3pm_f": round(h["temperature_2m"][at.get("15:00", 15)])}
    except Exception as ex:  # noqa: BLE001 - the weather is a nicety
        log.info("ride: no weather (%s)", ex)
        return None


# ---- sources --------------------------------------------------------------------------------------

def _seconds(v):
    v = str(v or "")
    try:
        if ":" in v:
            return sum(int(float(x)) * 60 ** i for i, x in enumerate(reversed(v.split(":"))))
        return int(float(v)) if v else 0
    except ValueError:
        return 0


def latest(feed):
    """A feed's episodes, newest first: [{title, url, at, seconds}]."""
    import feedparser
    from . import episodes
    data, _ = episodes._get(feed, timeout=30)
    out = []
    for e in feedparser.parse(data).entries:
        url = next((l.get("href") for l in e.get("links", []) if l.get("rel") == "enclosure"), None)
        t = e.get("published_parsed") or e.get("updated_parsed")
        if url:
            out.append({"title": " ".join(str(e.get("title") or "").split()), "url": url, "at": calendar.timegm(t) if t else 0,
                        "seconds": _seconds(e.get("itunes_duration"))})
    return sorted(out, key=lambda x: -x["at"])


def fetch(url, folder):
    """An episode's audio into its own folder (kept for a retry the same morning)."""
    from . import episodes
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "audio"
    if not path.exists() or path.stat().st_size < 1000:
        episodes._download(url, folder)
    return path


def language_span(path, lang):
    """{start, end} of the stretch in that language (tools/language_span.py, at the lowest priority), or None."""
    from . import media
    r = subprocess.run(["nice", "-n", "19", media.WHISPER[0], str(SPAN), str(path), lang, "--threads", "4"],
                       capture_output=True, text=True, timeout=1800)
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None
    if out.get("error"):
        log.info("ride: %s", out["error"])
        return None
    return {"start": round(max(0.0, out["start"] - 0.3), 1), "end": round(out["end"] + 0.3, 1)}


def transcript(path, key):
    """The first CLIP_MAX seconds of an episode as [[start, end, text]], kept by key for the rest of the day."""
    from . import media
    keep = WORK / "tx" / (hashlib.sha1(key.encode()).hexdigest()[:16] + ".json")
    if keep.exists():
        return json.loads(keep.read_text())
    res = media.whisper(str(path), start=0, duration=CLIP_MAX, low=True)
    lines = [[round(s["start"], 1), round(s["end"], 1), s["text"].strip()] for s in res.get("segments", []) if s.get("text", "").strip()]
    keep.parent.mkdir(parents=True, exist_ok=True)
    keep.write_text(json.dumps(lines, ensure_ascii=False))
    return lines


def ask_json(prompt, timeout=300):
    from . import ai
    out = ai.run(prompt, timeout=timeout)
    m = re.search(r"[\[{].*[\]}]", out, re.S)
    if not m:
        raise ValueError("no JSON in the answer")
    return json.loads(m.group(0))


def _heads(items):
    return "\n".join(f"- {it.get('title')} ({it.get('section')})" for it in items)


def choose_episode(cands, src, items):
    """Of several candidate episodes, the one the model thinks holds what the source is for (the first without it)."""
    if len(cands) == 1:
        return cands[0]
    menu = "\n".join(f"{i}. {c.get('show') + ': ' if c.get('show') else ''}{c['title']}"
                     + (f" — {c['notes'][:220]}" if c.get("notes") else "") for i, c in enumerate(cands))
    want = src.get("brief") or "a clip that speaks to an idea in today's paper"
    try:
        n = int(ask_json(f"""One {src['minutes'][0]} to {src['minutes'][1]} minute clip from one of these episodes will play in a listener's
morning mix. What it's for: {want}.
Today's paper, for context:
{_heads(items)}

The episodes:
{menu}

Choose the one most likely to hold it. JSON only: {{"n": number, "why": "one line"}}""")["n"])
        return cands[n] if 0 <= n < len(cands) else cands[0]
    except Exception as ex:  # noqa: BLE001
        log.info("ride: the model didn't choose an episode (%s)", ex)
        return cands[0]


def choose_stretch(lines, src, ep, items):
    """{start, end, title, about} for the clip, from the transcript, or None."""
    lo, hi = src["minutes"]
    want = src.get("brief") or ("the best listen on its own: an idea or exchange that holds together without the rest of the "
                                "episode, ideally one that speaks to today's paper")
    tx = "\n".join(f"[{a}-{b}] {t}" for a, b, t in lines)
    try:
        p = ask_json(f"""Below is a timestamped transcript ({ep.get('show') or src['label']}: {ep['title']}). A {lo} to {hi} minute stretch of it
will play, cut out, in a listener's morning mix. Today's paper, for context:
{_heads(items)}

Choose {want}. It must start where a thought starts (not mid-sentence, not on a thank-you, an introduction, an ad or housekeeping)
and end where a thought lands. JSON only: {{"start": seconds, "end": seconds, "title": "a short plain title for the clip, under 8 words",
"about": "one plain sentence on what it says"}}, using the transcript's times.

Transcript:
{tx}""", timeout=600)
        start, end = float(p["start"]), float(p["end"])
    except Exception as ex:  # noqa: BLE001
        log.info("ride: the model didn't choose a stretch (%s)", ex)
        return None
    last = lines[-1][1] if lines else 0
    if not (0 <= start < end <= last + 1) or not ((lo - 1) * 60 <= end - start <= (hi + 1.5) * 60):
        log.info("ride: a stretch out of bounds (%s-%s)", start, end)
        return None
    return {"start": start, "end": end, "clip_title": str(p.get("title") or "")[:80], "about": str(p.get("about") or "")[:300]}


def used_episodes(but_day=None):
    """Every episode an earlier ride played (a bulletin or a clip), so no ride plays one twice. The day being made again
    doesn't count: its ride is replaced."""
    from . import edition_audio
    used = set()
    for p in edition_audio.DIR.glob("????-??-??-*.json") if edition_audio.DIR.exists() else []:
        if but_day and p.name.startswith(but_day.isoformat()):
            continue
        try:
            m = json.loads(p.read_text())
        except ValueError:
            continue
        used |= {c.get("episode") for c in m.get("chapters", []) if c.get("episode")}
    return used


def subscription_episodes(conn, src, now, used=None):
    """New episodes of the podcasts you follow (only the shows the source names, when it names some), long enough to hold
    a clip, but not the ones the source skips, not the Edition's own, and not one a ride already played."""
    from . import edition_audio
    used = used_episodes() if used is None else used
    rows = conn.execute("SELECT e.url, e.title, e.podcast_title, e.duration, e.published, e.notes FROM gp_episodes e "
                        "JOIN gp_subs s ON s.url = e.podcast WHERE s.removed IS NULL AND e.published > ? ORDER BY e.published DESC",
                        (now - 12 * 86400,)).fetchall()
    out = []
    for r in rows:
        show = r[2] or ""
        if edition_audio.is_ours(r[0]) or r[0] in used or (r[3] or 0) < src.get("shortest", 15) * 60 \
                or any(s.lower() in show.lower() for s in src.get("skip", [])) \
                or (src.get("only") and not any(s.lower() in show.lower() for s in src["only"])):
            continue
        out.append({"url": r[0], "title": r[1] or "", "show": show, "at": r[4] or 0, "seconds": r[3] or 0,
                    "notes": " ".join(re.sub(r"<[^>]+>", " ", r[5] or "").split())})
    return out[:40]


def gather(key, src, items, folder, now, use_ai=True, used=frozenset()):
    """One source made ready: {key, kind, label, title, at, path, start?, end?, about?, episode}, or None. Nothing an
    earlier ride played (`used`): a bulletin whose newest is one of those is left out until the next one comes."""
    try:
        if src["kind"] == "bulletin":
            ep = latest(src["feed"])[0]
            if ep["url"] in used:
                log.info("ride: %s left out (nothing new since the last ride)", key)
                return None
            path = fetch(ep["url"], folder / key)
            out = {"key": key, "kind": "bulletin", "label": src["label"], "title": ep["title"], "at": ep["at"], "path": str(path), "episode": ep["url"]}
            if src.get("language"):
                span = language_span(path, src["language"])
                if not span:
                    return None
                out.update(span)
            return out
        if not use_ai:                      # nobody to choose a stretch
            return None
        if src.get("from") == "subscriptions":
            with db.session() as conn:
                cands = subscription_episodes(conn, src, now, used)
        else:
            eps = latest(src["feed"])
            cands = [e for e in eps if e["at"] >= eps[0]["at"] - NEWEST_DAY and e["url"] not in used][:8]
        if not cands:
            return None
        ep = choose_episode(cands, src, items)
        path = fetch(ep["url"], folder / key)
        cut = choose_stretch(transcript(path, ep["url"]), src, ep, items)
        if not cut:
            return None
        return {"key": key, "kind": "clip", "label": src["label"], "show": ep.get("show") or src["label"], "title": ep["title"],
                "at": ep["at"], "path": str(path), "episode": ep["url"], **cut}
    except Exception as ex:  # noqa: BLE001 - one source down costs only its part
        log.warning("ride: %s left out (%s)", key, ex)
        return None


# ---- the host -------------------------------------------------------------------------------------

def facts_for(day, paper_day, items, got, wx, hebrew, parasha, hopeful=None):
    def when(at):            # the day a part is from, only when it isn't today's
        if not at:
            return ""
        d = datetime.datetime.fromtimestamp(at)
        return "today" if d.date() >= day else d.strftime("%A")
    return {"date": f"{day.strftime('%A')}, {day.day} {day.strftime('%B')}", "hebrew_date": hebrew, "parasha": parasha,
            "weather": wx, "paper_day": paper_day,
            "paper": [{"section": it.get("section"), "title": it.get("title"), "summary": (it.get("summary") or "")[:300]} for it in items
                      if it.get("section") != "Something hopeful"],
            "parts": [{"key": g["key"], "what": g["label"], "episode": g["title"], "from_day": when(g["at"]),
                       "about": g.get("about") or ""} for g in got]} | ({"hopeful": hopeful} if hopeful else {})


def host_lines(facts, order, use_ai=True):
    """{"open", "before": {key: line}, "paper", "close"}: by the model in the host's manner, or made from the facts."""
    lines = fallback_lines(facts, order)
    if not use_ai:
        return lines
    hope_rule = ("\n- hopeful (70 to 120 words): the paper's something hopeful (facts.hopeful), told plainly from its own words only, "
                 "as a short story for the ear; begin by calling it something hopeful.") if "hopeful" in order and facts.get("hopeful") else ""
    try:
        got = ask_json(f"""You are the one voice that links a listener's morning audio mix: real news bulletins and clips, with music between. He
hears it getting ready and then on a thirty-minute bike ride. You are plain, warm, direct, a little dry. Keep to these facts and add
nothing that isn't in them. No opinions on the news, no hype, no jokes for their own sake, no "stay tuned". Write numbers, times,
degrees and terms like omega-3 the way they're said ("omega three", "seven twelve"). Hebrew words in English letters the way
they're said, hyphens between syllables (Kis-lev, Va-yish-lakh). Never mention a script, these notes or being an AI.

The order of the mix: {json.dumps(order)}
Facts: {json.dumps(facts, ensure_ascii=False)}

JSON only: {{"open": "...", "before": {{"<a part's key>": "...", ...}}, "paper": "...",{' "hopeful": "...",' if hope_rule else ''} "close": "..."}}
- open (40 to 70 words): good morning, the date and the Hebrew date, the weather for the ride and the day (what to wear is fine), and what's first.
- before: for each part after the first, a line under 30 words that hands to it; when a part is from an earlier day, say so; for a
  clip, why it's there and roughly how long.
- paper (70 to 110 words): three or four pieces from the paper ({facts.get('paper_day')}), a sentence each, from their titles and summaries only.
- close (under 20 words): that's the ride, and one plain line to send him off.{hope_rule}""", timeout=300)
        for k in ("open", "paper", "hopeful", "close"):
            if isinstance(got.get(k), str) and got[k].strip():
                lines[k] = got[k].strip()
        for k, v in (got.get("before") or {}).items():
            if k in lines["before"] and isinstance(v, str) and v.strip():
                lines["before"][k] = v.strip()
        lines["how"] = "model"
    except Exception as ex:  # noqa: BLE001 - the facts still make them
        log.info("ride: the host's lines from the facts (%s)", ex)
    return lines


def fallback_lines(facts, order):
    parts = {p["key"]: p for p in facts["parts"]}
    keys = [k for k in order if k in parts]
    wx = facts.get("weather") or {}
    weather_ = (f" {wx.get('where') or 'Outside'} it's {wx['at_6am_f']} degrees at six, up to {wx['high_f']} this afternoon."
                if wx.get("at_6am_f") is not None else "")
    first = parts[keys[0]]["what"] if keys else "the news"
    heads = [p["title"] for p in facts.get("paper", [])[:4] if p.get("title")]
    hope = facts.get("hopeful") or {}
    told = " ".join(re.split(r"(?<=[.!?])\s+", hope.get("text") or "")[:3]).strip()
    return {"hopeful": f"Something hopeful. {hope.get('title', '').rstrip('.!?')}. {told}".strip() if hope else "",
            "open": f"Good morning. It's {facts['date']}{', the ' + facts['hebrew_date'] if facts.get('hebrew_date') else ''}.{weather_} First, {first}.",
            "before": {k: f"Next, {parts[k]['what']}." for k in keys[1:]},
            "paper": ("From the paper: " + ". ".join(heads) + ".") if heads else "",
            "close": "That's the ride.", "how": "facts"}


# ---- songs ----------------------------------------------------------------------------------------

def choose_songs(n, want, day, played=None):
    """n tracks from the music catalogue: the energies asked for, the right length, none played on a ride in the last week,
    no two from one album. [{id, path, title, by}]"""
    from . import music
    if not n or not music.ROOT:
        return []
    played = played if played is not None else _played()
    recent = {i for d, ids in played.items() if (day - datetime.date.fromisoformat(d)).days < SONG_REST for i in ids}
    lo, hi = want["seconds"]
    pool = [dict(t, id=i) for i, t in music.load()["tracks"].items()
            if t.get("moods") and not t.get("off") and not t.get("gone") and t.get("energy") in want["energy"]
            and lo <= (t.get("secs") or 0) <= hi and i not in recent]
    random.Random(day.isoformat()).shuffle(pool)
    out, albums = [], set()
    for t in pool:
        alb = (t.get("by"), t.get("album"))
        if alb in albums or not (Path(music.ROOT) / t["path"]).exists():
            continue
        albums.add(alb)
        out.append({"id": t["id"], "path": str(Path(music.ROOT) / t["path"]), "title": t.get("title") or "", "by": t.get("by") or ""})
        if len(out) == n:
            break
    return out


def _played():
    try:
        return json.loads(SONGS_PLAYED.read_text())
    except (OSError, ValueError):
        return {}


def _remember_songs(day, ids):
    p = _played()
    p[day.isoformat()] = ids
    p = {d: v for d, v in p.items() if (day - datetime.date.fromisoformat(d)).days < 30}
    SONGS_PLAYED.parent.mkdir(parents=True, exist_ok=True)
    SONGS_PLAYED.write_text(json.dumps(p))


# ---- sound ----------------------------------------------------------------------------------------

def _ff(args, data=None):
    r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y"] + args, input=data, capture_output=True, timeout=1800)
    if r.returncode:
        raise RuntimeError((r.stderr or b"").decode("utf-8", "replace")[-400:] or "ffmpeg failed")
    return r.stdout


def _duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def level(path, start=None, end=None, lufs=-16, fade_in=0.0, fade_out=0.0):
    """Stereo 44.1 kHz s16 PCM of a file or a stretch of it, at a loudness, with fades."""
    a = (["-ss", f"{start:.2f}"] if start is not None else []) + (["-to", f"{end:.2f}"] if end is not None else []) + ["-i", str(path)]
    dur = (end - (start or 0)) if end is not None else _duration(path) - (start or 0)
    f = [f"loudnorm=I={lufs}:TP=-1.5:LRA=11"] + ([f"afade=t=in:d={fade_in}"] if fade_in else []) \
        + ([f"afade=t=out:st={max(0.0, dur - fade_out):.2f}:d={fade_out}"] if fade_out and dur else [])
    return _ff(a + ["-af", ",".join(f), "-ar", str(SR), "-ac", "2", "-f", "s16le", "-"])


def spoken(text, host):
    """The host's line in Kokoro (edition_audio.speak: kept, and waits out Kokoro's restarts), at the mix's level."""
    from . import edition_audio
    gap = b"\x00\x00" * int(edition_audio.RATE * 0.35)
    mono = gap.join(edition_audio.speak(p.strip(), host["voice"], host["speed"]) for p in re.split(r"\n\s*\n", text) if p.strip())
    return _ff(["-f", "s16le", "-ar", str(edition_audio.RATE), "-ch_layout", "mono", "-i", "pipe:0",
                "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", str(SR), "-ac", "2", "-f", "s16le", "-"], data=mono)


def assemble(plan, host):
    """[(kind, payload, chapter title or None)] -> (PCM, chapters). kind: song (path), host (text), audio ({path, start?, end?})."""
    out, chapters = bytearray(), []
    for kind, what, title in plan:
        if out:
            out += b"\x00" * 4 * int(SR * GAP[kind])
        start = len(out) / 4 / SR
        if kind == "song":
            out += level(what["path"], lufs=-18, fade_in=1.5, fade_out=4)
        elif kind == "host":
            out += spoken(what, host)
        else:
            out += level(what["path"], start=what.get("start"), end=what.get("end"), fade_in=0.4 if what.get("start") else 0,
                         fade_out=1.2 if what.get("end") else 0)
        end = round(len(out) / 4 / SR, 2)
        if title:
            chapters.append({"start": round(start, 2), "end": end, "title": title} | ({"episode": what["episode"]} if isinstance(what, dict) and what.get("episode") else {}))
        elif chapters:
            chapters[-1]["end"] = end         # a hand-over line belongs to what came before it
    return bytes(out), chapters


def encode(pcm, out, title, chapters):
    """MP3 (128k stereo: there's music in it) with ID3 chapters, written beside and then moved into place."""
    from . import edition_audio
    meta = [";FFMETADATA1", f"title={edition_audio._ff(title)}", "artist=Daf Edition"]
    for c in chapters:
        meta += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(c['start'] * 1000)}", f"END={int(c['end'] * 1000)}", f"title={edition_audio._ff(c['title'])}"]
    tmp, mf = out.with_suffix(".tmp.mp3"), out.with_suffix(".ffmeta")
    mf.write_text("\n".join(meta) + "\n")
    try:
        _ff(["-f", "s16le", "-ar", str(SR), "-ac", "2", "-i", "pipe:0", "-i", str(mf), "-map_metadata", "1", "-map_chapters", "1",
             "-c:a", "libmp3lame", "-b:a", "128k", "-id3v2_version", "3", str(tmp)], data=pcm)
        tmp.replace(out)
    finally:
        mf.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)


def bulletin_title(label, title):
    """A bulletin's chapter: the episode's own title without a feed's " | tagline", with the label only when it doesn't say it."""
    t = re.split(r"\s+\|\s+", title or "")[0].strip()
    return t if t and label.lower() in t.lower() else f"{label} · {t}".strip(" ·")


def plan_of(order, got, lines, songs):
    """The mix in order: the songs, the host's lines and the sources that came through, each with its chapter title."""
    plan, songs, first = [], list(songs), True
    for step in order:
        if step == "song":
            if songs:
                s = songs.pop(0)
                plan.append(("song", s, f"{s['title']} · {s['by']}".strip(" ·")))
        elif step == "open":
            plan.append(("host", lines["open"], "Good morning"))
        elif step == "paper":
            if lines.get("paper"):
                plan.append(("host", lines["paper"], "From the paper"))
        elif step == "hopeful":
            if lines.get("hopeful"):
                plan.append(("host", lines["hopeful"], "Something hopeful"))
        elif step == "close":
            plan.append(("host", lines["close"], None))
        elif step in got:
            g = got[step]
            if not first and lines["before"].get(step):
                plan.append(("host", lines["before"][step], None))
            title = bulletin_title(g["label"], g["title"]) if g["kind"] == "bulletin" else f"{g.get('clip_title') or g['title']} · {g['show']}"
            plan.append(("audio", g, title))
            first = False
    return plan


# ---- making it ------------------------------------------------------------------------------------

def made(day):
    """The day's ride, if there is one: its facts."""
    from . import edition_audio
    for p in sorted(edition_audio.DIR.glob(f"{day.isoformat()}-*.json"), reverse=True) if edition_audio.DIR.exists() else []:
        try:
            m = json.loads(p.read_text())
        except ValueError:
            continue
        if m.get("kind") == "ride" and (edition_audio.DIR / f"{m['key']}.mp3").exists():
            return m
    return None


def make(day=None, use_ai=True):
    """Gather, cut, link and join the day's ride, and put it in the feed. Returns its facts."""
    from . import edition_audio, hopeful, torah
    s = config.load_settings()
    r = settings(s)
    if not r["program"]:
        raise ValueError("No ride program in the settings")
    day = day or T.today(s)
    now = time.time()
    folder = WORK / day.isoformat()
    with db.session() as conn:
        paper_day, items = paper(conn, day, set(r["quiet"]))
        hope = next(({"title": it.get("title") or "", "why": it.get("why") or "", "text": hopeful.text_of(conn, it)}
                     for it in items if it.get("section") == hopeful.SECTION), None)
        try:
            h = torah.hebrew_date(conn, day) or {}
            parasha = ((torah.calendar(conn, day) or {}).get("Parashat Hashavua") or {}).get("name")
        except Exception:  # noqa: BLE001
            h, parasha = {}, None
    t0 = time.time()
    got = {}
    used = used_episodes(but_day=day)
    for key in [k for k in r["program"] if k in r["sources"]]:
        g = gather(key, r["sources"][key], items, folder, now, use_ai, used)
        if g:
            got[key] = g
    if not got:
        raise RuntimeError("Nothing came through: no source gave anything today")
    order = [k for k in r["program"] if k in STEPS or k in got]
    facts = facts_for(day, paper_day, items, [got[k] for k in order if k in got], weather(r["weather"]), h.get("text"), parasha, hope)
    lines = host_lines(facts, order, use_ai=use_ai)
    songs = choose_songs(order.count("song"), r["songs"], day)
    pcm, chapters = assemble(plan_of(order, got, lines, songs), r["host"])
    key = f"{day.isoformat()}-{int(time.time())}"
    title = f"Morning ride, {day.strftime('%A')} {day.day} {day.strftime('%B')}"
    edition_audio.DIR.mkdir(parents=True, exist_ok=True)
    encode(pcm, edition_audio.DIR / f"{key}.mp3", title, chapters)
    meta = {"key": key, "kind": "ride", "day": day.isoformat(), "made": 0, "title": title, "how": lines.get("how", "facts"),
            "hosts": [r["host"]], "seconds": round(len(pcm) / 4 / SR, 1), "bytes": (edition_audio.DIR / f"{key}.mp3").stat().st_size,
            "spoken": int(time.time()), "took": int(time.time() - t0), "chapters": chapters, "lines": [], "parts": [],
            "host_lines": lines, "songs": [x["id"] for x in songs]}
    tmp = edition_audio.DIR / f"{key}.json.tmp"
    tmp.write_text(json.dumps(meta, ensure_ascii=False))
    tmp.replace(edition_audio.DIR / f"{key}.json")
    _remember_songs(day, meta["songs"])
    for old in edition_audio.DIR.glob(f"{day.isoformat()}-*.json"):      # a ride made again replaces that day's ride
        try:
            m = json.loads(old.read_text())
        except ValueError:
            continue
        if m.get("kind") == "ride" and m["key"] != key:
            for f in edition_audio.DIR.glob(f"{m['key']}.*"):
                f.unlink(missing_ok=True)
    shutil.rmtree(folder, ignore_errors=True)
    for p in (WORK / "tx").glob("*.json") if (WORK / "tx").exists() else []:
        if now - p.stat().st_mtime > 3 * 86400:
            p.unlink(missing_ok=True)
    edition_audio.prune()
    log.info("ride %s: %d min, %d of %d sources, lines by %s, in %d s", key, round(meta["seconds"] / 60), len(got),
             len([k for k in r["program"] if k in r["sources"]]), meta["how"], meta["took"])
    return meta


def maybe_make():
    """From the sync loop: today's ride once today's Edition is there (and not before `after`), three tries a day."""
    s = config.load_settings()
    r = settings(s)
    if not r["on"]:
        return
    from . import edition
    now = datetime.datetime.now(T.tz_of(s))
    day = now.date()
    if r["after"] and now.strftime("%H:%M") < r["after"]:
        return
    with db.session() as conn:
        ed = edition.get(conn, day)
        if not ed or not ed["items"] or edition.is_building() or made(day):
            return
        row = conn.execute("SELECT v FROM kv WHERE k = 'ride_tries'").fetchone()
        t = json.loads(row[0]) if row else {}
        if t.get("day") == day.isoformat() and t.get("n", 0) >= 3:
            return
    if not _making.acquire(blocking=False):
        return
    try:
        with db.session() as conn:
            conn.execute("INSERT OR REPLACE INTO kv (k, v) VALUES ('ride_tries', ?)",
                         (json.dumps({"day": day.isoformat(), "n": (t.get("n", 0) + 1) if t.get("day") == day.isoformat() else 1}),))
        make(day)
    finally:
        _making.release()


def is_making():
    return _making.locked()
