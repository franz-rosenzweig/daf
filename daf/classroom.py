"""A course as a classroom (web/classroom.js: a course's Syllabus, Notes, Readings, Homework and Ask).

What Daf makes from a course's lectures and keeps beside it, one `course_work` row a thing:
- `L<n>:notes`: study notes for lecture n, the key ideas in order and the terms worth knowing, each
  with where in the lecture it's said, made by the model from the lecture's transcript.
- `L<n>:homework`: three questions to answer in writing and a six-question quiz, from the transcript.
  An answer is checked by the model against what the lecture said; a quiz is scored here.
- `paper:1`, `paper:2`: a paper to write after the middle lecture and after the last one, its prompt
  made from the lectures up to there; checked like an answer, at more length.
- `final`: a quiz over every lecture.
- `listen:<n>`: a spoken recap of lectures 1 to n, written by the model and read by Kokoro in Listen's
  voice (edition_audio.voice), kept as an MP3 with a chapter a lecture and each paragraph's time.
- `timeline`: the people, works and events the course discusses, placed in history, each with its lecture.
- `compare:<a>-<b>`: two lectures side by side: who or what each is about, their answers to the same
  questions with where each is said, and where they agree and part.
Flashcards come from a lecture's terms, each tied to the moment it's said (a highlight on the lecture),
so they join the daily review. The reading list's free books come from Standard Ebooks or Gutenberg
(freebooks.py). Making and checking run in the background; the page asks again while one is going.
"""
import json
import math
import re
import threading
import time

from . import ai, areas, config, db

WORDS = 14000           # a lecture's transcript, at most, in what the model reads
NEAR = 240              # seconds either side of a question's moment, for checking an answer
_busy = set()           # (area, key) being made or checked right now


def _now():
    return int(time.time())


def _json(text):
    from .areaagent import _json as j
    return j(text)


def _clip(v, n):
    return " ".join(str(v or "").split())[:n]


def _t(v, top):
    try:
        t = int(float(v))
    except (TypeError, ValueError):
        return None
    return t if 0 <= t <= max(top, 0) + 5 else None


# ---- the course and its lectures ---------------------------------------------------------------

def course(c, aid):
    """(area row, course view) for a course's area; KeyError when it isn't one."""
    from . import courses
    a = c.execute("SELECT * FROM areas WHERE id = ?", (aid,)).fetchone()
    if not a or not a["course"]:
        raise KeyError(aid)
    return a, courses.view(c, a, areas._items(c, aid))


def lecture(k, n):
    for x in k["lectures"]:
        if x["n"] == n:
            return x
    raise KeyError(f"lecture {n}")


def transcript(c, did, words=WORDS, around=None):
    """The lecture's transcript as `(t:SECONDS) text` lines; `around` = (t0, t1) for only that stretch."""
    row = c.execute("SELECT blocks FROM doc_content WHERE id = ?", (did,)).fetchone()
    try:
        blocks = json.loads(row["blocks"]) if row else []
    except ValueError:
        blocks = []
    out, used = [], 0
    for b in blocks if isinstance(blocks, list) else []:
        if not isinstance(b, dict) or b.get("t") != "cue" or b.get("ts") is None:
            continue
        if around and not (around[0] <= b["ts"] <= around[1]):
            continue
        text = " ".join(str(b.get("x") or "").split())
        out.append(f"(t:{int(b['ts'])}) {text}")
        used += len(text.split())
        if used >= words:
            out.append("[…]")
            break
    return "\n".join(out)


def _duration(c, did):
    r = c.execute("SELECT duration FROM docs WHERE id = ?", (did,)).fetchone()
    return int(r["duration"] or 0) if r else 0


# ---- what's kept ---------------------------------------------------------------------------------

def get(c, aid, key):
    r = c.execute("SELECT * FROM course_work WHERE area_id = ? AND key = ?", (aid, key)).fetchone()
    if not r:
        return None
    out = dict(r)
    for f in ("data", "answers"):
        try:
            out[f] = json.loads(r[f]) if r[f] else ({} if f == "answers" else None)
        except ValueError:
            out[f] = {} if f == "answers" else None
    out["busy"] = (aid, key) in _busy
    return out


def _put(c, aid, key, **f):
    have = c.execute("SELECT 1 FROM course_work WHERE area_id = ? AND key = ?", (aid, key)).fetchone()
    for k in ("data", "answers"):
        if k in f and not isinstance(f[k], (str, type(None))):
            f[k] = json.dumps(f[k], ensure_ascii=False)
    f["updated"] = _now()
    if have:
        c.execute("UPDATE course_work SET " + ", ".join(k + " = ?" for k in f) + " WHERE area_id = ? AND key = ?", (*f.values(), aid, key))
    else:
        f.setdefault("made", _now())
        c.execute("INSERT INTO course_work (area_id, key, " + ", ".join(f) + ") VALUES (?, ?, " + ", ".join("?" * len(f)) + ")", (aid, key, *f.values()))
    c.commit()


def _background(aid, key, fn):
    if (aid, key) in _busy:
        return False
    _busy.add((aid, key))

    def go():
        c2 = db.connect()
        try:
            fn(c2)
        except Exception as e:  # noqa: BLE001 - kept with the row, shown on the page
            try:
                _put(c2, aid, key, state="error", error=str(e)[:300] or "Nothing came back")
            except Exception:  # noqa: BLE001
                pass
        finally:
            _busy.discard((aid, key))
            c2.close()
    threading.Thread(target=go, daemon=True).start()
    return True


KEY = re.compile(r"^(L(\d{1,3}):(notes|homework)|paper:[12]|final|listen:(\d{1,3})|timeline|compare:(\d{1,3})-(\d{1,3}))$")


def check_key(key):
    m = KEY.match(key or "")
    if not m or (m.group(5) and int(m.group(5)) >= int(m.group(6))):
        raise KeyError(key)
    return key


def audio_dir():
    return config.STATE / "class-audio"


# ---- making ------------------------------------------------------------------------------------

HEAD = ("Course: {course}{code}, given by {lecturer}.\nLecture {n}: {title}.\nWhat it covers: {about}\n\n"
        "The lecture's transcript follows, each paragraph with where it starts in seconds as (t:SECONDS).\n\n{text}\n\n")

NOTES = HEAD + (
    "Make study notes for someone who has just watched this lecture. Return JSON only:\n"
    '{{"ideas": [{{"text": "...", "t": SECONDS}}], "terms": [{{"term": "...", "def": "...", "t": SECONDS}}]}}\n'
    "- ideas: the 4 to 6 key ideas, in the order the lecture makes them, each in one or two plain sentences; t is where it's said.\n"
    "- terms: 4 to 8 terms, names or works worth knowing, each with a definition under 15 words; t is where it's explained.\n"
    "Plain words, no markdown. Only what this lecture says.")

HOMEWORK = HEAD + (
    "Make homework for after this lecture. Return JSON only:\n"
    '{{"questions": [{{"q": "...", "t": SECONDS}}], "quiz": [{{"q": "...", "options": ["...", "...", "...", "..."], "answer": 0, "why": "...", "t": SECONDS}}]}}\n'
    "- questions: exactly 3 questions to answer in a few sentences of one's own: the first checks the lecture's central idea, "
    "the second asks to explain or compare, the third applies it to a new case or to the student's own life. t is where the lecture answers it.\n"
    "- quiz: exactly 6 multiple-choice questions, 4 options each, one right (answer = its index from 0), wrong options that are "
    "plausible; why = one sentence on the right answer; t = where it's said.\n"
    "Plain words, no markdown. Only what this lecture teaches.{avoid}")

QUIZ_ONLY = HEAD + (
    "Make a new six-question quiz for after this lecture. Return JSON only:\n"
    '{{"quiz": [{{"q": "...", "options": ["...", "...", "...", "..."], "answer": 0, "why": "...", "t": SECONDS}}]}}\n'
    "Exactly 6 questions, 4 options each, one right (answer = its index from 0), plausible wrong options; why = one sentence; "
    "t = where it's said. Don't repeat these earlier questions:\n{avoid}")

PAPER = ("Course: {course}{code}, given by {lecturer}.\nThe lectures so far:\n{lectures}\n\n"
         "Write one paper prompt for a student who has watched these lectures: a question that asks them to take a position and "
         "argue it, using at least two of the lectures. Return JSON only: "
         '{{"prompt": "...", "words": {words}, "uses": [LECTURE NUMBERS]}}. Plain words, one or two sentences.')

FINAL = ("Course: {course}{code}, given by {lecturer}.\nEvery lecture, with what it covers and its key ideas:\n{lectures}\n\n"
         "Make a final exam: exactly {n} multiple-choice questions spread across the lectures, 4 options each, one right. Return JSON only: "
         '{{"quiz": [{{"q": "...", "options": ["...", "...", "...", "..."], "answer": 0, "why": "...", "lecture": N, "t": SECONDS or null}}]}}. '
         "Plain words, plausible wrong options, nothing the lectures don't teach.")

CHECK = ("Course: {course}. Lecture {n}: {title}.\nWhat the lecture says around the question:\n{text}\n\n"
         "The question: {q}\nThe student's answer: {a}\n\n"
         "Check the answer against what the lecture says. Return JSON only: "
         '{{"verdict": "good" | "almost" | "not yet", "feedback": "...", "t": SECONDS}}. '
         "feedback: one or two plain sentences to the student (\"you\"): what's right, and the one thing missing or wrong. "
         "t: where in the lecture to look again. Be fair and brief; a short answer that has the idea is good.")

CHECK_PAPER = ("Course: {course}. The paper's prompt: {q}\nWhat the lectures it draws on say:\n{text}\n\n"
               "The student's paper:\n{a}\n\nRead it as a teacher would. Return JSON only: "
               '{{"verdict": "good" | "almost" | "not yet", "feedback": "..."}}. feedback: three or four plain sentences to the '
               "student (\"you\"): what works, what the argument needs, and one thing from the lectures it could use.")


def _head(a, k, lec, text):
    return dict(course=a["name"], code=f" ({k['code']})" if k.get("code") else "", lecturer=k.get("lecturer") or "the lecturer",
                n=lec["n"], title=re.sub(r"^\d+\.\s*", "", lec["title"]), about=_clip(lec.get("about"), 900) or "(not given)", text=text)


def _bare(title):
    return re.sub(r"^\d+\.\s*", "", title or "")


def _ideas(c, aid, n):
    d = (get(c, aid, f"L{n}:notes") or {}).get("data") or {}
    return "; ".join(i["text"] for i in d.get("ideas") or [])


def _overview(c, aid, lecs, about=600, head=700):
    """Each lecture as a line: its title, what it covers and its key ideas (or, with no notes, the transcript's opening)."""
    out = []
    for x in lecs:
        ideas = _ideas(c, aid, x["n"])[:900]
        start = transcript(c, x["id"], words=head) if not ideas and head else ""
        out.append(f"Lecture {x['n']}. {_bare(x['title'])}: {_clip(x.get('about'), about)} {ideas} {start}".strip())
    return out


def _known(c, aid, lec):
    """Whether there's anything to go on for a lecture beyond its title."""
    return bool(_clip(lec.get("about"), 10) or _ideas(c, aid, lec["n"]) or transcript(c, lec["id"], words=20))


def _quiz(items, top, n):
    out = []
    for x in items if isinstance(items, list) else []:
        if not isinstance(x, dict):
            continue
        opts = [_clip(o, 220) for o in x.get("options") or [] if _clip(o, 220)]
        try:
            ans = int(x.get("answer"))
        except (TypeError, ValueError):
            continue
        q = _clip(x.get("q"), 400)
        if q and len(opts) == 4 and 0 <= ans < 4:
            item = {"q": q, "options": opts, "answer": ans, "why": _clip(x.get("why"), 300), "t": _t(x.get("t"), top)}
            if x.get("lecture") is not None:
                try:
                    item["lecture"] = int(x["lecture"])
                except (TypeError, ValueError):
                    pass
            out.append(item)
    return out[:n]


def make_now(c, aid, key, run=None):
    """Makes `key` (see the top) and keeps it; raises on a lecture with no transcript yet."""
    run = run or ai.run
    a, k = course(c, aid)
    m = KEY.match(key)
    if m and m.group(2):
        lec = lecture(k, int(m.group(2)))
        text = transcript(c, lec["id"])
        if not text:
            raise ValueError("No transcript yet")
        top = _duration(c, lec["id"])
        if m.group(3) == "notes":
            got = _json(run(NOTES.format(**_head(a, k, lec, text)), timeout=300)) or {}
            ideas = [{"text": _clip(x.get("text"), 500), "t": _t(x.get("t"), top)} for x in got.get("ideas") or [] if isinstance(x, dict) and _clip(x.get("text"), 500)][:8]
            terms = [{"term": _clip(x.get("term"), 80), "def": _clip(x.get("def"), 200), "t": _t(x.get("t"), top)}
                     for x in got.get("terms") or [] if isinstance(x, dict) and _clip(x.get("term"), 80) and _clip(x.get("def"), 200)][:10]
            if not ideas:
                raise RuntimeError("The notes came back empty")
            _put(c, aid, key, data={"ideas": ideas, "terms": terms}, state="done", error=None)
        else:
            got = _json(run(HOMEWORK.format(avoid="", **_head(a, k, lec, text)), timeout=300)) or {}
            qs = [{"q": _clip(x.get("q"), 400), "t": _t(x.get("t"), top)} for x in got.get("questions") or [] if isinstance(x, dict) and _clip(x.get("q"), 400)][:3]
            quiz = _quiz(got.get("quiz"), top, 6)
            if not qs or not quiz:
                raise RuntimeError("The homework came back empty")
            _put(c, aid, key, data={"questions": qs, "quiz": quiz}, answers={}, state="done", error=None)     # (made again: answered afresh)
        return get(c, aid, key)
    lecs = k["lectures"]
    if not lecs:
        raise ValueError("No lectures")
    if key.startswith("paper:"):
        upto = math.ceil(len(lecs) / 2) if key == "paper:1" else len(lecs)
        lines = []
        for x in lecs[:upto]:
            n = get(c, aid, f"L{x['n']}:notes")
            ideas = "; ".join(i["text"] for i in ((n or {}).get("data") or {}).get("ideas") or [])[:900]
            lines.append(f"{x['n']}. {re.sub(r'^\d+\.\s*', '', x['title'])}: {_clip(x.get('about'), 500)} {ideas}")
        got = _json(run(PAPER.format(course=a["name"], code=f" ({k['code']})" if k.get("code") else "", lecturer=k.get("lecturer") or "the lecturer",
                                     lectures="\n".join(lines), words=800 if key == "paper:1" else 1200), timeout=240)) or {}
        prompt = _clip(got.get("prompt"), 600)
        if not prompt:
            raise RuntimeError("No prompt came back")
        uses = [int(u) for u in got.get("uses") or [] if str(u).isdigit() and 1 <= int(u) <= upto]
        _put(c, aid, key, data={"prompt": prompt, "words": 800 if key == "paper:1" else 1200, "after": upto, "uses": uses or list(range(1, upto + 1))},
             state="done", error=None)
        return get(c, aid, key)
    if m.group(4):
        return _listen(c, aid, key, a, k, int(m.group(4)), run)
    if key == "timeline":
        return _timeline(c, aid, a, k, run)
    if m.group(5):
        return _compare(c, aid, key, a, k, int(m.group(5)), int(m.group(6)), run)
    # the final
    lines = _overview(c, aid, lecs)
    want = min(40, max(12, (k.get("exam") or {}).get("questions") or 20))
    want = min(want, 3 * len(lecs) + 6)
    got = _json(run(FINAL.format(course=a["name"], code=f" ({k['code']})" if k.get("code") else "", lecturer=k.get("lecturer") or "the lecturer",
                                 lectures="\n".join(lines), n=want), timeout=420)) or {}
    quiz = _quiz(got.get("quiz"), 10 ** 6, want)
    if not quiz:
        raise RuntimeError("The final came back empty")
    _put(c, aid, key, data={"quiz": quiz}, answers={}, state="done", error=None)
    return get(c, aid, key)


def make_start(c, aid, key):
    """Makes `key` in the background (again, if it's there): the row says making until it's done."""
    check_key(key)
    a, k = course(c, aid)
    m = KEY.match(key)
    if m.group(2):
        lec = lecture(k, int(m.group(2)))
        if not transcript(c, lec["id"], words=50):
            raise ValueError("No transcript yet")
    elif m.group(4):
        n = int(m.group(4))
        lecture(k, n)
        if not any(transcript(c, x["id"], words=50) for x in k["lectures"] if x["n"] <= n):
            raise ValueError("No transcript yet")
    elif m.group(5):
        for n in (int(m.group(5)), int(m.group(6))):
            if not _known(c, aid, lecture(k, n)):
                raise ValueError("No transcript yet")
    elif key == "timeline" and not any(_known(c, aid, x) for x in k["lectures"]):
        raise ValueError("No transcript yet")
    old = get(c, aid, key)
    _put(c, aid, key, state="making", error=None, **({} if old else {"data": None, "answers": {}}))
    _background(aid, key, lambda c2: make_now(c2, aid, key))
    return get(c, aid, key)


def new_quiz(c, aid, key, run=None):
    """A lecture's quiz, made again (its questions and their answers stay)."""
    run = run or ai.run
    a, k = course(c, aid)
    m = KEY.match(key)
    if not (m and m.group(3) == "homework"):
        raise KeyError(key)
    w = get(c, aid, key)
    if not w or not w.get("data"):
        raise KeyError(key)
    lec = lecture(k, int(m.group(2)))
    top = _duration(c, lec["id"])
    avoid = "\n".join("- " + x["q"] for x in w["data"]["quiz"])
    got = _json(run(QUIZ_ONLY.format(avoid=avoid, **_head(a, k, lec, transcript(c, lec["id"]))), timeout=240)) or {}
    quiz = _quiz(got.get("quiz"), top, 6)
    if not quiz:
        raise RuntimeError("No quiz came back")
    data, ans = w["data"], w["answers"] or {}
    data["quiz"] = quiz
    ans.pop("quiz", None)
    _put(c, aid, key, data=data, answers=ans, state="done", error=None)
    return get(c, aid, key)


# ---- Listen: a spoken recap ------------------------------------------------------------------------

LISTEN = ("Course: {course}{code}, given by {lecturer}.\nThe lectures so far, each with what it covers and its key ideas:\n{lectures}\n\n"
          "Lecture {m}, the latest one with a transcript, in full (each paragraph with where it starts as (t:SECONDS)):\n{text}\n\n"
          "Write a spoken recap of lectures 1 to {n}, for the student to listen to before going on: about {words} words for one voice. "
          "Open with where the course has got to; go through the lectures in order, a few sentences each and the most for the latest; "
          "end with the question the course carries forward. Talk to the student plainly and warmly, as a good teacher would. "
          "No headings, lists, markdown, times or stage directions; dates and numbers written as they're said. Return JSON only: "
          '{{"parts": [{{"lecture": N, "text": "..."}}]}}: a part for each lecture in order, its paragraphs separated by a blank line, '
          "the opening in the first part and the ending in the last.")


def _listen(c, aid, key, a, k, n, run):
    from . import edition_audio as EA
    lecs = [x for x in k["lectures"] if x["n"] <= n]
    with_text = [x for x in lecs if transcript(c, x["id"], words=20)]
    if not with_text:
        raise ValueError("No transcript yet")
    last = with_text[-1]
    got = _json(run(LISTEN.format(course=a["name"], code=f" ({k['code']})" if k.get("code") else "", lecturer=k.get("lecturer") or "the lecturer",
                                  lectures="\n".join(_overview(c, aid, lecs, head=0)), m=last["n"], n=n,
                                  text=transcript(c, last["id"], words=9000), words=min(900, 300 + 60 * n)), timeout=420)) or {}
    titles = {x["n"]: _bare(x["title"]) for x in lecs}
    parts = []
    for p in got.get("parts") or []:
        if not isinstance(p, dict):
            continue
        text = EA.speakable(re.sub(r"\s*\(t:\s*\d+\)", "", str(p.get("text") or "")))
        try:
            ln = int(p.get("lecture"))
        except (TypeError, ValueError):
            ln = None
        ln = ln if ln in titles else None
        if text and parts and ln in (None, parts[-1]["lecture"]):        # (the ending, or a lecture in two parts: one chapter)
            parts[-1]["text"] += "\n\n" + text
        elif text:
            parts.append({"lecture": ln, "text": text})
    if not parts:
        raise RuntimeError("The recap came back empty")
    s = config.load_settings()
    host = {"name": "", "voice": s.get("tts_voice") or "af_heart", "speed": float(s.get("tts_speed") or 1.0)}
    pcm, times, lines = EA.voice(parts, [host])
    out = []
    for p, (t0, t1) in zip(parts, times):
        out.append({"lecture": p["lecture"], "title": f"{p['lecture']}. {titles[p['lecture']]}" if p["lecture"] else a["name"],
                    "start": t0, "end": t1, "lines": [[l[0], l[1], l[2]] for l in lines if t0 <= l[0] <= t1]})
    d = audio_dir()
    d.mkdir(parents=True, exist_ok=True)
    name = f"{re.sub(r'[^A-Za-z0-9_-]', '', aid)[:40]}-{n}-{_now()}.mp3"
    EA.encode(pcm, d / name, f"{a['name']}: lectures 1 to {n}", [{"start": p["start"], "end": p["end"], "title": p["title"]} for p in out], artist="Daf")
    old = ((get(c, aid, key) or {}).get("data") or {}).get("file")
    _put(c, aid, key, data={"file": name, "upto": n, "seconds": round(len(pcm) / 2 / EA.RATE, 1), "parts": out}, state="done", error=None)
    if old and old != name:
        (d / old).unlink(missing_ok=True)
    return get(c, aid, key)


def audio_of(c, aid, key):
    """The recap's MP3 (a `listen:<n>` that's made), or KeyError."""
    m = KEY.match(key or "")
    if not m or not m.group(4):
        raise KeyError(key)
    name = (((get(c, aid, key) or {}).get("data")) or {}).get("file") or ""
    p = audio_dir() / name
    if not re.fullmatch(r"[A-Za-z0-9_-]+\.mp3", name) or not p.is_file():
        raise KeyError(key)
    return p


# ---- Timeline and Compare ----------------------------------------------------------------------------

TIMELINE = ("Course: {course}{code}, given by {lecturer}.\nEvery lecture, with what it covers and its key ideas:\n{lectures}\n\n"
            "Make a timeline of the course: the people, works and events its lectures discuss, placed in history. Return JSON only: "
            '{{"events": [{{"year": YEAR, "when": "...", "who": "...", "what": "...", "lecture": N}}]}}. '
            "year: a whole number to sort by (negative for BC); when: the date as it's usually written (1785, c. 350 BC, the 1840s); "
            "who: the person, work or event in a few words; what: one plain sentence on it and why it matters to the course; "
            "lecture: the lecture that discusses it. 8 to 24 events, only what the lectures discuss.")

COMPARE = ("Course: {course}{code}, given by {lecturer}.\n\nA. {one}\n\nB. {two}\n\n"
           "Compare these two lectures for a student: what each argues, where they agree and where they part. Return JSON only: "
           '{{"a": {{"name": "...", "line": "..."}}, "b": {{"name": "...", "line": "..."}}, '
           '"rows": [{{"point": "...", "a": "...", "b": "...", "ta": SECONDS or null, "tb": SECONDS or null}}], "agree": "...", "differ": "..."}}. '
           "name: the thinker or view each lecture is about, in a few words; line: its position in one sentence; rows: 4 to 7 questions "
           "both lectures answer (What makes an act right? Where does knowledge come from?), each lecture's answer in one or two plain "
           "sentences, ta and tb where in lecture A and in lecture B it's said; agree and differ: one or two sentences each. "
           "Plain words, no markdown, only what the lectures say.")


def _timeline(c, aid, a, k, run):
    got = _json(run(TIMELINE.format(course=a["name"], code=f" ({k['code']})" if k.get("code") else "", lecturer=k.get("lecturer") or "the lecturer",
                                    lectures="\n".join(_overview(c, aid, k["lectures"]))), timeout=300)) or {}
    have = {x["n"] for x in k["lectures"]}
    events = []
    for e in got.get("events") or []:
        if not isinstance(e, dict):
            continue
        try:
            year = int(float(e.get("year")))
        except (TypeError, ValueError):
            continue
        who, what = _clip(e.get("who"), 120), _clip(e.get("what"), 400)
        try:
            ln = int(e.get("lecture"))
        except (TypeError, ValueError):
            ln = None
        if who and what and -10000 < year < 3000:
            events.append({"year": year, "when": _clip(e.get("when"), 40) or (f"{-year} BC" if year < 0 else str(year)), "who": who, "what": what,
                           "lecture": ln if ln in have else None})
    if not events:
        raise RuntimeError("The timeline came back empty")
    events.sort(key=lambda e: (e["year"], e["lecture"] or 0))
    _put(c, aid, "timeline", data={"events": events[:30]}, state="done", error=None)
    return get(c, aid, "timeline")


def _side(c, aid, lec, words=7000):
    text = transcript(c, lec["id"], words=words)
    ideas = _ideas(c, aid, lec["n"])
    return (f"Lecture {lec['n']}: {_bare(lec['title'])}\nWhat it covers: {_clip(lec.get('about'), 900) or '(not given)'}\n"
            + (f"Key ideas: {ideas}\n" if ideas else "")
            + (f"Its transcript, each paragraph with where it starts as (t:SECONDS):\n{text}" if text else "No transcript yet."))


def _compare(c, aid, key, a, k, na, nb, run):
    la, lb = lecture(k, na), lecture(k, nb)
    got = _json(run(COMPARE.format(course=a["name"], code=f" ({k['code']})" if k.get("code") else "", lecturer=k.get("lecturer") or "the lecturer",
                                   one=_side(c, aid, la), two=_side(c, aid, lb)), timeout=360)) or {}
    top_a, top_b = _duration(c, la["id"]), _duration(c, lb["id"])
    rows = [{"point": _clip(r.get("point"), 200), "a": _clip(r.get("a"), 500), "b": _clip(r.get("b"), 500),
             "ta": _t(r.get("ta"), top_a) if top_a else None, "tb": _t(r.get("tb"), top_b) if top_b else None}
            for r in got.get("rows") or [] if isinstance(r, dict) and _clip(r.get("point"), 200) and _clip(r.get("a"), 500) and _clip(r.get("b"), 500)][:8]
    side = lambda x, lec: {"n": lec["n"], "name": _clip((x or {}).get("name"), 80) or _bare(lec["title"]), "line": _clip((x or {}).get("line"), 400)}  # noqa: E731
    if len(rows) < 2:
        raise RuntimeError("The comparison came back empty")
    _put(c, aid, key, data={"a": side(got.get("a") if isinstance(got.get("a"), dict) else None, la),
                            "b": side(got.get("b") if isinstance(got.get("b"), dict) else None, lb),
                            "rows": rows, "agree": _clip(got.get("agree"), 500), "differ": _clip(got.get("differ"), 500)}, state="done", error=None)
    return get(c, aid, key)


# ---- answering ------------------------------------------------------------------------------------

def choose(c, aid, key, i, choice):
    """A quiz answer: kept (the first one counts), and the right one back with why and where."""
    check_key(key)
    w = get(c, aid, key)
    quiz = ((w or {}).get("data") or {}).get("quiz") or []
    if not 0 <= i < len(quiz) or not 0 <= choice < 4:
        raise ValueError("No such question")
    ans = w["answers"] or {}
    picks = ans.setdefault("quiz", {})
    picks.setdefault(str(i), choice)
    _put(c, aid, key, answers=ans)
    q = quiz[i]
    return {"right": q["answer"], "why": q["why"], "t": q.get("t"), "chosen": picks[str(i)]}


def answer(c, aid, key, i, text, run=None):
    """A written answer (or a paper, i = 0): kept now, checked in the background."""
    check_key(key)
    text = (text or "").strip()[:20000]
    if not text:
        raise ValueError("An answer, please")
    w = get(c, aid, key)
    data = (w or {}).get("data") or {}
    paper = key.startswith("paper:")
    if not paper and not 0 <= i < len(data.get("questions") or []):
        raise ValueError("No such question")
    ans = w["answers"] or {}
    ans.setdefault("q", {})[str(i)] = {"text": text, "state": "checking", "at": _now()}
    _put(c, aid, key, answers=ans)
    job = f"{key}#{i}"

    def check(c2):
        try:
            got = check_now(c2, aid, key, i, run=run)
        except Exception as e:  # noqa: BLE001 - the answer stays; the check says what went wrong
            got = {"state": "error", "error": str(e)[:200]}
        w2 = get(c2, aid, key)
        a2 = w2["answers"] or {}
        mine = a2.setdefault("q", {}).get(str(i)) or {}
        if mine.get("text") == text:
            mine.update(got)
            a2["q"][str(i)] = mine
            _put(c2, aid, key, answers=a2)
    if run:                                  # (tests: now)
        c_ = c
        check(c_)
    else:
        _background(aid, job, check)
    return get(c, aid, key)


def check_now(c, aid, key, i, run=None):
    run = run or ai.run
    a, k = course(c, aid)
    w = get(c, aid, key)
    data = w["data"]
    mine = (w["answers"].get("q") or {}).get(str(i)) or {}
    if key.startswith("paper:"):
        lines = []
        for n in data.get("uses") or []:
            x = lecture(k, n)
            notes = (get(c, aid, f"L{n}:notes") or {}).get("data") or {}
            lines.append(f"Lecture {n}. {x['title']}: {_clip(x.get('about'), 500)} " + "; ".join(t["text"] for t in notes.get("ideas") or []))
        got = _json(run(CHECK_PAPER.format(course=a["name"], q=data["prompt"], text="\n".join(lines), a=mine.get("text", "")), timeout=300)) or {}
        top = 0
    else:
        n = int(KEY.match(key).group(2))
        lec = lecture(k, n)
        q = data["questions"][i]
        t0 = q.get("t") or 0
        text = transcript(c, lec["id"], around=(t0 - NEAR, t0 + NEAR)) or transcript(c, lec["id"], words=4000)
        got = _json(run(CHECK.format(course=a["name"], n=n, title=re.sub(r"^\d+\.\s*", "", lec["title"]), text=text, q=q["q"], a=mine.get("text", "")), timeout=240)) or {}
        top = _duration(c, lec["id"])
    verdict = got.get("verdict") if got.get("verdict") in ("good", "almost", "not yet") else None
    if not verdict:
        raise RuntimeError("The check came back empty")
    return {"state": "checked", "verdict": verdict, "feedback": _clip(got.get("feedback"), 900), "t": _t(got.get("t"), top) if top else None}


# ---- flashcards from a lecture's terms -----------------------------------------------------------

def cards(c, settings, aid, n):
    """Each term of lecture n's notes as a flashcard (front the term, back its meaning), on a highlight
    of the transcript's paragraph where it's said, so the card leads back to the moment."""
    from . import cards as C, reader
    a, k = course(c, aid)
    lec = lecture(k, n)
    w = get(c, aid, f"L{n}:notes")
    data = (w or {}).get("data") or {}
    if not data.get("terms"):
        raise ValueError("No notes yet")
    row = c.execute("SELECT blocks FROM doc_content WHERE id = ?", (lec["id"],)).fetchone()
    blocks = json.loads(row["blocks"]) if row and row["blocks"] else []
    made = 0
    for term in data["terms"]:
        if term.get("card"):
            continue
        t = term.get("t") or 0
        best = None
        for i, b in enumerate(blocks):
            if isinstance(b, dict) and b.get("t") == "cue" and b.get("ts") is not None and b["ts"] <= t:
                best = (i, b)
        if not best:
            continue
        i, b = best
        text = " ".join(str(b.get("x") or "").split())
        hid = reader.add_highlight(c, settings, lec["id"], i, 0, len(text), text, t=b["ts"])
        term["card"] = C.save(c, hid, "qa", term["term"], term["def"])
        made += 1
    _put(c, aid, f"L{n}:notes", data=data)
    return made


# ---- what the Syllabus shows of it ---------------------------------------------------------------

def summary(c, aid, k):
    """Each lecture's work (notes made, answers, quiz) and the course's totals, for the Syllabus."""
    rows = {r["key"]: r for r in (get(c, aid, x["key"]) for x in c.execute("SELECT key FROM course_work WHERE area_id = ?", (aid,)).fetchall())}
    per, answered, asked, right, tried = {}, 0, 0, 0, 0
    for x in k["lectures"]:
        hw = rows.get(f"L{x['n']}:homework")
        notes = rows.get(f"L{x['n']}:notes")
        d = {"notes": bool(notes and notes.get("data")), "homework": None}
        if hw and hw.get("data"):
            qs = hw["data"].get("questions") or []
            got = (hw["answers"] or {}).get("q") or {}
            picks = (hw["answers"] or {}).get("quiz") or {}
            quiz = hw["data"].get("quiz") or []
            ok = sum(1 for i, ch in picks.items() if i.isdigit() and int(i) < len(quiz) and quiz[int(i)]["answer"] == ch)
            d["homework"] = {"answered": sum(1 for v in got.values() if v.get("text")), "of": len(qs),
                             "quiz": f"{ok} of {len(quiz)}" if len(picks) >= len(quiz) and quiz else None}
            answered += d["homework"]["answered"]
            asked += len(qs)
            if len(picks) >= len(quiz) and quiz:
                right += ok
                tried += len(quiz)
        per[x["n"]] = d
    def state(key):
        r = rows.get(key)
        if not r:
            return None
        if r["state"] == "making" or r.get("busy"):
            return {"state": "making"}
        return {"state": r["state"], "done": bool(((r["answers"] or {}).get("q") or {}).get("0", {}).get("verdict")) or
                bool((r["answers"] or {}).get("quiz"))}
    hls = c.execute("SELECT COUNT(*), SUM(CASE WHEN COALESCE(h.note, r.user_note, '') != '' THEN 1 ELSE 0 END) FROM highlights h "
                    "LEFT JOIN review_state r ON r.hl_id = h.id WHERE h.deleted = 0 AND h.book_id IN (" +
                    ",".join("?" * len(k["lectures"])) + ")", [x["id"] for x in k["lectures"]]).fetchone() if k["lectures"] else (0, 0)
    return {"lectures": per, "answers": f"{answered} of {asked}" if asked else "", "quizzes": f"{round(right / tried * 100)}%" if tried else "",
            "highlights": hls[0] or 0, "notes": hls[1] or 0,
            "papers": {"1": state("paper:1"), "2": state("paper:2")}, "final": state("final"),
            "paper_after": [math.ceil(len(k["lectures"]) / 2), len(k["lectures"])]}


def mine(c, did):
    """My highlights and notes on a lecture, in the order they're said."""
    out = []
    for h in c.execute("SELECT h.id, h.text, h.note, h.pos, r.user_note FROM highlights h LEFT JOIN review_state r ON r.hl_id = h.id "
                       "WHERE h.book_id = ? AND h.deleted = 0", (did,)):
        try:
            t = (json.loads(h["pos"] or "{}") or {}).get("t")
        except ValueError:
            t = None
        out.append({"id": h["id"], "text": _clip(h["text"], 600), "note": _clip(h["user_note"] or h["note"], 600), "t": t})
    out.sort(key=lambda x: (x["t"] is None, x["t"] or 0))
    return out


# ---- free readings ---------------------------------------------------------------------------------

def _words(title):
    from . import library
    return {w for w in library.norm(title).split() if len(w) > 2 and w not in ("the", "and", "of", "on", "a", "an")}


def free(c, aid):
    """The readings Daf doesn't have that Standard Ebooks or Gutenberg do: [{i, source, id, title, author}]."""
    from . import freebooks, library
    import concurrent.futures
    a, k = course(c, aid)
    want = [(i, r) for i, r in enumerate(k["readings"]) if not r["book"] and not r.get("url") and r["title"]]

    def look(ir):
        i, r = ir
        book = r["in"] or r["title"]
        sur = library.surname(r["by"] or "")
        try:
            got = freebooks.search(f"{book} {sur}".strip())
        except Exception:  # noqa: BLE001 - a site that doesn't answer: nothing free from it now
            return None
        want = _words(book)
        for x in (got.get("results") if isinstance(got, dict) else got) or []:
            have = _words(x.get("title") or "")
            same = want and len(want & have) >= max(1, math.ceil(len(want) * 0.75))      # (Ilych or Ilyich: most of the words will do)
            if same and (not sur or sur in (x.get("author") or "").lower()):
                return {"i": i, "source": x.get("source"), "id": x.get("id"), "title": x.get("title"), "author": x.get("author")}
        return None
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        return [x for x in pool.map(look, want) if x]
