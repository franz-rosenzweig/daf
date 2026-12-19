"""Manga volumes marked read or unread by hand (daf/manga.py mark), with Komga stood in for."""
import os
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).parent
os.environ.setdefault("DAF_STATE", str(HERE / "state-unused"))   # importing daf never touches the real state

from daf import manga  # noqa: E402

ACCTS = ("http://komga", {manga.WRITER: "k1", "other@x": "k2"})


class Mark(unittest.TestCase):
    def setUp(self):
        self.lib = {"series": {}, "books": {"b1": {"id": "b1", "pages": 180, "page": 40, "completed": False, "at": None},
                                            "b2": {"id": "b2", "pages": 200, "page": 200, "completed": True, "at": "2026-12-01T00:00:00Z"}}}
        manga._lib.update(data=self.lib, at=9e12)

    def tearDown(self):
        manga._lib.update(data=None, at=0)

    def test_read_is_the_kindles_finished(self):
        with mock.patch.object(manga, "_conf", return_value=ACCTS), mock.patch.object(manga, "_req") as req:
            self.assertEqual(manga.mark(["b1", "b1"], True), 1)
        req.assert_called_once_with("/api/v1/books/b1/read-progress", method="PATCH", body={"completed": True})
        self.assertEqual((self.lib["books"]["b1"]["completed"], self.lib["books"]["b1"]["page"]), (True, 180))

    def test_unread_clears_every_account(self):
        with mock.patch.object(manga, "_conf", return_value=ACCTS), mock.patch.object(manga, "_req") as req:
            manga.mark(["b2"], False)
        self.assertEqual([c.args[1] for c in req.call_args_list], [manga.WRITER, "other@x"])
        self.assertTrue(all(c.kwargs["method"] == "DELETE" for c in req.call_args_list))
        self.assertEqual((self.lib["books"]["b2"]["completed"], self.lib["books"]["b2"]["page"]), (False, 0))

    def test_one_account_refusing_is_fine_all_isnt(self):
        def one(path, who=None, **k):
            if who == "other@x":
                raise manga.MangaError("Komga said 404")
        with mock.patch.object(manga, "_conf", return_value=ACCTS), mock.patch.object(manga, "_req", side_effect=one):
            manga.mark(["b2"], False)
        with mock.patch.object(manga, "_conf", return_value=ACCTS), \
                mock.patch.object(manga, "_req", side_effect=manga.MangaError("Komga didn't answer")), self.assertRaises(manga.MangaError):
            manga.mark(["b1"], False)

    def test_nothing_asked_nothing_sent(self):
        with mock.patch.object(manga, "_req") as req:
            self.assertEqual(manga.mark([], True), 0)
        req.assert_not_called()


if __name__ == "__main__":
    unittest.main()
