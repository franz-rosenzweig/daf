"""The other library's shelf and search inside its books (daf/otherlibrary.py, daf/booktext.py), against a
small Calibre library made here: two EPUBs, a PDF with words, a scanned one, and a book Daf can't open."""
import os
import sqlite3
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).parent
os.environ.setdefault("DAF_STATE", str(HERE / "state-unused"))   # importing daf never touches the real state

from daf import booktext, config, freebooks, otherlibrary  # noqa: E402

SCHEMA = """CREATE TABLE books (id INTEGER PRIMARY KEY, title TEXT, sort TEXT, author_sort TEXT, path TEXT, has_cover BOOL,
  timestamp TEXT, pubdate TEXT, series_index REAL);
CREATE TABLE authors (id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE books_authors_link (id INTEGER PRIMARY KEY, book INT, author INT);
CREATE TABLE tags (id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE books_tags_link (id INTEGER PRIMARY KEY, book INT, tag INT);
CREATE TABLE data (id INTEGER PRIMARY KEY, book INT, format TEXT, name TEXT);
CREATE TABLE identifiers (id INTEGER PRIMARY KEY, book INT, type TEXT, val TEXT);
CREATE TABLE comments (id INTEGER PRIMARY KEY, book INT, text TEXT);
CREATE TABLE publishers (id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE books_publishers_link (id INTEGER PRIMARY KEY, book INT, publisher INT);
CREATE TABLE series (id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE books_series_link (id INTEGER PRIMARY KEY, book INT, series INT);
CREATE TABLE languages (id INTEGER PRIMARY KEY, lang_code TEXT);
CREATE TABLE books_languages_link (id INTEGER PRIMARY KEY, book INT, lang_code INT, item_order INT);
INSERT INTO books VALUES
  (1, 'Inferno', 'Inferno', 'Alighieri, Dante', 'Dante/Inferno (1)', 1, '2026-12-01', '1995-05-01 00:00:00+00:00', 1),
  (2, 'Poemas humanos', 'Poemas humanos', 'Vallejo, César', 'Vallejo/Poemas (2)', 0, '2026-12-03', '0101-01-01 00:00:00+00:00', 1),
  (3, 'Domesday', 'Domesday', 'Anonymous', 'Anon/Domesday (3)', 0, '2026-12-02', NULL, 1),
  (4, 'Scans', 'Scans', 'Nobody', 'Nobody/Scans (4)', 0, '2026-12-04', NULL, 1),
  (5, 'Mobi only', 'Mobi only', 'Nobody', 'Nobody/Mobi (5)', 0, '2026-12-05', NULL, 1);
INSERT INTO authors VALUES (1, 'Dante Alighieri'), (2, 'César Vallejo'), (3, 'Anonymous'), (4, 'Nobody');
INSERT INTO books_authors_link VALUES (1, 1, 1), (2, 2, 2), (3, 3, 3), (4, 4, 4), (5, 5, 4);
INSERT INTO tags VALUES (1, 'The Aristocratic Age / Italy'), (2, 'Western Canon'), (3, 'The Chaotic Age / Latin America'),
  (4, 'The Middle Ages / Medieval Europe / History'), (5, 'The Chaotic Age / France');
INSERT INTO books_tags_link VALUES (1, 1, 1), (2, 1, 2), (3, 2, 3), (4, 2, 2), (5, 3, 4), (6, 4, 5);
INSERT INTO data VALUES (1, 1, 'EPUB', 'inferno'), (2, 2, 'EPUB', 'poemas'), (3, 3, 'PDF', 'domesday'), (4, 4, 'PDF', 'scans'), (5, 5, 'MOBI', 'm');
INSERT INTO comments VALUES (1, 1, '<div><p>The first part of the <b>Comedy</b>.</p><script>x()</script></div>');
INSERT INTO publishers VALUES (1, 'Penguin');
INSERT INTO books_publishers_link VALUES (1, 1, 1);
INSERT INTO series VALUES (1, 'The Divine Comedy');
INSERT INTO books_series_link VALUES (1, 1, 1);
INSERT INTO languages VALUES (1, 'eng'), (2, 'spa');
INSERT INTO books_languages_link VALUES (1, 1, 1, 0), (2, 2, 2, 0);"""

LONG = " ".join(f"Sentence number {i} goes on for a while, as sentences in old books do." for i in range(160))


def make_epub(path, files, toc):
    """files: [(name, body)], toc: [(href, label)] in an EPUB 3 nav."""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        items = "".join(f'<item id="c{i}" href="{n}" media-type="application/xhtml+xml"/>' for i, (n, _b) in enumerate(files))
        spine = "".join(f'<itemref idref="c{i}"/>' for i in range(len(files)))
        z.writestr("OEBPS/content.opf", '<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0"><metadata/><manifest>'
                   f'<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>{items}</manifest><spine>{spine}</spine></package>')
        z.writestr("OEBPS/nav.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><body><nav epub:type="toc"><ol>' +
                   "".join(f'<li><a href="{h}">{t}</a></li>' for h, t in toc) + "</ol></nav></body></html>")
        for n, body in files:
            z.writestr("OEBPS/" + n, f'<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>x</title>'
                       f'<style>p {{ color: red }}</style></head><body>{body}</body></html>')


def make_pdf(path, pages):
    """A small PDF with these lines on its pages (Helvetica), for pypdf to read back. No pages' words: a scan."""
    objs, kids, nid = {}, [], 4
    for lines in pages:
        pid, cid = nid, nid + 1
        nid += 2
        kids.append(pid)
        stream = "BT /F1 11 Tf 72 720 Td 14 TL " + " ".join(f"({l}) Tj T*" for l in lines) + " ET" if lines else ""
        objs[cid] = f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream"
        objs[pid] = (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {cid} 0 R "
                     "/Resources << /Font << /F1 3 0 R >> >> >>")
    objs[1] = "<< /Type /Catalog /Pages 2 0 R >>"
    objs[2] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>"
    objs[3] = "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    out, offs = b"%PDF-1.4\n", {}
    for i in sorted(objs):
        offs[i] = len(out)
        out += f"{i} 0 obj\n{objs[i]}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {max(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offs[i]:010d} 00000 n \n".encode() for i in range(1, max(objs) + 1))
    out += f"trailer\n<< /Size {max(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(out)


INFERNO = [
    ("copy.xhtml", "<p>Copyright 1995. All rights reserved. ISBN 0140448950</p>"),
    ("c1.xhtml", '<h2 id="c1">Canto I</h2><p>Midway upon the journey of our life</p><p>I found myself within a forest dark,</p>'
                 f'<p>For the straightforward pathway had been lost.</p><p>{LONG}</p>'),
    ("c2.xhtml", '<h2 id="top">Canto II</h2><p>Day was departing, and the embrowned air</p>'
                 '<h2 id="c3">Canto III</h2><p>Through me the way is to the city dolent.</p><!-- a comment --><p>Abandon all hope, ye who enter here.</p>'),
    ("ix.xhtml", "<h2>Index</h2><p>Hope, gate of, 12, 14</p><p>Forest, dark, 1</p>"),
]
INFERNO_TOC = [("c1.xhtml#c1", "Canto I"), ("c2.xhtml", "Canto II"), ("c2.xhtml#c3", "Canto III"), ("ix.xhtml", "Index")]
POEMAS = [("p.xhtml", "<h1>Los heraldos negros</h1><p>Hay golpes en la vida, tan fuertes<br/>Golpes como del odio de Dios;<br/>"
                      "el corazón lleno de pena</p>")]


class Shelf(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = Path(t.name)
        self.lib = self.tmp / "Classics"
        for d in ("Dante/Inferno (1)", "Vallejo/Poemas (2)", "Anon/Domesday (3)", "Nobody/Scans (4)", "Nobody/Mobi (5)"):
            (self.lib / d).mkdir(parents=True)
        make_epub(self.lib / "Dante/Inferno (1)/inferno.epub", INFERNO, INFERNO_TOC)
        make_epub(self.lib / "Vallejo/Poemas (2)/poemas.epub", POEMAS, [("p.xhtml", "Los heraldos negros")])
        make_pdf(self.lib / "Anon/Domesday (3)/domesday.pdf",
                 [["In Hertfordshire the king holds the manor of Hitchin.", "It answered for five hides then and now.", "There is land for thirty ploughs and a mill."],
                  ["In Kent the archbishop holds Canterbury in demesne.", "Burgesses there pay forty shillings in rent.", "The whole is worth fifty pounds to the king."] * 3])
        make_pdf(self.lib / "Nobody/Scans (4)/scans.pdf", [[], [], []])
        (self.lib / "Nobody/Mobi (5)/m.mobi").write_bytes(b"x")
        c = sqlite3.connect(self.lib / "metadata.db")
        c.executescript(SCHEMA)
        c.close()
        for p in (mock.patch.object(config, "OTHER_LIBRARY", self.lib), mock.patch.object(config, "STATE", self.tmp / "state"),
                  mock.patch.object(freebooks, "_mark_have", lambda r: [x.setdefault("have", None) for x in r])):
            p.start()
            self.addCleanup(p.stop)

    def build(self, **k):
        return booktext.build(say=None, **k)

    # ---- the text ----
    def test_epub_text(self):
        secs = booktext.epub(self.lib / "Dante/Inferno (1)/inferno.epub")
        self.assertEqual(len(secs), 2)                                   # the copyright page and the index left out
        marks, text = secs[1]
        self.assertEqual([m[1] for m in marks], ["Canto II", "Canto III"])
        self.assertEqual(marks[0][0], 0)
        self.assertEqual(text[marks[1][0]:].split("\n")[0], "Canto III")  # the fragment's place in the text
        self.assertNotIn("comment", text)
        self.assertNotIn("color", text)                                  # no style
        lines = booktext.epub(self.lib / "Vallejo/Poemas (2)/poemas.epub")[0][1].split("\n")
        self.assertEqual(lines[1:], ["Hay golpes en la vida, tan fuertes", "Golpes como del odio de Dios;", "el corazón lleno de pena"])

    def test_one_file_book(self):
        """A whole book in one file, its title page and index too: only those stretches go."""
        f = self.tmp / "one.epub"
        make_epub(f, [("all.xhtml", "<h1>Poems</h1><p>Translated by Someone. All rights reserved.</p>"
                                    '<h2 id="p1">First Poem</h2><p>The sea is calm tonight.</p>'
                                    '<h2 id="p2">Second Poem</h2><p>The tide is full, the moon lies fair.</p>'
                                    '<h2 id="ix">Index</h2><p>Sea, calm, 1</p>')],
                  [("all.xhtml", "Also by the Translator"), ("all.xhtml#p1", "First Poem"), ("all.xhtml#p2", "Second Poem"),
                   ("all.xhtml#ix", "Index")])
        [(marks, text)] = booktext.epub(f)
        self.assertEqual([m[1] for m in marks], ["First Poem", "Second Poem"])
        self.assertEqual(text.split("\n"), ["First Poem", "The sea is calm tonight.", "Second Poem", "The tide is full, the moon lies fair."])
        self.assertEqual(text[marks[1][0]:].split("\n")[0], "Second Poem")
        self.assertEqual(booktext.read("EPUB", f)[0][0], "First Poem")

    def test_contents_then_text(self):
        """A contents list that runs on into the text with no entry where the text starts keeps the text, and a
        poem called The Table is a poem."""
        f = self.tmp / "essays.epub"
        make_epub(f, [("e.xhtml", '<h1 id="e">Early Essays</h1><p>A word first.</p><h2 id="c">Contents</h2><p>On Money</p>'
                                  "<h2>On Money</h2><p>Money is the alienated ability of mankind.</p>"),
                      ("p.xhtml", '<h2 id="t">The Table</h2><p>And you didn’t like parties</p><h2 id="w">The Window</h2><p>Light on the sill.</p>')],
                  [("e.xhtml#e", "Early Essays"), ("e.xhtml#c", "Contents"), ("p.xhtml#t", "The Table"), ("p.xhtml#w", "The Window")])
        (m1, t1), (m2, t2) = booktext.epub(f)
        self.assertEqual(([m[1] for m in m1], t1.split("\n")[-1]), (["Early Essays"], "Money is the alienated ability of mankind."))
        self.assertEqual(([m[1] for m in m2], t2.split("\n")[1]), (["The Table", "The Window"], "And you didn’t like parties"))

    def test_deep_book(self):
        """A section nested deeper than Python likes to recurse (some old conversions are) is still read."""
        f = self.tmp / "deep.epub"
        make_epub(f, [("d.xhtml", "<div>" * 1200 + "<p>Down at the bottom <i>of</i> the well.</p>" + "</div>" * 1200)], [("d.xhtml", "The Well")])
        [(marks, text)] = booktext.epub(f)
        self.assertEqual((marks, text), ([(0, "The Well")], "Down at the bottom of the well."))

    def test_passages(self):
        parts = booktext.read("EPUB", self.lib / "Dante/Inferno (1)/inferno.epub")
        self.assertTrue(all(len(t) <= booktext.LONG for _c, _p, t, _i in parts))
        self.assertEqual(parts[0][0], "Canto I")
        self.assertTrue(parts[0][2].startswith("Canto I\nMidway upon the journey of our life\nI found myself"))
        self.assertEqual(parts[-1][0], "Canto II")                      # a new chapter starts a passage once there's enough
        self.assertEqual([x[1] for x in parts[-1][3]], ["Canto III"])    # and a short one is kept inside it
        cut = booktext._cut(LONG)
        self.assertGreater(len(cut), 1)
        self.assertTrue(all(c.endswith(".") for c in cut[:-1]))          # at a sentence

    def test_pdf(self):
        pages = booktext.pdf(self.lib / "Anon/Domesday (3)/domesday.pdf")
        self.assertEqual([p[0] for p in pages], [1, 2])
        with self.assertRaises(booktext.NoText):
            booktext.pdf(self.lib / "Nobody/Scans (4)/scans.pdf")

    # ---- the index ----
    def test_build_and_search(self):
        r = self.build()
        self.assertEqual((r["read"], r["failed"]), (4, 1))               # the MOBI isn't one Daf opens; the scan has no words
        st = booktext.status()
        self.assertEqual((st["books"], st["words"], st["total"], st["building"]), (4, 3, 4, False))
        self.assertEqual(booktext.book_state(4)["passages"], 0)
        self.assertIn("pictures", booktext.book_state(4)["error"])

        def found(q, **k):
            return [(b["id"], [h["chapter"] for h in b["hits"]]) for b in booktext.search(q, **k)["books"]]
        self.assertEqual(found('"journey of our life"'), [(1, ["Canto I"])])
        self.assertEqual(found("midw*"), [(1, ["Canto I"])])            # a beginning
        self.assertEqual(found("corazon golpes"), [(2, ["Los heraldos negros"])])   # no accents needed, any order
        self.assertEqual(found("hope -abandon"), [])
        self.assertEqual(found("hope"), [(1, ["Canto III"])])
        r = booktext.search("archbishop canterbury")
        self.assertEqual(r["books"][0]["hits"][0]["page"], 2)            # a PDF's page
        hit = booktext.search('"journey of our life"')["books"][0]["hits"][0]
        self.assertEqual(hit["text"][hit["marks"][0][0]:hit["marks"][0][1]], "journey of our life")
        self.assertEqual(hit["find"], "Midway upon the journey of our life")
        self.assertEqual(booktext.search("")["books"], [])
        for odd in ('"unclosed', "***", "-only", 'NEAR(a b', "AND OR NOT", "a:b", "^x"):
            booktext.search(odd)                                         # never an FTS syntax error

    def test_book_and_passage(self):
        self.build()
        r = booktext.search("sentence", book=1)
        self.assertEqual(r["books"][0]["found"], len(r["books"][0]["hits"]))
        ns = [h["n"] for h in r["books"][0]["hits"]]
        self.assertEqual(ns, sorted(ns))                                 # in the order they come
        part = r["books"][0]["hits"][1]["id"]
        p = booktext.passage(part, "sentence", before=1, after=1)
        self.assertEqual([x["id"] for x in p["parts"]], [part - 1, part, part + 1])
        self.assertEqual(p["book"]["title"], "Inferno")
        self.assertIsNotNone(p["next"])
        first = booktext.passage(p["parts"][0]["id"] - 1 if p["prev"] else part, "")
        self.assertTrue(first["parts"])
        with self.assertRaises(KeyError):
            booktext.passage(99999)

    def test_again_changed_and_gone(self):
        self.build()
        self.assertEqual(self.build()["read"], 0)                       # nothing new
        f = self.lib / "Vallejo/Poemas (2)/poemas.epub"
        make_epub(f, [("p.xhtml", "<p>Me moriré en París con aguacero</p>")], [])
        os.utime(f, (time.time() + 5, time.time() + 5))
        self.assertEqual(self.build()["read"], 1)
        self.assertEqual([b["id"] for b in booktext.search("paris")["books"]], [2])
        self.assertEqual(booktext.search("golpes")["books"], [])
        c = sqlite3.connect(self.lib / "metadata.db")
        c.execute("DELETE FROM data WHERE book = 2")
        c.commit()
        c.close()
        os.utime(self.lib / "metadata.db", (time.time() + 9, time.time() + 9))
        self.assertEqual(self.build()["gone"], 1)
        self.assertEqual(booktext.search("paris")["books"], [])

    def test_again(self):
        self.build()
        self.assertEqual(self.build(again=True, only=[1])["read"], 1)     # one book, the rest kept
        self.assertEqual(booktext.status()["books"], 4)
        self.assertEqual(self.build(again=True)["read"], 4)              # everything, from an empty index
        self.assertEqual(booktext.status()["books"], 4)
        self.assertEqual([b["id"] for b in booktext.search("hope")["books"]], [1])

    def test_workers(self):
        self.assertEqual(self.build(workers=2)["read"], 4)
        self.assertEqual([b["id"] for b in booktext.search("hope")["books"]], [1])

    def test_no_index_yet(self):
        self.assertFalse(booktext.search("hope")["ready"])
        self.assertEqual(booktext.status()["books"], 0)

    # ---- the shelf ----
    def test_shelf(self):
        s = otherlibrary.shelf()
        self.assertEqual(s["name"], "Classics")
        self.assertEqual(s["total"], 4)
        self.assertEqual([g["name"] for g in s["groups"]], ["The Middle Ages", "The Aristocratic Age", "The Chaotic Age"])   # in the order they came
        chaos = s["groups"][2]
        self.assertEqual((chaos["count"], [k["name"] for k in chaos["kids"]]), (2, ["France", "Latin America"]))
        self.assertEqual(s["tags"], [{"name": "Western Canon", "count": 2}])

    def test_books(self):
        r = otherlibrary.books("The Middle Ages")
        self.assertEqual(([b["id"] for b in r["books"]], [k["name"] for k in r["kids"]]), ([3], ["Medieval Europe"]))
        self.assertEqual([b["id"] for b in otherlibrary.books("Western Canon")["books"]], [1, 2])       # by author: Alighieri, Vallejo
        self.assertEqual([b["id"] for b in otherlibrary.books("", "", "added")["books"]], [4, 2, 3, 1])
        self.assertEqual([b["id"] for b in otherlibrary.books("", "vallejo")["books"]], [2])
        self.assertEqual(otherlibrary.books("", "", "title", 1, 2)["total"], 4)
        self.assertEqual(len(otherlibrary.books("", "", "title", 1, 2)["books"]), 2)

    def test_book(self):
        self.build()
        b = otherlibrary.book(1)
        self.assertEqual((b["title"], b["author"], b["year"], b["publisher"], b["languages"]), ("Inferno", "Dante Alighieri", 1995, "Penguin", ["eng"]))
        self.assertEqual(b["series"], {"name": "The Divine Comedy", "index": 1.0})
        self.assertIn("<b>Comedy</b>", b["description"])
        self.assertNotIn("script", b["description"])
        self.assertGreater(b["words"]["passages"], 1)
        self.assertIsNone(otherlibrary.book(2)["year"])                  # Calibre's "no date"
        with self.assertRaises(KeyError):
            otherlibrary.book(5)                                         # nothing Daf opens

    def test_cover_small(self):
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (600, 900), (200, 30, 30))
        ImageDraw.Draw(im).rectangle((100, 100, 500, 300), fill=(250, 240, 220))
        im.save(self.lib / "Dante/Inferno (1)/cover.jpg")
        small = otherlibrary.cover(1, 120)
        self.assertTrue(str(small).startswith(str(self.tmp / "state" / "cache")))
        with Image.open(small) as im:
            self.assertEqual(im.size, (120, 180))
        self.assertEqual(otherlibrary.cover(1), self.lib / "Dante/Inferno (1)/cover.jpg")
        self.assertIsNone(otherlibrary.cover(2, 120))                    # none in Calibre
        Image.new("RGB", (600, 900), (255, 255, 255)).save(self.lib / "Vallejo/Poemas (2)/cover.jpg")
        c = sqlite3.connect(self.lib / "metadata.db")
        c.execute("UPDATE books SET has_cover = 1 WHERE id = 2")
        c.commit()
        c.close()
        os.utime(self.lib / "metadata.db", (time.time() + 5, time.time() + 5))
        self.assertIsNone(otherlibrary.cover(2, 120))                    # a blank one is none
        self.assertIsNone(otherlibrary.cover(2, 120))


if __name__ == "__main__":
    unittest.main()
