"""Something hopeful (daf/hopeful.py): the day's entries from On This Day and the one picked, the piece written from it
with or without the model, the Feed document it becomes, the model naming hopeful news beside its pick (edition.pick_ai),
and the morning ride's line. Every entry and headline here is made up; nothing goes to Wikipedia or the model.

Run: .venv/bin/python -m unittest discover tests
"""
import datetime
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("DAF_STATE", str(HERE / "state-unused"))

from daf import ai, db, edition, hopeful, ride  # noqa: E402

DAY = datetime.date(2026, 3, 18)


def page(title, extract, thumb=""):
    return {"title": title, "normalizedtitle": title.replace("_", " "), "extract": extract,
            "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/" + title}}, "thumbnail": {"source": thumb} if thumb else None}


FEED = {
    "selected": [
        {"year": 1901, "text": "A flood in Riverton destroyed the old mill.", "pages": [page("Riverton_flood", "A flood destroyed the mill.")]},
        {"year": 1937, "text": "The Harbour Library, founded by Ada Lund, opened its doors free to every reader in the town.",
         "pages": [page("Town", "A town by the sea."), page("Harbour_Library", "The Harbour Library is a free public library founded in 1937 by Ada Lund.", "https://upload.example/h.jpg")]},
    ],
    "events": [{"year": 1950, "text": "A battle was fought at the ford.", "pages": [page("Ford_battle", "A battle.")]}],
    "births": [{"year": 1912, "text": "Mira Holm, engineer who built the first clean-water pumps for the valley (d. 1990)",
                "pages": [page("Mira_Holm", "Mira Holm was an engineer who built the valley's first clean-water pumps.")]}],
}


def fresh_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(db.SCHEMA)
    for table, col, decl in db.MIGRATIONS:
        if col not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
    return conn


class Entries(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        for p in (mock.patch.object(hopeful, "CACHE", Path(t.name) / "hopeful"), mock.patch.object(hopeful, "_get", return_value=FEED)):
            p.start()
            self.addCleanup(p.stop)

    def test_entries_and_the_pick_by_words(self):
        es = hopeful.entries(DAY)
        self.assertEqual([e["title"] for e in es], ["Riverton_flood", "Harbour_Library", "Ford_battle", "Mira_Holm"])   # the page the text names
        self.assertTrue((hopeful.CACHE / "03-18.json").exists())
        self.assertEqual(hopeful.score(es[0]), -1.0)                    # a flood is never hopeful
        self.assertEqual(hopeful.pick(es, use_ai=False)["title"], "Harbour_Library")
        self.assertIsNone(hopeful.pick([es[0], es[2]], use_ai=False))  # nothing hopeful today: no piece

    def test_the_note_without_the_model(self):
        n = hopeful.note(DAY, use_ai=False)
        self.assertEqual((n["id"], n["section"], n["why"], n["source"]), ("hope:2026-03-18", "Something hopeful", "This day in 1937", hopeful.SOURCE))
        self.assertEqual(n["paragraphs"], ["The Harbour Library is a free public library founded in 1937 by Ada Lund."])
        self.assertEqual((n["title"], n["thumb"], n["how"]), ("Harbour Library", "https://upload.example/h.jpg", "summary"))

    def test_the_note_by_the_model(self):
        answers = iter([json.dumps({"pick": 1}),                       # the flood and the battle are left out before it sees them: 1 is Mira Holm
                        json.dumps({"title": "Clean water for the valley", "text": "Mira Holm built pumps. " * 15 + "\n\nThe valley drank."})])
        with mock.patch.object(ai, "run", side_effect=lambda *a, **k: next(answers)), mock.patch.object(hopeful, "intro", return_value="Mira Holm was an engineer."):
            n = hopeful.note(DAY, use_ai=True)
        self.assertEqual((n["title"], n["why"], n["how"]), ("Clean water for the valley", "Born this day in 1912", "model"))
        self.assertEqual(len(n["paragraphs"]), 2)

    def test_the_document_and_its_text(self):
        n = hopeful.note(DAY, use_ai=False)
        conn = fresh_db()
        hopeful.materialize(conn, n)
        r = conn.execute("SELECT kind, where_, status, source, url FROM docs WHERE id = ?", (n["id"],)).fetchone()
        self.assertEqual(tuple(r), ("article", "feed", "unseen", hopeful.SOURCE, "https://en.wikipedia.org/wiki/Harbour_Library"))
        self.assertIn("Ada Lund", hopeful.text_of(conn, {"id": n["id"]}))
        self.assertEqual(hopeful.text_of(conn, {"id": "fr:1", "summary": "A dek."}), "A dek.")


class Edition(unittest.TestCase):
    def test_setting(self):
        self.assertEqual(edition.settings({})["hopeful"], 1)
        self.assertEqual(edition.settings({"edition": {"hopeful": 5}})["hopeful"], 1)
        self.assertEqual(edition.settings({"edition": {"hopeful": 0}})["hopeful"], 0)

    def test_the_model_names_hopeful_news(self):
        short = [{"id": f"fr:{i}", "kind": "article", "source": f"Source {i}", "minutes": 5, "title": f"Title {i}", "summary": "", "score": 1.0 - i / 10,
                  "facts": {}, "topic": ""} for i in range(6)]
        prof = {"topics": [], "sources": {}, "words": {}, "recent": [], "down": []}
        e = dict(edition.settings({}), pieces=3, desks=[], wildcard=0)
        prompts = []
        def run(text, **k):
            prompts.append(text)
            return json.dumps({"pieces": [{"id": "fr:0", "section": "Ideas", "why": "a"}, {"id": "fr:1", "section": "Ideas", "why": "b"},
                                          {"id": "fr:2", "section": "Craft", "why": "c"}], "hopeful": {"id": "fr:4", "why": "A river comes back."}})
        with mock.patch.object(ai, "run", side_effect=run):
            hope = {}
            chosen = edition.pick_ai(short, prof, e, None, hope=hope)
            self.assertEqual([c["id"] for c in chosen], ["fr:0", "fr:1", "fr:2"])
            self.assertEqual((hope["c"]["id"], hope["why"]), ("fr:4", "A river comes back."))
            self.assertIn('"hopeful"', prompts[-1])
            edition.pick_ai(short, prof, e, None)                        # off: not asked for
            self.assertNotIn('"hopeful"', prompts[-1])
        h = hopeful.from_news(hope["c"], hope["why"])
        self.assertEqual((h["section"], h["why"]), ("Something hopeful", "A river comes back"))


class Ride(unittest.TestCase):
    def test_the_hosts_line_and_its_chapter(self):
        facts = {"date": "Wednesday, 18 March", "parts": [], "paper": [], "hopeful": {"title": "Clean water for the valley.", "text": "One. Two. Three. Four."}}
        lines = ride.fallback_lines(facts, ["open", "hopeful", "close"])
        self.assertEqual(lines["hopeful"], "Something hopeful. Clean water for the valley. One. Two. Three.")
        plan = ride.plan_of(["open", "hopeful", "close"], {}, lines, [])
        self.assertEqual([(p[0], p[2]) for p in plan], [("host", "Good morning"), ("host", "Something hopeful"), ("host", None)])
        self.assertEqual(ride.plan_of(["hopeful"], {}, dict(lines, hopeful=""), []), [])      # no piece today: no line
        self.assertIn("hopeful", ride.settings({"edition": {"ride": {"program": ["open", "hopeful", "close"]}}})["program"])


if __name__ == "__main__":
    unittest.main()
