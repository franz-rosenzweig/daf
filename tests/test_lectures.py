"""Lectures from a folder on the server (daf/lectures.py): a course folder into Library video docs with
their transcripts, the reader's player details (Jellyfin's copy through the public proxy, Daf's own on
its own network), and the video route serving only what's in the lectures folder, signed in."""
import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).parent
os.environ.setdefault("DAF_STATE", str(HERE / "state-unused"))   # importing daf never touches the real state

from fastapi import HTTPException  # noqa: E402

from daf import app, auth, config, db, lectures, reader  # noqa: E402

SRT = """1
00:00:01,200 --> 00:00:04,737
Professor Shelly Kagan:
All right, so this is Philosophy

2
00:00:04,737 --> 00:00:07,480
176.
The class is on death.

3
00:00:20,000 --> 00:00:24,000
We'll start with the soul. And then we go on

4
00:00:25,000 --> 00:00:29,000
to value theory, which is the second half.

5
00:07:00,000 --> 00:07:04,000
Student: Is there a final?

6
00:07:05,000 --> 00:07:08,000
Professor Shelly Kagan:
No final.
"""
NFO = """<?xml version="1.0" encoding="utf-8" standalone="yes"?>
<movie><title>Course Introduction</title><sorttitle>01</sorttitle><plot>Professor Kagan introduces the course.</plot>
<director>Shelly Kagan</director><studio>Open Yale Courses</studio><set>Death (Yale PHIL 176)</set>
<premiered>2007-01-16</premiered><website>https://oyc.yale.edu/philosophy/phil-176/lecture-1</website></movie>"""
CHAPTERS = [{"start_time": 0.0, "title": "What This Class Is NOT"}, {"start_time": 398.0, "title": "Course Requirements"}]


def req(cookie=False, proxied=False):
    h = {"cf-ray": "abc"} if proxied else {}
    return SimpleNamespace(cookies={auth.COOKIE: "ok"} if cookie else {}, headers=h)


class Lectures(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "lectures"
        self.course = self.root / "Open Yale Courses" / "Shelly Kagan" / "Death"
        self.course.mkdir(parents=True)
        (self.course / "01 Course Introduction.mp4").write_bytes(b"\x00" * 64)
        (self.course / "01 Course Introduction.nfo").write_text(NFO)
        (self.course / "01 Course Introduction.en.srt").write_text(SRT)
        (self.course / "02 The Nature of Persons.mp4").write_bytes(b"\x00" * 32)
        (self.course / "folder.jpg").write_bytes(b"\xff\xd8\xff")
        (self.course / "About this course.txt").write_text("About")
        (base / "secret.mp4").write_bytes(b"\x00")                      # outside the lectures folder
        state = base / "state"
        self.p = [mock.patch.object(config, "STATE", state), mock.patch.object(config, "DB_PATH", state / "daf.db"),
                  mock.patch.object(config, "LECTURES", str(self.root)), mock.patch.object(config, "JELLYFIN", ""),
                  mock.patch.object(config, "JELLYFIN_PUBLIC", ""), mock.patch.dict(lectures._jf, at=0.0, paths={}),
                  mock.patch.object(auth, "check_cookie", lambda v: v == "ok"),
                  mock.patch.object(lectures, "probe", lambda p: (CHAPTERS, 2763) if p.name.startswith("01") else ([], 1800))]
        for p in self.p:
            p.start()
        self.c = db.connect()

    def tearDown(self):
        self.c.close()
        for p in self.p:
            p.stop()
        self.tmp.cleanup()

    def scan(self):
        r = lectures.scan(self.c, str(self.course))
        self.c.commit()
        return r

    # ---- the transcript --------------------------------------------------------------------------

    def test_subtitles_become_paragraphs_with_their_speakers(self):
        ls = lectures.srt_lines(SRT)
        self.assertEqual(ls[0]["spk"], "Professor Shelly Kagan")
        self.assertEqual(ls[0]["ts"], 1)
        self.assertTrue(ls[0]["x"].startswith("All right, so this is Philosophy 176. The class is on death."))
        student = next(l for l in ls if l["spk"] == "Student")
        self.assertEqual((student["ts"], student["x"]), (420, "Is there a final?"))
        self.assertEqual(ls[-1], {"ts": 425, "spk": "Professor Shelly Kagan", "x": "No final."})
        self.assertNotIn(":", "".join(l["x"] for l in ls if l["x"].startswith("Professor")))     # the label isn't in the words

    def test_a_long_run_breaks_at_a_sentence_end(self):
        text = "\n\n".join(f"{i + 1}\n00:00:{i * 2:02d},000 --> 00:00:{i * 2 + 2:02d},000\nThis is sentence number {i} of a long stretch." for i in range(25))
        ls = lectures.srt_lines(text)
        self.assertGreater(len(ls), 1)
        self.assertTrue(all(l["x"].endswith(".") for l in ls))
        self.assertEqual([l["ts"] for l in ls], sorted(l["ts"] for l in ls))

    def test_chapters_are_headings_among_the_cues(self):
        bl = lectures.blocks(SRT, CHAPTERS)
        self.assertEqual([b["t"] for b in bl[:2]], ["h3", "cue"])
        self.assertEqual(bl[0]["x"], "What This Class Is NOT")
        i = next(i for i, b in enumerate(bl) if b.get("x") == "Course Requirements")
        self.assertEqual(bl[i]["ts"], 398)
        self.assertGreater(bl[i + 1]["ts"], 398)
        self.assertEqual([b["x"] for b in lectures.blocks("", CHAPTERS)], ["What This Class Is NOT", "Course Requirements"])

    # ---- the scan --------------------------------------------------------------------------------

    def test_a_course_into_the_library(self):
        r = self.scan()
        self.assertEqual((r["course"], r["added"], r["updated"], len(r["lectures"])), ("Death (Yale PHIL 176)", 2, 0, 2))
        one = dict(self.c.execute("SELECT * FROM docs WHERE id = ?", (r["lectures"][0],)).fetchone())
        self.assertEqual((one["kind"], one["where_"], one["status"]), ("video", "library", "later"))
        self.assertEqual(one["title"], "1. Course Introduction")
        self.assertEqual((one["author"], one["source"], one["category"]), ("Shelly Kagan", "Death (Yale PHIL 176)", "Open Yale Courses"))
        self.assertEqual(one["url"], "https://oyc.yale.edu/philosophy/phil-176/lecture-1")
        self.assertEqual(one["duration"], 2763)
        self.assertEqual(one["ext_id"], "Open Yale Courses/Shelly Kagan/Death/01 Course Introduction.mp4")
        self.assertTrue(one["id"].startswith("lec:") and one["thumb"] == "/api/lectures/" + one["id"] + "/poster")
        self.assertGreater(one["words"], 10)
        two = dict(self.c.execute("SELECT * FROM docs WHERE id = ?", (r["lectures"][1],)).fetchone())
        self.assertEqual((two["title"], two["author"], two["url"]), ("2. The Nature of Persons", "Shelly Kagan", None))
        self.assertGreater(one["added"], two["added"])                 # newest first in the Library: the first lecture on top
        blocks = json.loads(self.c.execute("SELECT blocks FROM doc_content WHERE id = ?", (one["id"],)).fetchone()[0])
        self.assertEqual(blocks[0]["t"], "h3")
        hit = self.c.execute("SELECT id FROM docs_fts WHERE docs_fts MATCH 'soul'").fetchall()
        self.assertEqual([h[0] for h in hit], [one["id"]])              # found by search

    def test_scanning_again_keeps_where_it_is(self):
        r = self.scan()
        lid = r["lectures"][0]
        self.c.execute("UPDATE docs SET status = 'archive', progress = 0.5, note = 'mine' WHERE id = ?", (lid,))
        r2 = self.scan()
        self.assertEqual((r2["added"], r2["updated"]), (0, 2))
        self.assertEqual(r2["lectures"], r["lectures"])                # the same ids
        row = self.c.execute("SELECT status, progress, note FROM docs WHERE id = ?", (lid,)).fetchone()
        self.assertEqual(tuple(row), ("archive", 0.5, "mine"))

    def test_nothing_outside_the_lectures_folder(self):
        with self.assertRaises(ValueError):
            lectures.scan(self.c, str(Path(self.tmp.name)))
        with self.assertRaises(ValueError):
            lectures.scan(self.c, str(self.root / ".." / "state"))
        r = self.scan()
        lid = r["lectures"][0]
        self.c.execute("UPDATE docs SET ext_id = '../secret.mp4' WHERE id = ?", (lid,))
        self.assertIsNone(lectures.path_of(self.c, lid))
        os.symlink(Path(self.tmp.name) / "secret.mp4", self.course / "03 Sneaky.mp4")
        self.c.execute("UPDATE docs SET ext_id = 'Open Yale Courses/Shelly Kagan/Death/03 Sneaky.mp4' WHERE id = ?", (lid,))
        self.assertIsNone(lectures.path_of(self.c, lid))                # a link out of the folder is outside it
        self.assertIsNone(lectures.path_of(self.c, "cal:1"))

    def test_an_nfo_with_entities_is_ignored(self):
        bad = self.course / "x.nfo"
        bad.write_text('<?xml version="1.0"?><!DOCTYPE m [<!ENTITY a "aaaa">]><movie><title>&a;</title></movie>')
        self.assertEqual(lectures.nfo(bad), {})

    def test_no_lectures_folder_no_scan(self):
        with mock.patch.object(config, "LECTURES", ""):
            with self.assertRaises(ValueError):
                lectures.scan(self.c, str(self.course))

    # ---- playing ---------------------------------------------------------------------------------

    def jellyfin(self, items=None, down=False):
        """Daf with a Jellyfin login; Jellyfin's list of the user's videos is `items` (path, id)."""
        asked = []

        def urlopen(r, timeout=None):
            asked.append(r.full_url)
            self.assertIn('MediaBrowser Token="tok"', r.headers["Authorization"])
            if down:
                raise OSError("refused")
            return io.BytesIO(json.dumps({"Items": [{"Path": p, "Id": i} for p, i in items or []]}).encode())
        ps = [mock.patch.object(config, "JELLYFIN", "http://jf.local:8096"), mock.patch.object(config, "JELLYFIN_PUBLIC", "https://watch.example"),
              mock.patch.dict(os.environ, {"DAF_JELLYFIN_USER": "u1", "DAF_JELLYFIN_TOKEN": "tok"}),
              mock.patch.object(lectures.urllib.request, "urlopen", urlopen)]
        for p in ps:
            p.start()
            self.addCleanup(p.stop)
        return asked

    def test_the_reader_gets_the_player(self):
        lid = self.scan()["lectures"][0]
        d = reader.get_doc(self.c, lid, prefetch=True)
        self.assertEqual((d["lecture"], d["media"]), (True, "/api/lectures/" + lid.replace(":", "%3A") + "/video"))
        self.assertNotIn("media_jf", d)                                              # no Jellyfin login: Daf's own only

    def test_jellyfins_copy_of_the_same_file(self):
        first, second = self.scan()["lectures"]
        asked = self.jellyfin([("/data/media/lectures/Open Yale Courses/Shelly Kagan/Death/01 Course Introduction.mp4", "abc123"),
                               ("/data/media/lectures/Other/Death/02 The Nature of Persons.mp4", "nope")])
        d = reader.get_doc(self.c, first, prefetch=True)
        self.assertEqual(d["media_jf"], "https://watch.example/Videos/abc123/stream?static=true&api_key=tok")
        self.assertTrue(d["media"].startswith("/api/lectures/"))                    # still there, the fallback
        self.assertNotIn("media_jf", reader.get_doc(self.c, second, prefetch=True))  # same name, another course's folder
        self.assertEqual(len(asked), 1)                                              # asked once, and kept
        self.assertIn("userId=u1", asked[0])

    def test_jellyfin_down(self):
        lid = self.scan()["lectures"][0]
        self.jellyfin(down=True)
        d = reader.get_doc(self.c, lid, prefetch=True)
        self.assertNotIn("media_jf", d)
        self.assertTrue(d["media"])

    def test_jellyfin_only_through_the_proxy(self):
        lid = self.scan()["lectures"][0]
        self.jellyfin([("/data/media/lectures/Open Yale Courses/Shelly Kagan/Death/01 Course Introduction.mp4", "abc123")])
        with mock.patch.object(app.ai, "questions", lambda: []):
            self.assertIn("media_jf", app.get_doc(lid, req(proxied=True), 0, self.c))
            self.assertNotIn("media_jf", app.get_doc(lid, req(), 0, self.c))       # on Daf's own network: its own copy

    def test_the_video_route(self):
        lid = self.scan()["lectures"][0]
        for r in (req(cookie=True), req(cookie=True, proxied=True)):
            r = app.get_lecture_video(lid, r, self.c)
            self.assertEqual(Path(r.path).name, "01 Course Introduction.mp4")
            self.assertEqual(r.media_type, "video/mp4")
        with self.assertRaises(HTTPException) as e:
            app.get_lecture_video(lid, req(), self.c)
        self.assertEqual(e.exception.status_code, 401)
        with self.assertRaises(HTTPException) as e:
            app.get_lecture_video("lec:nothing", req(cookie=True), self.c)
        self.assertEqual(e.exception.status_code, 404)

    def test_the_poster(self):
        lid = self.scan()["lectures"][0]
        self.assertEqual(Path(app.get_lecture_poster(lid, self.c).path).name, "folder.jpg")
        (self.course / "folder.jpg").unlink()
        with self.assertRaises(HTTPException):
            app.get_lecture_poster(lid, self.c)

    def test_the_service_worker_leaves_videos_alone(self):
        sw = (HERE.parent / "web" / "sw.js").read_text()
        for name in ("OFFLINE_API", "PICTURE", "BOOK_FILE"):
            js = re.search(r"const " + name + r" = /(.+)/;", sw).group(1)
            self.assertIsNone(re.search(js.replace("\\/", "/"), "/api/lectures/lec%3Aabc/video"), name)


if __name__ == "__main__":
    unittest.main()
