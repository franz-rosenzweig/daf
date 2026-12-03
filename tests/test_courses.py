"""A course in Learn (daf/courses.py): a folder of lectures becomes an area with its lectures in
order and the books of its reading list; its page says how far along it is and what's next."""
import asyncio
import json
import os
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

HERE = Path(__file__).parent
os.environ.setdefault("DAF_STATE", str(HERE / "state-unused"))   # importing daf never touches the real state

from daf import app, areaagent, areas, config, courses, db, home, lectures  # noqa: E402

READING = """Shelly Kagan, Death (Yale University Press, 2012) - the book of this course
Plato, Phaedo
Thomas Nagel, "Death," in Mortal Questions (1979)
Richard Brandt, "The Morality and Rationality of Suicide," in Moral Problems, ed. James Rachels (1979)
Jonathan Swift, Gulliver's Travels, Part III, chapter 10
"""


class Courses(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "lectures"
        self.course = self.root / "Open Yale Courses" / "Shelly Kagan" / "Death"
        self.course.mkdir(parents=True)
        for name in ("1 Course Introduction", "2 The Nature of Persons", "10 Personal Identity"):
            (self.course / (name + ".mp4")).write_bytes(b"\x00" * 16)
        (self.course / "folder.jpg").write_bytes(b"\xff\xd8\xff")
        (self.course / "Recommended Reading.txt").write_text(READING)
        (self.course / "About this course.txt").write_text("Death\nhttps://oyc.yale.edu/philosophy/phil-176\n\nAbout it.")
        (self.root / "Peterson Academy" / "Someone" / "Another Course").mkdir(parents=True)
        (self.root / "Peterson Academy" / "Someone" / "Another Course" / "1 One.mp4").write_bytes(b"\x00")
        (self.root / "Peterson Academy" / "readme.txt").write_text("x")
        state = base / "state"
        self.p = [mock.patch.object(config, "STATE", state), mock.patch.object(config, "DB_PATH", state / "daf.db"),
                  mock.patch.object(config, "LECTURES", str(self.root)), mock.patch.object(config, "JELLYFIN", ""),
                  mock.patch.object(lectures, "probe", lambda p: ([], 3000))]
        for p in self.p:
            p.start()
        self.c = db.connect()
        self.c.execute("INSERT INTO books (id, kind, title, author, status, progress) VALUES ('cal:5', 'book', 'Death', 'Shelly Kagan', 'reading', 30)")
        self.c.execute("INSERT INTO books (id, kind, title, author) VALUES ('cal:6', 'book', 'Mortal Questions', 'Thomas Nagel')")
        self.c.execute("INSERT INTO books (id, kind, title, author) VALUES ('cal:7', 'book', 'Death', 'Someone Else')")
        self.c.execute("INSERT INTO books (id, kind, title, author, private) VALUES ('cal:8', 'book', 'Phaedo', 'Plato', 1)")
        self.c.commit()

    def tearDown(self):
        self.c.close()
        for p in self.p:
            p.stop()
        self.tmp.cleanup()

    def add(self):
        r = courses.add(self.c, "Open Yale Courses/Shelly Kagan/Death")
        self.c.commit()
        return r

    def test_a_reading_lists_lines(self):
        p = courses.parse_reading
        self.assertEqual(p("Plato, Phaedo")["book"], "Phaedo")
        k = p("Shelly Kagan, Death (Yale University Press, 2012) - the book of this course")
        self.assertEqual((k["by"], k["title"], k["book"], k["note"]), ("Shelly Kagan", "Death", "Death", "the book of this course"))
        n = p('Thomas Nagel, "Death," in Mortal Questions (1979)')
        self.assertEqual((n["by"], n["title"], n["book"]), ("Thomas Nagel", "Death", "Mortal Questions"))
        self.assertEqual(p('Richard Brandt, "The Morality and Rationality of Suicide," in Moral Problems, ed. James Rachels (1979)')["book"], "Moral Problems")
        self.assertEqual(p("Jonathan Swift, Gulliver's Travels, Part III, chapter 10")["book"], "Gulliver's Travels")
        e = p('Paul Edwards, "Existentialism and Death: A Survey of Some Confusions and Absurdities" (1969)')
        self.assertEqual((e["title"], e["book"], e["essay"]), ("Existentialism and Death: A Survey of Some Confusions and Absurdities", "", True))
        self.assertIsNone(p("   "))
        # Title by Author, a long title with a comma in it, a "Dr" before the name
        t = p("Power Failure, The Rise and Fall of General Electric by William D. Cohan")
        self.assertEqual((t["title"], t["by"], t["book"]), ("Power Failure, The Rise and Fall of General Electric", "William D. Cohan", "Power Failure, The Rise and Fall of General Electric"))
        self.assertEqual((p("Its Not You by Dr Ramani Durvasula")["by"], p("Beyond Good and Evil")["title"]), ("Ramani Durvasula", "Beyond Good and Evil"))
        f = p("Charles W. Calomiris and Stephen H. Haber, Fragile by Design")
        self.assertEqual((f["by"], f["title"]), ("Charles W. Calomiris and Stephen H. Haber", "Fragile by Design"))
        self.assertEqual(p("Flow The Psychology of Optimal Experience by Csikszentmihalyi")["by"], "Csikszentmihalyi")
        # a paper with its link, and a link alone
        q = p('Calomiris and Jaremski, "Florida (Un)chained," in Journal of Financial Intermediation (2023) - https://doi.org/10.1016/j.jfi.2023.101043')
        self.assertEqual((q["by"], q["title"], q["book"], q["url"], q["note"]),
                         ("Calomiris and Jaremski", "Florida (Un)chained", "Journal of Financial Intermediation", "https://doi.org/10.1016/j.jfi.2023.101043", ""))
        b = p("https://www.sciencedirect.com/science/article/abs/pii/S1042957324000184")
        self.assertEqual((b["title"], b["url"][:26], b["book"]), ("sciencedirect.com", "https://www.sciencedirect.", ""))
        self.assertEqual(p("Kant, Groundwork of the Metaphysics of Morals - Lecture 2")["note"], "Lecture 2")

    def test_the_folders_there_are(self):
        fs = courses.folders(self.c)
        self.assertEqual([(f["folder"], f["name"], f["lecturer"], f["provider"], f["lectures"], f["area"]) for f in fs],
                         [("Open Yale Courses/Shelly Kagan/Death", "Death", "Shelly Kagan", "Open Yale Courses", 3, None),
                          ("Peterson Academy/Someone/Another Course", "Another Course", "Someone", "Peterson Academy", 1, None)])
        aid = self.add()["area"]
        self.assertEqual(courses.folders(self.c)[0]["area"], aid)

    def test_a_folder_becomes_an_area(self):
        r = self.add()
        self.assertEqual((r["added"], r["lectures"]), (3, 3))
        p = areas.page(self.c, r["area"])
        self.assertTrue(p["area"]["course"])
        self.assertEqual([x.split("/")[2] for x in p["area"]["pics"]], ["lectures", "cover", "cover"])     # the course's picture once, then its books
        self.assertFalse(p["area"]["suggest"])
        k = p["course"]
        self.assertEqual([l["title"] for l in k["lectures"]], ["1. Course Introduction", "2. The Nature of Persons", "10. Personal Identity"])   # 2 before 10
        self.assertEqual((k["lecturer"], k["provider"], k["url"]), ("Shelly Kagan", "Open Yale Courses", "https://oyc.yale.edu/philosophy/phil-176"))
        self.assertEqual((k["watched"], k["total"], k["left"], k["next"]["n"]), (0, 3, "2 h 30 min", 1))
        self.assertTrue(k["poster"].endswith("/poster"))
        # the reading list: Kagan's own Death (not the other Death), Nagel's essay in the book Daf has, the private Phaedo left alone
        self.assertEqual([(x["by"], x["title"], x["in"], (x["book"] or {}).get("id")) for x in k["readings"]],
                         [("Shelly Kagan", "Death", "", "cal:5"), ("Plato", "Phaedo", "", None), ("Thomas Nagel", "Death", "Mortal Questions", "cal:6"),
                          ("Richard Brandt", "The Morality and Rationality of Suicide", "Moral Problems", None),
                          ("Jonathan Swift", "Gulliver's Travels", "", None)])
        self.assertEqual([x["find"] for x in k["readings"] if not x["book"]], ["Phaedo Plato", "Moral Problems", "Gulliver's Travels Jonathan Swift"])
        refs = [r_["ref"] for r_ in self.c.execute("SELECT ref FROM area_items WHERE area_id = ? ORDER BY ord", (r["area"],))]
        self.assertEqual(refs[:3], ["doc:" + l["id"] for l in k["lectures"]])
        self.assertEqual(set(refs[3:]), {"book:cal:5", "book:cal:6"})

    def test_how_far_along(self):
        aid = self.add()["area"]
        ids = [l["id"] for l in areas.page(self.c, aid)["course"]["lectures"]]
        self.c.execute("UPDATE docs SET progress = 100 WHERE id = ?", (ids[0],))
        self.c.execute("UPDATE docs SET progress = 50 WHERE id = ?", (ids[1],))
        k = areas.page(self.c, aid)["course"]
        self.assertEqual((k["watched"], k["next"]["n"], k["next"]["pct"], k["left"]), (1, 2, 50, "1 h 15 min"))
        for i in ids:
            self.c.execute("UPDATE docs SET progress = 100 WHERE id = ?", (i,))
        k = areas.page(self.c, aid)["course"]
        self.assertEqual((k["watched"], k["next"], k["left"]), (3, None, ""))

    def test_adding_again_brings_it_up_to_date(self):
        aid = self.add()["area"]
        (self.course / "3 Arguments.mp4").write_bytes(b"\x00")
        r = self.add()
        self.assertEqual((r["area"], r["added"], r["lectures"]), (aid, 1, 4))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM areas").fetchone()[0], 1)
        self.assertEqual([l["n"] for l in areas.page(self.c, aid)["course"]["lectures"]], [1, 2, 3, 4])
        self.assertEqual(areas.page(self.c, aid)["course"]["lectures"][2]["title"], "3. Arguments")

    def test_its_overview(self):
        aid = self.add()["area"]
        p = areas.page(self.c, aid)
        x = areaagent.extra(self.c, aid, p)
        self.assertEqual([s["kind"] for s in x["sections"]], ["lectures", "readings"])          # (no plan, questions or highlights yet)
        self.assertEqual(len(x["sections"][0]["lectures"]), 3)
        self.assertEqual(x["raw"], areaagent.COURSE)
        # an area that isn't a course never shows them, even arranged by hand
        other = areas.create(self.c, "Birds", suggest=False)
        got = areaagent.clean_sections(self.c, other, [{"kind": "lectures"}, {"kind": "readings"}, {"kind": "next"}])
        self.assertEqual([s["kind"] for s in got], ["next"])
        self.assertEqual([s["kind"] for s in areaagent.clean_sections(self.c, aid, [{"kind": "lectures"}, {"kind": "readings"}])], ["lectures", "readings"])

    # ---- its pace ----------------------------------------------------------------------------------

    MON = date(2026, 11, 30)

    def paced(self, aid, today):
        a = self.c.execute("SELECT * FROM areas WHERE id = ?", (aid,)).fetchone()
        return courses.view(self.c, a, areas._items(self.c, aid), today=today)

    def test_a_pace_gives_each_lecture_its_day(self):
        aid = self.add()["area"]
        self.assertIsNone(self.paced(aid, self.MON)["pace"])
        courses.set_pace(self.c, aid, {"days": [1, 3], "per": 1}, today=self.MON)          # Mondays and Wednesdays, one a day
        k = self.paced(aid, self.MON)
        self.assertEqual([(l["due"], l["when"]) for l in k["lectures"]], [("2026-11-30", "Today"), ("2026-12-02", "Wed"), ("2026-12-07", "Dec 7")])
        self.assertEqual((k["pace"]["ends"], k["pace"]["today"], k["pace"]["status"], k["next"]["when"]), ("Dec 7", 1, "on", "Today"))
        # today's watched: the next one is Wednesday's, and it still ends the same day
        first = k["lectures"][0]["id"]
        self.c.execute("UPDATE docs SET progress = 100 WHERE id = ?", (first,))
        self.c.execute("INSERT INTO kv (k, v) VALUES (?, ?)", (courses.DONE + first, str(int(time.mktime(self.MON.timetuple())) + 3600)))
        k = self.paced(aid, self.MON)
        self.assertEqual((k["next"]["when"], k["pace"]["today"], k["pace"]["ends"], k["pace"]["status"]), ("Wed", 0, "Dec 7", "on"))
        # one more the same day: ahead of it
        self.c.execute("UPDATE docs SET progress = 100 WHERE id = ?", (k["lectures"][1]["id"],))
        self.c.execute("INSERT INTO kv (k, v) VALUES (?, ?)", (courses.DONE + k["lectures"][1]["id"], str(int(time.mktime(self.MON.timetuple())) + 7200)))
        k = self.paced(aid, self.MON)
        self.assertEqual((k["pace"]["status"], k["pace"]["off"], k["next"]["when"]), ("ahead", 1, "Wed"))

    def test_behind_the_pace(self):
        aid = self.add()["area"]
        courses.set_pace(self.c, aid, {"days": [1, 3], "per": 1}, today=self.MON)
        k = self.paced(aid, date(2026, 12, 3))                                           # Thursday, nothing watched: Monday's and Wednesday's are owed
        self.assertEqual((k["pace"]["status"], k["pace"]["off"], k["next"]["when"]), ("behind", 2, "Mon"))
        self.assertEqual(k["pace"]["ends"], "Dec 14")

    def test_a_day_to_finish_by(self):
        aid = self.add()["area"]
        courses.set_pace(self.c, aid, {"days": [0, 1, 2, 3, 4, 5, 6], "finish": "2026-12-04"}, today=self.MON)
        k = self.paced(aid, self.MON)
        self.assertEqual((k["pace"]["per"], k["pace"]["ends_iso"], k["pace"]["status"]), (1, "2026-12-02", ""))
        courses.set_pace(self.c, aid, {"days": [1], "finish": "2026-12-01"}, today=self.MON)   # one study day left: all three on it
        k = self.paced(aid, self.MON)
        self.assertEqual((k["pace"]["per"], k["pace"]["today"], k["pace"]["ends"]), (3, 3, "Today"))
        k = self.paced(aid, date(2026, 12, 5))                                          # past the day, still not done
        self.assertEqual(k["pace"]["status"], "late")

    def test_setting_and_clearing_a_pace(self):
        aid = self.add()["area"]
        for bad in ({"days": []}, {"days": [9]}, {"days": [1], "finish": "2026-11-30"}, {"days": [1], "finish": "soon"}):
            with self.assertRaises(ValueError):
                courses.set_pace(self.c, aid, bad, today=self.MON)
        other = areas.create(self.c, "Birds", suggest=False)
        with self.assertRaises(KeyError):
            courses.set_pace(self.c, other, {"days": [1]}, today=self.MON)               # not a course
        courses.set_pace(self.c, aid, {"days": [1, "3", 3], "per": 99}, today=self.MON)
        self.assertEqual((self.paced(aid, self.MON)["pace"]["days"], self.paced(aid, self.MON)["pace"]["per"]), ([1, 3], 6))
        courses.set_pace(self.c, aid, {"clear": True})
        self.assertIsNone(self.paced(aid, self.MON)["pace"])
        app.put_course_pace(aid, {"days": [2], "per": 2}, self.c)
        self.assertEqual(areas.page(self.c, aid)["course"]["pace"]["per"], 2)

    def test_todays_lecture_on_today(self):
        aid = self.add()["area"]
        self.assertEqual(courses.due(self.c, today=self.MON), [])                       # no pace, nothing on Today
        courses.set_pace(self.c, aid, {"days": [1, 3], "per": 2}, today=self.MON)
        got = courses.due(self.c, today=self.MON)
        self.assertEqual([(x["area"], x["n"], x["today"], x["status"]) for x in got], [(aid, 1, 2, "on")])
        self.assertEqual(courses.due(self.c, today=date(2026, 12, 1)), [])               # Tuesday isn't a study day
        x = courses.due(self.c, today=date(2026, 12, 2))[0]                              # Wednesday, Monday's two not watched
        self.assertEqual((x["n"], x["status"], x["off"]), (1, "behind", 2))

    def test_readings_to_the_kindle_the_day_before(self):
        from daf import kindlequeue
        (self.course / "Recommended Reading.txt").write_text(READING + "Plato, Crito - Lecture 2\nThomas Nagel, Mortal Questions - Lecture 3\n")
        aid = self.add()["area"]
        self.c.execute("INSERT INTO books (id, kind, title, author) VALUES ('cal:9', 'book', 'Crito', 'Plato')")
        self.c.commit()
        queued = []
        def queue(c, bid, shelf=None):
            if bid == "cal:6":
                raise LookupError("no file yet")
            queued.append((bid, shelf))
        with mock.patch.object(kindlequeue, "queue_book", queue), mock.patch.object(kindlequeue, "on_device", lambda c: {}):
            self.assertEqual(courses.kindle_readings(self.c, today=self.MON), [])        # off: nothing
            with self.assertRaises(KeyError):
                courses.set_kindle(self.c, areas.create(self.c, "Birds", suggest=False), True)
            courses.set_pace(self.c, aid, {"days": [1, 3], "per": 1}, today=self.MON)  # lecture 2 is Wednesday's, lecture 3 the Monday after
            self.assertEqual(courses.set_kindle(self.c, aid, True), [])                  # Monday: Wednesday's is two days off
            self.assertTrue(areas.page(self.c, aid)["course"]["kindle"])
            first = self.paced(aid, self.MON)["lectures"][0]["id"]                          # Monday's watched
            self.c.execute("UPDATE docs SET progress = 100 WHERE id = ?", (first,))
            self.c.execute("INSERT INTO kv (k, v) VALUES (?, ?)", (courses.DONE + first, str(int(time.mktime(self.MON.timetuple())) + 3600)))
            self.assertEqual(courses.kindle_readings(self.c, today=date(2026, 12, 1)), ["cal:9"])
            self.assertEqual(queued, [("cal:9", "Courses/Death")])
            self.assertEqual(courses.kindle_readings(self.c, today=date(2026, 12, 2)), [])   # each once
            self.assertEqual(courses.kindle_readings(self.c, today=date(2026, 12, 6)), [])   # lecture 3's book has no file yet: tried again
            self.assertFalse(self.c.execute("SELECT 1 FROM kv WHERE k = ?", (courses.KINDLE + aid + ":cal:6",)).fetchone())
            courses.set_kindle(self.c, aid, False)
            self.assertFalse(areas.page(self.c, aid)["course"]["kindle"])
        # without a pace: the next lecture's readings, at once
        courses.set_pace(self.c, aid, {"clear": True})
        self.c.execute("DELETE FROM kv WHERE k LIKE ?", (courses.KINDLE + "%",))
        queued.clear()
        with mock.patch.object(kindlequeue, "queue_book", queue), mock.patch.object(kindlequeue, "on_device", lambda c: {"cal:9": {"state": "Kindle"}}):
            self.assertEqual(courses.set_kindle(self.c, aid, True), [])                  # lecture 2 is next; Crito is on the Kindle already
            self.assertEqual(queued, [])
            self.assertTrue(self.c.execute("SELECT 1 FROM kv WHERE k = ?", (courses.KINDLE + aid + ":cal:9",)).fetchone())

    def test_when_a_lecture_was_watched_is_kept(self):
        aid = self.add()["area"]
        lid = areas.page(self.c, aid)["course"]["lectures"][0]["id"]

        class Asked:
            def __init__(self, pct):
                self.pct = pct

            async def json(self):
                return {"pct": self.pct}
        asyncio.run(app.put_doc_progress(lid, Asked(40), self.c))
        self.assertIsNone(self.c.execute("SELECT v FROM kv WHERE k = ?", (courses.DONE + lid,)).fetchone())
        asyncio.run(app.put_doc_progress(lid, Asked(100), self.c))
        when = float(self.c.execute("SELECT v FROM kv WHERE k = ?", (courses.DONE + lid,)).fetchone()[0])
        self.assertLess(abs(when - time.time()), 5)

    def test_not_a_course_folder(self):
        with self.assertRaises(ValueError):
            courses.add(self.c, "Peterson Academy")                       # no videos right in it
        with self.assertRaises(ValueError):
            courses.add(self.c, "../state")

    def test_lectures_stay_off_the_librarys_rows(self):
        self.add()
        self.c.execute("INSERT INTO docs (id, kind, where_, status, title, duration, added) VALUES ('kk:9', 'video', 'library', 'later', 'A long talk', 3600, strftime('%s','now'))")
        with mock.patch.object(home.ebooks, "readable_ids", lambda *a, **k: set(), create=True):
            h = home.shelves(self.c, config.load_settings())
        self.assertEqual([c["id"] for c in h["long"]], ["kk:9"])
        self.assertEqual([c["id"] for c in h["recent"]], ["kk:9"])

    def test_learns_buttons_each_have_one_job(self):
        """learn.js's clicks are one chain of `else if (d.ln === …)`: a name that's in two of its branches
        only ever reaches the first (the Plan's Remove once cleared the pace instead)."""
        import re
        js = (HERE.parent / "web" / "learn.js").read_text()
        seen = {}
        for n, line in enumerate(js.splitlines(), 1):
            m = re.match(r"    (?:else )?if \(", line)                  # (a branch of the chain, by its indent)
            if not m:
                continue
            depth, end = 1, m.end()
            while depth and end < len(line):
                depth += {"(": 1, ")": -1}.get(line[end], 0)
                end += 1
            for name in re.findall(r"d\.ln === '(\w+)'", line[m.end():end]):
                seen.setdefault(name, []).append(n)
        self.assertGreater(len(seen), 20)
        self.assertEqual({k: v for k, v in seen.items() if len(v) > 1}, {})
        self.assertIn('data-ln="pnone"', js)                             # the pace sheet's No pace
        # Courses has a page of its own, and a card's move sends the whole order
        self.assertIn("id && id !== 'courses' ? area(", js)
        self.assertEqual(js.count("ids: orderWith("), 2)

    def test_moving_one_pages_cards_keeps_the_others(self):
        a = areas.create(self.c, "DnD")
        k = self.add()["area"]
        b = areas.create(self.c, "Hebrew")
        self.assertEqual([x["id"] for x in areas.list_areas(self.c)], [a, k, b])
        self.assertEqual([x["course"] for x in areas.list_areas(self.c)], [False, True, False])
        areas.reorder(self.c, [b, k, a])                                 # Areas' two cards changed places; the course is where it was
        self.assertEqual([x["id"] for x in areas.list_areas(self.c)], [b, k, a])

    def test_what_daf_keeps_about_a_course(self):
        """A course without .nfo files or a reading list: Daf's own course.json gives its lectures' titles and
        abouts, its code, its reading list (in place of the folder's) and its poster; the folder is never written."""
        folder = "Peterson Academy/Someone/Another Course"
        d = self.root / folder
        (d / "1 One.mp4").rename(d / "1 One - Another Course Peterson Academy.mp4")
        (d / "2 Two - Another Course Peterson Academy.mp4").write_bytes(b"\x00")
        (d / "Recomended Reading.txt").write_text("Some Book by A. Writer\n")
        extra = Path(self.tmp.name) / "extra"
        kept = extra / folder
        kept.mkdir(parents=True)
        before = sorted(x.name for x in d.iterdir())
        with mock.patch.object(config, "COURSE_EXTRA", extra):
            r = courses.add(self.c, folder)                                 # (no course.json yet: the folder's own list, misspelt name and all)
            k = areas.page(self.c, r["area"])["course"]
            self.assertEqual([(x["title"], x["by"]) for x in k["readings"]], [("Some Book", "A. Writer")])
            self.assertEqual(k["lectures"][0]["title"], "1. One - Another Course Peterson Academy")
            self.assertIsNone(lectures.poster_of(self.c, k["lectures"][0]["id"]))
            (kept / "course.json").write_text(json.dumps({
                "title": "Another Course, Its Real Name", "code": "PSYC 999", "url": "https://example.org/another-course", "about": "What the course is.",
                "exam": {"minutes": 40, "questions": 46},
                "lectures": [{"n": 1, "title": "One", "about": "The first."}, {"n": 2, "title": "Two", "about": "The second."}],
                "readings": ['Kant, Groundwork of the Metaphysics of Morals - Lecture 2',
                             'Someone, "A Paper," in A Journal (2020) - https://doi.org/10.1/x']}))
            (kept / "poster.jpg").write_bytes(b"\xff\xd8\xff")
            courses.add(self.c, folder)                                      # Read again
            k = areas.page(self.c, r["area"])["course"]
        self.assertEqual([(x["title"], x["about"]) for x in k["lectures"]], [("1. One", "The first."), ("2. Two", "The second.")])
        self.assertEqual(self.c.execute("SELECT source FROM docs WHERE id = ?", (k["lectures"][0]["id"],)).fetchone()[0], "Another Course, Its Real Name")
        self.assertEqual((k["code"], k["about"], k["url"], k["exam"]["questions"]), ("PSYC 999", "What the course is.", "https://example.org/another-course", 46))
        self.assertEqual([(x["title"], x["note"], x["url"], x["find"]) for x in k["readings"]],
                         [("Groundwork of the Metaphysics of Morals", "Lecture 2", "", "Groundwork of the Metaphysics of Morals Kant"),
                          ("A Paper", "", "https://doi.org/10.1/x", "")])
        with mock.patch.object(config, "COURSE_EXTRA", extra):
            self.assertEqual(lectures.poster_of(self.c, k["lectures"][0]["id"]), (kept / "poster.jpg").resolve())
            self.assertEqual(lectures.extra("../../etc"), {})                 # (never outside its own folder)
        self.assertEqual(sorted(x.name for x in d.iterdir()), before)

    def test_a_transcript_daf_keeps(self):
        """A lecture with no subtitles beside it reads the transcript tools/lecture_whisper.py kept for it."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("lw", HERE.parent / "tools" / "lecture_whisper.py")
        lw = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(lw)
        folder = "Peterson Academy/Someone/Another Course"
        video = self.root / folder / "1 One.mp4"
        extra = Path(self.tmp.name) / "extra"
        with mock.patch.object(config, "COURSE_EXTRA", extra):
            self.assertEqual(lectures._subtitles(video), "")
            out = lectures.kept_srt(video)
            self.assertEqual(out, (extra / folder / "1 One.en.srt").resolve())
            out.parent.mkdir(parents=True)
            out.write_text(lw.srt([{"start_ms": 0, "end_ms": 4200, "text": " Good evening. "}, {"start_ms": 4200, "end_ms": 3_725_010, "text": "Kant."}]))
            self.assertEqual(lectures._subtitles(video), "1\n00:00:00,000 --> 00:00:04,200\nGood evening.\n\n2\n00:00:04,200 --> 01:02:05,010\nKant.\n\n")
            courses.add(self.c, folder)
            did = lectures.doc_id(folder + "/1 One.mp4")
            blocks = json.loads(self.c.execute("SELECT blocks FROM doc_content WHERE id = ?", (did,)).fetchone()[0])
            self.assertIn("Good evening.", json.dumps(blocks))


if __name__ == "__main__":
    unittest.main()
