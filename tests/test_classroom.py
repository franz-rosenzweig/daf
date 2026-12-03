"""A course as a classroom (daf/classroom.py): study notes, homework, answers checked, papers, the final,
flashcards from a lecture's terms, and what the Syllabus shows. The model is a stand-in here."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).parent
os.environ.setdefault("DAF_STATE", str(HERE / "state-unused"))

from daf import classroom, config, courses, db, edition_audio, lectures  # noqa: E402

SRT = ("1\n00:00:00,000 --> 00:00:20,000\nToday, Kant and the good will.\n\n2\n00:05:00,000 --> 00:05:30,000\nOnly a good will is good.\n\n"
       "3\n00:10:00,000 --> 00:10:30,000\nDuty, not inclination, gives an act its worth.\n\n")


class Classroom(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "lectures"
        d = self.root / "Peterson Academy" / "Dr. Hicks" / "Ethics"
        d.mkdir(parents=True)
        for name in ("1 Locke", "2 Kant", "3 Kierkegaard", "4 Mill"):
            (d / (name + ".mp4")).write_bytes(b"\x00")
        (d / "2 Kant.en.srt").write_text(SRT)
        (d / "1 Locke.en.srt").write_text(SRT.replace("Kant", "Locke"))
        self.p = [mock.patch.object(config, "STATE", base / "state"), mock.patch.object(config, "DB_PATH", base / "state" / "daf.db"),
                  mock.patch.object(config, "LECTURES", str(self.root)), mock.patch.object(config, "JELLYFIN", ""),
                  mock.patch.object(config, "COURSE_EXTRA", base / "extra"), mock.patch.object(lectures, "probe", lambda p: ([], 3600))]
        for p in self.p:
            p.start()
        self.c = db.connect()
        self.aid = courses.add(self.c, "Peterson Academy/Dr. Hicks/Ethics")["area"]
        self.c.commit()
        self.asked = []

    def tearDown(self):
        self.c.close()
        for p in self.p:
            p.stop()
        self.tmp.cleanup()

    def model(self, *answers):
        it = iter(answers)

        def run(text, timeout=0):
            self.asked.append(text)
            return json.dumps(next(it))
        return run

    def test_study_notes_from_the_transcript(self):
        run = self.model({"ideas": [{"text": "Only a good will is good without qualification.", "t": 300}, {"text": "", "t": 1}],
                          "terms": [{"term": "Good will", "def": "willing what duty requires", "t": 2}, {"term": "Maxim", "def": "", "t": 9}]})
        w = classroom.make_now(self.c, self.aid, "L2:notes", run=run)
        self.assertEqual(w["data"], {"ideas": [{"text": "Only a good will is good without qualification.", "t": 300}],
                                     "terms": [{"term": "Good will", "def": "willing what duty requires", "t": 2}]})
        self.assertIn("(t:600) Duty, not inclination", self.asked[0])
        self.assertIn("Lecture 2: Kant", self.asked[0])
        with self.assertRaises(ValueError):
            classroom.make_start(self.c, self.aid, "L3:notes")          # no transcript yet
        with self.assertRaises(KeyError):
            classroom.check_key("../x")

    def test_homework_quiz_and_a_checked_answer(self):
        quiz = [{"q": f"Q{i}", "options": ["a", "b", "c", "d"], "answer": i % 4, "why": "because", "t": 300} for i in range(6)]
        run = self.model({"questions": [{"q": "Why the good will?", "t": 600}, {"q": "Shopkeeper?", "t": 5000}, {"q": "Your rule?"}],
                          "quiz": quiz + [{"q": "bad", "options": ["a"], "answer": 0}]})
        w = classroom.make_now(self.c, self.aid, "L2:homework", run=run)
        self.assertEqual([q["t"] for q in w["data"]["questions"]], [600, None, None])   # (past the end: no moment)
        self.assertEqual(len(w["data"]["quiz"]), 6)
        self.assertEqual(classroom.choose(self.c, self.aid, "L2:homework", 1, 3), {"right": 1, "why": "because", "t": 300, "chosen": 3})
        self.assertEqual(classroom.choose(self.c, self.aid, "L2:homework", 1, 1)["chosen"], 3)     # the first answer counts
        for i in range(6):
            classroom.choose(self.c, self.aid, "L2:homework", i, i % 4)
        w = classroom.answer(self.c, self.aid, "L2:homework", 0, "Everything else can be misused.",
                             run=self.model({"verdict": "good", "feedback": "You have it.", "t": 301}))
        mine = w["answers"]["q"]["0"]
        self.assertEqual((mine["state"], mine["verdict"], mine["feedback"], mine["t"]), ("checked", "good", "You have it.", 301))
        self.assertIn("(t:600) Duty", self.asked[-1])                 # the lecture around the question's moment
        self.assertNotIn("(t:0)", self.asked[-1])
        s = classroom.summary(self.c, self.aid, classroom.course(self.c, self.aid)[1])
        self.assertEqual(s["lectures"][2]["homework"], {"answered": 1, "of": 3, "quiz": "5 of 6"})
        self.assertEqual((s["answers"], s["quizzes"], s["paper_after"]), ("1 of 3", "83%", [2, 4]))

    def test_a_new_quiz_keeps_the_questions(self):
        quiz = [{"q": f"Q{i}", "options": ["a", "b", "c", "d"], "answer": 0, "why": "", "t": 1} for i in range(6)]
        classroom.make_now(self.c, self.aid, "L2:homework", run=self.model({"questions": [{"q": "Why?", "t": 1}], "quiz": quiz}))
        classroom.choose(self.c, self.aid, "L2:homework", 0, 0)
        w = classroom.new_quiz(self.c, self.aid, "L2:homework", run=self.model({"quiz": [dict(x, q="New " + x["q"]) for x in quiz]}))
        self.assertEqual((w["data"]["questions"][0]["q"], w["data"]["quiz"][0]["q"], w["answers"].get("quiz")), ("Why?", "New Q0", None))
        self.assertIn("- Q5", self.asked[-1])

    def test_flashcards_from_the_terms(self):
        classroom.make_now(self.c, self.aid, "L2:notes", run=self.model({"ideas": [{"text": "x", "t": 1}],
                                                                       "terms": [{"term": "Duty", "def": "what reason requires", "t": 610}]}))
        self.assertEqual(classroom.cards(self.c, {}, self.aid, 2), 1)
        self.assertEqual(classroom.cards(self.c, {}, self.aid, 2), 0)            # once
        card = self.c.execute("SELECT c.front, c.back, h.text, h.pos FROM cards c JOIN highlights h ON h.id = c.hl_id").fetchone()
        self.assertEqual((card["front"], card["back"], card["text"], json.loads(card["pos"])["t"]),
                         ("Duty", "what reason requires", "Duty, not inclination, gives an act its worth.", 600))
        self.assertEqual([x["t"] for x in classroom.mine(self.c, lectures.doc_id("Peterson Academy/Dr. Hicks/Ethics/2 Kant.mp4"))], [600])

    def test_a_paper_and_the_final(self):
        w = classroom.make_now(self.c, self.aid, "paper:1", run=self.model({"prompt": "Locke or Kant?", "words": 5000, "uses": [1, 2, 9]}))
        self.assertEqual(w["data"], {"prompt": "Locke or Kant?", "words": 800, "after": 2, "uses": [1, 2]})
        self.assertIn("1. Locke", self.asked[-1])
        self.assertNotIn("3. Kierkegaard", self.asked[-1])
        w = classroom.answer(self.c, self.aid, "paper:1", 0, "Kant, because…", run=self.model({"verdict": "almost", "feedback": "Use Locke too."}))
        self.assertEqual(w["answers"]["q"]["0"]["verdict"], "almost")
        quiz = [{"q": f"F{i}", "options": ["a", "b", "c", "d"], "answer": 2, "why": "", "lecture": 1 + i % 4} for i in range(20)]
        w = classroom.make_now(self.c, self.aid, "final", run=self.model({"quiz": quiz}))
        self.assertEqual(len(w["data"]["quiz"]), 18)                          # (3 a lecture and 6 more, for 4 lectures)
        self.assertEqual(w["data"]["quiz"][3]["lecture"], 4)

    def test_a_spoken_recap(self):
        made = []
        clock = iter(range(1000, 2000))

        def encode(pcm, out, title, chapters, artist=None):
            made.append((title, chapters))
            out.write_bytes(b"ID3")
        parts = {"parts": [{"lecture": 1, "text": "Where we are.\n\nLocke said the mind starts blank (t:40)."},
                           {"lecture": 2, "text": "Kant: only a good will is good."}, {"lecture": 9, "text": ""},
                           {"lecture": 2, "text": "So, the question we carry on with."}]}
        with mock.patch.object(edition_audio, "speak", lambda text, v, sp: b"\x01\x00" * edition_audio.RATE), \
                mock.patch.object(edition_audio, "encode", encode), mock.patch.object(classroom, "_now", lambda: next(clock)):
            w = classroom.make_now(self.c, self.aid, "listen:3", run=self.model(parts))
            first = classroom.audio_of(self.c, self.aid, "listen:3")
            classroom.make_now(self.c, self.aid, "listen:3", run=self.model(parts))
        d = w["data"]
        self.assertEqual([(p["lecture"], p["title"], len(p["lines"])) for p in d["parts"]], [(1, "1. Locke", 2), (2, "2. Kant", 2)])
        self.assertEqual(d["parts"][0]["lines"][1][2], "Locke said the mind starts blank.")        # (no times read out)
        self.assertEqual(made[0], ("Ethics: lectures 1 to 3", [{"start": p["start"], "end": p["end"], "title": p["title"]} for p in d["parts"]]))
        self.assertIn("(t:600) Duty", self.asked[0])                        # the latest lecture with a transcript, in full
        self.assertIn("Lecture 3. Kierkegaard", self.asked[0])
        self.assertFalse(first.exists())                                     # made again: the old recording goes
        self.assertTrue(classroom.audio_of(self.c, self.aid, "listen:3").exists())
        with self.assertRaises(KeyError):
            classroom.audio_of(self.c, self.aid, "timeline")

    def test_a_timeline_in_order(self):
        w = classroom.make_now(self.c, self.aid, "timeline", run=self.model({"events": [
            {"year": 1785, "when": "1785", "who": "Kant's Groundwork", "what": "Duty as the test.", "lecture": 2},
            {"year": "1689", "who": "Locke", "what": "The blank slate.", "lecture": 1},
            {"year": -350, "when": "c. 350 BC", "who": "Aristotle", "what": "Virtue as habit.", "lecture": 9},
            {"when": "someday", "who": "No year", "what": "x"}]}))
        self.assertEqual([(e["when"], e["who"], e["lecture"]) for e in w["data"]["events"]],
                         [("c. 350 BC", "Aristotle", None), ("1689", "Locke", 1), ("1785", "Kant's Groundwork", 2)])

    def test_two_lectures_compared(self):
        w = classroom.make_now(self.c, self.aid, "compare:1-2", run=self.model({
            "a": {"name": "Locke", "line": "Experience makes the mind."}, "b": {"line": "Reason gives the law."},
            "rows": [{"point": "Where does the moral law come from?", "a": "From God and nature.", "b": "From reason itself.", "ta": 12, "tb": 9000},
                     {"point": "What counts?", "a": "Consequences, partly.", "b": "The will.", "ta": None, "tb": 600}, {"point": "Half", "a": "only a"}],
            "agree": "Both trust reason.", "differ": "Kant leaves out consequences."}))
        d = w["data"]
        self.assertEqual((d["a"]["name"], d["b"]["name"], d["b"]["n"]), ("Locke", "Kant", 2))
        self.assertEqual([(r["ta"], r["tb"]) for r in d["rows"]], [(12, None), (None, 600)])          # (past the end: no moment)
        self.assertIn("A. Lecture 1: Locke", self.asked[0])
        self.assertIn("B. Lecture 2: Kant", self.asked[0])
        with self.assertRaises(ValueError):
            classroom.make_start(self.c, self.aid, "compare:3-4")             # nothing to go on yet
        for bad in ("compare:2-2", "compare:2-1", "listen:", "timeline:1"):
            with self.assertRaises(KeyError):
                classroom.check_key(bad)

    def test_a_readings_lectures(self):
        n = courses.lecture_numbers
        self.assertEqual((n("Lecture 2"), n("Lectures 5 and 6"), n("Lectures 1–3"), n("lectures 1, 4"), n("from Part One"), n("")),
                         ([2], [5, 6], [1, 2, 3], [1, 4], [], []))


if __name__ == "__main__":
    unittest.main()
