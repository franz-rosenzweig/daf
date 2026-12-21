"""The morning ride (daf/ride.py): its settings, the order it plays in, the host's lines without the model, the songs it
picks, how the parts join with their chapters, the clip bounds, and that it sits in the Edition's feed beside (not
instead of) the spoken Edition. Every station and show here is made up.

Run: .venv/bin/python -m unittest discover tests
"""
import datetime
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("DAF_STATE", str(HERE / "state-unused"))

from daf import db, edition_audio as EA, music, ride  # noqa: E402

DAY = datetime.date(2026, 3, 18)
SOURCES = {
    "world": {"kind": "bulletin", "feed": "https://news.example.org/hourly.xml", "label": "Harbour Radio News"},
    "home": {"kind": "bulletin", "feed": "https://radio.example.net/feed", "label": "Valley News", "language": "pt"},
    "talk": {"kind": "clip", "feed": "https://talk.example.com/rss", "label": "The Morning Talk", "minutes": [4, 6], "brief": "a local story"},
    "ideas": {"kind": "clip", "from": "subscriptions", "label": "A podcast", "minutes": [6, 8], "skip": ["Quiz Night"]},
}
PROGRAM = ["song", "open", "world", "home", "song", "talk", "paper", "ideas", "close", "song"]


def settings_with(**ride_):
    return {"edition": {"ride": dict({"on": True, "sources": SOURCES, "program": PROGRAM}, **ride_)}}


def fresh_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(db.SCHEMA)
    for table, col, decl in db.MIGRATIONS:
        if col not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
    return conn


class Settings(unittest.TestCase):
    def test_sources_and_program_are_kept_only_when_they_make_sense(self):
        bad = dict(SOURCES, broken={"kind": "bulletin", "feed": "file:///etc/passwd"}, nokind={"feed": "https://x.example/f"},
                   **{"Bad Key": {"kind": "bulletin", "feed": "https://x.example/f"}})
        r = ride.settings(settings_with(sources=bad, program=PROGRAM + ["broken", "nowhere", "close"]))
        self.assertEqual(sorted(r["sources"]), ["home", "ideas", "talk", "world"])
        self.assertEqual(r["program"], PROGRAM + ["close"])
        self.assertTrue(r["on"])
        self.assertEqual(r["sources"]["home"]["language"], "pt")
        self.assertEqual(r["sources"]["ideas"], {"kind": "clip", "label": "A podcast", "from": "subscriptions", "skip": ["Quiz Night"], "only": [], "shortest": 15,
                                                 "minutes": [6, 8], "brief": ""})

    def test_off_without_a_program_and_the_host_checked(self):
        self.assertFalse(ride.settings({"edition": {"ride": {"on": True}}})["on"])
        self.assertFalse(ride.settings({})["on"])
        r = ride.settings(settings_with(host={"name": "Sam", "voice": "../x", "speed": 9}, after="6:5", weather={"lat": "33.4", "lon": -112, "name": "Here"}))
        self.assertEqual(r["host"], {"name": "Sam", "voice": "am_michael", "speed": 2.0})
        self.assertEqual(r["after"], "")
        self.assertEqual(r["weather"], {"lat": 33.4, "lon": -112.0, "name": "Here"})
        self.assertEqual(ride.settings(settings_with(after="06:45"))["after"], "06:45")


FACTS = {"date": "Wednesday, 18 March", "hebrew_date": "28 Adar", "parasha": None, "paper_day": "2026-03-18",
         "weather": {"where": "Lisbon", "high_f": 66, "low_f": 50, "rain_chance": 10, "sunrise": "06:20", "at_6am_f": 52,
                     "wind_6am_mph": 5, "wind_from_degrees": 90, "at_3pm_f": 65},
         "paper": [{"section": "Lead", "title": "The harbour at night", "summary": ""}, {"section": "Science", "title": "Moss on Mars", "summary": ""}],
         "parts": [{"key": "world", "what": "Harbour Radio News", "episode": "9am", "from_day": "Wednesday", "about": ""},
                   {"key": "talk", "what": "The Morning Talk", "episode": "Hour 1", "from_day": "Tuesday", "about": "Bridges"}]}


class Lines(unittest.TestCase):
    def test_without_the_model_the_facts_make_them(self):
        lines = ride.host_lines(FACTS, ["song", "open", "world", "talk", "paper", "close"], use_ai=False)
        self.assertEqual(lines["how"], "facts")
        self.assertIn("Wednesday, 18 March, the 28 Adar", lines["open"])
        self.assertIn("Lisbon it's 52 degrees at six", lines["open"])
        self.assertTrue(lines["open"].endswith("First, Harbour Radio News."))
        self.assertEqual(lines["before"], {"talk": "Next, The Morning Talk."})
        self.assertEqual(lines["paper"], "From the paper: The harbour at night. Moss on Mars.")

    def test_the_models_lines_are_taken_only_where_they_fit(self):
        orig = ride.ask_json
        ride.ask_json = lambda p, timeout=300: {"open": "Morning.", "before": {"talk": "Now the talk.", "nope": "x"}, "paper": "", "close": 7}
        try:
            lines = ride.host_lines(FACTS, ["open", "world", "talk", "close"])
        finally:
            ride.ask_json = orig
        self.assertEqual((lines["open"], lines["before"], lines["close"], lines["how"]),
                         ("Morning.", {"talk": "Now the talk."}, "That's the ride.", "model"))
        self.assertTrue(lines["paper"].startswith("From the paper"))     # an empty answer keeps the facts' line


GOT = {"world": {"key": "world", "kind": "bulletin", "label": "Harbour Radio News", "title": "9am", "path": "/w", "episode": "https://news.example.org/9.mp3"},
       "ideas": {"key": "ideas", "kind": "clip", "label": "A podcast", "show": "Thinking Aloud", "title": "Ep 12", "clip_title": "On maps",
                 "path": "/i", "start": 10.0, "end": 400.0, "episode": "https://pod.example.com/12.mp3"}}
LINES = {"open": "Morning.", "before": {"ideas": "Next, a clip."}, "paper": "From the paper: one.", "close": "That's the ride."}


class Plan(unittest.TestCase):
    def test_the_order_with_what_came_through(self):
        songs = [{"title": "Song A", "by": "Band", "path": "/a"}, {"title": "Song B", "by": "", "path": "/b"}]
        plan = ride.plan_of(["song", "open", "world", "home", "paper", "ideas", "close", "song", "song"], GOT, LINES, songs)
        self.assertEqual([(k, t) for k, _, t in plan], [
            ("song", "Song A · Band"), ("host", "Good morning"), ("audio", "Harbour Radio News · 9am"),
            ("host", "From the paper"), ("host", None), ("audio", "On maps · Thinking Aloud"), ("host", None), ("song", "Song B")])
        self.assertEqual(plan[4][1], "Next, a clip.")      # the hand-over comes right before its part

    def test_bulletin_chapters_are_short(self):
        self.assertEqual(ride.bulletin_title("Harbour Radio News", "9am ET, March 18 | The latest headlines"), "Harbour Radio News · 9am ET, March 18")
        self.assertEqual(ride.bulletin_title("Valley News", "Valley News @19 on 18/03/2026"), "Valley News @19 on 18/03/2026")

    def test_a_part_says_its_day_only_when_its_not_today(self):
        today = time.mktime((2026, 3, 18, 9, 0, 0, 0, 0, -1))
        f = ride.facts_for(DAY, "2026-03-18", [], [dict(GOT["world"], at=today), dict(GOT["ideas"], at=today - 2 * 86400)], None, None, None)
        self.assertEqual([p["from_day"] for p in f["parts"]], ["today", "Monday"])

    def test_parts_join_with_their_chapters(self):
        sec = lambda s: b"\x01\x00" * 2 * int(ride.SR * s)      # noqa: E731 - stereo s16
        orig = ride.level, ride.spoken
        ride.level = lambda path, start=None, end=None, **k: sec(3 if path == "/a" else 5)
        ride.spoken = lambda text, host: sec(1)
        try:
            pcm, ch = ride.assemble([("song", {"path": "/a"}, "Song A"), ("host", "Morning.", "Good morning"),
                                     ("audio", dict(GOT["world"]), "News"), ("host", "Next.", None), ("audio", dict(GOT["ideas"]), "Clip")], {})
        finally:
            ride.level, ride.spoken = orig
        g = ride.GAP
        self.assertEqual([c["title"] for c in ch], ["Song A", "Good morning", "News", "Clip"])
        news_end = 3 + g["host"] + 1 + g["audio"] + 5 + g["host"] + 1       # the hand-over line is the news chapter's tail
        self.assertAlmostEqual(ch[2]["end"], news_end, places=2)
        self.assertEqual(ch[3]["episode"], "https://pod.example.com/12.mp3")
        self.assertAlmostEqual(len(pcm) / 4 / ride.SR, news_end + g["audio"] + 5, places=2)


class Songs(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        tracks = {}
        for i, (album, energy, secs) in enumerate([("A", 3, 200), ("A", 3, 210), ("B", 3, 220), ("C", 2, 200), ("D", 3, 60), ("E", 3, 230)]):
            p = self.tmp / f"t{i}.flac"
            p.write_bytes(b"x")
            tracks[f"id{i}"] = {"path": p.name, "title": f"T{i}", "by": "X", "album": album, "energy": energy, "secs": secs, "moods": ["epic"]}
        self.orig = music.ROOT, music.load
        music.ROOT, music.load = str(self.tmp), lambda: {"moods": [], "tracks": tracks}

    def tearDown(self):
        music.ROOT, music.load = self.orig
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_the_right_energy_and_length_one_per_album_none_from_this_week(self):
        got = ride.choose_songs(5, {"energy": [3], "seconds": [150, 280]}, DAY, played={})
        ids = {s["id"] for s in got}
        self.assertEqual(len(got), 3)                       # A once, B, E: C is the wrong energy, D too short
        self.assertTrue(ids <= {"id0", "id1", "id2", "id5"} and len(ids & {"id0", "id1"}) == 1)
        week = ride.choose_songs(5, {"energy": [3], "seconds": [150, 280]}, DAY, played={"2026-03-15": ["id2"], "2026-03-01": ["id5"]})
        self.assertNotIn("id2", {s["id"] for s in week})
        self.assertIn("id5", {s["id"] for s in week})       # a song from more than a week ago comes back
        self.assertEqual(ride.choose_songs(2, {"energy": [3], "seconds": [150, 280]}, DAY, played={}),
                         ride.choose_songs(2, {"energy": [3], "seconds": [150, 280]}, DAY, played={}))     # the same day, the same pick


class Clips(unittest.TestCase):
    LINES_ = [[0, 5, "Hello."], [5, 400, "A long stretch."], [400, 900, "More."]]

    def pick(self, answer, minutes=(4, 6)):
        orig = ride.ask_json
        ride.ask_json = lambda p, timeout=300: answer
        try:
            return ride.choose_stretch(self.LINES_, {"label": "Talk", "minutes": list(minutes), "brief": ""}, {"title": "Hour 1"}, [])
        finally:
            ride.ask_json = orig

    def test_a_stretch_inside_the_episode_and_about_the_length_asked(self):
        self.assertEqual(self.pick({"start": 5, "end": 300, "title": "Bridges", "about": "On bridges."}),
                         {"start": 5.0, "end": 300.0, "clip_title": "Bridges", "about": "On bridges."})
        self.assertIsNone(self.pick({"start": 5, "end": 30}))                 # far too short
        self.assertIsNone(self.pick({"start": 100, "end": 2000}))             # past the end
        self.assertIsNone(self.pick({"start": 300, "end": 100}))

    def test_language_span_reads_the_tool_and_pads_it(self):
        import subprocess
        orig = subprocess.run

        class R:
            stdout = 'loading\n{"start": 136.6, "end": 439.9, "total": 596.0}\n'
        subprocess.run = lambda *a, **k: R()
        try:
            self.assertEqual(ride.language_span("/x", "he"), {"start": 136.3, "end": 440.2})
            R.stdout = '{"error": "no he in it"}'
            self.assertIsNone(ride.language_span("/x", "he"))
        finally:
            subprocess.run = orig

    def test_subscription_episodes_leave_out_the_skipped_short_used_and_our_own(self):
        tmp = Path(tempfile.mkdtemp())
        d0 = EA.DIR
        EA.DIR = tmp
        conn = fresh_db()
        now = time.time()
        conn.execute("INSERT INTO gp_subs (url, added) VALUES ('https://pod.example.com/feed', 0), ('https://quiz.example.com/feed', 0)")
        eps = [("https://pod.example.com/1.mp3", "Long talk", "Thinking Aloud", 3600, "https://pod.example.com/feed"),
               ("https://pod.example.com/2.mp3", "Short one", "Thinking Aloud", 300, "https://pod.example.com/feed"),
               ("https://pod.example.com/3.mp3", "Used already", "Thinking Aloud", 3600, "https://pod.example.com/feed"),
               ("https://quiz.example.com/1.mp3", "Round one", "Quiz Night", 3600, "https://quiz.example.com/feed")]
        for url, title, show, dur, feed in eps:
            conn.execute("INSERT INTO gp_episodes (url, title, podcast_title, duration, published, podcast) VALUES (?, ?, ?, ?, ?, ?)",
                         (url, title, show, dur, now - 86400, feed))
        (tmp / "2026-03-17-1.json").write_text(json.dumps({"key": "2026-03-17-1", "kind": "ride", "chapters": [{"episode": "https://pod.example.com/3.mp3"}]}))
        try:
            got = ride.subscription_episodes(conn, {"skip": ["quiz night"]}, now)
        finally:
            EA.DIR = d0
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertEqual([e["title"] for e in got], ["Long talk"])

    def test_a_source_can_take_only_the_shows_it_names_and_shorter_ones(self):
        src = ride._source("garden", {"kind": "clip", "from": "subscriptions", "only": ["Garden Hour", "Seed Talk"], "shortest": 8, "minutes": [5, 7]})
        self.assertEqual((src["only"], src["shortest"]), (["Garden Hour", "Seed Talk"], 8))
        self.assertEqual(ride._source("x", {"kind": "clip", "from": "subscriptions"})["shortest"], 15)
        conn = fresh_db()
        now = time.time()
        conn.execute("INSERT INTO gp_subs (url, added) VALUES ('https://g.example.com/feed', 0), ('https://pod.example.com/feed', 0)")
        for url, title, show, dur, feed in [("https://g.example.com/1.mp3", "Tomatoes", "The Garden Hour", 600, "https://g.example.com/feed"),
                                            ("https://g.example.com/2.mp3", "Too short", "The Garden Hour", 300, "https://g.example.com/feed"),
                                            ("https://pod.example.com/1.mp3", "Long talk", "Thinking Aloud", 3600, "https://pod.example.com/feed")]:
            conn.execute("INSERT INTO gp_episodes (url, title, podcast_title, duration, published, podcast) VALUES (?, ?, ?, ?, ?, ?)",
                         (url, title, show, dur, now - 86400, feed))
        self.assertEqual([e["title"] for e in ride.subscription_episodes(conn, src, now, used=set())], ["Tomatoes"])
        self.assertEqual([e["title"] for e in ride.subscription_episodes(conn, ride._source("x", {"kind": "clip", "from": "subscriptions"}), now, used=set())],
                         ["Long talk"])

    def test_nothing_an_earlier_ride_played_comes_back(self):
        tmp = Path(tempfile.mkdtemp())
        d0, latest0, fetch0, choose0, tx0, cut0 = EA.DIR, ride.latest, ride.fetch, ride.choose_episode, ride.transcript, ride.choose_stretch
        EA.DIR = tmp
        now = time.time()
        (tmp / "2026-03-17-1.json").write_text(json.dumps({"key": "2026-03-17-1", "kind": "ride", "chapters": [
            {"episode": "https://news.example.org/9am.mp3"}, {"episode": "https://talk.example.com/monday.mp3"}]}))
        (tmp / "2026-03-18-1.json").write_text(json.dumps({"key": "2026-03-18-1", "kind": "ride", "chapters": [
            {"episode": "https://talk.example.com/tuesday-hour-2.mp3"}]}))
        feeds = {"https://news.example.org/hourly.xml": [{"title": "9am", "url": "https://news.example.org/9am.mp3", "at": now - 3600, "seconds": 300}],
                 "https://talk.example.com/rss": [{"title": "Tuesday, hour 2", "url": "https://talk.example.com/tuesday-hour-2.mp3", "at": now - 7200, "seconds": 2400},
                                                 {"title": "Tuesday, hour 1", "url": "https://talk.example.com/tuesday-hour-1.mp3", "at": now - 9000, "seconds": 2400},
                                                 {"title": "Monday", "url": "https://talk.example.com/monday.mp3", "at": now - 86400, "seconds": 7200}]}
        offered = []
        ride.latest = lambda feed: feeds[feed]
        ride.fetch = lambda url, folder: tmp / "audio"
        ride.choose_episode = lambda cands, src, items: (offered.append([c["title"] for c in cands]), cands[0])[1]
        ride.transcript = lambda path, key: []
        ride.choose_stretch = lambda tx, src, ep, items: {"start": 0, "end": 300, "clip_title": "A clip", "about": ""}
        try:
            self.assertIn("https://talk.example.com/tuesday-hour-2.mp3", ride.used_episodes())
            used = ride.used_episodes(but_day=DAY)
            self.assertIsNone(ride.gather("world", SOURCES["world"], [], tmp, now, used=used))
            got = ride.gather("talk", SOURCES["talk"], [], tmp, now, used=used)
            self.assertEqual(offered, [["Tuesday, hour 2", "Tuesday, hour 1"]])     # Monday's is played; today's remake may redo hour 2
            self.assertEqual(got["episode"], "https://talk.example.com/tuesday-hour-2.mp3")
            used |= {"https://talk.example.com/tuesday-hour-2.mp3", "https://talk.example.com/tuesday-hour-1.mp3"}
            self.assertIsNone(ride.gather("talk", SOURCES["talk"], [], tmp, now, used=used))
        finally:
            EA.DIR, ride.latest, ride.fetch, ride.choose_episode, ride.transcript, ride.choose_stretch = d0, latest0, fetch0, choose0, tx0, cut0
            shutil.rmtree(tmp, ignore_errors=True)


class Feed(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.d0 = EA.DIR
        EA.DIR = self.tmp

    def tearDown(self):
        EA.DIR = self.d0
        shutil.rmtree(self.tmp, ignore_errors=True)

    def put(self, key, **m):
        (self.tmp / f"{key}.json").write_text(json.dumps(dict({"key": key, "day": key[:10], "made": 5, "title": key, "seconds": 60,
                                                              "bytes": 10, "spoken": 9, "chapters": [], "lines": []}, **m)))
        (self.tmp / f"{key}.mp3").write_bytes(b"ID3")

    def test_the_ride_is_in_the_feed_but_isnt_the_spoken_edition(self):
        self.put("2026-03-18-100", title="Wednesday", chapters=[{"start": 0, "end": 9, "title": "Headlines", "id": "a1", "url": "https://d.example/#read/a1"}])
        self.put("2026-03-18-200", kind="ride", made=0, title="Morning ride, Wednesday 18 March",
                 chapters=[{"start": 0, "end": 5, "title": "Song A · Band"}, {"start": 5, "end": 60, "title": "Harbour Radio News · 9am"}])
        self.assertEqual(EA.get(DAY)["key"], "2026-03-18-100")
        self.assertEqual(ride.made(DAY)["key"], "2026-03-18-200")
        items = ET.fromstring(EA.feed("tok", {"public_url": "https://d.example"})).findall("./channel/item")
        self.assertEqual([i.find("title").text for i in items], ["Morning ride, Wednesday 18 March", "Wednesday"])
        self.assertIn("2. Harbour Radio News · 9am", items[0].find("description").text)


if __name__ == "__main__":
    unittest.main()
