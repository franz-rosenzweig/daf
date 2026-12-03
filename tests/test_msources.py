"""Manga sources (daf/msources.py): what Daf decides itself, with the engine stood in for."""
import os
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).parent
os.environ.setdefault("DAF_STATE", str(HERE / "state-unused"))   # importing daf never touches the real state

from daf import msources as S  # noqa: E402


class Words(unittest.TestCase):
    def test_engine_errors_lose_their_java(self):
        self.assertEqual(S._tidy("java.lang.Exception: HTTP error 403\n\tat x.y"), "HTTP error 403")
        self.assertEqual(S._tidy("okhttp3.HttpException: java.io.IOException: timeout"), "timeout")

    def test_folder_names_like_the_engine(self):
        self.assertEqual(S._safe('Re:Zero? "Kara"'), "Re_Zero_ _Kara_")

    def test_reading_direction_from_genres(self):
        self.assertEqual(S.direction({"genre": ["Drama", "Manhwa"]}), "WEBTOON")
        self.assertEqual(S.direction({"genre": ["Superhero", "Comic"]}), "LEFT_TO_RIGHT")
        self.assertEqual(S.direction({"genre": ["Action"]}), "")


class Chapters(unittest.TestCase):
    def ch(self, i, read=False, page=0):
        return {"id": i, "name": f"Ch. {i}", "chapterNumber": float(i), "sourceOrder": i, "isRead": read, "isDownloaded": False,
                "lastPageRead": page, "pageCount": 20, "uploadDate": "1700000000000", "scanlator": None}

    def test_pages_count_from_one(self):
        self.assertEqual(S._chapter(self.ch(1, page=4))["page"], 5)
        self.assertEqual(S._chapter(self.ch(1))["page"], 0)

    def test_next_is_the_one_after_the_last_read(self):
        chs = [S._chapter(c) for c in [self.ch(1, True), self.ch(2, True), self.ch(3), self.ch(4)]]
        self.assertEqual(S._after_last_read(chs)["id"], 3)
        self.assertIsNone(S._after_last_read([S._chapter(self.ch(1, True))]))
        self.assertEqual(S._after_last_read([S._chapter(self.ch(1))])["id"], 1)

    def test_ids(self):
        self.assertEqual(S.chapter_id("src-42"), 42)
        with self.assertRaises(KeyError):
            S.chapter_id("0RHAE9GKX3D68")
        with self.assertRaises(KeyError):
            S._mid("src-x")


class FromTheKindle(unittest.TestCase):
    def test_a_chapter_finished_in_komga_is_read_here(self):
        lib = {"series": {"k1": {"folder": "Re_Zero", "src": True}, "k2": {"folder": "Re_Zero", "src": False}},
               "books": {"b1": {"series": "k1", "number": "12", "completed": True},
                         "b2": {"series": "k1", "number": "13", "completed": False},
                         "b3": {"series": "k2", "number": "14", "completed": True}}}       # a volume shelf with the same name: not ours
        unread = {"chapters": {"nodes": [{"id": 7, "chapterNumber": 12.0, "manga": {"id": 3, "title": "Re:Zero"}},
                                          {"id": 8, "chapterNumber": 13.0, "manga": {"id": 3, "title": "Re:Zero"}},
                                          {"id": 9, "chapterNumber": 14.0, "manga": {"id": 3, "title": "Re:Zero"}}]}}
        with mock.patch("daf.manga.library", return_value=lib), mock.patch.object(S, "gql", return_value=unread), \
                mock.patch.object(S, "mark") as mark, mock.patch.object(S, "to_anilist") as al:
            self.assertEqual(S.from_komga(), 1)
        mark.assert_called_once_with([7], True)
        al.assert_called_once_with(3)


class AniList(unittest.TestCase):
    def test_a_series_only_tried_out_stays_off_anilist(self):
        with mock.patch.object(S, "_token", return_value="t"), mock.patch.object(S, "_links", return_value={}), \
                mock.patch("daf.db.session"), mock.patch.object(S, "gql", return_value={"manga": {"inLibrary": False}}) as g, \
                mock.patch("daf.anilist._gql") as al:
            self.assertIsNone(S.to_anilist(3))
        self.assertEqual(g.call_count, 1)
        al.assert_not_called()


class Langs(unittest.TestCase):
    def test_languages_and_18_plus(self):
        p = {"langs": ["en", "all"], "nsfw": False}
        self.assertTrue(S._allowed(p, "en", "SAFE"))
        self.assertTrue(S._allowed(p, "all", "MIXED"))
        self.assertFalse(S._allowed(p, "fr", "SAFE"))
        self.assertFalse(S._allowed(p, "en", "NSFW"))
        self.assertTrue(S._allowed({**p, "nsfw": True}, "en", "NSFW"))


if __name__ == "__main__":
    unittest.main()
