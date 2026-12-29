"""The index database. Rebuildable: nothing here is the only copy of anything,
except Kindle page turns the plugin sent that KoInsight never saw."""
import sqlite3
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS pages (          -- Kindle page turns, from KoInsight and the Daf plugin
  md5 TEXT NOT NULL,
  start INTEGER NOT NULL,                   -- epoch seconds (UTC)
  duration INTEGER NOT NULL,
  page INTEGER,
  total INTEGER,
  origin TEXT NOT NULL,
  PRIMARY KEY (md5, start)
);
CREATE TABLE IF NOT EXISTS kindle_books (
  md5 TEXT PRIMARY KEY,
  title TEXT,
  authors TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  source TEXT NOT NULL,                     -- kindle | audio | article | paper | podcast | video
  origin TEXT NOT NULL,                     -- which adapter wrote it
  item TEXT,
  title TEXT,
  author TEXT,
  start INTEGER,                            -- epoch seconds, NULL for day-only entries
  seconds INTEGER NOT NULL,
  day TEXT,                                 -- YYYY-MM-DD when only the day is known (paper)
  private INTEGER NOT NULL DEFAULT 0,
  note TEXT
);
CREATE INDEX IF NOT EXISTS sessions_start ON sessions (start);
CREATE INDEX IF NOT EXISTS sessions_day ON sessions (day);
CREATE TABLE IF NOT EXISTS source_status (
  name TEXT PRIMARY KEY,
  ok INTEGER NOT NULL,
  checked INTEGER NOT NULL,
  last_data INTEGER,
  detail TEXT
);
CREATE TABLE IF NOT EXISTS books (           -- one row per work: every Kindle copy, the audiobook and the vault note
  id TEXT PRIMARY KEY,                      -- cal:<calibre id> | vault:<slug> | md5:<md5> | abs:<item> | kk:<bookmark>
  kind TEXT NOT NULL,                       -- book | article
  title TEXT NOT NULL,
  author TEXT,
  calibre_id INTEGER,
  calibre_path TEXT,
  vault_path TEXT,
  status TEXT,
  progress REAL,
  progress_note TEXT,
  last_read INTEGER,
  audio_pct REAL,
  audio_note TEXT,
  url TEXT,
  private INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS book_keys (key TEXT PRIMARY KEY, book_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ink (           -- what's written on an article with a pen (ink.py)
  id TEXT PRIMARY KEY,                      -- the page's own id for the stroke
  doc TEXT NOT NULL,
  tool TEXT NOT NULL,                       -- pen | marker
  color TEXT,
  size REAL,
  data TEXT NOT NULL,                       -- {"at": its place, "pts": [[x, y, pressure], ...]}
  created INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ink_doc ON ink (doc);
CREATE TABLE IF NOT EXISTS sketch_tabs (    -- the Sketchbook beside what you read (sketchbook.py): a page a tab
  item TEXT NOT NULL,                       -- book:<book id> | doc:<doc id> | manga:<Komga series id>
  tab TEXT NOT NULL,                        -- "" (General) | c:<a chapter's href> | v:<Komga book id>
  title TEXT,
  pos REAL,                                 -- where it is in the book (0 to 1): the tabs' order, and the Kindle's place for it
  updated INTEGER NOT NULL,
  PRIMARY KEY (item, tab)
);
CREATE TABLE IF NOT EXISTS sketch_marks (   -- what's on a Sketchbook page: its blocks (text, ink, image) and their strokes
  id TEXT PRIMARY KEY,                      -- the page's own id for it
  item TEXT NOT NULL,
  tab TEXT NOT NULL,
  kind TEXT NOT NULL,                       -- text | ink | image | stroke
  data TEXT NOT NULL,                       -- JSON (sketchbook._clean)
  created INTEGER NOT NULL,
  updated INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sketch_marks_tab ON sketch_marks (item, tab);
CREATE TABLE IF NOT EXISTS sketch_notes (   -- each item's Sketchbook note in the vault, as Daf last wrote or read it
  item TEXT PRIMARY KEY,
  path TEXT NOT NULL,
  hash TEXT,                                -- the file's, then: changed since, it was edited in Obsidian
  base TEXT                                 -- JSON {tab: [[block id, what it said]…]}: what it had then, to merge with
);
CREATE TABLE IF NOT EXISTS sketch_files (   -- the vault files a Sketchbook block is (an Ink SVG, a picture), as last written or read
  path TEXT PRIMARY KEY,
  item TEXT NOT NULL,
  blk TEXT NOT NULL,
  hash TEXT,
  ids TEXT                                  -- JSON: the stroke ids it had then
);
CREATE INDEX IF NOT EXISTS sketch_files_blk ON sketch_files (blk);
CREATE TABLE IF NOT EXISTS sketch_kindle (  -- a book's Sketchbook pages as the Kindle has them, as bookmarks with a note
  id TEXT PRIMARY KEY,                      -- <item>|<tab>
  hash TEXT NOT NULL,
  at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS highlights (
  id TEXT PRIMARY KEY,
  book_id TEXT,
  source TEXT NOT NULL,                     -- kindle | karakeep
  text TEXT,
  note TEXT,                                -- the note typed where the highlight was made
  chapter TEXT,
  page INTEGER,
  created INTEGER,
  pos TEXT,
  seen INTEGER NOT NULL,
  deleted INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS highlights_book ON highlights (book_id);
CREATE TABLE IF NOT EXISTS review_state (    -- Daf's own data: spaced repetition and notes added in Daf
  hl_id TEXT PRIMARY KEY,
  status TEXT NOT NULL,                     -- kept | less
  interval INTEGER NOT NULL DEFAULT 0,
  due TEXT,
  reviews INTEGER NOT NULL DEFAULT 0,
  last TEXT,
  user_note TEXT,
  note_updated INTEGER,
  vault_hash TEXT
);
CREATE TABLE IF NOT EXISTS shelves (        -- your own shelves of books, like BookOrbit's collections
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  created INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS shelf_books (
  shelf_id TEXT NOT NULL,
  book_id TEXT NOT NULL,
  added INTEGER NOT NULL,
  PRIMARY KEY (shelf_id, book_id)
);
CREATE TABLE IF NOT EXISTS kindle_sidecars (  -- each book's KOReader notes file, as the Daf plugin sent it (highlights, title)
  md5 TEXT PRIMARY KEY, file TEXT, data TEXT NOT NULL, received INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS kindle_sent (    -- documents sent to the Kindle as EPUBs (kindlesend.py)
  doc_id TEXT PRIMARY KEY,
  file TEXT NOT NULL,
  at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS kindle_epubs (   -- each EPUB Send to Kindle wrote, by KOReader's md5 of the file (refilled from the files)
  md5 TEXT PRIMARY KEY,
  file TEXT NOT NULL,
  parts TEXT NOT NULL                       -- JSON [[doc id, length], …]: chapter n is the nth article
);
CREATE TABLE IF NOT EXISTS manga_files (    -- KOReader's md5 of each file in the manga library (manga.refresh_index)
  path TEXT PRIMARY KEY,                    -- relative to the manga root: <series folder>/<file>
  size INTEGER NOT NULL,
  mtime INTEGER NOT NULL,
  md5 TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS manga_files_md5 ON manga_files (md5);
CREATE TABLE IF NOT EXISTS manga_books (    -- Daf book rows that are manga volumes (read on the Kindle), and their Komga book
  book_id TEXT PRIMARY KEY,
  komga_book TEXT,
  series TEXT,
  series_name TEXT
);
CREATE TABLE IF NOT EXISTS ops (            -- writes sent with X-Daf-Op: a repeat (an offline queue sending again) gets the first answer
  id TEXT PRIMARY KEY,
  at INTEGER NOT NULL,
  status INTEGER NOT NULL,
  ctype TEXT,
  body BLOB
);
CREATE TABLE IF NOT EXISTS imports (        -- an export file from another app (imports.py), worked through in the background
  id TEXT PRIMARY KEY,
  service TEXT NOT NULL,                    -- instapaper | pocket | omnivore | readwise | raindrop | goodlinks | wallabag | bookmarks | csv | opml
  name TEXT,                                -- the file's name
  created INTEGER NOT NULL,
  items TEXT NOT NULL,                      -- JSON: what the file holds, in Daf's shape
  opts TEXT,                                -- JSON: {archived: bool}
  state TEXT NOT NULL,                      -- ready | running | done | stopped
  pos INTEGER NOT NULL DEFAULT 0,           -- the next item
  added INTEGER NOT NULL DEFAULT 0, had INTEGER NOT NULL DEFAULT 0, skipped INTEGER NOT NULL DEFAULT 0,
  failed INTEGER NOT NULL DEFAULT 0, highlights INTEGER NOT NULL DEFAULT 0,
  errors TEXT,                              -- JSON: the last few [{url, error}]
  finished INTEGER
);
CREATE TABLE IF NOT EXISTS feedback (       -- Send feedback: kept here, and filed as an issue on GitHub (feedback.py)
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at INTEGER NOT NULL,
  text TEXT NOT NULL,
  ctx TEXT,                                 -- JSON: where Daf was and what it said
  issue TEXT,                               -- the issue's address, once filed
  error TEXT
);
CREATE TABLE IF NOT EXISTS book_review (    -- how often a book's highlights come up in the daily review
  book_id TEXT PRIMARY KEY,
  freq TEXT NOT NULL                        -- more | less | never (no row: as usual)
);
CREATE TABLE IF NOT EXISTS ebook_pages (    -- pages shown in Daf's book reader, once a day each (for page goals)
  book_id TEXT NOT NULL,
  day TEXT NOT NULL,
  page TEXT NOT NULL,
  PRIMARY KEY (book_id, day, page)
);
CREATE TABLE IF NOT EXISTS review_days (day TEXT PRIMARY KEY, ids TEXT NOT NULL, done TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS reading_notes (   -- voice and text notes filed under a book
  id TEXT PRIMARY KEY,
  book_id TEXT,
  page INTEGER,
  total INTEGER,
  text TEXT NOT NULL,
  created INTEGER NOT NULL,
  source TEXT NOT NULL,
  vault_hash TEXT
);
CREATE TABLE IF NOT EXISTS audio_bookmarks (id TEXT PRIMARY KEY, book_id TEXT, title TEXT, at REAL, created INTEGER);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS sefaria_cache (k TEXT PRIMARY KEY, v TEXT NOT NULL, at INTEGER NOT NULL);   -- Sefaria's contents, books, links (sefaria.py)
CREATE TABLE IF NOT EXISTS kindle_pushed (   -- Daf highlights the Kindle plugin has added to KOReader
  hl_id TEXT PRIMARY KEY, device TEXT, at INTEGER);
CREATE TABLE IF NOT EXISTS cards (           -- flashcards made from highlights (cards.py)
  id TEXT PRIMARY KEY, hl_id TEXT NOT NULL, kind TEXT NOT NULL, front TEXT NOT NULL, back TEXT, created INTEGER,
  due TEXT, interval INTEGER, ease REAL, reps INTEGER, lapses INTEGER, last TEXT, first_seen TEXT, suspended INTEGER);
CREATE TABLE IF NOT EXISTS book_adds (       -- books added from Daf's Add a book (Hardcover), shown until a note or Calibre has them
  hc_id INTEGER PRIMARY KEY, title TEXT NOT NULL, author TEXT, cover TEXT, isbn TEXT, year INTEGER,
  status INTEGER, created INTEGER NOT NULL, kindle_shelf TEXT);
CREATE TABLE IF NOT EXISTS book_pairs (      -- an audiobook paired with a book by hand (bookpairs.py); book_id NULL: a book of its own
  key TEXT PRIMARY KEY, book_id TEXT, at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS book_files (      -- a book file sent from Daf for one of its books, until Calibre has it (importer.py)
  name TEXT PRIMARY KEY, hc_id INTEGER, book_id TEXT, title TEXT, author TEXT, created INTEGER NOT NULL,
  cal_id INTEGER, kindle_shelf TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS book_imports (    -- book files into Calibre through Daf's import folder (importer.py)
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, file TEXT, source TEXT, status TEXT NOT NULL,   -- queued working added held failed gone
  book_id TEXT, hc_id INTEGER, title TEXT, author TEXT, isbn TEXT, force INTEGER DEFAULT 0,
  cal_id INTEGER, dup_of INTEGER, note TEXT, error TEXT, created INTEGER NOT NULL, done INTEGER);
CREATE INDEX IF NOT EXISTS book_imports_status ON book_imports(status, id);
CREATE TABLE IF NOT EXISTS kindle_queue (    -- files for the Kindle, which its plugin downloads on Wi-Fi (kindlequeue.py)
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, ref TEXT, name TEXT NOT NULL, shelf TEXT NOT NULL, path TEXT NOT NULL,
  size INTEGER, requested INTEGER NOT NULL, delivered INTEGER, error TEXT);
CREATE TABLE IF NOT EXISTS feeds (           -- the feeds Daf reads itself (sources/rss.py), once it's in charge of the Feed
  id TEXT PRIMARY KEY,                        -- "feed/12", as FreshRSS named them, so posts' docs.feed still points here
  url TEXT NOT NULL UNIQUE, title TEXT, site TEXT, folder TEXT NOT NULL DEFAULT '', icon TEXT,
  etag TEXT, modified TEXT, fetched INTEGER, ok INTEGER, error TEXT, errors INTEGER DEFAULT 0,
  every INTEGER, attrs TEXT, added INTEGER);
CREATE TABLE IF NOT EXISTS feed_seen (        -- every post a feed has given ("id:<guid>", "link:<url>"), so a forgotten one never comes back
  feed TEXT NOT NULL, key TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY (feed, key));
CREATE TABLE IF NOT EXISTS soundscapes (       -- the scenes the model heard in a part of a book, and their sounds (soundscape.py)
  book_id TEXT NOT NULL, file TEXT NOT NULL,  -- the book's file as "size:mtime": a new edition is read again
  start INTEGER NOT NULL, end INTEGER NOT NULL,   -- the part, in characters of audiomap's text
  scenes TEXT NOT NULL,                       -- [{start, scene, sounds: {id: level}}]
  made INTEGER NOT NULL, model TEXT, error TEXT,
  PRIMARY KEY (book_id, file, start));
CREATE TABLE IF NOT EXISTS feed_folders (       -- a Feed folder's settings (rss.py): where its posts show
  name TEXT PRIMARY KEY,
  show TEXT NOT NULL DEFAULT 'all');          -- all (in All feeds) | folder (only in its folder) | hidden (only for the Edition: where_ 'pool')
CREATE TABLE IF NOT EXISTS greader_ids (       -- each Feed item's id in the reader apps' Google Reader API (greader.py)
  gid INTEGER PRIMARY KEY,                    -- a microsecond, as FreshRSS's ids are: an fr: item's own, else when Daf got it
  doc TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS kindle_files (    -- every book on the Kindle, as its plugin last reported them (kindleshelves.py)
  path TEXT PRIMARY KEY,                      -- from its home folder: "Recovery/Title - Author (342).pdf"
  md5 TEXT, book_id TEXT, shelf TEXT NOT NULL DEFAULT '', seen INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS calibre_pushed (  -- Daf's own highlights written into Calibre for its viewer (calibreannots.py): what was sent last
  hl_id TEXT PRIMARY KEY, uuid TEXT NOT NULL, cal_id INTEGER NOT NULL, fmt TEXT NOT NULL, hash TEXT NOT NULL,   -- hash: Daf's side as last sent or taken
  removed INTEGER NOT NULL DEFAULT 0, at INTEGER NOT NULL, seen TEXT);                                             -- seen: Calibre's side as Daf last knew it
CREATE TABLE IF NOT EXISTS kindle_moves (    -- a book Daf asked the Kindle to move to another shelf, until its plugin has
  id INTEGER PRIMARY KEY AUTOINCREMENT,       -- (dest "" is the home folder, off every shelf)
  path TEXT NOT NULL, dest TEXT NOT NULL, book_id TEXT, requested INTEGER NOT NULL, done INTEGER, error TEXT);
CREATE TABLE IF NOT EXISTS hc_links (        -- Daf books linked to Hardcover by hand (no hardcoverBookId in a vault note)
  book_id TEXT PRIMARY KEY, hc_book_id INTEGER NOT NULL, linked INTEGER);
CREATE TABLE IF NOT EXISTS doc_edits (       -- titles and authors you corrected; reapplied after every sync
  id TEXT PRIMARY KEY, title TEXT, author TEXT, updated INTEGER);
CREATE TABLE IF NOT EXISTS book_marks (      -- bookmarks in books read in Daf
  id TEXT PRIMARY KEY, book_id TEXT NOT NULL, cfi TEXT NOT NULL, fraction REAL, chapter TEXT, excerpt TEXT, created INTEGER);
CREATE TABLE IF NOT EXISTS book_forgets (    -- Forget My Place: when, so a place from before it (sent late, kept offline) doesn't bring it back
  book_id TEXT PRIMARY KEY, at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS book_positions (  -- where you are in a book read in Daf (EPUB CFI)
  book_id TEXT PRIMARY KEY, cfi TEXT, fraction REAL, chapter TEXT, updated INTEGER);
CREATE TABLE IF NOT EXISTS paper_pages (     -- photos of marked paper pages (Phase 7)
  id TEXT PRIMARY KEY, created INTEGER NOT NULL, photo TEXT NOT NULL, caption TEXT,
  book_id TEXT, page INTEGER, lang TEXT, header TEXT,
  lines TEXT, margin TEXT, chosen TEXT,       -- JSON: [{text, marked}], [{line, text}], [indices]
  status TEXT NOT NULL, error TEXT);          -- new | read | saved | error
CREATE TABLE IF NOT EXISTS paper_copies (   -- books you have on paper (paperbooks.py); their sittings are lines in the vault's reading log
  book_id TEXT PRIMARY KEY, added INTEGER NOT NULL,
  reading INTEGER NOT NULL DEFAULT 0,         -- 1: on the Reading list of On paper
  total INTEGER,                              -- how many pages the paper copy has, when given
  finished INTEGER);                          -- when it came off the Reading list as done
CREATE TABLE IF NOT EXISTS docs (           -- the Feed (FreshRSS) and the Library (Karakeep)
  id TEXT PRIMARY KEY,                      -- fr:<freshrss item> | kk:<karakeep bookmark>
  kind TEXT NOT NULL,                       -- article | video | tweet | pdf | podcast
  where_ TEXT NOT NULL,                     -- feed | library
  status TEXT NOT NULL,                     -- feed: unseen | seen; library: inbox | later | archive; either: deleted
  title TEXT, author TEXT, source TEXT, category TEXT, url TEXT,
  published INTEGER, added INTEGER, words INTEGER, summary TEXT, thumb TEXT, enclosure TEXT,
  ext_id TEXT,
  progress REAL NOT NULL DEFAULT 0,
  note TEXT,
  opened INTEGER
);
CREATE INDEX IF NOT EXISTS docs_where ON docs (where_, status, published);
CREATE TABLE IF NOT EXISTS doc_content (id TEXT PRIMARY KEY, blocks TEXT NOT NULL, fetched INTEGER NOT NULL);
-- Full-text search over saved articles, emails and feed items: kept in step with doc_content by triggers.
CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(id UNINDEXED, title, body, tokenize = 'unicode61 remove_diacritics 2');
CREATE TRIGGER IF NOT EXISTS doc_content_fts_ins AFTER INSERT ON doc_content BEGIN
  DELETE FROM docs_fts WHERE id = NEW.id;
  INSERT INTO docs_fts (id, title, body) VALUES (NEW.id, COALESCE((SELECT title FROM docs WHERE id = NEW.id), ''),
    COALESCE((SELECT group_concat(json_extract(value, '$.x'), ' ') FROM json_each(NEW.blocks)), ''));
END;
CREATE TRIGGER IF NOT EXISTS doc_content_fts_upd AFTER UPDATE ON doc_content BEGIN
  DELETE FROM docs_fts WHERE id = NEW.id;
  INSERT INTO docs_fts (id, title, body) VALUES (NEW.id, COALESCE((SELECT title FROM docs WHERE id = NEW.id), ''),
    COALESCE((SELECT group_concat(json_extract(value, '$.x'), ' ') FROM json_each(NEW.blocks)), ''));
END;
CREATE TRIGGER IF NOT EXISTS doc_content_fts_del AFTER DELETE ON doc_content BEGIN
  DELETE FROM docs_fts WHERE id = OLD.id;
END;
CREATE TABLE IF NOT EXISTS asks (id INTEGER PRIMARY KEY AUTOINCREMENT, doc_id TEXT, q TEXT, quote TEXT, a TEXT, at INTEGER);
CREATE TABLE IF NOT EXISTS jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, ref TEXT NOT NULL, status TEXT NOT NULL,
  detail TEXT, error TEXT, created INTEGER, started INTEGER, finished INTEGER);
CREATE TABLE IF NOT EXISTS gp_subs (url TEXT PRIMARY KEY, title TEXT, added INTEGER, removed INTEGER, checked INTEGER);
CREATE TABLE IF NOT EXISTS gp_actions (id INTEGER PRIMARY KEY AUTOINCREMENT, podcast TEXT, episode TEXT, action TEXT, position INTEGER,
  started INTEGER, total INTEGER, timestamp INTEGER, device TEXT, guid TEXT, received INTEGER);
CREATE TABLE IF NOT EXISTS gp_episodes (url TEXT PRIMARY KEY, link TEXT, title TEXT, podcast TEXT, podcast_title TEXT, published INTEGER);
CREATE TABLE IF NOT EXISTS episode_text (    -- a podcast episode's transcript (episodes.py), by its audio's address
  audio TEXT PRIMARY KEY, blocks TEXT NOT NULL, chapters TEXT, source TEXT, lang TEXT, made INTEGER);
CREATE TABLE IF NOT EXISTS shortlist (       -- books and audiobooks on the Shortlist (shortlist.py; a document's is docs.starred)
  kind TEXT NOT NULL,                       -- book | audiobook
  ref TEXT NOT NULL,                        -- the book's id | Audiobookshelf's item
  title TEXT, author TEXT, added INTEGER NOT NULL,
  PRIMARY KEY (kind, ref));
CREATE TABLE IF NOT EXISTS ep_files (        -- podcast episodes kept on the server (downloads.py), by their audio's address
  audio TEXT PRIMARY KEY, feed TEXT, path TEXT, size INTEGER, type TEXT,
  state TEXT NOT NULL,                      -- queued | going | done | failed
  error TEXT, asked INTEGER, done INTEGER);
CREATE TABLE IF NOT EXISTS nudges (at INTEGER NOT NULL, app TEXT, shown INTEGER NOT NULL, reason TEXT, minutes_left INTEGER);
CREATE TABLE IF NOT EXISTS inbox (           -- links shared to Daf from the phone, until Karakeep has them
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  url TEXT, title TEXT, text TEXT,
  created INTEGER NOT NULL,
  status TEXT NOT NULL                      -- new | saved | failed
);
CREATE TABLE IF NOT EXISTS areas (          -- Learn's areas (areas.py): a subject, its goal and colour, and whether the helper suggests
  id TEXT PRIMARY KEY, name TEXT NOT NULL, goal TEXT, color TEXT, ord INTEGER NOT NULL DEFAULT 0, suggest INTEGER NOT NULL DEFAULT 1,
  created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS area_items (     -- what's in an area, in the order to go through it: book:<id> | doc:<id> | feed:<id> | url:<address> | want:<title>|<by>
  area_id TEXT NOT NULL, ref TEXT NOT NULL, ord INTEGER NOT NULL DEFAULT 0, added INTEGER NOT NULL, PRIMARY KEY (area_id, ref));
CREATE TABLE IF NOT EXISTS area_suggest (   -- the helper's suggestions for an area: new until added or set aside
  id TEXT PRIMARY KEY, area_id TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, by TEXT, url TEXT,
  state TEXT NOT NULL DEFAULT 'new', made INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS course_work (    -- what Daf makes from a course's lectures (classroom.py): study notes, homework, papers, the final, with my answers
  area_id TEXT NOT NULL, key TEXT NOT NULL, data TEXT, answers TEXT, state TEXT NOT NULL DEFAULT 'making', error TEXT, made INTEGER, updated INTEGER,
  PRIMARY KEY (area_id, key));
CREATE TABLE IF NOT EXISTS area_chat (      -- what's been asked in an area (areaagent.py): the answer is JSON, paragraphs with where each came from
  id TEXT PRIMARY KEY, area_id TEXT NOT NULL, q TEXT NOT NULL, anywhere INTEGER NOT NULL DEFAULT 0, refs TEXT, a TEXT,
  state TEXT NOT NULL DEFAULT 'asking', made INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS editions (        -- the Edition, one a day (edition.py): the pieces chosen, in order, with why
  day TEXT PRIMARY KEY, made INTEGER NOT NULL, items TEXT NOT NULL, how TEXT, kindle TEXT);
CREATE TABLE IF NOT EXISTS edition_votes (   -- thumbs on an Edition's pieces: +1 / -1, with what the piece was, for the taste
  id TEXT PRIMARY KEY, vote INTEGER NOT NULL, at INTEGER NOT NULL, source TEXT, title TEXT);
CREATE TABLE IF NOT EXISTS devices (
  token_hash TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  created INTEGER NOT NULL,
  last_seen INTEGER
);
"""


def connect():
    config.STATE.mkdir(parents=True, exist_ok=True)
    # One connection per request; FastAPI may open it on one thread and use it on another.
    conn = sqlite3.connect(config.DB_PATH, timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=15000")
    conn.executescript(SCHEMA)
    for table, col, decl in MIGRATIONS:
        if col not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
            except sqlite3.OperationalError as e:      # another connection added it a moment ago
                if "duplicate column" not in str(e):
                    raise
    conn.executescript(TRIGGERS)
    if not conn.execute("SELECT 1 FROM kv WHERE k = 'fts_v1'").fetchone():
        # Once: index what was saved before full-text search existed.
        conn.execute("DELETE FROM docs_fts")
        conn.execute("INSERT INTO docs_fts (id, title, body) SELECT c.id, COALESCE(d.title, ''), "
                     "COALESCE((SELECT group_concat(json_extract(value, '$.x'), ' ') FROM json_each(c.blocks)), '') "
                     "FROM doc_content c LEFT JOIN docs d ON d.id = c.id WHERE json_valid(c.blocks)")
        conn.execute("INSERT INTO kv (k, v) VALUES ('fts_v1', '1') ON CONFLICT(k) DO NOTHING")
        conn.commit()
    if not conn.execute("SELECT 1 FROM kv WHERE k = 'kk_desc_escaped'").fetchone():
        # Once: escape Karakeep descriptions that were kept as raw html (sources/karakeep.py).
        from .sources import karakeep
        n = karakeep.repair_descriptions(conn)
        conn.execute("INSERT INTO kv (k, v) VALUES ('kk_desc_escaped', ?) ON CONFLICT(k) DO NOTHING", (str(n),))
        conn.commit()
    return conn


MIGRATIONS = [("areas", "course", "TEXT"),      # courses.py: what course an area is, as JSON
              ("areas", "plan", "TEXT"), ("areas", "plan_draft", "TEXT"), ("areas", "layout", "TEXT"), ("areas", "layout_draft", "TEXT"),   # areaagent.py
              ("feeds", "show", "TEXT"), ("books", "hc_id", "INTEGER"), ("docs", "duration", "INTEGER"), ("audio_bookmarks", "transcribed", "INTEGER"), ("highlights", "color", "TEXT"), ("review_state", "tags", "TEXT"), ("review_state", "fav", "INTEGER"),
              ("docs", "tags", "TEXT"), ("docs", "ai_summary", "TEXT"),
              ("docs", "starred", "INTEGER"), ("sessions", "pages", "INTEGER"),
              ("sessions", "page_from", "INTEGER"), ("sessions", "page_to", "INTEGER"),     # a paper sitting's pages, from the reading log
              ("docs", "feed", "TEXT"), ("shelves", "hc_list", "INTEGER"), ("shelves", "kindle", "TEXT"), ("docs", "full", "INTEGER"),
              ("docs", "deleted", "INTEGER"), ("book_marks", "calibre", "TEXT"),
              ("highlights", "changed", "INTEGER"), ("calibre_pushed", "seen", "TEXT"),   # when a reader highlight last changed (TRIGGERS); Calibre's side as last known   # a bookmark made in Calibre's viewer: its key there (calibrehl.import_bookmarks)
              # what a feed says about an episode (episodes.parse_feed)
              ("gp_episodes", "guid", "TEXT"), ("gp_episodes", "author", "TEXT"), ("gp_episodes", "image", "TEXT"),
              ("gp_episodes", "duration", "INTEGER"), ("gp_episodes", "notes", "TEXT"), ("gp_episodes", "transcript_url", "TEXT"),
              ("gp_episodes", "transcript_type", "TEXT"), ("gp_episodes", "chapters_url", "TEXT"), ("gp_episodes", "checked", "INTEGER")]


# After the migrations, since they use their columns.
TRIGGERS = """
-- When a highlight made in Daf's reader last changed (its words, place, colour, or removed/restored),
-- so a change made to it in Calibre's viewer can be weighed against Daf's (calibreannots.pull).
CREATE TRIGGER IF NOT EXISTS highlights_changed AFTER UPDATE OF text, pos, color, deleted ON highlights
FOR EACH ROW WHEN NEW.source = 'epub' AND (OLD.text IS NOT NEW.text OR OLD.pos IS NOT NEW.pos OR OLD.color IS NOT NEW.color OR OLD.deleted IS NOT NEW.deleted)
BEGIN
  UPDATE highlights SET changed = CAST(strftime('%s', 'now') AS INTEGER) WHERE id = NEW.id;
END;
"""


@contextmanager
def session():
    conn = connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def read_only(path):
    """Open someone else's SQLite file without any chance of writing to it."""
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
