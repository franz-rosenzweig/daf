"""A course in Learn (daf/courses.py): a folder of lectures becomes an area with its lectures in
order and the books of its reading list; its page says how far along it is and what's next."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).parent
os.environ.setdefault("DAF_STATE", str(HERE / "state-unused"))   # importing daf never touches the real state

from daf import areaagent, areas, config, courses, db, home, lectures  # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
