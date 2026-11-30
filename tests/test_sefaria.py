"""Sefaria's library in Daf (daf/sefaria.py), with Sefaria's answers made up: the contents, a book's
chapters, a chapter as verse blocks, the cache, a verse's links and the vault note's references."""
import json
import os
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("DAF_STATE", str(Path(__file__).parent / "state-unused"))   # importing daf never touches the real state

from daf import db, sefaria, torah, vaultnotes  # noqa: E402


def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(db.SCHEMA)
    for table, col, decl in db.MIGRATIONS:
        if col not in {r[1] for r in c.execute(f"PRAGMA table_info({table})")}:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
    c.executescript(db.TRIGGERS)
    return c


INDEX = [{"category": "Tanakh", "heCategory": "תנ\"ך", "enDesc": "long", "contents": [
    {"category": "Torah", "heCategory": "תורה", "contents": [{"title": "Genesis", "heTitle": "בראשית", "order": 1}, {"title": "Exodus", "heTitle": "שמות"}]},
    {"title": "A Loose Book", "heTitle": "ספר"}]},
    {"category": "Talmud", "heCategory": "תלמוד", "contents": [{"category": "Bavli", "contents": [{"title": "Berakhot", "heTitle": "ברכות"}]}]}]

GEN1 = {"ref": "Genesis 1", "heRef": "בראשית א׳", "sections": ["1"], "textDepth": 2, "book": "Genesis", "indexTitle": "Genesis",
        "heIndexTitle": "בראשית", "next": "Genesis 2", "prev": None, "primary_category": "Tanakh", "categories": ["Tanakh", "Torah"],
        "versions": [
            {"language": "he", "versionTitle": "Miqra", "license": "CC-BY-SA",
             "text": ["<big>בְּ</big>רֵאשִׁ֖ית בָּרָ֣א", "וְהָאָ֗רֶץ הָיְתָ֥ה {פ}", "וַיֹּ֥אמֶר אֱלֹהִ֖ים"]},
            {"language": "en", "versionTitle": "JPS", "license": "CC-BY-NC",
             "text": ["When G<small>OD</small> began<sup class=\"footnote-marker\">a</sup><i class=\"footnote\">Or “In the beginning”</i>",
                      "the earth being <b>unformed", ""]}]}

RASHI1 = {"ref": "Rashi on Genesis 1", "heRef": "רש\"י על בראשית א׳", "sections": ["1"], "textDepth": 3, "book": "Rashi on Genesis",
          "indexTitle": "Rashi on Genesis", "next": "Rashi on Genesis 2:2", "prev": None, "primary_category": "Commentary",
          "categories": ["Tanakh", "Rishonim on Tanakh", "Rashi", "Torah"],
          "versions": [{"language": "he", "versionTitle": "Rosenbaum", "text": [["<b>בראשית.</b> אמר", "<b>ברא</b> שני"], [], ["<b>ויאמר</b> שלישי"]]}]}

HAGGADAH = {"ref": "Pesach Haggadah, Kadesh", "heRef": "הגדה של פסח, קדש", "sections": [], "textDepth": 1, "book": "Pesach Haggadah, Kadesh",
            "indexTitle": "Pesach Haggadah", "next": "Pesach Haggadah, Urchatz", "prev": None, "categories": ["Liturgy", "Haggadah"],
            "versions": [{"language": "he", "versionTitle": "PD", "text": ["<small>מוזגים</small>", "קַדֵּשׁ"]},
                         {"language": "en", "versionTitle": "Koren", "text": ["<i>The first cup", "KADESH"]}]}


class Fake:
    """Sefaria's API, by path. Counts the calls, so a test can see what came from the cache."""
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, url):
        path = url[len(sefaria.API):]
        self.calls.append(path)
        for k, v in self.answers.items():
            if path.startswith(k):
                if isinstance(v, Exception):
                    raise v
                return json.loads(json.dumps(v))
        return {"error": "Could not find title in reference"}


class Text(unittest.TestCase):
    def test_inline_keeps_bold_drops_footnotes_and_balances(self):
        self.assertEqual(sefaria.inline('When G<small>OD</small> began<sup class="footnote-marker">a</sup><i class="footnote">x</i>'), "When G<small>OD</small> began")
        self.assertEqual(sefaria.inline("<b>open <span class='x'>and</span> &amp; <script>no</script>"), "<b>open and &amp; no</b>")
        self.assertEqual(sefaria.inline("stray</i> <B>loud</B>"), "stray <b>loud</b>")
        self.assertEqual(sefaria.inline("<b>א <i>ב</b> ג</i>"), "<b>א <i>ב</i></b> ג")
        he = sefaria.inline("בָּרָ֣א־שָׁ֑ם {פ}", he=True)
        self.assertEqual(he, "בָּרָא-שָׁם")                  # nikud kept, cantillation and the paragraph mark gone
        self.assertNotIn("<", sefaria.inline("&lt;img src=x onerror=alert(1)&gt;"))

    def test_units(self):
        self.assertEqual(sefaria.unit_of({"book": "Genesis", "sections": ["1", "3"], "textDepth": 2}), "Genesis 1")
        self.assertEqual(sefaria.unit_of({"book": "Berakhot", "sections": ["2a"], "textDepth": 2}), "Berakhot 2a")
        self.assertEqual(sefaria.unit_of({"book": "Rashi on Genesis", "sections": ["1", "3"], "textDepth": 3}), "Rashi on Genesis 1")
        self.assertEqual(sefaria.unit_of({"book": "Pesach Haggadah, Kadesh", "sections": [], "textDepth": 1}), "Pesach Haggadah, Kadesh")
        self.assertEqual(sefaria.unit_of({"book": "Genesis", "sections": [], "textDepth": 2, "firstAvailableSectionRef": "Genesis 1"}), "Genesis 1")
        self.assertEqual(sefaria.to_unit("Rashi on Genesis 2:2"), "Rashi on Genesis 2")
        self.assertEqual(sefaria.to_unit("Berakhot 2b"), "Berakhot 2b")
        self.assertEqual(sefaria.to_unit("Siddur Ashkenaz, Shabbat, Psalm 95"), "Siddur Ashkenaz, Shabbat, Psalm 95")
        self.assertEqual(sefaria.section_label(2, "Talmud"), "2a")
        self.assertEqual(sefaria.section_label(5, "Talmud"), "3b")
        self.assertEqual(sefaria.section_label(5, "Perek"), "6")

    def test_build_chapter(self):
        blocks, words, credit = sefaria.build(GEN1, "Genesis 1")
        self.assertEqual([b["ref"] for b in blocks], ["Genesis 1:1", "Genesis 1:2", "Genesis 1:3"])
        self.assertEqual([b["n"] for b in blocks], ["1", "2", "3"])
        self.assertEqual(blocks[0]["he"], "בְּרֵאשִׁית בָּרָא")
        self.assertEqual(blocks[0]["hh"], "<big>בְּ</big>רֵאשִׁית בָּרָא")
        self.assertEqual(blocks[0]["x"], "When GOD began")
        self.assertEqual(blocks[1]["h"], "the earth being <b>unformed</b>")
        self.assertNotIn("hh", blocks[1])                    # plain Hebrew needs no html of its own
        self.assertEqual(blocks[2]["h"], "")                 # no English: the Hebrew stands alone
        self.assertEqual(blocks[2]["x"], "וַיֹּאמֶר אֱלֹהִים")
        self.assertEqual([c["title"] for c in credit], ["Miqra", "JPS"])
        self.assertGreater(words, 4)

    def test_build_commentary_numbers_each_verse_once(self):
        blocks, _w, credit = sefaria.build(RASHI1, "Rashi on Genesis 1")
        self.assertEqual([b["ref"] for b in blocks], ["Rashi on Genesis 1:1:1", "Rashi on Genesis 1:1:2", "Rashi on Genesis 1:3:1"])
        self.assertEqual([b["n"] for b in blocks], ["1:1", "1:2", "3:1"])          # every comment its own number
        self.assertTrue(all(b["h"] == "" for b in blocks))
        self.assertEqual(len(credit), 1)

    def test_build_node(self):
        blocks, _w, _c = sefaria.build(HAGGADAH, "Pesach Haggadah, Kadesh")
        self.assertEqual([b["ref"] for b in blocks], ["Pesach Haggadah, Kadesh 1", "Pesach Haggadah, Kadesh 2"])
        self.assertEqual(blocks[0]["hh"], "<small>מוזגים</small>")
        self.assertEqual(blocks[0]["h"], "<i>The first cup</i>")


class Library(unittest.TestCase):
    def setUp(self):
        self.c = conn()
        self.addCleanup(self.c.close)

    def test_contents_one_level_at_a_time_and_cached(self):
        fake = Fake({"/index": INDEX})
        with patch.object(torah, "_get", fake):
            top = sefaria.shelf(self.c, [])
            self.assertEqual([(x["c"], x["count"]) for x in top["items"]], [("Tanakh", 3), ("Talmud", 1)])
            self.assertEqual(top["recent"], [])
            t = sefaria.shelf(self.c, ["Tanakh"])
            self.assertEqual(t["path"], [{"c": "Tanakh", "he": "תנ\"ך"}])
            self.assertEqual(t["items"], [{"c": "Torah", "he": "תורה", "count": 2}, {"b": "A Loose Book", "he": "ספר"}])
            self.assertEqual(sefaria.shelf(self.c, ["Tanakh", "Torah"])["items"][0], {"b": "Genesis", "he": "בראשית"})
            with self.assertRaises(sefaria.NotFound):
                sefaria.shelf(self.c, ["Tanakh", "Nowhere"])
            self.assertEqual(sefaria.shelf(self.c, ["Talmud"])["path"], [{"c": "Talmud", "he": "תלמוד"}, {"c": "Bavli", "he": None}])   # one shelf inside: shown at once
        self.assertEqual(fake.calls, ["/index"])                 # fetched once, then kept
        self.assertNotIn("long", self.c.execute("SELECT v FROM sefaria_cache WHERE k = 'toc'").fetchone()[0])

    def test_old_copy_when_sefaria_is_down(self):
        with patch.object(torah, "_get", Fake({"/index": INDEX})):
            sefaria.toc(self.c)
        self.c.execute("UPDATE sefaria_cache SET at = 0")         # long past its two weeks
        with patch.object(torah, "_get", Fake({"/index": OSError("down")})):
            self.assertEqual(sefaria.toc(self.c)[0]["c"], "Tanakh")
        with patch.object(torah, "_get", Fake({"/index": OSError("down")})):
            other = conn()
            self.addCleanup(other.close)
            with self.assertRaises(OSError):
                sefaria.toc(other)                               # nothing kept, nothing to show

    def test_open_keeps_the_text_and_points_at_the_verse(self):
        verse = dict(GEN1, ref="Genesis 1:3", sections=["1", "3"])
        fake = Fake({"/v3/texts/Genesis%201%3A3": verse, "/v3/texts/Genesis%201": GEN1})
        with patch.object(torah, "_get", fake):
            r = sefaria.open_ref(self.c, "Genesis 1:3")
            self.assertEqual(r, {"id": "sef:Genesis_1", "at": 2})
            self.assertEqual(sefaria.open_ref(self.c, "Genesis 1"), {"id": "sef:Genesis_1", "at": None})
            self.assertEqual(sefaria.open_ref(self.c, "Genesis 1:2"), {"id": "sef:Genesis_1", "at": 1})
            self.assertEqual(sefaria.open_ref(self.c, "Genesis 1:2-3"), {"id": "sef:Genesis_1", "at": 1})
        self.assertEqual(len(fake.calls), 2)                      # the verse, then its chapter; the rest are Daf's own
        d = dict(self.c.execute("SELECT * FROM docs WHERE id = 'sef:Genesis_1'").fetchone())
        self.assertEqual((d["kind"], d["where_"], d["title"], d["author"], d["source"], d["category"]), ("torah", "torah", "Genesis 1", "בראשית א׳", "Sefaria", "Tanakh"))
        m = sefaria.meta(self.c, "sef:Genesis_1")
        self.assertEqual((m["ref"], m["book"], m["next"], m["prev"]), ("Genesis 1", "Genesis", "Genesis 2", None))
        # found by its words too (full-text search)
        self.assertEqual(self.c.execute("SELECT id FROM docs_fts WHERE docs_fts MATCH 'unformed'").fetchone()[0], "sef:Genesis_1")

    def test_open_a_commentary_and_a_missing_ref(self):
        with patch.object(torah, "_get", Fake({"/v3/texts/Rashi%20on%20Genesis%201": RASHI1})):
            sefaria.open_ref(self.c, "Rashi on Genesis 1")
            self.assertEqual(sefaria.meta(self.c, "sef:Rashi_on_Genesis_1")["next"], "Rashi on Genesis 2")
            with self.assertRaises(sefaria.NotFound):
                sefaria.open_ref(self.c, "Nothing 7")

    def test_the_parasha_gets_its_book(self):
        m = sefaria.meta(self.c, "sef:I_Samuel_20:18-42")
        self.assertEqual((m["book"], m["parasha"]), ("I Samuel", True))
        self.assertIsNone(sefaria.meta(self.c, "kk:1"))

    def test_library_chapters_stay_off_earlier_weeks(self):
        self.c.execute("INSERT INTO docs (id, kind, where_, status, title, author, source, published) VALUES "
                       "('sef:Genesis_6:9-11:32', 'torah', 'torah', 'inbox', 'Parashat Noach', 'Torah', 'Sefaria', 1)")
        with patch.object(torah, "_get", Fake({"/v3/texts/Genesis%201": GEN1})):
            sefaria.open_ref(self.c, "Genesis 1")
        self.c.execute("UPDATE docs SET opened = 5")
        with patch.object(torah, "ensure_week", return_value=[]), patch.object(torah, "calendar", return_value={}), \
             patch.object(torah, "divrei", return_value=([], [])):
            earlier = torah.shelf(self.c)["earlier"]
        self.assertEqual([d["id"] for d in earlier], ["sef:Genesis_6:9-11:32"])
        self.assertEqual([r["id"] for r in sefaria.recent(self.c)], ["sef:Genesis_1"])     # and the library's Recent has only its own

    def test_book_layouts(self):
        gen = {"title": "Genesis", "categories": ["Tanakh", "Torah"], "schema": {"nodeType": "JaggedArrayNode", "depth": 2, "addressTypes": ["Perek", "Pasuk"],
               "sectionNames": ["Chapter", "Verse"], "titles": [{"lang": "en", "text": "Genesis", "primary": True}, {"lang": "he", "text": "בראשית", "primary": True}]}}
        talmud = {"title": "Berakhot", "categories": ["Talmud"], "schema": {"nodeType": "JaggedArrayNode", "depth": 2, "addressTypes": ["Talmud", "Integer"],
                  "sectionNames": ["Daf", "Line"], "titles": []}}
        hag = {"title": "Pesach Haggadah", "categories": ["Liturgy"], "schema": {"titles": [{"lang": "he", "text": "הגדה", "primary": True}], "nodes": [
            {"nodeType": "JaggedArrayNode", "depth": 1, "titles": [{"lang": "en", "text": "Kadesh", "primary": True}, {"lang": "he", "text": "קדש", "primary": True}]},
            {"titles": [{"lang": "en", "text": "Magid", "primary": True}], "nodes": [
                {"nodeType": "JaggedArrayNode", "depth": 2, "addressTypes": ["Integer", "Integer"], "titles": [{"lang": "en", "text": "Dayenu", "primary": True}]}]},
            {"nodeType": "JaggedArrayNode", "depth": 2, "default": True, "key": "default", "addressTypes": ["Integer", "Integer"]}]}}
        fake = Fake({"/v2/raw/index/Genesis": gen, "/shape/Genesis": [{"title": "Genesis", "chapters": [31, 25, 0]}],
                     "/v2/raw/index/Berakhot": talmud, "/shape/Berakhot": [{"title": "Berakhot", "chapters": [0, 0, 14, 19, 15]}],
                     "/v2/raw/index/Pesach%20Haggadah": hag, "/shape/Pesach%20Haggadah": [{"isComplex": True, "chapters": [
                         {"title": "Pesach Haggadah, Kadesh", "chapters": 13}, {"title": "Pesach Haggadah, Magid, Dayenu", "chapters": [3, [0], 2]},
                         {"title": "Pesach Haggadah", "chapters": [4]}]}]})
        with patch.object(torah, "_get", fake):
            g = sefaria.book(self.c, "Genesis")
            self.assertEqual((g["he"], g["node"]["secs"], g["node"]["ref"], g["read"]), ("בראשית", ["1", "2"], "Genesis", {}))
            self.assertEqual(sefaria.book(self.c, "Berakhot")["node"]["secs"], ["2a", "2b", "3a"])
            h = sefaria.book(self.c, "Pesach Haggadah")["node"]
            self.assertEqual(h["kids"][0], {"t": "Kadesh", "he": "קדש", "ref": "Pesach Haggadah, Kadesh", "open": True})
            self.assertEqual(h["kids"][1]["kids"][0]["ref"], "Pesach Haggadah, Magid, Dayenu")
            self.assertEqual(h["kids"][1]["kids"][0]["secs"], ["1", "3"])
            self.assertEqual((h["kids"][2]["t"], h["kids"][2]["ref"], h["kids"][2]["secs"]), (None, "Pesach Haggadah", ["1"]))
            sefaria.book(self.c, "Genesis")
        self.assertEqual(fake.calls.count("/shape/Genesis"), 1)

    def test_links_by_category_best_known_first(self):
        raw = [{"ref": "Ramban on Genesis 1:3:1", "category": "Commentary", "collectiveTitle": {"en": "Ramban", "he": "רמב\"ן"}, "compDate": [1250]},
               {"ref": "Da'at Zekenim on Genesis 1:3:1", "category": "Commentary", "collectiveTitle": {"en": "Da'at Zekenim"}, "compDate": [1100]},
               {"ref": "Rashi on Genesis 1:3:2", "category": "Commentary", "collectiveTitle": {"en": "Rashi", "he": "רש\"י"}, "compDate": [1075]},
               {"ref": "Rashi on Genesis 1:3:10", "category": "Commentary", "collectiveTitle": {"en": "Rashi"}},
               {"ref": "Rashi on Genesis 1:3:2", "category": "Commentary", "collectiveTitle": {"en": "Rashi"}},
               {"ref": "Jastrow, אור", "category": "Reference", "index_title": "Jastrow"},
               {"ref": "Bereshit Rabbah 3:1", "category": "Midrash", "index_title": "Bereshit Rabbah"}, "junk"]
        with patch.object(torah, "_get", Fake({"/links/": raw})):
            r = sefaria.links(self.c, "Genesis 1:3")
        self.assertEqual([c["cat"] for c in r["cats"]], ["Commentary", "Midrash", "Reference"])
        com = r["cats"][0]
        self.assertEqual([b["t"] for b in com["books"]], ["Rashi", "Ramban", "Da'at Zekenim"])
        self.assertEqual([x[0] for x in com["books"][0]["refs"]], ["Rashi on Genesis 1:3:2", "Rashi on Genesis 1:3:10"])
        self.assertEqual(com["n"], 4)

    def test_empty_shelves_are_left_out(self):
        idx = [{"category": "Tanakh", "contents": [{"category": "Empty", "contents": [{"category": "Also empty", "contents": []}]},
                                                   {"title": "Genesis"}, {"title": "Exodus"}]}]
        with patch.object(torah, "_get", Fake({"/index": idx})):
            self.assertEqual([x.get("c") or x.get("b") for x in sefaria.shelf(self.c, ["Tanakh"])["items"]], ["Genesis", "Exodus"])

    def test_find(self):
        name = {"is_ref": True, "is_section": True, "ref": "Psalms 23", "completion_objects": [
            {"title": "Psalms", "type": "ref", "key": "Psalms"}, {"title": "psalms", "type": "Topic", "key": "psalms"},
            {"title": "Rashi", "type": "TocCategory", "key": ["Tanakh", "Rishonim on Tanakh", "Rashi"]}]}
        with patch.object(torah, "_get", Fake({"/name/": name})):
            r = sefaria.find(self.c, "  Psalms 23 ")
        self.assertEqual(r["ref"], "Psalms 23")
        self.assertEqual(r["hits"], [{"t": "Psalms", "ref": "Psalms"}, {"t": "Rashi", "path": ["Tanakh", "Rishonim on Tanakh", "Rashi"]}])
        self.assertEqual(sefaria.find(self.c, "   "), {"hits": []})
        talmud = {"is_ref": False, "completion_objects": [{"title": "Talmud Eser HaSefirot", "type": "ref", "key": "Talmud Eser HaSefirot"},
                  {"title": "Jerusalem Talmud", "type": "TocCategory", "key": ["Talmud", "Yerushalmi"]}, {"title": "Talmud", "type": "TocCategory", "key": ["Talmud"]}]}
        with patch.object(torah, "_get", Fake({"/name/": talmud})):
            self.assertEqual(sefaria.find(self.c, "talmud")["hits"][0], {"t": "Talmud", "path": ["Talmud"]})       # the exact name first


class Vault(unittest.TestCase):
    def test_a_library_highlight_cites_its_own_reference(self):
        import tempfile
        import time
        from daf import config
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "vault" / "Reference" / "torah").mkdir(parents=True)
            with patch.object(config, "STATE", root), patch.object(config, "DB_PATH", root / "daf.db"), patch.object(config, "VAULT", root / "vault"):
                c = db.connect()
                try:
                    with patch.object(torah, "_get", Fake({"/v3/texts/Rashi%20on%20Genesis%201": RASHI1})):
                        sefaria.open_ref(c, "Rashi on Genesis 1")
                    c.execute("INSERT INTO highlights (id, book_id, source, text, pos, created, seen) VALUES ('h1', 'sef:Rashi_on_Genesis_1', 'daf', 'שני', ?, ?, 1)",
                              (json.dumps({"b": 1, "s": 6, "e": 9}), int(time.time())))
                    vaultnotes.write_article(c, config.load_settings(), "sef:Rashi_on_Genesis_1")
                    c.commit()
                    path = c.execute("SELECT vault_path FROM books WHERE id = 'sef:Rashi_on_Genesis_1'").fetchone()[0]
                    note = (root / "vault" / path).read_text(encoding="utf-8")
                finally:
                    c.close()
        self.assertTrue(path.startswith("Reference/torah/"))
        self.assertIn("Rashi on Genesis 1:1:2", note)
        self.assertNotIn("[[רש", note)                           # its Hebrew name isn't an author


if __name__ == "__main__":
    unittest.main()
