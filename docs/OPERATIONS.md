*Moved here from the top-level README on 2026-10-11, word for word; the README is now the project's front page. This is the working log of how Daf runs on the server.*

# Daf

A personal reading app for one reader's own stack. Goal: an hour of reading a day in Year 30
(2026-10-09 to 2027-10-08). The plan for the whole app is in [PLAN.md](../PLAN.md).

**Open it:** https://daf.tiresia.xyz (the cloudflared tunnel on the server → localhost:8440), or
http://<server>:8440 on the tailnet. Install it as an app from the phone's browser menu on the
https address; offline reading needs that address too (service workers want a secure origin).

**Sign-in:** username + password (`auth.json`; a new install's username is `reader` until changed). Change
both in Preferences → Account or with `daf set-password [--user NAME]`; a new password signs out
every other browser. Five wrong tries from one address lock it for 15 minutes, twenty from anywhere
in an hour pause sign-in for 15 minutes, and Ezer says so on Signal (at most every 6 hours). Behind
the tunnel the client address comes from `CF-Connecting-IP` (trusted only from loopback) and cookies
are `Secure`. Devices (Kindle, phone, AntennaPod, `/api/save`) use their own tokens. Links in
messages use settings `public_url` (now https://daf.tiresia.xyz). The Kindle keeps the tailnet URL.

## What runs where

| | |
|---|---|
| Code | `/srv/dev/daf` (Python package `daf/`, web app `web/`, Kindle plugin `kindle/`) |
| Service | systemd user unit `daf.service` (copy in `systemd/`): web app + API on :8440, sync every 5 min |
| State | `/srv/docker/daf`: `daf.db` (index, rebuildable), `auth.json`, `settings.json`, `kindle-token` |
| Vault | Daf writes `Reference/reading/Reading Log YYYY.md` (paper minutes), in book notes only the region between `<!-- daf -->` and `<!-- daf-end -->` (notes added in Daf, voice and text reading notes), and a note per highlighted article, video, podcast, tweet, PDF, reel or Torah reading in `Reference/clippings`, `youtube`, `podcasts`, `instagram` and `torah`, with the full text inside its region (see "Vault notes with the full text" below). Edits made in Obsidian inside a region win. |
| Logs | `journalctl --user -u daf -f` |

After changing code: `systemctl --user restart daf`. The web app has no build step.

## Command line (`bin/daf`)

    daf doctor                          every source, and how fresh it is
    daf sync                            pull every source now
    daf today [--json] [--date D]       today's minutes, by source and sitting
    daf year [30|29]                    the year so far
    daf log-paper 40 [--shabbat | --yesterday | --date D] [--note TEXT]
    daf set-password                    change the web password
    daf kindle-token NAME               new device token (printed once)
    daf review [--json]                 today's highlights
    daf morning [--send]                the morning highlight (a cron job sends it)
    daf note "n: text"                  file a note under the morning highlight or the current Kindle book
    daf voice-note FILE                 transcribe (faster-whisper) and file the same way
    daf nightstand [ID ...]             show or set the three nightstand books
    daf paper-page PHOTO [--caption "page 112 middlemarch"]   a marked paper page -> highlights
    daf clip "TEXT"                     a podcast link with a time: transcribe the minute before it
    daf jobs                            transcripts and clips, waiting or done
    daf captions-rebuild [ID ...] [--dry-run]   video transcripts with YouTube's rolling repeats, made again from the captions
    daf vault-backfill [--dry-run DIR]  rewrite Daf's article notes the current way (DIR: copies there, the vault untouched)

Ezer (`.claude/scripts/signal-bot.py`, rules ahead of the router, no model call):
- `read 40 paper`, `paper 40`, `shabbat 60`: paper minutes.
- `n: …` / `note: …`: under this morning's highlight (if sent in the last 20 h and not yet noted),
  otherwise a reading note on the book last read on the Kindle, at that page.
- A voice note with no text: transcribed and filed under the book read on the Kindle in the
  last 3 hours (or if it starts with "note"); otherwise the transcript comes back unfiled.
- A photo captioned `page`, `p: 112` or `page 112 middlemarch`: `daf paper-page` (below).
- A link with a time that isn't YouTube or X (`#t=750`, AntennaPod's "Starting position: 00:12:30",
  or `clip <link> 12:30`): `daf clip`, the minute before that point, transcribed.

## Highlights and review (Phase 2)

- **Books** (`library.py`): one row per work. Kindle copies (by KOReader md5), the
  Audiobookshelf item and the vault note are matched to the Calibre id by normalized title,
  so two copies of one novel are one book.
- **Highlights** (`sources/highlights.py`): KOReader sidecars synced to `/srv/koreader/Libros`
  (parsed by `sources/lua.py`), KoInsight's annotation table as fallback, Karakeep highlights,
  and Audiobookshelf bookmarks whose title is a sentence. Ids are stable hashes of book + text.
- **Review** (`review.py`): one fixed set per day (5 by default): due first, then new ones
  weighted toward the nightstand and recent highlights; at most 2 per book; private books never.
  Keep: 4 days, then x2.5. Less: 120+ days.
- **Private books**: titles matching `private_titles` (defaults in `config.py`, more in
  `settings.json`, which is not in git) still count toward the hour but show as "Private
  reading" and never appear in review, the morning message, the nightstand or the Kindle.

## The reader (Phase 4)

- **Feed** = FreshRSS over its Google Reader API (`sources/freshrss.py`, credentials read in place by
  `secrets.py`: the homepage's FreshRSS API password). Newest unread items back to the expiry window
  (30 days by default, Preferences up to a year or never) become `docs` with cleaned text (`content.py`). Seen in Daf = read in FreshRSS;
  read elsewhere = seen here on the next sync. Older unread items count as seen in Daf; a button
  (Feed → Seen) marks them read in FreshRSS too, only when pressed.
- **Library** = Karakeep's REST API (`sources/karakeep.py`): list, archived text, save, archive.
  "Later" is Daf's own status. Links shared to Daf from the phone go to Karakeep on the next sync.
- **Reading view** (`web/reader.js`): highlight by selection or `h`, notes (`n`), Ask (Claude CLI,
  `secrets.claude_model()`), read-aloud through Kokoro (`/api/tts`, cached in `/srv/docker/daf/tts`),
  progress, Aa (theme, typeface, size, width), `[` `]` panels, ⌘K search. Highlights write a clipping
  note in `Reference/clippings` with Daf's region (the full text since 2026-10-25, below).
- **Reading time**: the open reading view sends a 15-second beat while you're active (or while
  read-aloud plays). Each article is one session per day; finished days go into the vault reading log.
  Beats made offline wait in localStorage (`daf.beatq`) and are sent with their own time (`at`).
- **Offline** (`web/sw.js`): network first, the cached copy when the network fails, for the shell,
  `/api/me`, Today, Review, Books, Highlights, Torah, lists and single docs. Opening the Library
  prefetches the text of up to 30 Inbox/Later articles and tweets (`?prefetch=1` doesn't mark them
  opened). Service workers only run on a secure origin, so this works once Daf has its HTTPS address
  (or on `localhost`); on `http://<server>:8440` the page simply needs the network.

## Watch and listen (Phase 5)

- **Jobs** (`media.py`): a queue in `jobs`, worked by one thread in the service (restarts requeue
  anything left running). `daf jobs` lists them.
- **Videos** (Karakeep video bookmarks): captions with yt-dlp first, faster-whisper when there are none
  (`tools/whisper_segments.py`, run with Daf's own Python; yt-dlp and faster-whisper are in its .venv from requirements.txt since the October 2026 OS upgrade to Python 3.14 left the host's copies behind). The transcript is cue blocks
  with timestamps, speakers and chapters. The captions job asks yt-dlp what the video has first (info.json:
  chapters, length, tracks), then downloads the one track `media.caption_track` picks: one a person made
  (`subtitles`) before YouTube's automatic ones, English before Hebrew (`he`/`iw`), plain `en` before
  `en-orig`. Asking for every English track at once got a 429 on a spare one, and yt-dlp stopped before
  writing the info.json, so the chapters were lost too. YouTube's auto-captions roll: each cue opens with the line the
  last one ended on, and a 10 ms cue between them shows the line just finished, so every line came three
  times until November 2026. `_parse_vtt` now keeps the lines a cue adds (`_fresh`: its first lines go when
  they're the lines just shown, but never a line with its own word timings, so a speaker saying the same
  words twice keeps both), makes `>>` a new paragraph and drops `[Music]`-style lines. A paragraph ends at
  the last sentence end in a line once it's 6 s or 140 chars long, even mid-line, or at 500 chars when the
  captions have no punctuation. Hand-made captions read as before. Transcripts made earlier:
  `daf captions-rebuild` finds the ones with 3+ doubled runs (`media.doubled_runs`; whisper's never have
  them), fetches YouTube's captions again and rewrites the transcript and its vault note, right there in
  the command (so run it from the code the service runs). A transcript with highlights is left as it is:
  they're kept by paragraph number (`pos.b`), which a new transcript changes. An Edition already sent to
  the Kindle keeps the old text.
  Tests: `.venv/bin/python -m unittest discover tests` (real caption excerpts in tests/fixtures).
  The player is YouTube's privacy-mode embed
  (`youtube-nocookie.com`); Invidious couldn't stream (its companion answers 500), so it's only a link.
  Click a line to seek, `c` or Clip 30s highlights the last 30 seconds, Follow along scrolls with it.
  Video time counts only if Preferences says so (off by default).
- **Podcasts**: Daf speaks the part of the gpodder.net v2 API AntennaPod uses (`gpodder.py`; login sets a
  `daf_gp` cookie, later calls use it). Password = Preferences → Podcasts → Make a password. Play actions
  become `podcast` sessions (shown, never counted). Feeds of subscriptions are read once a day for
  episode names. A share "with position" sent to Ezer becomes a `clip` highlight, written to
  `Reference/podcasts`. Clipping a minute takes about 30 seconds.
  - **From Nextcloud's GPodder Sync:** `daf podcasts-import` reads its two tables (through psql in the
    AIO database container, never writing) into Daf's: subscriptions, unsubscriptions and each
    episode's last play. Run again, it adds only what's new. Done once on 2026-10-11 (22 podcasts, 74
    episodes); then AntennaPod's sync moves from Nextcloud to Daf.
- **Audiobookshelf bookmarks**: the minute before each bookmark is transcribed (ffmpeg over the
  audiobook's files) into a highlight shown as "Audiobook, h:mm:ss" in the book note.

## Paper and Torah (Phase 7)

- **Books on paper** (`paperbooks.py`, web `#onpaper`, `onpaper.js`): table `paper_copies` (book id,
  reading, page total, finished), filled by Paper copy on a book's page, Add a paper book, Add a book's
  Paper copy row, and once (kv `paper_copies_seeded`) from vault book notes with `format: paper`
  (physical, print, hardcover, paperback). `/api/onpaper` lists Reading and the shelf with the last
  page, day and minutes from the paper sittings; `PUT /api/books/{id}/paper` sets a copy;
  `POST /api/paper` takes `from`/`to`/`book`, counts the pages, fills the minutes from your paper pace
  (`paperbooks.pace`, minutes per page from the last 40 sittings with pages) and puts the book on
  Reading. All Books: column `paper`, search `paper:true`. The sittings stay lines in the reading log.
- **Paper pages** (`paper_pages.py`, web `#paper`): a photo of a marked page, from Ezer, the share
  target (Android: Share → Daf) or the Paper pages view. Claude (CLI, only the Read tool, `--add-dir`
  `/srv/docker/daf/pages`) transcribes it line by line in English or Hebrew, flags marked lines, and
  copies margin handwriting. Marked lines are kept at once; each run of adjacent lines is one `paper`
  highlight with the page, and a margin note beside it becomes its note. The book comes from the
  caption, then the running head, then the last paper page in the past two weeks; otherwise Daf asks.
  A paper book with no vault note gets a minimal one in `Reference/books` (type: book, format: paper).
  Photos stay in `/srv/docker/daf/pages`. About 15 seconds a page.
- **Torah shelf** (`torah.py`, web `#torah`): Sefaria's calendar (diaspora, home time zone) gives the
  week's parasha with aliyot and the haftarah; each becomes a doc (`where_ = 'torah'`) of verse blocks,
  Hebrew (nikud, no cantillation) beside the JPS English. Both / עברית / English toggle in the reader.
  The Feed's "Divrei Torah" folder supplies the week's divrei Torah and episodes, those naming the parasha first.
  Highlights go to `Reference/torah`, each with its verse.
- **Sefaria's library** (`sefaria.py`, `web/sefaria.js`; `#torah/library/<category>/…`, `#torah/book/<title>`):
  the Torah page's Library half. Every route is a GET (opening only fetches and keeps), so a test that
  fakes non-GET calls still opens texts. `/api/sefaria/toc?path=` is one level of Sefaria's `/api/index`
  (trimmed to names, kept as `toc`, with `recent` at the top: `sef:` docs not by Torah/Haftarah, by last
  sitting); `/book?title=` is `/api/v2/raw/index` + `/api/shape` as a tree of nodes (`secs` labels, Talmud
  2a/2b; `open` for a depth-1 node) with `read` (opened refs → progress); `/open?ref=` → `{id, at}`;
  `/find?q=` is `/api/name` (`ref` to read, `book`, `go` for a node, `hits`); `/go?ref=` opens a node or
  sends a book to its page; `/links?ref=` is `/api/links?with_text=0` by category (`ORDER`, `FIRST` then
  oldest); `/text?ref=` one linked passage. Kept in the `sefaria_cache` table (`toc` 14 days, `book:`,
  `links:`, `text:` 30, `name:` 7; a stale copy serves when Sefaria fails, and a 400/404 is `NotFound`).
  A unit is a depth-1 address (a chapter, an amud, a chapter of a depth-3 commentary) or a depth-1 node;
  it becomes doc `sef:<ref with _>` (kind and `where_` `torah`, author its Hebrew ref, category Sefaria's
  primary category) with verse blocks `{n, ref, he, hh?, x, h}`: `x` is the English or else the Hebrew,
  `h`/`hh` keep b/i/small/big (balanced), cantillation dropped as on the shelf. Kept for good: a second
  open never asks Sefaria. Its meta (`ref`, `book`, `next`/`prev` as units, the versions) is
  `sefaria_cache` `doc:<id>` and comes with `GET /api/docs/{id}` as `sefaria` (the parasha's gets its
  book, so its verse numbers open links too). In the reader (`C.Sefaria.opened`, reader.js) the verse
  numbers open the connections popup, the chapters on either side go under the text (`location.replace`)
  with the versions' titles, and `.heonly`/`.enonly` verses show in every language view. Earlier weeks
  on the shelf are `author IN ('Torah', 'Haftarah')` only; the vault note's line for a library highlight
  is the block's `ref`.
- **Sefaria UX round** (2026-11-30, from three UX audits): a text opens at its verse through the reader's
  `#read/<id>/p:<i>` (setFocus; `R.keepBar` keeps the bar through a jump, as does the language switch,
  which keeps the top verse in place); chapters before/after use `C.swap`; `leaveDoc` sends a torah doc
  opened straight to its book (or `#torah`). Highlights on verses keep to a lane (reader.js `lanes`/`laneAt`:
  the number, Hebrew and English are one text, so a highlight over verses marks and saves only the language
  it starts in; offsets unchanged). The popup sits under (or over) the verse, a sheet on a phone with the
  verse scrolled above it, follows `#main`'s scroll; Back (shell.js `closeFront`) and Esc (a window capture
  listener, before focus.js) call `C.Sefaria.back()`: up a level, then closed. Verse numbers are
  `role=button` (Enter/Space), taken in the capture phase so a highlight's bar doesn't open under them.
  Commentaries number every comment `v:c` (blocks' `n`), `.vgroup` spaces each verse's first. The search
  draws only the answer to what's in the box (`S.findN`), Enter waits for it, and it's dropped on leaving
  except for a read and back (`S.qAt`). Shelves with no books are left out and a shelf of one shelf shows
  that one; exact names lead `find`. Each shelf's and book's scroll is kept for Back; long books
  (>80 parts) fold their top parts (`details.sffold`); a tractate's sides pair up (`.sfdaf`). Open looks in
  Daf's own docs first (`_kept`: a ref's chapter by its prefixes), so it works with Sefaria down.
- **Lookup** (`lookup.py`): select one word → Define (Hebrew: Sefaria's BDB, Klein, Jastrow; English:
  Wiktionary; cached in kv). "In this sentence" and Translate (a Hebrew phrase) ask Claude, ~10 s.

## Books in Daf (the EPUB reader)

- **Engine:** foliate-js (MIT, the core of the Foliate e-reader), vendored as-is in
  `web/vendor/foliate-js` at commit 78914ae; `web/book.js` is Daf's reader around it, inside the same
  reading view as articles (contents and search left; Info / Ask right; the Notebook beside it; Aa menu shared).
- **Files:** every Calibre book (`library.rebuild` now includes all of them) with EPUB, KEPUB, AZW3,
  MOBI, FB2 or CBZ; served from `cwa-library` by `/api/ebooks/{id}/file`. Books → Your library lists
  them; a book page has "Read in Daf".
- **Reading:** Scroll or Pages (two columns on a wide screen without the panel), themes Auto / Light /
  Sepia / Dark, Source Serif, Literata, Frank Ruhl Libre (Hebrew), Atkinson Hyperlegible, Figtree or the
  book's own font, size / line spacing / width, justify. Footnotes open in a popover by the link.
  The footer has the chapter, minutes left in it and in the book, and the percent (tap it to jump).
  Keys: ← → (space in Pages), t contents, / search, l listen, h/n highlight/note a selection, b bookmark,
  ] panel, ? the list. The footer also shows the printed page when the EPUB has a page list.
  The screen stays awake while a book is open.
- **Position:** an EPUB CFI per book in `book_positions` (and localStorage), so phone and desktop agree;
  the newest wins on open ("Picked up at 45%"). If the Kindle is further along (KOReader page turns),
  Daf offers to go there by percent. A newer Daf position also wins on the Books page.
- **Highlights:** source `epub`, anchored by CFI, into review and the book note's Daf region
  ("**Read in Daf** · chapter"). The Notebook (sketchbook.js) shows every highlight in the book (Daf's,
  the Kindle's, audiobook and paper ones) as cards on its chapter's page and in its List; a tap goes to it.
- **Bookmarks** (`book_marks`): b or the ribbon in the top bar; listed at the top of Contents.
- **Listen:** Kokoro reads from the top of the screen a paragraph at a time (`POST /api/tts/text`),
  highlights it, follows it across pages and chapters; speed, sleep timer (15–60 min). Counts as reading.
- **Time:** beats every 15 s while active (2-minute idle cutoff) → `ebook` sessions, "Books in Daf",
  counted by default, written to the vault reading log like article minutes.
- **Series:** Info shows the Calibre series and the next book; near the end Daf offers to start it.
- **Kindle highlights in the book:** placed by KOReader's xpointer (`DocFragment[n]` is the section, the
  element path narrows it), then matched on their words (first 8 and last 6, whitespace and quotes squashed),
  falling back to the whole section and then a search; drawn like Daf's own, with "Kindle" in the toolbar.
- **Daf → the Kindle** (the Daf plugin, not kosync, which stays on Komga): when a book opens in KOReader the
  plugin asks `GET /api/kindle/book?md5=` and (1) if Daf's position is newer than the Kindle's last page
  turn in that book and more than 1% away, asks "You read further in Daf… Go there?" (GotoPercent; "Stay
  here" is remembered for that position); (2) adds Daf highlights (source `epub`) as KOReader annotations,
  found with `findAllText` on the first 10 and last 7 words (`findText` from the start finds nothing on
  2025.04), with the Daf note; each is acknowledged (`kindle_pushed`) and also remembered on the device.
  When those come back in the sidecar, the importer skips them as duplicates of the Daf highlight.
  Tools → Daf → "Get my place and highlights from Daf" does it by hand. Tested in the emulator.
  (0) Before (1), when `/api/kindle/book` says `audio: true` (the book has an ABS item), the plugin asks
  `GET /api/kindle/audio?md5=&since=` with since = the newer of its last page turn and Daf's `updated`,
  plus 60 s (`askAudio`). `audiomap.kindle_offer`: ABS's place (`playable`: at > 30 s, not finished,
  lastUpdate > since) → `to_book`; a prepared book's points answer at once (`how == "words"`), else
  `{pending: true}` and `to_book(exact=True)` (whisper) runs on a thread `daf-kindle-audio`, kept in
  `_offers` by (book, item, second). The plugin asks again every 5 s, 8 times at most, while the same
  document is open, then offers "You listened further in the audiobook… Go there?" (`offerAudio`): the
  words found with `findAllText` (first 10, then first 6, then last 6; the hit nearest the fraction),
  `GotoXPointer` with the old page on the link stack, else GotoPercent. No offer when the place is within a
  page of where the book is; "Stay here" is remembered per md5 by ABS's lastUpdate (`declined_audio`).
  When nothing comes, (1) runs as before. Closing a book with an audiobook, or sleeping in it, posts the
  page to `/api/kindle/where` whether or not Sound is on (`sendPageForAudio`), which keeps it per book in
  kv `kindle_page:<book>` for Listen from here. Tested in the simulator against a stand-in for Daf
  (pending, then the offer; Go there on the page with the words; the page posted on close).
- **Colors:** yellow, green, blue, pink, purple (KOReader on the Kindle draws them all gray).

## Highlights, everywhere (`web/hl.js`, `daf/jump.py`)

- **The look:** a soft fill with a firmer underline (`--hl-<color>` and `--hl-<color>-line`, for
  light, dark and sepia). In books, `HL.draw` draws on foliate's overlay from the text boxes only (an
  empty paragraph inside a highlight draws nothing), blended multiply in light themes and screen in dark.
  A dot at the end means a note. Articles use `<mark class="hl">` with the same tokens.
- **The toolbar** (`#selbar`, a pill): over a selection, Highlight / Note / Define or Translate / Ask /
  Copy; over a highlight, remove (the colored circle; Undo in the toast), note, tags, the five colors,
  and … (copy, ask, share as image, view in notebook, favorite, auto highlight). The reader in front
  supplies what only it can do (`HL.active`).
- **Auto highlight** (per device, on with a mouse, off on touch): selecting more than one word highlights
  it at once; Alt (⌥) selects without. Selections grow to whole words. A highlight over existing ones
  merges with them (`replaces`), carrying notes, tags, favorite and review history (`review.carry`).
  Article highlights can span paragraphs (`pos.be`, the end block). Karakeep's highlights, which come
  without a position, are found in the text by their words.
- **Open at the exact spot:** every highlight row carries `open` (`jump.py`): `#ebook/<book>/hl:<id>` when
  Calibre has a file (Daf's by CFI, the Kindle's by xpointer, audiobook and paper ones by searching their
  words), `#read/<doc>/hl:<id>`, or `#book/<id>/hl:<id>`. The spot flashes. Used by the Highlights page,
  book pages, the Notebook, review (o), On this day.
- **Highlights page:** search (text, notes, tags, titles), source chips, color, tag, favorites, order
  (newest, by book in reading order, oldest), export of what's showing as Markdown, CSV or JSON
  (`/api/highlights/export`). Book pages list highlights in reading order by chapter, with Export.
- **Tags and favorites** live in `review_state` (`tags` JSON, `fav`). Tags go into the vault note as
  `#tags` on the quote's last line; a Kindle highlight with tags gets an entry there. Favorites come up
  twice as often in review.
- **Share as image:** a 1080×1350 card (the quote beside its color, title, author), with Share, Copy and
  Download.

## Home, stats, the … menu

- **Library home** (`home.py`, `#library`): shelves of cards: Continue reading (books + articles in progress),
  Recently added, Quick reads (≤10 min), Long reads (≥30 min), Recently highlighted, New in the Feed.
  Configure hides shelves (localStorage `daf.homeHidden`).
- **Stats** (`stats.py`, `#stats`): streaks (days at the hour, days reading, best), two weeks of dots,
  totals and the Year 30 projection at the last 30 days' pace, minutes by hour and weekday (90 days),
  sources, highlights per week, books waiting (2–97%, untouched 14+ days), reading now, finished, and
  "On this day". Today shows the streak and On this day; the Kindle screen shows the streak.
- **Summaries and tags:** Library documents with text get a two- or three-sentence summary by Claude
  (`reader.summarize`, job `summary`, six per sync, never private ones), shown in Info ("Summarized by
  Claude") and as the list snippet; Feed items have a "Summarize with Claude" button. Karakeep's tags
  (mostly its AI's) are kept in `docs.tags`, shown in Info, and the Library list filters by one.
- **Inline tags:** ".shame" or ".big-idea" in a note tags the highlight: a Daf note when you
  finish typing it (focus leaves, or Save in review); a Kindle note when it's new or changed on import
  (`review.dot_tags`, `add_tags`, never removing).
- **Add to Daf** (the + by Library, a file dropped anywhere, or a link pasted outside a text field): links go
  to Karakeep at once (`/api/add/link`); EPUB, MOBI, AZW3, FB2 and CBZ into Daf's import folder
  (`importer.queue`, `DAF_INBOX`), then Books; PDFs to Karakeep as assets (`/api/add/file`).
- **Library and Feed lists:** order by newest, oldest, published, shortest, longest or started first (per
  list, on this device). The **Shortlist** (★, f) is Karakeep's favourites, two-way, until archived. In an
  article, ↑ ↓ in the top bar (Shift K / Shift J) open the previous or next item of the list it came from;
  Preferences → Reader → "After Done or Later, open the next one" (per device).
- **Never again:** in review (x) or a highlight's …, a highlight leaves review for good (status `never`);
  "Back into review" undoes it. **Follow in the Feed:** Add to Daf can subscribe FreshRSS to a site, in a folder.
- **Reading settings for one book:** Aa → "Just for this book" keeps that book's typeface, size, spacing,
  width, layout and justification (localStorage `bookType.<id>`); the theme stays the app's.
- **Hardcover** (`hardcover.py`, `web/hardcover.js`; key HARDCOVER_API_KEY from the vault's `.claude/.env`): the vault's
  own two-way sync (`.claude/scripts/hardcover-sync.py`, every 30 min) owns the book notes' status, rating, review and
  progress, so Daf never writes those keys; it talks to Hardcover, and that sync pulls the change into the note.
  Daf sends progress from its own reader (forward only, never to a finished book; every 30 min in the sync loop) and
  moves a Want-to-read book it sees you start to Reading; marks a book Read with a date and an optional rating when
  you say so (book page, the end of a book in Daf, or Today when the Kindle reaches 98%+). Books match by the vault
  note's `hardcoverBookId` (231 of them) or a link made on the book page (`hc_links`, search by Calibre ISBN, then
  title). Books shows the Want to read shelf. **Hardcover marks a book Read, dated today, the moment it's rated**, so
  Daf only rates Read books, and re-reads the book after a status change instead of adding a second read.
- **Flashcards** (`cards.py`, table `cards`): from a highlight's … (toolbar, row, or the review
  card's Flashcard), a fill-in-the-blank (tap the words to hide; stored as `{{…}}` in the text) or a question and
  answer; "Suggest with Claude" proposes both. Due cards follow the day's highlights in Review: space shows the answer,
  1 Again (once more today), 2 Hard, 3 Good, 4 Easy; new cards come back in a day (Easy: four), then the interval grows
  by the card's ease, Anki-style. Up to `cards_per_day` (5) new cards a day.
- **Newsletters** (`sources/newsletters.py`): Daf reads the Proton mailbox through Proton Mail Bridge (IMAP
  127.0.0.1:1143, the office agent's PROTON_* keys from `/srv/office/.env`), read-only (BODY.PEEK, readonly select of
  "All Mail"), and finds senders with List-Unsubscribe / List-Id. Preferences → Newsletters lists them (likely
  newsletters first, shops folded away, private ones never) and the ticked ones (`settings.newsletters`) come in as
  Library documents of kind `email` (ids `nl:<hash of Message-ID>`, last 30 days, every 15 min), cleaned of newsletter
  chrome (preheader padding, app buttons, icons, footer), with the web version as the original. Reading state is Daf's.
  Bridge puts the UID after the literal in FETCH replies.
- **Themed review:** `#review/tag/<tag>`, `#review/fav`, `#review/color/<c>` (`/api/review/themed`): up to
  ten of those highlights, shuffled, with the same keep / less / note; linked from the Highlights page.
- **Article … menu:** document note, read aloud, ask, move, reset progress, edit title and author
  (`doc_edits`, laid over Karakeep's and FreshRSS's after every sync), open/copy the original, open the
  vault note, keyboard shortcuts (m, ?, o, Shift L/N/R/C/M).

## Goals, books, search, and sending to the Kindle (2026-10-09, late)

- **Goals** (`goals.py`, `web/goals.js`, Preferences → Goals, `#prefs/goals`):
  - **The goals:** one per kind, each on or off: reading time (a day, week or month); pages
    (a day or week); books (in Year N, a calendar year, or by 35); days with reading a week; a
    streak at the goal; highlights a week; and days with the daily review a week. Presets:
    Gentle, Year 30, Deep.
  - **History:** each goal keeps a dated `history` in settings.json. A change counts from today,
    so earlier days, streaks and the year grids are judged by the goal they had (`T.grid`
    returns each day's `targets`).
  - **The main goal** drives the ring on Today. `/api/today` and `/api/phone/widget` add `main`
    and `goals[]`; `/api/kindle/*` adds `main`. `goal` stays the day's minutes target, because
    the Kindle adds its own minutes to it.
  - **Pages:**
    - Kindle page turns of 5 s or more, each page once a day;
    - `ebook_pages` from Daf's reader (pages shown for 5 s);
    - paper pages logged as `· 32 pages ·` in the reading-log line (`sessions.pages`); a line with
      `· p. 112–136 ·` also gives `sessions.page_from`/`page_to`, and `· [[note|title]] ·` or
      `· *Title* ·` names the book (`sessions.item`), see `daf/sources/paper.py`.
  - **Books:** Hardcover read dates plus Daf's ≥97%. Manga volumes don't count unless the books
    goal's switch says so.
  - **Previews and milestones:** previews use your own pace (`goals.pace`). Year 30 milestones
    get a small celebration once per device.
- **A book's page:** reading stats from `bookstats.py`:
  - time across the Kindle, Daf and the audiobook;
  - sittings;
  - Kindle pages an hour;
  - the last 30 days;
  - time left and a finish date at the recent pace.

  "Review these" reviews that book's highlights (`#review/book/<id>`). How often the book comes
  up in the daily review is More / As usual / Less / Never (`book_review`; Less is ×0.35, More
  ×2.5, Never leaves it out).
- **Search inside saved text:** FTS5 over `doc_content`, kept up to date by triggers and filled
  once (`docs_fts`). ⌘K shows the title and a snippet; opening a result goes to
  `#read/<id>/q:<words>`, which scrolls to the first match and marks it.
- **Several at once:** in Library and Feed lists:
  - Cmd/Ctrl-click or the round checkbox picks a row, Shift-click picks a range, and x picks the
    current row. On a phone, Select turns tapping into picking.
  - The bar at the bottom archives, moves, marks seen, shortlists, saves or sends to the Kindle
    (`POST /api/docs/bulk`).
- **Send to Kindle** (`kindlesend.py`): from an article's … menu or the bulk bar.
  - Daf makes one EPUB 3 of the articles, right-to-left for Hebrew; several articles become a digest.
  - It goes to `/srv/koreader/Libros/Daf` (`DAF_KINDLE_DIR`), which Syncthing hands to KOReader.
    A sandbox must set `DAF_KINDLE_DIR` to a scratch folder.
  - **Back from the Kindle:** each EPUB is recorded by KOReader's partial md5 (table `kindle_epubs`,
    refilled from the files by `kindlesend.scan`, since every chapter carries `<meta name="daf-doc">`).
    - Highlights made in it belong to their articles: chapter n of the xpointer is the nth article, and
      the words place them in the article's text. They open at their spot, go to the article's clipping
      note with any note typed on the Kindle, and the daily review shows them under the article.
    - Deleting the EPUB on the Kindle (its sidecar goes too) keeps the highlights. Deleting one
      highlight on the Kindle removes it from Daf.
    - Page turns in it are article reading, split by each article's share of the text, and set each
      article's progress. A digest never shows up as a book.
- **Tags on documents:** "+ Tag" / Edit in the info panel opens the highlight tag editor. Karakeep
  items attach and detach their tags in Karakeep; feed items and emails keep them in Daf. Saving a
  feed item to the Library takes its tags along.
- **Saved views:** "Save view" on a list keeps its tab, tag and order in settings.json (`views`) and
  in the sidebar under Shortlist (`#view/<id>`).
- **Flashcards for Anki:** Highlights → Export → a tab-separated file Anki imports
  (`/api/cards/export`). Cloze cards become `{{c1::…}}`.
- **Highlights → Review these:** a themed review of whatever the filters show (`#review/filter/<query>`).
- **PDFs as printed** (`web/pdfview.js`, pdf.js 4.10.38 vendored in `web/vendor/pdfjs`, Apache 2.0):
  `#pdf/<doc>[/hl:<id>]`, opened by the text view's Pages button.
  - **Pages:** drawn as they scroll into view, with a text layer to select on; selections snap to whole
    words.
  - **Highlights:** drawn on the page in Daf's colours. A highlight made on a page keeps `pos.pdf`
    (`{pg, r}`, rects as fractions of the page) and, when its words are in the text view, its place
    there too. One made in the text view is found on the page by its words.
  - **Reading:** zoom with + and −. The page is remembered, progress is the page you're on, and the
    time counts as reading.
- **Shelves** (`web/shelves.js`, tables `shelves` and `shelf_books`): your own groups of books.
  - A Shelves row on Books, and `#shelf/<id>` with Rename and Delete.
  - Chips on a book's page to put it on or take it off a shelf.
  - **Hardcover lists are shelves** (`shelves.hc_list`, `hardcover.sync_lists`): every list made on Hardcover
    comes in with the half-hourly Hardcover sync, and a book put on or taken off it in Daf changes the list
    at once (`insert_list_book` / `delete_list_book`), as does a rename. Only books Daf knows on Hardcover
    take part, private books never go up, and Daf never makes a list (lists can be public). Deleting one
    is done on Hardcover; its shelf then stays in Daf as an ordinary one.
- **Readwise, the years before Daf** (`sources/readwise.py`): the Readwise exports in `Reference/clippings`
  (bullets ending in a "View Highlight" link, with "Note:" under them) are read on every sync and never
  written. Each highlight keeps its Readwise id; it hangs off the Library's copy of the page when there is
  one, otherwise a `rw:` article whose vault note is the Readwise note. They come up in the daily review,
  and Highlights has a Readwise filter.
- **A highlight on a Feed item saves it to the Library**: the server saves it after the
  first highlight and the reading view moves to the Library copy (`saved_as`).
- **One-word highlights** from the browser extension (or Karakeep) are found as whole words in the reading
  view, the words before them choosing between the places they appear.
- **Filters on lists:** Filter in a Library or Feed list narrows it by source, author, length, date added,
  highlighted or not started. The filtering happens on the server (`/api/docs?source=&author=&minlen=&maxlen=&since=&hl=&fresh=`).
  The active filters show as chips. A saved view keeps its filters; "Save to the view" updates them.
- **Send to Kindle images:**
  - Fetched six at a time, shrunk to 1200 px wide, and kept to 20 MB at most.
  - Only public addresses are fetched, with redirects checked too. Tracking pixels and icons are left out.
  - Needs Pillow, which is in requirements.txt.
- **Read aloud follows the sentence:** `H.follow` in `web/hl.js` marks the sentence Kokoro is on with the
  CSS Custom Highlight API (`::highlight(daf-speaking)`, the `--speak-line` colour), timed by
  characters. It works in articles and in books. The page's DOM and the shells' `[data-tts]` and
  `[data-bt]` buttons don't change.

## Later additions (Phase 8)

- **PDFs** (`pdfdoc.py`): opening a PDF in the Library queues a `pdf` job: Daf downloads it
  (Karakeep's asset if any, else the URL; on a certificate error it tries the host with/without
  `www.`, never without verification), keeps it in `/srv/docker/daf/pdf`, and reads its text with
  pypdf into paragraphs with page markers. Running heads/feet repeated on 40% of pages are dropped.
  "Pages" in the reader opens the file itself (`/api/docs/{id}/pdf`).
- **Tweets:** X's '(2) Name on X: "…" / X' title becomes "Name on X" with the first tweet as the
  lead; repeated avatars are hidden; each tweet gets a thread rule.
- **Vault search** (`vaultsearch.py`): ⌘K adds vault notes (names first, then `grep -F` over the
  text, hidden folders and `.claude` skipped; more in settings `vault_search_exclude`). Results open
  in Obsidian (`obsidian://open`).
- **Torah essays:** `Reference/torah/<parasha>/*.md` (Covenant & Conversation) for the week show on
  the Torah shelf; they open in Daf as docs `ve:<hash>` (markdown → blocks, clipping furniture
  dropped) and highlights go back into the same note's Daf region.
- **Devices:** `POST /api/save {url, title}` with a device token saves a link (Mac, Shortcuts).
  Mac menu-bar brief: `mac/NEXT.md`. Android widget brief: `android/NEXT.md`.

## Sources (Phase 1)

- **Kindle:** KoInsight's database (history; current only when KoInsight syncs), and the
  Daf KOReader plugin once installed, which posts page turns on sleep, on closing a book,
  and when Wi-Fi connects. Turns are stored once per (book md5, start) whichever way
  they arrive. Sittings = turns less than 10 minutes apart.
- **Audiobookshelf:** `absdatabase.sqlite`, read-only. Audiobooks count; the podcast
  library is stored private, never named, never counted. Playing in Daf goes through ABS's API
  (`absapi.py`, see "The Podcasts tab, Audiobookshelf…" below), and its sessions come back here.
- **Paper:** the reading-log notes in the vault, found by `type: reading-log`.

## The Kindle

`tools/install-kindle.sh` copies `kindle/daf.koplugin` over SSH (Tailscale, :2222), creates
`settings/daf.lua` with the URL and a device token the first time, and checks the Lua on the
device. Restart KOReader afterwards. Menu: Tools → Daf (Open Daf, today's minutes, send now,
sleep screen on/off, open Daf on the first wake of the morning). Turning the sleep screen off
restores the previous screensaver message.

**The Daf tab** (`dafscreen.lua`, drawn with `canvas.lua` like Home since 2026-10-20): today's
minutes and bar, the day's review (Keep / Less often, ‹ › or swipe), and the nightstand (tap a
book to open it). It draws from the
last `/api/kindle/home` answer kept in `settings/daf.lua`, so it works with Wi-Fi off; taps made
offline wait in `pending_review` and go to `/api/kindle/review` on the next sync. Books are found
by KOReader's partial md5 over the reading history, then by title in the file name. A gesture can
open it: Gestures → pick one → General → "Daf: open the Daf screen".

Testing without the Kindle: the KOReader Linux build (v2025.04, same as the Kindle) runs under
`xvfb-run` with `EMULATE_READER_W=1236 EMULATE_READER_H=1648 EMULATE_READER_DPI=300`, the plugin
symlinked into its `plugins/`, and a user patch that calls `showScreen()` and `Screen:shot()`.
Point it at a copy of the state (`DAF_STATE=… uvicorn daf.app:app --port 8441`) so taps don't
touch the real review. JSON `null` arrives in Lua as a function; `denull()` strips them.

## Tools

- `tools/shot.py OUT.png [--path /#sources] [--mobile --width 390 --height 844] [--dark] [--full]`:
  signed-in screenshot through the headless Chrome container.

## Manga (`daf/manga.py`, `web/manga.js`)

Komga is the library and Daf is where it's read; nothing is copied out of Komga.

- **Pages:** `#manga` shows the series and the ones under way, `#manga/<series>` a series' volumes, and
  `#mread/<book>[/<page>]` is the reader, full screen.
  - Right to left by default, left to right, or one long strip for webtoons.
  - Two pages side by side when the screen is wider than tall, with wide spreads alone and "Shift pages"
    for pairs that start wrong.
  - Tap the sides, swipe, or use the arrows to turn pages; tap the middle for the bars; pinch or
    double-tap to zoom. The choices are kept per series.
- **Progress:** goes to Komga as the Kindle's account (`kindle@tiresia.xyz`), so the Kindle opens where Daf
  left off and `manga-track.py` takes a finished volume to AniList. Daf reads both accounts and shows the
  furthest, so progress from Kahon (Mihon's Komga tracker) shows up too.
- **Images:** pages are shrunk to the screen as WebP in four sizes and cached under
  `STATE/manga-cache` (3 GB at most, oldest dropped first).
- **Minutes:** time in the reader is source `manga` ("Manga in Daf", counted by default), one session per
  series a day.
- **Kindle volumes:** `manga.refresh_index` (after each sync, outside its transaction) keeps the KOReader md5
  of every file in `/srv/media/manga` (`manga_files`) and ties Daf's book rows to Komga (`manga_books`),
  by md5, by file name, or by `series-map.json` and the volume number. Those rows leave Books, their Kindle
  time is titled by series, and the books goal leaves them out unless manga counts.
- **Keys:** `/srv/docker/manga-import/komga.json` (mode 600, manga-track's), read in place.
- **AniList (`daf/anilist.py`, `web/anilist.js`, 2026-10-26):** `manga-track.py` (cron, :25 every hour) sets
  progress on AniList with the sign-in Daf keeps in `STATE/anilist/token.json` (mode 600; AniList's implicit
  grant, a year at a time: the client id is in settings, the redirect is `/anilist`, which `sw.js` lets
  through). The script leaves `{at, summary, error}` in `/srv/docker/manga-import/last-run.json` for the
  Preferences card and the Sources check. It used Suwayomi's tracker until Suwayomi was retired the same day;
  what Suwayomi's reader had marked read is kept in `suwayomi-snapshot.json` and still counts.


### Manga sources (`daf/msources.py`, `web/msources.js`, 2026-12-03)

Mihon/Tachiyomi extensions, run by Suwayomi's server as an engine with no screens of its own (the `suwayomi`
container: `WEB_UI_ENABLED=false`, basic auth as `daf`, the password in `/srv/docker/suwayomi/daf-password`,
published on 127.0.0.1:4567 only). Daf talks to its GraphQL API (`gql()`); no repo is built in.

- **Pages:** `#msrc` (followed series, installed sources, the download queue), `#msrc/ext` (repos, extensions,
  languages, 18+, download new chapters), `#msrc/s/<source>[/latest|/search/<q>]`, `#msrc/find/<q>` (every
  source at once, six at a time, 45 s at most), `#msrc/m/<manga>`. Routes are `/api/msrc/...`.
- **Reading:** a chapter is the book `src-<chapter id>` to `/api/manga/books/...`, so `web/mreader.js` reads it
  unchanged; its series is `src-<manga id>` (per-series reader settings work). Pages go through
  `manga.page_image` (shrunk and cached like Komga's). Progress goes to the engine (`lastPageRead`, `isRead`);
  minutes are source `manga`, one session per series a day.
- **Following** is the engine's library; its update runs every 12 hours. On first use Daf turns off its
  "skip series not started / with unread chapters" so every followed series is checked.
- **Downloads** are CBZ with ComicInfo.xml in `/srv/media/manga-sources/mangas/<source>/<series>/`, mounted
  read-only in Komga as `/data/manga-sources`, the **Sources** library (ComicInfo import on). `manga.shelf()`
  leaves that library out (found by its folder, which only an admin account is told).
- **From the Kindle:** after each sync, `msources.from_komga()` marks read the downloaded chapters that Komga
  has as completed (series folder = the engine's title with `\/:*?"<>|` as `_`, book number = chapter number).
- **AniList:** a finished chapter (or one marked read) pushes the highest read chapter number (forward only,
  on a thread of its own), only for a followed series (`inLibrary`) or one linked by hand (`by: hand`). Links live in kv `msrc_anilist` (`{manga id: {id, title, url}}`, `{id: null}` = no match or unlinked);
  automatic only when the title is AniList's name for exactly one manga. Daf's choices are kv `msrc_prefs`.

## Offline

What you do with no network is kept on the device and goes to the server when it's back; what you read
can be kept ahead of time.

- **The outbox** (`app.js` `OUTBOX`, `localStorage daf.outbox`): book places, highlights, bookmarks;
  article highlights, notes, tags, status, progress, star and title; reading time (articles, books,
  manga); the daily review and cards; paper minutes; reading notes. Each write carries `X-Daf-Op`
  (a random id); the server keeps the first answer to each op for a month (`ops` table) and gives it
  again for a repeat, so nothing counts twice. A write waits at most six seconds on a connection that
  doesn't answer, then goes to the outbox. While it waits, the page gets the answer it would have had
  (a highlight's id is the server's own hash). Time is kept with each write (`at`): an offline review
  counts on the day it was done, a highlight keeps when it was made, paper minutes their day.
- **Shown:** "Offline · N waiting" in the corner (tap: send now); Today counts the minutes still on
  the device. What needs the server (Ask, summaries, Send to Kindle, adding links) says so offline.
- **Kept ahead:** `GET /api/offline/plan` names what to keep (the pages' own requests, character for
  character: Today, the review for today and the next three days, the Library and Feed lists, Books,
  Highlights, manga; `docs` to keep with their pictures; `ebooks` files; covers). Daf for Android keeps
  it natively; in a browser or the Mac app the page fetches it through the service worker every six
  hours. `/api/review?day=` builds a coming day's review now, without repeating the days before it.
- **The service worker** keeps lists also by what they are (where, tab, kind), so a list opens offline
  whatever order this device shows it in.

## Themes and typefaces

- **Themes** (`web/themes.js`): `FAMILIES`, each a light and a dark palette of a few colours (bg, side,
  fg, accent, read, ok, bad, five highlight hues). `T.vars` makes every token style.css uses from them,
  set inline on `<html>` (they win over style.css's own `:root`, which stays as the no-script look).
  - `settings.appearance` = {mode: system|light|dark, light, dark} (`config.clean_appearance`), applied
    from `/api/today`'s settings on every load.
  - `localStorage daf.themeVars` holds both versions, so index.html's first script paints the right one
    before any CSS rule shows.
  - `html[data-mode]` says light or dark, and `meta[name=theme-color]` follows the sidebar.
  - A `daf-theme` event ({name, dark, bg, side, fg, accent}) goes out on every change, for the apps'
    own chrome.
  - The old Aa themes (light, sepia, dark, black) move over once: sepia becomes Paper, black becomes
    Black.
- **Typefaces** (`web/fonts`, made by `tools/fetch-fonts.py`): 24 OFL families from Fontsource, Latin,
  Latin Extended and Hebrew subsets only, about 4.4 MB, with their own `@font-face` rules and unicode
  ranges in `web/fonts/fonts.css`.
  - No Google Fonts request any more. index.html and the book's pages (book.js `fontCSS`) load Daf's
    copies.
  - `T.FACES` / `T.stack(id)` give the reading stack; Hebrew falls back to Frank Ruhl Libre (serif) or
    Heebo (sans).
- **Your own fonts:** `POST /api/fonts?name=<file>` (the raw file; TTF, OTF, WOFF or WOFF2 by magic
  bytes, up to 8 MB) saves to `STATE/fonts`.
  - The family and style come from the file name ("Bookerly-BoldItalic" → Bookerly, 700, italic).
  - `settings.fonts` lists them; `GET` and `DELETE /api/fonts/<file>`.
  - `T.userFontCSS` adds their `@font-face` rules to the page and the book.

## Backups

- **Borg** (a nightly Borg script, 03:30) takes all of `/srv/docker`,
  Daf's state included, and `/srv/dev`. It keeps 7 daily, 4 weekly and 6 monthly archives and mirrors
  them to old the server.
- **`daf backup`** (cron 03:00, before Borg) writes a consistent copy of `daf.db` to
  `STATE/backups/daf-<date>.db.gz` and keeps 14 (mode 600).
  - It uses SQLite's online backup, so it's safe while Daf writes in WAL mode, which a plain file copy
    isn't.
  - Each copy is integrity-checked; a failure goes to Signal through `notify.sh`.
  - Borg then carries the clean copy. Restore: `gunzip -c daf-<date>.db.gz > daf.db` with daf.service
    stopped.
- **Left out:** the manga page cache lives in `STATE/cache/manga`, which Borg's `*/cache/*` rule skips;
  Daf rebuilds it from Komga.
- **What only Daf has:** reading sessions and time, the Kindle page turns the plugin sent, review
  history and state, cards, settings, your fonts. Highlights and notes are in the vault as well.


## Delete, pictures, paywalls, keys, AI, the morning email, feedback, imports (2026-10-12)

This round went down the list of what a full read-later app does and built all of what Daf was
missing, plus four things first set aside as not worth it.

- **Delete** is a status, `deleted`, for a doc in either place (`reader.set_status`; `docs.deleted`
  is when). Every list, count, search and summary job skips it. A Feed item is marked read in FreshRSS
  at once; a Karakeep one stays in Karakeep for `UNDO_SECONDS` (600) so Undo can bring it back, then
  `reader.purge_deleted` (each sync, before `karakeep.sync`) deletes the bookmark and the row. A doc
  with highlights stays as a quiet row (`deleted = 1`) so its highlights keep their title; saving the
  same page again moves them to the new bookmark (`pages.save_page`). Karakeep's sync keeps `deleted`
  as it is. The Feed's 30-day prune takes deleted items with the seen ones. Anything that isn't
  Karakeep's (emails, Torah, Feed items) keeps its row as `deleted = 1` for good, so the sync that
  brought it (which skips ids it has) doesn't bring it back.
- **Undo** (`reader.js` `pushUndo`/`undoLast`): every Done, Later, Shortlist and Delete, single or
  bulk, pushes its inverse; the toast's Undo and z pop the newest.
- **Pictures as highlights**: a highlight whose text is Markdown's picture, `![alt](address)`, with
  `pos.img` the address (`reader.add_highlight(img=...)`, http(s) only). The reader frames the figure
  (`figure.hlimg`); `H.quote` draws it everywhere a highlight shows; the vault gets the Markdown, which
  Obsidian shows. Articles only; books and PDFs' pages still highlight text.
- **The page as you see it**: the extension (0.3.0) sends the page's HTML (`snapshot()` in
  content.js: scripts out, pictures and links made absolute, its own marks unwrapped, up to 6 MB) with
  Save and with the first highlight on a page; the popup's "Give Daf this page's text" sends it for a
  page already saved. `pages.keep_text` finds the article with trafilatura (`content.article`, shared
  with fulltext.py) and keeps it when it has more words than Daf's copy, and clears `ai_summary` so the
  summary is made again from the whole thing. `/api/web/page` answers `where: "deleted"`.
  URL helpers moved from webapi.py to `daf/pages.py`.
- **The extension updates itself** (0.5.1 on, Firefox and Zen): the Firefox manifest has
  `gecko.update_url` = https://daf.tiresia.xyz/extension/updates.json, which they check about once a
  day. `GET /extension/updates.json` offers the newest file in `extension/signed/` (with its sha256),
  and `GET /extension/daf-<version>.xpi` serves it. Both are open, no sign-in: signed builds of the
  public extension code. To ship a change: bump `version` in extension/manifest.json, run
  `extension/sign.sh`, commit the new file in `extension/signed/`; no restart (read from disk). Chrome
  and Arc (unpacked) don't update themselves; Safari's comes with the Mac app.
- **Keys** (`web/keys.js`): one table of scope → action → default keys for lists, articles, books,
  the review and manga; settings `keys` holds your changes (`PUT /api/keys`), `/api/today` brings them,
  localStorage `daf.keys` keeps them for a cold start. Handlers call `DafCore.Keys.is(e, scope, action)`;
  a letter typed with another layout (Hebrew) matches by `e.code`. Every shortcut sheet is
  `Keys.sheet(scope)`. shell.js presses the bound key for the menus (docs/SHELL.md).
- **AI** (`daf/ai.py`): `DEFAULTS` holds the instruction part of each prompt (summary, ask, ask_book,
  word_en, word_he, card); settings `ai` keeps your changes, the model (`""` = `DAF_CLAUDE_MODEL`), the
  ready questions (`/api/docs/{id}` and `/api/ebooks/{id}` send `questions`) and `auto_summary`, which
  `queue_summaries` obeys. `ai.run` is the one place the CLI is called (paper_pages keeps its own,
  with its tools).
- **The morning email** (`daf/digest.py`): settings `digest` {on, hour, feed}; the sync loop's
  `extras()` sends it once a day at the hour in the home zone, only with something new (kv
  `digest_last`, three tries on a day it fails). SMTP through the Bridge (`PROTON_SMTP_PORT`, 1025),
  from daf@tiresia.xyz (`digest.SENDER`, or settings `digest.from`; tiresia.xyz is a custom domain on
  the owner's Proton account, so Proton signs it; changed 2026-10-13) to PROTON_USER. `/api/digest/preview`
  renders it; `POST /api/digest/send` sends one now.
  Private titles are left out.
- **Feedback** (`daf/feedback.py`): kept in table `feedback`, then `gh issue create -R
  franz-rosenzweig/old-daf --label feedback` (the private repo, never the public one; env
  DAF_FEEDBACK_REPO) as lander (the label is made on first use). It carries the
  route, device, window, theme and the page's last errors (`DafCore.errs`, app.js); a private title
  is replaced. Ones GitHub didn't take are tried again by `extras()` for a day. POST /api/feedback is
  in the outbox, so it waits offline.
- **Imports** (`daf/imports.py`): `detect` reads Instapaper, Pocket (CSV zip or ril_export.html),
  Omnivore (zip), Readwise Reader, Raindrop, GoodLinks, Wallabag, Netscape bookmarks, OPML and any
  CSV/JSON with a url column into one shape; table `imports` keeps the items, the options and the
  counts. `POST /api/import` only reads the file; `/start` runs a thread (`_work`: the items read
  once, one item at a time, 0.25 s apart, committing after the save so Karakeep's archive/star/tag
  calls run without the write lock) that `extras()` restarts after a restart. Links go through
  `pages.save_page` (keeps the saved date), then archive/star/tags in Karakeep; highlights are `daf`
  highlights placed by their words (`pos {q}`), never twice. Feeds go through `freshrss.subscribe`,
  skipping ones already followed.
- **Drag and drop** takes several files at once and a link dragged from another tab (`text/uri-list`);
  a drag that starts inside Daf isn't one.
- **Sandbox**: scratchpad `sbf.sh` starts sbfake.py with stand-ins for Karakeep (save, archive, star,
  tags, delete, PDF), FreshRSS (mark, subscribe, subscriptions), the email and GitHub; checks in
  apitest.py (31), imptest.py (15) and uitest.py (29).

## The audit round (2026-10-13)

Two read-only audit agents (server and web) went through Daf; these are the fixes, made on the
`audit-fixes` branch.

- **Nothing slow on the event loop.** The routes that wait on Karakeep, FreshRSS, Komga, GitHub, the
  Kindle send or the database are plain `def`s now (FastAPI runs them on worker threads), reading their
  JSON through the `json_body` dependency (webapi.py's `_body` is the same, as a dependency). The rest
  of the `async def` routes do only quick work. `/api/paper` no longer runs a whole sync: it appends
  the line and reads the paper log back (`paper.import_entries`).
- **The sync commits after each source** (`conn.commit()` before each block in `sync.run`), so the
  write lock isn't held through the next source's network calls.
- **X-Daf-Op is claimed before the write runs** (`_op_claim` puts a status-0 row in `ops`; a repeat
  that arrives meanwhile waits for the answer, up to 20 s, then gets 503 and stays queued; a 5xx or
  401 releases the claim). The middleware's database work runs in the thread pool, and nothing is
  replayed to a request without a cookie or a token.
- **Vault notes after a highlight changes** all go through `vaultnotes.write_for`: an id in `docs`
  gets its clipping note (`write_article`), anything else its book note. A note added in the review,
  over Signal ("n:"), a tag, a removal or a restore on an article's highlight no longer leaves only
  the noted highlights in its clipping note. `write_all` does the same.
- **Saving a Feed item that Karakeep already has** keeps the Library copy (place, Later, note, star,
  tags, summary, text) and only adds to it (`reader.save_to_library`); a page saved again after its
  purge takes the old row's highlights, sessions, books row (its vault note) and note
  (`pages.save_page`).
- **Reading after midnight counts for the new day** (`today.beat_start` keeps a session's start at
  or after that day's midnight), and the three beats (articles, books, manga) are one upsert each,
  so two first beats at once don't fail.
- **Summaries** skip items under 60 words and items that already had a job, so short tweets don't
  hold the queue; `pages.keep_text` drops the old job when a longer text arrives.
- **Private titles**: the phone widget and the Kindle home show "A private book" for one on the
  nightstand; picture highlights are said in words on the phone (`reader.plain`). Asking about a
  private book yourself still sends it to the model (Preferences → AI says so).
- **Feedback** is retried only after its first try failed and two minutes passed (no double issues),
  and one GitHub never took is said on Signal after a day. **The morning email** tries three times
  a day and then says so on Signal.
- **`GET /share`** from another site asks first (a form that posts); the share menu and Daf itself
  save at once (`Sec-Fetch-Site`).
- **Smaller:** `vault_search_exclude` is read from settings again; clipping file names stay under
  200 bytes; a bad date to `/api/paper` is a 400, not a 500 that would block the offline queue; bulk
  status checks the status once and lists per-document failures; the books goal and Hardcover use the
  home time zone; deleted docs leave the home shelf, the Torah page's divrei Torah and the caption jobs;
  the model's errors reach the page in Daf's words (`ai.plain_error`).
- **Web:** the offline queue reads the stored queue afresh for each send and removes only what it
  sent (new writes made during a flush were lost), and sets aside one Daf keeps refusing after five
  tries (`daf.outbox.stuck`, included in Send feedback); queued tag edits keep their tags; a sheet in
  front takes the keys (and Esc closes only it); a Library tag doesn't follow into the Feed; a saved
  view's order can change and be saved; the manga reader doesn't open over a page you've gone to;
  the Notebook's Delete highlight removes it from the text too; picture highlights undo, list in
  Contents and jump to the figure; Forget my place forgets on the server (`DELETE
  /api/ebooks/{id}/position`); leaving an article opened straight from a link goes to its list;
  several dragged links are each saved; key hints and `/` follow Preferences → Keyboard; keys work by
  position with a Hebrew layout (Q no longer opens search; the brackets aren't mirrored); `?` answers
  on every page; the row hover bar is off on touch screens.

## Recovery (`daf/recovery.py`, `web/recovery.js`, 2026-10-13)

`#recovery`, under Library. `GET /api/recovery` builds it from Calibre:
- **The Big Book** is the book whose title matches `BIG_BOOK` (cal:17 now). Its EPUB's NCX contents,
  in spine order, are split into the first 164 pages (The Doctor's Opinion and chapters 1-11, with
  the Fourth Edition's first pages from `PAGES`; the file has no page markers), the stories (Part
  I-III) and the appendices.
- **How far:** each chapter's start is its place in the spine by size, and "read" comes from the
  furthest of Daf's place and the Kindle's progress.
- **Readings and prayers** open with `#ebook/<id>/q:<words>`: book.js `goToWords` finds the passage
  with the reader's search. Only public-domain texts (the Serenity Prayer, St. Francis) and the first
  words of each passage live in the code.
- **More to read** is A.A. literature by name (`OTHER`). Never widen it to general words like
  "recovery" or "addiction": they match books that don't belong on this page.

There's no check-in form and no date counter, on purpose.

## Speed (2026-10-13)

**Slow name lookups (`DAF_SERIAL_DNS=1`, `daf/netfix.py`, 2026-11-12).** Where the resolver answers an
IPv4 lookup and an IPv6 lookup each at once, but asked both together (glibc's usual parallel lookup)
drops one answer, every new host name waits out the five-second timeout. With `DAF_SERIAL_DNS=1` in
Daf's environment, Daf asks for IPv4, then IPv6. Off by default. The real fix is a local caching resolver in front (on
morten, systemd-resolved's stub had been turned off for a DNS container; turning it back on, 2026-11-12,
made every lookup instant, and Daf runs without the switch again).

Daf answers in 5-35 ms; through daf.tiresia.xyz every request costs 250-450 ms (even from the server), so
a page that made several reads and revalidated ~40 files took seconds. Now (measured with 300 ms added
per request: Daf opens 2.0 s → 0.4 s, the Library list 418 → 65 ms, Books 339 → 11 ms, a book opened
before 3.5 → 0.8 s):

- **Fingerprinted files** (`daf/webcache.py`): `/` serves index.html with each script and style as
  `/name.js?v=<sha1[:10]>`; those go out `immutable` (the headers middleware), vendor files for an hour
  with a week of stale-while-revalidate, fonts for a month. `/sw.js` is served with `VERSION` (a hash
  over every file's size and mtime in web/) and `FILES` (the fingerprinted list) filled in.
- **The service worker** (web/sw.js): caches `daf-shell-<VERSION>` (the page answered from here at
  once and refreshed behind; every other file of the page device-first), `daf-data-v1` (API reads,
  network-first, as before), `daf-img-v1` (covers, manga thumbnails and pages, feed icons,
  device-first, 3000 kept) and `daf-books-v1` (book files, device-first, 60 kept; `cache: 'reload'`
  fetches again). A change anywhere in web/ is a new sw.js: the browser installs the new set on the
  next load and the one after runs it; old shell caches are dropped. In Daf for Android book files and
  manga pages pass through (the app keeps them itself, `Offline.intercept`).
- **Pages draw from the device first** (`DafCore.swr` in app.js): Today, the Library and Feed lists,
  Home, Books, Highlights, Manga, Stats, Torah and Recovery render the kept copy at once, then draw
  again in place (scroll kept) if the network brings something new, unless a menu, a sheet, a field
  or a tap since the page was drawn says you're busy. The sidebar's counts do the same.
- **Warm menus**: `warm()` in app.js reads the offline plan's URLs (not books or fonts) a few seconds
  after Daf opens and every ten minutes while it's in front.
- **Books**: book.js fetches the file beside the book's details, from the device when kept, and
  again only if its size differs from Calibre's (`d.size`).
- **Covers and manga thumbnails** go out for a week with a month of stale-while-revalidate.
- Test: scratchpad swtest.py (9 checks), swtime.py (timings) and swupdate.py (an update reaches a
  device), through a forwarder on localhost:18443 inside docker-chrome-1 (container daf-swproxy,
  scratchpad swp/proxy.py, with `/__count` and `/__delay?ms=`), because a service worker needs a
  secure origin and Chrome treats localhost as one.

## Phone fixes (2026-10-14)

- Each Android device has its own token now, named android-<model> (android-sm-s926u, android-sm-t580). Before, the phone and the tablet shared "android", and whichever connected last killed the other's token, which broke Save to Daf with "Daf doesn't know this phone's token". Making an android-* token deletes the old shared row.
- The page tells Daf for Android two things through the `reading` op (docs/SHELL.md): whether the volume keys turn pages, and whether Daf's bar owns text selection. The volume switch is per device, in localStorage `daf.volumeKeys`, and off by default.
- `tools/sandbox.py` runs a sandbox whose outside writes (Karakeep, FreshRSS, Hardcover, Komga progress, the email, GitHub) are stand-ins that print what they were asked. It refuses to start on the real state. Run straight from uvicorn, the sandbox has no sync loop, so shared links stay in its inbox.

## Tips, What's new, and pages that update themselves (2026-10-14)

- `web/tips.js` holds the tips (TIPS: a feature's view, its control's selector, the words) and What's new (NEWS, newest first). Add a NEWS line with each user-facing change. State is in settings.json `tips` {off, seen, news} through GET/POST /api/tips. In the console, `DafCore.Tips.why()` says why no tip shows.
- index.html carries `<meta name="daf-version">` (webcache), and /api/health returns the live version. A page that's older reloads at a calm moment: on the next move outside a reader, or on coming back after 30 s away, never while something plays. Before this, the apps could run an old page for days after an update.

## Daf keeps the Library (Karakeep read only) (2026-10-14)

- settings.json `library.karakeep`: "on" (Karakeep keeps the Library, the old way), "read" (Daf keeps it; Karakeep is only read, for bookmarks made there; nothing is written to it), "off" (Karakeep isn't asked). `daf karakeep-import` moves it from "on" to "read", once; `--again` fills in anything still missing.
- New saves are dl:<16 hex> rows. A "page" job (its own worker thread, `daf-pages`, so it never waits behind a transcript) reads the page: urllib with the public-address guard, then the headless Chrome in docker-chrome-1 (daf/browser.py, DevTools on :9222) for robot checks and script pages. Pictures are kept in STATE/thumbs (/api/thumb/<hash>.jpg, at most 960 px). Uploaded PDFs are kept in pdfdoc's folder.
- A "tags" job gives a new save 2 to 4 tags (ai prompt "tags", Preferences → AI switch), never a private one. A "tagtidy" job asks the model for a tidy-up of the doc tags (kv tag_tidy); Preferences → Library tags applies only the ticked changes.
- **When Karakeep goes for good** (with the owner's OK first): set library.karakeep to "off", `karakeep dump` into the borg backup, stop the web and meilisearch containers, and keep **docker-chrome-1**: browser.py needs it.
- The sandbox has no job workers: run pages.fetch / tagging.tag_doc by hand against its state (scratchpad libtest.py).

## Karakeep retired (2026-10-19)

- settings library.karakeep = "off": Daf asks Karakeep nothing (no sync, no check on Sources). Its containers (web, meilisearch) are stopped and sit behind the compose profile "karakeep" in /srv/docker/docker-compose.yml (backup .bak-20261019-karakeep), so a plain `docker compose up -d` leaves them off. Data stays in /srv/docker/karakeep-app and /srv/docker/meilisearch, in the nightly borg. To bring it back: `docker compose --profile karakeep up -d web meilisearch`, and library.karakeep "read".
- **docker-chrome-1 stays**: daf/browser.py reads robot-checked pages with it.
- What used Karakeep now uses Daf's API for local tools (/api/tools/library, /api/tools/save, /api/tools/docs/{id}; /api/thumb takes a device token), each with its own device token: the desk ("desk", DESK_DAF_TOKEN in /srv/docker/desk/.env: the Saved page, k-capture, save/archive/star, pictures) and the office agent ("office", DAF_TOKEN in /srv/office/.env: `read saved`). The homepage tile is Daf's (services.yaml backup .bak-20261019-karakeep).
- Left for a root moment: keep.tiresia.xyz in /etc/cloudflared/config.yml (and its DNS record) now leads nowhere. The vault script karakeep-sync.py was no longer scheduled; Reference/karakeep/ keeps its 30 notes.

## KoInsight retired; the Feed keeps a month (2026-10-20)

- settings koinsight = "off": no import, no Sources check. The KoInsight container is stopped and behind the compose profile "koinsight" (backup docker-compose.yml.bak-20261020-koinsight); its data stays in /srv/docker/koinsight (borg). Its old annotations still fill highlights (sources/highlights.py reads the file if it's there).
- The Kindle: plugins/koinsight.koplugin renamed .retired and settings/koinsight.lua sync_on_suspend false (backup .bak-20261020), so it doesn't try to sync at every sleep. To undo: rename it back, then restart KOReader.
- Kindle numbers for local tools: /api/tools/kindle?days=N (device token). The desk's Trends and reading card use it with DESK_DAF_TOKEN; the homepage tile "Kindle" uses /srv/docker/homepage/kindle-stats.sh (token "homepage" in kindle-stats.env, cron every 30 min; it replaced koinsight-stats.sh).
- Left for a root moment: koinsight.tiresia.xyz in /etc/cloudflared/config.yml.
- The Feed: feed_expire_days defaults to 30; Preferences offers a week up to a year or never (3650). A larger window makes the next sync fetch once back to its start (kv feed_window). FreshRSS's archiving keep_unreads is now true (config.php backup .bak-20261020), so unread articles stay as long as the window wants them.

## The Kindle: Home, and highlights through the plugin (2026-10-20)

- Syncthing is off on the Kindle (its plugin is disabled), so the Daf plugin now sends each book's notes file (highlights and notes) itself: POST /api/kindle/annotations, kept per md5 in kindle_sidecars, which library.sidecars() reads before any Syncthing copy. On the plugin side the settings keep notes_sent (file → mtime).
- Home (kindle/daf.koplugin/home.lua) draws itself at fixed places, designed at 1236 px. Covers are cached in <data>/cache/daf-home. /api/kindle/home now also gives hebrew_date (Hebcal, cached in kv), parasha (Sefaria calendar) and private_md5s. Settings home_on_start (default on).
- Later the same day: Home lost the review (it's on the Daf tab, now a canvas page too) and the shelves (on Shelves). Shelves got KOReader's own long-press dialog (fm.file_chooser:showFileDialog, after moving the browser underneath to the same folder), a "Move to shelf…" row added with fm:addFileDialogButtons("daf_move"), a Put-it-here bar after Cut/Copy, and Files ▾. canvas.lua C.watchFiles() wraps FileChooser.refreshPath, FileManager.cutFile/copyFile and onToggleSelectMode once, so a shelf redraws after KOReader's own file actions. Don't use KOReader's Menu widget for lists here: Project: Title patches Menu.init and a tap on a plain Menu crashed KOReader in the simulator; ButtonDialog with rows_per_page works.
- Project: Title lays the file browser out again after the plugins register, leaving a second FileManagerMenu with no plugins as fm.menu (the browser itself still opens the first). canvas.lua C.fileMenu() finds the one with the plugins and gives the empty one the same list, so the menu from Home is complete.
- readerprefs.lua puts the global settings KOReader only builds inside a book (status_bar, page_turns, follow_links, long_press, translation_settings, fulltext_search_settings) into the file browser's menu: each reader module's addToMainMenu runs on a stand-in for an open EPUB, with redraws as no-ops, and every callback is wrapped so an error shows a message. Placed by editing the cached ui/elements/filemanager_menu_order table once. Tested by walking every item and callback in the simulator (scratchpad walk.lua, ~1,600 calls, no errors).
- **Covers (2026-10-21), covers.lua.** Shelves used to make every missing cover by opening the book with FileManagerBookInfo:getCoverImage (crengine for EPUB, MuPDF for CBZ/PDF) on the main thread, one per tick, keyed by exact size, so Home, Lately and the shelf grid each opened a book again. Now a size that isn't cached is cut from, in order: a custom cover (DocSettings:findCustomCoverFile), the book's master (<md5>.jpg, ≤600 px tall at 1236 px wide), Project: Title's settings/PT_bookinfo_cache.sqlite3, then CoverBrowser's settings/bookinfo_cache.sqlite3 when its picture is at least 90% of the height asked for (its covers are mosaic-sized). Both databases are opened read only (`SQ3.open(path, "ro")`), looked up by directory + filename, then by filename alone when exactly one row has it (a book moved since it was indexed), and closed after 8 quiet seconds. Only when none of those has a cover is the book opened, and never in KOReader's own process: up to 8 at a time go to a child process (ffiutil.runInSubProcess, like Project: Title's own extraction, crengine cache in cache/daf-covers-cr3, purged after), which writes the sizes asked for and the master. The parent checks every 0.5 s and redraws the places waiting (Canvas:coverReady). A child stuck 90 s on a book is killed; a book that stopped a child leaves <md5>.try and gets <md5>.none next time. To make a book try again, delete its .none.
- The cache is cache/daf-home: gray JPEGs (turbojpeg TJPF_GRAY, quality 88) named <md5>_<w>x<h>.jpg, the masters, .none markers, and keys.lua (file → size, mtime, partial md5, so util.partialMD5 runs once per file version). The key is the file's partial md5, which follows a book to another shelf. The first run of this version (no .v2 file) empties the folder of the old PNGs. C.bookInfo now carries key (the md5 now) next to md5 (the one in the notes); C.isPrivate checks both, so a private book never opened on the Kindle is caught too.
- **The library pass:** Daf:coversAhead runs 3 s after Home shows. It walks the home folder (six deep) and makes each book's shelf-size cover (Shelf.usualCoverSize: the grid with no Cut/Copy bar) in 30 ms slices 0.2 s apart, sending books with no quick cover to the child. While a book is open it checks back every 20 s. It deletes any cached file whose md5 is on the private list, and never makes one for a private book (checked by the file's md5 and by the md5 in its notes). The log says `[Daf] covers: library pass over N books in S s: M made, K to open` and `[Daf] covers: opened N books in S s`. A shelf page makes its covers inside layout while it has under 300 ms spent (none on a partial redraw, since only that region refreshes), the rest one per tick after it's up, then the next page's through Covers.ahead.
- Measured on the Kindle (a standalone luajit over SSH, reading only): a Project: Title cover takes about 4 ms to query, 5 ms to unzstd and 12 ms to scale and crop; writing it as PNG took 62 ms and as JPEG 6.5 ms, which is why the cache is JPEG; util.partialMD5 is 4 to 5 ms a book. In the simulator, the time to fully draw a shelf page with an empty cache went from 1,363 ms (6 manga) and 850 ms (6 EPUBs), with the screen frozen for each, to 34 and 45 ms when Project: Title has the covers; books nothing has a cover for still take that long, but in the child, with the UI loop free (0 ms delay measured); a page already cached draws in 23 to 28 ms, and the next page is ready before the swipe. The Kindle is about 7 to 10 times slower than the simulator on these steps.
- Querying the Kindle's sqlite files by hand: /var (and /tmp) is a 64 MB tmpfs that's nearly full, so anything needing a temp b-tree (GROUP BY, ORDER BY on a blob table) fails with "database or disk is full" unless you run `PRAGMA temp_store=MEMORY` first.
- **The KOReader simulator** is /srv/dev/koreader-emu (README there): KOReader v2025.04 headless at the PW11's size. Its home/plugins/daf.koplugin links to the working copy in /srv/dev/daf-phone/kindle; point its settings/daf.lua at a sandbox. `./emu.sh start --night --ui pt --touch-only`, `shot`, `tap`, `hook 'event DafHome'`. Never at live Daf. Since the server's October OS upgrade, Mesa's llvmpipe threads made every forked child in the simulator (Project: Title's indexing, the covers and download children) hang at exit; emu.sh now sets `LP_NUM_THREADS=0 MESA_SHADER_CACHE_DISABLE=true`. The Kindle never had the problem.


## The taste on stuffs (2026-10-22)

- **What it is:** a public demo at stuffs.tiresia.xyz/daf/ (a static folder, no server): the real web app from `web/`, running in the browser on a sample library, with screenshots and links around it. Source in `taste/`: the page (`index.html`, `taste.css`, `taste.js`, `shots/`), the demo layer (`taste/app/`) and the sample library (`taste/data/`). Rebuild with `python3 -I tools/build_taste.py /srv/docker/stuffs/site/daf`; it replaces that folder (only one it made itself, marked `.daf-taste`). The cover is `/srv/docker/stuffs/site/covers/daf.webp`.
- **How it runs with no server:** `taste/app/demo.js` is loaded before the app's scripts and stands in front of `fetch`: every `api/` call is answered in the browser from `demo-seed.js` (made by the build) and what the visitor does, kept in localStorage `daftaste.v1` (plus the app's own `daf.*` keys). A made-up reader's year is generated per day from a fixed seed, so Today, the week, the Year 30 grid, Stats and the book pages look lived in on any date. Calls it doesn't know answer "That needs Daf's own server, so it isn't in this demo". demo.js also catches `window.DafCore` as app.js makes it, so the sidebar is filtered and the server-only places get their "Not in the demo" page from the very first drawing (a page can draw before reader.js and the later scripts have run; wrapping `navExtra` afterwards once let Recovery through for a moment). `demo-ui.js` (after the classic scripts) adds About this demo (with Reset) and makes exports and downloads from the demo's own data. `demo.css` hides the controls that need the server (Ask, Define, Listen, Hardcover, the account and service cards).
- **What the build changes in the copy (never in `web/`):** absolute paths become relative (`'/api/x'` → `'api/x'`, `/style.css` → `style.css`), covers get a `.jpg` ending (static files in `app/api/cover/`), book.js's pages load `fonts/fonts.css` from the folder, `sw.js`, `pdfview.js` (and pdf.js), `recovery.js`, the manifest and the Recovery line of What's new are left out, and the copy of foliate-js's paginator doesn't lay out a section that is still loading. That last one is a race the live app has too: a resize while a book's section loads (the Kindle notice appearing, the panel opening) runs `render()` before the new `<body>` exists and throws `Cannot destructure property 'style' of 'el' as it is null` (harmless; the load lays it out a moment later). Recovery never appears in the taste. If `index.html` or one of those lines changes shape, the build stops and says which; a new `/api/` call simply answers "not in this demo" until `demo.js` learns it.
- **The sample library:** four Project Gutenberg EPUBs kept as Gutenberg made them in `taste/data/books` (Meditations tr. Casaubon #2680, Walden #205, Pride and Prejudice #1342, The Odyssey tr. Butler #1727), covers made for the demo, three public-domain essays as Daf blocks in `articles.json` (Bacon, Lamb, Schopenhauer tr. Saunders), and made-up highlights, places and notes in `books.json`. The build checks every highlight against its book or essay and stops if one isn't found. Nothing from the real state, the vault or the library goes in, ever.
- **The docs' screenshots** (docs/images) are taken from the same sample library: `python3 -I tools/docs_shots.py [--only hero-light,feed,...]` makes a `--docs` build (it adds `taste/data/docs.json`, a made-up Feed, Torah shelf and Hardcover status, keeps the whole sidebar except Recovery and drops the demo's notes; the build refuses to put it on stuffs), serves it on 127.0.0.1, shoots each screen in Chrome for Testing and frames it like the old ones (same names, sizes, rounded window and shadow; the three phones in their frames). Today is shot in a time zone where it's evening, so it has three sittings (41 of 60 minutes). It fails on any page error, or if Recovery ever shows. appearance.png, torah.png and torah-dark.png aren't retaken there.
- **Checks:** load each screen in light, dark and at 390 px with no page errors, and confirm in the network log that nothing is asked outside `/daf/`. The landing page's screenshots (`taste/shots/`) are taken from the demo; Cloudflare keeps pictures a day, so a replaced one needs a new file name.

## Instagram reels (`daf/social.py`, since 2026-11-06)

- **Daf's server never talks to Instagram.** Instagram treats a sign-in replayed from a server as stolen and locks the account, so Daf keeps no Instagram sign-in and makes no request to Instagram or Meta. (From 2026-10-25 to 11-06 a "reel" job fetched reels with yt-dlp and kept cookies from the browser extension or the apps' Sign in to Instagram; that's all gone.)
- **Saving:** an instagram.com `/reel/`, `/reels/`, `/p/` or `/tv/` link is a video doc (`karakeep.kind_of`) under its canonical address `https://www.instagram.com/reel/<code>/` (or `/p/<code>/`), so a re-share with `?igsh=` finds the same doc. Its title is "Instagram reel" and no job is queued (`pages.save_page`). A stale "reel" job fails at once with `social.OFF`.
- **Opening:** `get_doc` adds `reel`, and `media` when `STATE/media/<id>.mp4` exists from before (played from `GET /api/media/<id>`), else `content_error` = `social.OFF`. `web/reader.js` `reelHead` shows the video or that line, and **Open on Instagram**.
- **Old clients:** `GET /api/instagram` answers signed out, `GET /api/web/instagram` answers `want: false`, and `POST /api/instagram/cookies` / `POST /api/web/instagram` answer 410, so the 0.6 extension and the 0.5.5 apps send nothing that's kept. `DELETE /api/instagram/cookies` (`social.forget`) empties `STATE/instagram/` and kv `instagram`.

## Adding books, and the Kindle's downloads (2026-10-25)

- **Matching** (`library.py`):
  - Calibre's `hardcover-book` identifier (the import and Find details fill it for most books), a note's `hardcoverBookId` and `book_adds` give each row `books.hc_id`. Matching is by that id first, then by title.
  - `norm()` keeps a non-Latin title's own letters (Hebrew titles all used to normalize to "" and matched each other).
  - `slug()` hashes such a title for its vault id.
  - `hardcover.build_map` starts from `books.hc_id`, so 60 more Calibre books have Hardcover sync.
  - **rekey:** when a book's id changes (hc: → vault: → cal:), `library.rekey` moves its rows in BOOK_REFS, its ebook/paper sessions, its kindle_queue row and its nightstand slot. It's found by hc_id, vault_path or calibre_id.
- **Add a book** (`hardcover.find_books`, `hardcover.add_book`, `web/addbook.js`):
  - `GET /api/books/find?q=`: ISBN through editions, else Hardcover search sorted by readers. Each hit is annotated with the Daf book, whether it has a file, and its Hardcover status (cached shelves up to 6 h old).
  - `POST /api/books/add {hc_book_id, status 1|2|0, kindle_shelf?}`: `insert_user_book` (privacy 3 for a private title; Reading also starts a read) unless it's already on a shelf, then a `book_adds` row. `rebuild` shows that as `hc:<id>` until a note or Calibre has the hc id. The cover comes from Hardcover through `pages.keep_thumb`, via `/api/cover/hc:<id>`.
  - hardcover-sync makes the note. Its cron runs WITHOUT `--no-create` again since 10-25. Two notes on old ids were re-pointed first (The Gay Science → 442702, Primary Greatness → 447079), after a dry run showed they'd otherwise duplicate. Backups are in that session's scratchpad.
- **Shelfmark** (`shelfmark.py`, `web/addbook.js`): `GET /api/shelfmark/search?q=` reads `/api/config` for Shelfmark's search mode. Universal calls `/api/metadata/search` for ebooks, then `GET /api/shelfmark/releases?provider=&book_id=&title=&author=` calls `/api/releases` for the picked book. Direct calls `/api/releases?source=direct_download&query=` immediately; each result is a release with its own Download. Copies already in Calibre are marked Open. Full download payloads stay on the server for an hour; the browser gets a random id and display fields, not the source's URL. `POST /api/shelfmark/download {id}` sends the payload to `/api/releases/download`. On a no-file book's page, `fileSection`'s **Find with Shelfmark** calls `AddBook.open(title + author, 'sm')`. Shelfmark downloads into Daf's import folder (its `/books` is `DAF_INBOX`), so the import picks the book up like any other. `DAF_SHELFMARK_URL` (default `http://127.0.0.1:8084`) and `SHELFMARK_API_KEY` (or `DAF_SHELFMARK_KEY`) are read through config/secrets; the key never reaches the browser.
- **A book's file** (`bookfiles.py`):
  - `POST /api/books/<id>/file` (multipart: file, kindle_shelf, force) refuses a book Calibre has (by hc id, ISBN or title: 409 with its id). It writes ISBN and `hardcover-book:<id>` identifiers into an EPUB's OPF (OPF2 `opf:scheme`, OPF3 `urn:isbn:` / `hardcover-book:`) and queues it (`importer.queue`, as "Title - Author.ext", with the book's title, author, ISBN and hc id for Calibre). The row goes in `book_files`.
  - The import sets `cal_id` and writes `hc_links` itself (`importer._settled`), or `error` when Calibre can't take it. `settle()` (before each rebuild) catches any it didn't: the Calibre book it became among those added since, by hc id, ISBN or title. `overrides()` makes the chosen hc id win over one a metadata fetch picked.
  - A file still not in Calibre after 6 h is noted.
- **The Kindle's downloads** (`kindlequeue.py`): Syncthing is off on the Kindle, so the plugin fetches its files itself.
  - Table `kindle_queue`. Device routes: `GET /api/kindle/inbox`, `GET /api/kindle/inbox/<id>/file`, `POST /api/kindle/inbox/<id>/done {error?}`, `POST /api/kindle/shelves {shelves}` (stored in kv `kindle_shelves`).
  - User routes: `GET /api/kindle/shelves`, `POST|DELETE /api/books/<id>/kindle {shelf}`. Books are named "Title - Author (<calibre id>).epub", like the Kindle's own.
  - A book waiting for its file keeps `kindle_shelf` on book_files/book_adds, and `follow_up()` (end of rebuild) queues it once Calibre has it.
  - Send to Kindle's EPUBs are queued too (shelf "Daf").
  - **The size is read when the Kindle asks.** `inbox()` stats each waiting file and gives the plugin the size it is at that moment, and updates `kindle_queue.size` when it differs. The size stored at queueing can't be trusted, because Calibre writes a book's file again whenever its details change (Daf's own `calibrewrite.embed_later` included), a few bytes bigger or smaller, and the plugin turns down a download that isn't the size it was told ("The file was bigger than Daf said", "The file came in short"). The file route serves whatever is on disk, so it never depended on the stored size.
  - **The plugin side** is kindle/daf.koplugin/inbox.lua, called from Daf:send after the pages, highlights and /api/kindle/home, so on every Wi-Fi sync (Wi-Fi coming on, a book closing, Home's refresh, Send now) except the one in onSuspend (`send(true, true)`), which shouldn't wait for downloads. It posts the home folder's top-level folders (no dot folders, no .sdr) to /api/kindle/shelves, then reads the inbox. An item already at `<home_dir>/<shelf>/<name>` with the same size is only marked done. A different file by that name, a name with a kind KOReader doesn't list (C.BOOK_EXT), a size over 210 MB, or less than 50 MB left after it (`util.diskUsage`) is reported as an error and not downloaded. Names and shelves have `\/:*?"<>|` and control characters taken out, and a leading dot is refused. Ids are percent-encoded.
  - The downloads run in a child process (ffiutil.runInSubProcess), one after another. Each streams to `.<name>.daf-part` in the shelf folder (made with util.makePath), stops past the size Daf gave, is checked against it, renamed, and reported done or with the reason. The parent checks the child every second, kills it after an hour, and when it's over refreshes the file browser and any shown Home or shelf (C.refreshShown), starts the covers pass (so the new books get covers) and shows "Daf put N books on your Kindle." The log says `[Daf] inbox: N of M files came in S s`. An item reported with {error} leaves the inbox until it's sent again (server side, d955ab0), so a broken connection (the download stopped, a non-200 answer, a short file) isn't reported: the item comes again on the next sync, and only its third failure in a row is reported. Settings keep `inbox_tries` {id → failures in a row}, pruned to what's still waiting.
  - Tested in the simulator against a sandbox on a fresh state: `DAF_STATE=<scratch> python -m daf.cli kindle-token sim`, tools/sandbox.py on a spare port, rows put straight into kindle_queue, and the simulator's settings/daf.lua pointed at it (and put back after).

## Vault notes with the full text (`daf/vaultnotes.py`, `daf/vaultmd.py`, 2026-10-25)

What I highlight or write a note on outside a book now lands in the vault as a note of its own, text and all.

- **Which notes:** `write_article` makes a note for any document in `docs` (Feed, Library, imports, tweets, PDFs, videos, podcasts, reels, Torah readings) and for a podcast clip's `pod:` books row, once it has a highlight (sources `daf`, `clip`, `kindle`, `karakeep`) or a document note. Folders: `Reference/clippings`, `youtube`, `podcasts`, `torah`, and `instagram` for reels.
- **The head** is written once, for a new note: frontmatter `title`, `author` (one `"[[Name]]"` per person, affiliations after a comma dropped, none for Torah), `url`, `daf` (`<public_url>/#read/<id>`, or `#book/<id>` for a clip), `source`, `category` (article, video, podcast, reel, tweet, pdf, torah), `published`, `saved`, `words`, `cover` (YouTube's, or a picture on the web), `categories` (`[[Clippings]]`, `[[Youtube Clippings]]`, `[[Podcast episodes]]` with `show`, which is what the vault's Bases filter on), `tags`, `datasource: daf`; then `#ai-assisted-note` and the title. Never `created`/`updated` (Obsidian adds those, the linter strips them) or the keys hardcover-sync and koreader-merge own (`NOT_DAFS`). After that only the `daf:` line changes, when a Feed item moves to the Library.
- **The region** (`<!-- daf -->` … `<!-- daf-end -->`): Source/Author/Published lines and an "In Daf" link (Source and Published left out when an older Daf's `## Data` head already says them), `## Notes` (the document note, ending `^daf-note`), `## Highlights` (quote, then `([[#^daf-b<block>|in the text]])` or the time or verse as the label, tags, the note, `^daf-h<id>`), and the text under `## Full text`, `## Transcript`, `## Show notes` (a podcast's), or `## Caption` + `## Transcript` (a reel's).
- **The text** (`vaultmd.Doc`): blocks → Markdown, h2/h3 → `###`/`####` (no bold inside), lists, quotes, pictures by address, PDF page marks, cues with `[m:ss](youtube…&t=Ns)` or `**m:ss**` and the speaker, verses as `**n** Hebrew` + English. Plain text is escaped so a `#`, `$`, `[[`, `==`, `^` or a leading `1.` in an article never becomes a tag, math, a link, a mark, a block id or a list. Highlights are placed by `pos` (b/s/e/be) when the words there still match (offsets counted without whitespace, since the reader counts over the page and the Kindle over the block's plain text), otherwise by their words (`pre` picks between repeats; long Kindle quotes by their ends). Marked words get `==…==` (trimmed off punctuation that would stop the mark closing), and each highlighted block gets `^daf-b<i>`. Past `FULL_TEXT_MAX` (150,000 characters), only highlighted blocks follow, with "…" between and a link to Daf.
- **Only Daf's own notes** (frontmatter `datasource: daf`) get the text. A Readwise note, a vault essay (`ve:`) or a karakeep-sync note (`Reference/karakeep`, linked by its `id:` for a `kk:` document that has no note yet) only gets highlights, without its `karakeep`-source ones and without a document note it already contains. A note Daf never wrote in doesn't get an empty region.
- **Vault wins**, as in book notes: an edited highlight note (`review_state.vault_hash`) or document note (kv `vault_note:<doc>`) is taken back into Daf before rewriting. Only the part above the text is read for that.
- **When:** every highlight change (`write_for`), a document note, an import (also a link's own note: Raindrop's `note`, a CSV's `note`/`notes`), `save_to_library` (the note follows, its `vault_path` carried over even when the Library copy had a books row), and after a `reel`, `captions`, `whisper`, `pdf` or `page` job (`vaultnotes.refresh`), so text that comes later fills the note in.
- **Backfill:** `daf vault-backfill --dry-run DIR` copies each affected note to DIR as it would be and rolls the database back; without it, it rewrites for real. It covers notes Daf made (`datasource: daf`), links Karakeep-era documents to their karakeep-sync note, and makes notes for documents that have highlights or a note and never got one. An older Daf's note keeps its head; the keys it lacks are added at the end of its frontmatter, and nothing already there changes.


## Podcast episodes (`daf/episodes.py`, 2026-10-28)

An episode gets a page in Daf: Daf's own player over its transcript, chapters, Clip 30s, and where you stop going back to AntennaPod.

- **One episode, one key:** its audio address (the feed's enclosure), which is also what AntennaPod syncs under. `keys()` adds any other feed's copy with the same guid. Its page is a `kind = 'podcast'` doc: the Feed item when there is one, its Library copy once it's highlighted or saved (`save_to_library` now carries `enclosure` and `duration`, and doesn't queue a `page` job for an episode), or a doc of its own, `ep:<sha1(audio)[:16]>` with `where_ = 'podcast'` (Save to Library, no Later/Done; Back goes to #podcasts). `doc_for()` prefers library, then feed, then its own.
- **Feeds** (`read_feed`, at most every 6 h per feed, kv `podfeed:<url>` = {at, title, image | error}): `parse_feed` reads guid, itunes duration/image/author, show notes (content:encoded or description), and the Podcasting 2.0 `podcast:transcript` (best of JSON > VTT > SRT > HTML) and `podcast:chapters` tags into new `gp_episodes` columns, keeping what an earlier read knew. AntennaPod's subscriptions go through it daily (`gpodder.refresh_feeds`); a Feed item's feed is found through kv `feed_subs`.
- **Transcripts** live in `episode_text` (audio → cue blocks with chapter h3s, chapters, source `publisher|whisper`, lang), never in the doc's `doc_content`, so a FreshRSS sync, "Load the full article" or the Feed forgetting an old item can't touch them. The reader gets `episodes.blocks()`: the transcript first, then an h3 "Show notes" and the doc's own blocks, so transcript highlights never move. When a transcript first arrives, `_store` moves every existing highlight on the episode's docs down by `len(transcript) + 1` (only the show notes could have had any), re-indexes `docs_fts` with transcript + show notes (`index()`, also on save_to_library), and refreshes vault notes. `episodes.doc_blocks()` is what vaultnotes uses, and `vaultmd.Doc(daf=…)` links a podcast's cue times to `<daf link>/t:<sec>`.
- **The `podtr` job** (ref = audio), on its own worker thread ("daf-podcasts", `media.LONG`) so an hour of whisper doesn't hold up reels and captions: chapters from the chapters JSON, else `ffprobe -show_chapters` (remote head, or the downloaded file); the publisher's transcript (`parse_transcript`: JSON segments, WebVTT/SRT with optional hours and `<v>` voices, HTML `<cite>/<time>/<p>`, or Buzzsprout's SRT-in-`<br>`), else the audio downloaded to `STATE/tmp` (disk; /tmp is RAM here; 1.5 GB cap) and `media.whisper` (small, int8, 8 threads: about 4–5× real time, so 12–15 min for an hour; English and Hebrew both fine). Cues are merged into lines (`_lines`): a new one per speaker, ending at a sentence after 6 s or 140 chars. A label before a colon that repeats 3+ times is a speaker (`_speakers`); "SPEAKER_01" becomes "Speaker 1".
- **Automatic** (`want(…, "auto")`, settings `podcasts.transcribe`, default on, Preferences → Podcasts): opening an episode page (not a `prefetch`), a play in Daf, and AntennaPod play actions from the last two days (`on_actions`, called by the gpodder upload route, so `podcasts-import` history doesn't queue hundreds). A failed auto try is retried after 6 h, three times at most; the Transcribe/Try again button (`"ask"`) and a clip (`"clip"`) always queue.
- **Where you are:** the page starts from `position()`, the latest play action for the episode from any device (says "where Daf/AntennaPod left off"; nothing under 15 s or within 30 s of the end). The player sends stretches to `POST /api/podcasts/position {doc, started, position, total}` on pause, on a jump (the stretch before it), every two minutes while playing, and by sendBeacon when the page hides. `played()` turns each into a gpodder play action (device `daf`, guid, the feed as `podcast`) through `gpodder.actions_upload`, which also makes the listening session; AntennaPod downloads it on its next sync. Episode pages send no reading beats (`reader.beat` skips podcasts).
- **Clip:** with a transcript, Clip 30s highlights its lines in the browser like a video's. Without one, `POST /api/podcasts/clip {doc, t, sec}` queues a `clip` job: `media.podcast_clip` whispers that stretch into a `source = 'clip'` highlight with pos `{t}` on the episode's doc (the Notebook opens it by seeking), and queues the whole transcript. Clips shared from AntennaPod to Ezer land on the episode's page the same way. A clipped Feed episode goes to the Library (`media._keep`).
- **Routes:** `POST /api/podcasts/open {audio}` → `{id}`; `GET /api/podcasts/show?feed=` (now podcasts.show, below); `POST /api/podcasts/transcribe {doc}`; `GET /api/podcasts/audio?u=` streams a plain-http episode Daf knows through Daf, Range passed through (an https page can't play http). `GET /api/podcasts` lists Listened lately one row per episode (with its doc if it has one), clips from every episode doc, and the shows with their pictures. `GET /api/docs/<id>/transcript` answers `{podtr, ready}` for an episode.
- **Web** (reader.js): `podHead`/`startPod` give `V.player` an `<audio>` so syncCue, seek, Follow along, Clip and the keys are the video's; ← → are −15/+30; the speed is `store podRate`; `mediaSession` for the Mac's media keys. `#read/<doc>/t:<sec>` opens at a time (a vault link). A transcript arriving while you listen re-opens the page where you were, still playing. `#podcasts/<feed>` is a show.
- **Tested** in a sandbox on a copy of the state: the three publisher formats in the subscriptions (JSON, WebVTT, Buzzsprout HTML), whisper on a whole episode and on a 5-minute one (57 s), highlights moving on a Feed episode and its Library copy, the gpodder actions AntennaPod would download, a Clip before the transcript (18 s), and playback, skips, speed, stretches and resume in headless Chrome. That Chrome (Alpine) can't decode MP3, so playback was tested with Ogg served over plain http, which also tested the audio route.

## The Podcasts tab, Audiobookshelf, and a book's audiobook (2026-11-05)

- **The tab** (`web/podcasts.js`, `daf/podcasts.py`; reader.js no longer has it): `#podcasts` (Listening), `#podcasts/shows|episodes|recordings|audiobooks|clips`, `#podcasts/<feed>` (a show), `#podcasts/abs/<item>` (a recording set). Chips sort and filter, kept per device (`daf.pod.*`: showsSort, epFilter, epSort, feedFilter, feedSort, recSort, bookSort, absFilter, absSort). A row's `.pcmain` opens the episode's page (`/api/podcasts/open`, with `found` for a directory episode); its `.pcplay` plays it without leaving (`GET /api/podcasts/play?audio=` makes the doc and returns `episodes.state(opening=False)`, then `C.Episode.item` from reader.js, so the episode page binds to the same player item `ep:<doc>`). Rows' buttons follow the player (`daf-player`, the audio's play/pause).
- **Data:** played/in progress/played-out from each episode's latest play action (`_states`: done = within 60 s of the end; in progress = past 15 s); transcribed = `episode_text`; clipped = highlights on its docs. `GET /api/podcasts/listening` ({going: started and not done, by last play; new: the last 3 weeks of followed shows, unplayed}), `/shows` (followed, with count, unplayed, newest), `/episodes?feed=&filter=&sort=&limit=&offset=`, `/show?feed=[&known=1]` (feed info, `following`, every episode; `known` skips reading the feed so the page draws at once, then asks again). `read_feed` keeps the channel's description, link and author in kv `podfeed:<url>` (`parse_feed(data, about)`); a feed read before that is read again the first time its page opens. A failed read keeps what an earlier one knew.
- **Search** (`C.Find` key `podcasts`, 350 ms; a show's own `podshow:<feed>`, a recording's `podabs`, both on the page): `GET /api/podcasts/search?q=` (shows by title/author/description; episodes whose title, show or notes have every word, ranked phrase-in-title > words-in-title > phrase-in-notes > whole words > inside other words, followed first, 40 at most; then transcript hits from `docs_fts` on podcast docs, with its snippet), `GET /api/abs/search?q=` (ABS's `/api/libraries/<id>/search` per library: books, podcast items and `recentEpisode`s), and `GET /api/podcasts/directory?q=&kind=shows|episodes` (the iTunes Search API, `media=podcast` / `entity=podcastEpisode`, no key, kept an hour in memory). Long lists show 8–12 with More.
- **Follow** (`POST /api/podcasts/follow {feed, follow}`): `gp_subs` (added = now, removed = NULL; or removed = now) and the feed read for its title. AntennaPod's `GET /api/2/subscriptions/…?since=` lists it under `add`/`remove` at its next sync; nothing is pushed. Checked against the gpodder route with a fresh device token in the sandbox.
- **A directory episode** (`podcasts.found`): remembered in `gp_episodes` with what iTunes said (`checked` NULL, so its page reads the feed once). Opening one that isn't from a followed show and was never played doesn't queue a whisper transcript (`episodes.state`); playing it does, as before.
- **Audiobookshelf** (`daf/absapi.py`, `web/audiobooks.js`): ABS's API at `DAF_ABS_URL` (default `http://127.0.0.1:13378`) with `AUDIOBOOKSHELF_API_KEY`, else the homepage's `HOMEPAGE_VAR_ABS_KEY` (secrets.abs_key; already in DAF_SECRET_FILES). Libraries, items (minified) and expanded items kept 5 min, `/api/me`'s mediaProgress 30 s (its token dropped). Podcast-type libraries are **Recordings** (one category, or one heading per library if there are several), book-type ones **Audiobooks**; `GET /api/abs` = {recordings, audiobooks (with the Daf book from `book_keys abs:<item>` and whether it's readable), going (started, not finished, not hidden from Continue Listening, by lastUpdate)}, `/api/abs/show/<item>`, `/api/abs/play/<item>[?episode=]` (tracks with `start` offsets, ABS's chapters, where you are; a finished one starts at 0). Titles are only ever fetched, never stored in Daf.
- **Audio and covers through Daf:** `GET /api/abs/audio/<item>/<ino>`: the file from disk through `media.ABS_MOUNTS` (FileResponse answers Range), else streamed from ABS's `/api/items/<id>/file/<ino>` with Range passed on; `GET /api/abs/cover/<item>` (`?width=480`). Both take the session cookie or a device token; the key never leaves the server.
- **Where you are, to ABS** (`absapi.played`, `POST /api/abs/progress {item, episode, at, listened, duration, end}`): as ABS's own apps do, a playback session per item: `POST /api/items/<id>/play[/<episode>]` (deviceInfo deviceId `daf`, clientName Daf, forceDirectPlay, so nothing is transcoded) once, then `POST /api/session/<sid>/sync {currentTime, timeListened, duration}`, and `/close` on stop or end. ABS closes a device's other sessions when one opens and forgets them all on restart; a 404 opens a new one. `timeListened` is wall-clock seconds since the last report (capped at an hour). The player item reports on pause, seek, every minute while playing, stop/end, and by sendBeacon when the page hides. ABS records the session; `sources/audiobookshelf.import_sessions` brings it back as listening time (audiobooks counted, podcasts private), so Daf makes no session of its own for these. **The sandbox** (`tools/sandbox.py`) replaces `absapi.write` (every write goes through it) with a stand-in that prints and remembers the place, and lays that over `progress()`.
- **A book's audiobook** (`daf/audiomap.py`; `GET /api/abs/book/<book>[?offer=1&since=&fraction=]`, `GET /api/abs/book/<book>/place?t=`, `POST /api/abs/book/<book>/start {cfi, fraction, text, exact}`): the EPUB is read once per file (lru 2): spine sections (zip sizes, as foliate measures), each linear one's body text (lxml, recover) one after another, the contents (EPUB 3 nav, else NCX) as character positions, the words and where each starts. A place in the reader → a character: its page text found by three-word runs (`_find_words`), else its CFI walked in the section's XHTML, else foliate's fraction. **The map** (`anchors`): the body (after front matter titles like Contents/Copyright, before Notes/Index/Acknowledgments past halfway) ↔ 0…duration; ABS chapter titles that share a word with a contents entry (numbers must agree, a leading track number is tried without; `_align` keeps both in order); and places learned from whisper (kv `audiomap:<book>` {text: total characters, at: [[char, second]]}, newer ones replace those within 2 min, out-of-order ones dropped). Straight lines between anchors. **Heard** (`exact`): 24 s through `media.whisper(model="base.en")` (7–8 s here under load, cached an hour, one at a time per window), every word given a time within its segment, found anywhere in the book (≥ 3 hits agreeing on one offset ±2 words). to_book hears the 20 s before the time (one pass); from_book hears around the guess and corrects by the distance in characters at the local pace, a second time if it was more than 400 characters off. The result is learned as an anchor. Measured on 7 pairs (21 places from whisper as the truth): the map alone within 6 min (median about 1.5 min; one notes-heavy book 13 min near its end); exact within 4 s both ways; Listen from here 3–15 s. Pairing by ABS chapter numbers or by chapter lengths (tried first) was 15–90 min off. A different translation (one of the seven) matches too few words in places, and the map's guess stands. **Where I'm reading** (`audiomap.reading_place`, for `/start` without a place and `reading` in `GET /api/abs/book/<book>`): the newer of `book_positions` and the Kindle's last page turn (`pages`, page/total), the Kindle's with its page's words when kv `kindle_page:<book>` is from that page (sent at most 2 min before the last turn).
- **In the web app:** the book page's buttons have `id="bacts"`; `C.Audiobooks.forBook(b)` adds **Listen** (resume) and, with a Daf position, **Listen from here** (and asks `/start` as the page opens, so the tap is quick). book.js dispatches `daf-book-open {id, mine, at}` after opening (the offer is asked only when `at` is empty: `/api/abs/book/<id>?offer=1&since=<mine.updated|at>&fraction=<mine.fraction>`, offered when ABS's lastUpdate is newer and the place is more than 0.4 % away) and lends `C.BookPlace` (`here()`: cfi, fraction and the page's text from `B.loc.range`; `go(words, fraction)`: findText, else goToFraction). `openMore` asks `C.Audiobooks.menu(id)` for **The audiobook from here**. Go there/Stay here are `.abnotice` in `#bnotice`.
- **Reading along** (`daf/readalong.py`, job kind `bookmap` on its own worker thread `daf-audiobooks`, one book at a time): `POST /api/abs/book/<book>/along` queues it (only from none/failed) → `{state, done}`; `GET …/along?status=1` is the same status (none, queued, going with `done` 0–1, ready, other, failed); `GET …/along` (404 until ready) is `{item, duration, secs: [[first word, words]] per spine section, t: [seconds], w: [word of the book]}`. The job: first `is_it` hears 40 s at 15/30/50/70/85 % and looks for it in the whole book (≥ 40 % of its three-word runs at one place); nothing found at two or more places that had speech → `other`, and nothing more is done. Then `media.whisper(..., model="base.en", low=True)` (nice 19, 4 threads) ten minutes at a time; `match()` looks for each segment of ≥ 4 words within 6000 characters of where the last one ended (`audiomap._find_words`, ≥ 30 % of its runs, not back more than 200 characters nor on faster than 40 characters a second), keeping (segment start, its first character) and, after a silence of a second or more, (the last one's end, the character after it). Segments not found pile up; past 40 words they're asked of ten times the window, then of the whole book (≥ 50 %), so an abridged jump or the end of a foreword the EPUB lacks is found again, and the newer half is kept to ask with what comes. After each ten minutes kv `readalong:<book>` (`{v, item, file: "size:mtime_ns" of the EPUB, dur, done, state, st: where the matching is}`) and kv `readalong-pts:<book>` (`{t, c}`) are written, so a restart or Prepare after a failure goes on from `done`. `ready` when ≥ 30 % of the seconds with speech were found. A new EPUB file or another audiobook makes the kept map stale (`meta` returns None) and the page offers Prepare again. `audiomap.from_book`/`to_book` use the points first (`time_at`/`char_at`, None where they don't reach), so a prepared book's offer and The audiobook from here need no whisper. **Measured** (2026-11-10, server under a load of 10–30 from other work): a whole 6.2-hour audiobook in 45 minutes as the job runs it (51 s for the first check, then 8.4× real time: 7.2 minutes an hour of audio), 99.3 % of the seconds with speech found, 4,857 points (a point every 4.7 s, never more than 17 s apart), 81 KB for the reader; a 17-minute chapter alone in 109 s at 8 threads and 119 s at nice 19 / 4 threads; against whisper's own word times, a sentence's start within 0.3 s (median), 0.6 s (90 %), 1.4 s (worst). A different translation (a modern EPUB against an older translation's recording): 27 of 251 segments of a chapter found, which `is_it` rejects.
- **In the reader** (book.js `B.along`, `AL`): `toggleListen()` (the … menu's Listen, the phone menu's, the L key) starts the audiobook when `C.Audiobooks.book[id].along.state === 'ready'` and `daf.bookListen` isn't `voice` (Themes & Settings → Listen, `C.BookAlong.aa()`), else Kokoro. The page's first words → a second (`alongAt`: the word counted the way audiomap counts them, `secWords`: body text in order without script/style, a space after each block, `[\p{L}\p{N}_’']+`; scaled when the browser's count for the section differs) → `C.Audiobooks.play(item, null, t - 0.3)`. `daf-player-time` (every timeupdate) → `alongTick`: the word at t + 0.25 s (straight lines between points closer than 30 s and slower than 8 words a second; none past 8 s after a lone point), its section (`goTo(index)` when it's another), the paragraph `.daf-speaking` and the sentence by `H.sentences(el)` (hl.js, shared with Kokoro's `H.follow`), and `scrollToAnchor` when it's off the page (Scroll: clear of the bottom 70 px). foliate's renderer `relocate` with a reason other than `anchor`, more than 1.5 s after one of ours, holds the page for 12 s. A click on the page's words (within 24 px) while it plays → `caretPositionFromPoint` → the sentence's first word → `Player.seek`. Paused, a tap is a tap. The reading beat skips while it plays in the book (ABS counts the time). The audiobook offer on opening is skipped while the page is following it.
- **An episode's page:** **Show notes** (when there's a transcript) scrolls to the "Show notes" heading and turns Follow along off.
- **Tested** in the sandbox on a copy of the state, read-only against the real ABS: the tab at 1317×823 and 823×1317 as the Android app, the phone and dark; filters, sorts, a show's page, search (yours, ABS, the directory), Follow reaching AntennaPod's subscription changes, a directory episode played and opened; playing an episode, a recording and an audiobook from their rows with the WAV stand-in (headless Chromium can't decode MP3), ABS sessions opened, synced and closed by the stand-in; the audio route with a Range request (206, Content-Range) and without a cookie (401); the book page's Listen and Listen from here, the offer on opening and Go there (the audiobook at 2:30:00 put the page on the sentence being read), and the … menu's The audiobook from here (the audio starts two seconds before the page's first words).

## Daf, focused (2026-10-30)

A design round toward Apple Books' calm and fewer icons (the "Daf, focused" canvas, 11 boards). Web only; the native Mac app was briefed to match.

- **The sidebar** (app.js `sideMode`/`railMode`/`renderSide`, reader.js `navLibrary`/`navFeed`): per device, `daf.sideShown` (true/false) and `daf.sideSize` (`mini`/`full`; read from the older `daf.side` once). Nothing depends on the window's width any more except the phone layout under 780 px: a coarse pointer starts mini, a fine one full (on the tablet the old width rules made it mini upright and full sideways, and forced full to mini under 1000 px, which felt random, 2026-10-31). One button (`data-act="sidetoggle"`, `.sidetog` in the brand row, `#sideshow` floating in the same corner when hidden) shows and hides; ⌘\ too. `.sidegrip` on the edge is dragged: the size nearest the pointer (full ≥ 146 px, mini ≥ 28 px, else hidden); on touch a small handle shows. Above 780 px `.side` doesn't scroll (its `.navfull` does), so the handle isn't clipped. `html.rail` is the mini look (the old tablet rail CSS), `html.sidehid` takes the column away; `.side.peek` slides the mini one in over the page (the `#sideshow` button, a touch swipe from x < 22 px, ⌘\), `.side.open` the full one. Reading routes (`read`, `ebook`, `pdf`, `mread`) are always hidden (`html.reading`). ⌘\ cycles full → mini → hidden, or peeks on a reading screen. Rows: Today, Review, Library (▸ kinds and saved views, `daf.libOpen`), Books, Feed (▸ folders, `daf.catsOpen`), Highlights; then **Pinned** from settings `nav_pins` (Preferences → Sidebar; podcasts, manga, torah, recovery, shortlist by default; paper, sources possible); then Search, Stats, Preferences, What's new. Everything is also in ⌘K. Below 780 px the phone's tab bar and More sheet are unchanged and hold the same rows.
- **The article bar** (reader.js `drawReaderTop`): back, Aa, the title (`.rtitle`, shown once the h1 has scrolled away: `.rv.titled`), Listen (icon), Save (Feed or `where_ = 'podcast'`), Done, …, notebook. Shortlist, Later, Open original, Focus and next/previous moved into `openMore`. `chrome()` in `onScroll` hides the bar (`.rv.chromehide`) after scrolling down past 160 px and shows it on scrolling up, near the top, the pointer within 64 px of the top, or a menu opening; resuming at a saved place sets `R.lastY` first so it doesn't count. `#rleft` (sticky under the text) says the minutes left.
- **Books** (book.js): the contents and the side panel are sheets at every width (`body.btocsheet` / `bpanelsheet`, `.bscrim` closes them, `openToc`/`openPanel(tab)`/`panelShown`); the grid is one column, so foliate's two columns (`max-column-count` 2 when paginated and the window is wide and landscape, ≥ 1180 px) always have room. Pages (`paginated`) is the default flow when the device hasn't chosen. The bar: back, title, Contents, Aa, Search, Bookmark, … (Listen, Notebook, About, Ask, Focus are in the … menu). `hideChrome()` on a page turn after the first 2.5 s, guarded while a menu, sheet, highlight bar, Listen or the jump box is up; `showChrome()` on the pointer near the top or bottom (the parent document's mousemove: the page itself is an iframe) and on a tap in the middle on a touch screen.
- **Phone books** (≤ 700 px): opens bare (`hideChrome` 600 ms after opening); the top is ✕ + title + author (`drawTop` branches on `PHONE()`), the footer stays visible when bare, and `.bctl` (slider `#bslide` → `goToFraction`, `#bslidet`, the round `pmenu` button) shows with the chrome. `openPhoneMenu` → `[data-pm]`: toc, notebook, search, aa, listen, ask, mark, focus, more.
- **Themes & Settings** (reader.js `openAa`, for articles and books): A/A (±2 px), Pages/Scroll, six `LOOKS` (day: daf, paper, eink; night: paper, eink, oled as Dusk, Night, Black: a day look sets `light` (and mode light if it's dark now), a night look `dark`), Auto/Light/Dark, then `<details>` for Font and Spacing (the open one is remembered while the panel redraws, `R.aaOpen`). `#pop.aapop`, and `.aasheet` (a bottom sheet) under 700 px.
- **Panels over the page fill its height** (2026-10-31): `.rpanel`/`.toc` have `align-self:start` for their sticky-column life; Chrome (and the Android WebView) now align positioned boxes, so as fixed sheets (≤ 1180 px, the book's sheets, focus mode's drawers) they were only as tall as their content: the tablet's "empty area". They get `align-self:stretch` there.
- **Focus mode's buttons**: the reader's panel button, the article's … → Info, and the book's Contents and … → About open focus mode's drawers (`C.Focus.panel(open?)`, `C.Focus.toc(open?)`), since focus mode hides the column and the book's sheets.

## Daf reads the feeds itself (2026-11-01)

- **sources/rss.py** has the same functions as sources/freshrss.py (subscriptions, folders, subscribe, edit_subscription, unsubscribe, icon, sync, mark_read…); **sources/feedsrc.py** picks one by `settings.feed_reader` ("daf" or FreshRSS by default), and every caller (reader.py, sync.py, imports.py, the /api/feed and /api/add/feed routes) asks it. `conn` is passed along for rss.py's sake; freshrss.py ignores it.
- **Tables:** `feeds` (id "feed/12" as FreshRSS named them, so docs.feed still points at them; url unique; folder; icon key; etag/modified; fetched/ok/error/errors; attrs) and `feed_seen` (feed, "id:<guid>" / "link:<url>"), so a post read and forgotten never comes back (kept 400 days).
- **sync:** feeds due every 30 min (feeds.every), 8 at a time, conditional GET, feedparser; posts go into docs (where='feed', id rss:<sha>) exactly as FreshRSS's did; the expiry window and the forgetting are freshrss.sync's. Pull to refresh reads every feed (force). One read of all 96 feeds takes about 16 s.
- **`daf feeds-import`** (rss.import_freshrss): FreshRSS's subscriptions through its API, its per-feed attributes through `docker exec freshrss php` (read-only; only read_upon_reception, ssl_verify and timeout are honoured), icons through f.php into STATE/feed-icons/<hash>, every post it brought in the window (read or not) into feed_seen by link, and feeds that FreshRSS had twice (gluetun, jellyseerr) merged into one. Then `feed_reader` = "daf". Mark read and star are local from then on.
- **Local tools on the Feed** (2026-11-01, instead of FreshRSS's SQLite, Fever and Google Reader APIs): `GET /api/tools/feed?folder=&limit=60&days=0` ({folders [{name, unread}], items [{id, folder, feed, feed_id, title, url, author, summary, published, kind, open}], unread, feeds, read_24h, open}; private titles left out), `POST /api/tools/feed/mark` ({ids, state: read | unread | save}; save is save_to_library, since a Feed item has no star in Daf) and `POST /api/tools/feed/mark-folder` ({folder}), with a device token: the desk (reader.py, wire.py's shelves, desk-api.py's feeds/mark) and the office (`read feeds`). The scripts that follow feeds use the command line: `daf feeds-list --json`, `daf feeds-add URL --folder F --title T`, `daf feeds-remove URL …` (substack-sync.py, security-watch.py). All of them go through feedsrc, so they work whichever reader is in charge.

## A search in every tab (`web/find.js`, 2026-11-05)

- **The component** (`C.Find`): `html(key, placeholder, run, wait)` gives a tab's bar its button, or, open, the arrow, the field and × (`.find`, `.find.open`); `q(key)` is the text a tab draws with ('' while shut); `run(q)` is called `wait` ms after the text changes (120 by default, 250 to 300 for the server's). Open, `.top:has(> .find.open)` hides the bar's other children except `.tabs`; the button, arrow and field are 40 px with −3 px margins, so the bar keeps its height. State is per key while the page lives (`state(key)` holds a tab's extras, like a list's `every`) and is cleared by any `[data-go]` click. Esc in the field closes it (capture, stopImmediatePropagation); Esc elsewhere closes it unless a modal, pop, palette or selbar is up; shell.js's `closeFront` closes it for Android's Back and `front()` counts it for `canBack`. Enter blurs the field, which puts the keyboard away. `match(q, ...texts)` is every word, case, accents and Hebrew points folded; `none()` is the empty state.
- **Library, Feed, saved views** (reader.js `findRows`, `listURL`, `findScope`, `drawTabCounts`): `GET /api/docs?…&q=&every=1` (reader.list_docs `q`: `title/source/author LIKE` or `id IN docs_fts MATCH`, title matches first, then the list's order; a text-only find carries `found`, the FTS snippet with \x02/\x03; `found_tabs` adds `found: {tab: n}`; `every` drops kind/cat/feed; `tab=any` is every tab). A search typed while the list loads belongs to `R.listing`, and listView drops its own answer once the URL has changed. **Home** (`homeFind`): `where=library&tab=any&every=1`, grouped by status, rows open only (`.homefind .hov` hidden, not `#rows`, so no swipe or select).
- **Books** (app.js `findBooks`): `GET /api/books/search?q=` (every folded word in the title, author, Calibre series (`ebooks.all_series`) or a shelf's name; non-private, no manga volumes; whole-title matches first, then last read; 150 at most, `count` is all). The page's sections are hidden under `#bfound` and come back as they were. "Your library" lost its own search box.
- **Highlights**: the old `#hlq` field is the component; `S.hlq` follows it. **On the page** (the rest): Manga (series; a series' volumes), Torah, Recovery (every chapter of all three parts at once), a shelf, Stats (its book lists and On this day; the charts step aside), Paper pages (the 5 s poll redraws the list only), Sources.
- **Offline**: sw.js passes any `?q=` through to the network, so a search is never kept or used as a list's `_any` copy; the pages use `api` rather than `swr` for them. Podcasts was left alone (its own rebuild).

## The Divrei Torah folder (2026-11-05)

- **torah.divrei** reads the Feed folder `torah.FOLDER` ("Divrei Torah"; it was Ruach, which is spirituality, not Torah) for the last 10 days by `COALESCE(published, added)`, so a feed just followed doesn't count its whole month as this week. `on_parasha` checks the title and the address's path (rabbisacks.org/covenant-conversation/chayei-sarah/…) with `mentions`. Order: on this parasha first, newest, longest (Chabad posts its week at one time). At most 3 per source on the parasha (2 per show for episodes) and each source's newest other post, 18 to read and 6 to listen to.
- **/api/torah** has `divrei` (posts), `listen` (kind podcast; they open in the episode player), `folder`; `ruach` repeats `divrei` for the Mac app until it reads the new name.
- **`daf feeds-add URL --folder F`** on a feed already followed moves it with its posts (reader.edit_feed; subscribe alone left the posts in the old folder), and `--full` turns on Always load the full article.

## The Sketchbook (`daf/sketchbook.py`, `daf/sketchvault.py`, `web/sketchbook.js`, 2026-11-05)

- **Model:** an item is `book:<book id>`, `doc:<doc id>` or `manga:<Komga series id>`; its tabs (`sketch_tabs`: tab, title, pos) are `""` (General), `c:<the chapter's TOC href>` (book.js's foliate `relocate` → the TOC entry at the top level, or one down when the top level is ≤ 8 parts holding chapters) and `v:<Komga book id>`. A page is rows in `sketch_marks`: blocks (`text` {ord, text, t?}, `ink` {ord, type writing|drawing, vb?, transcript?, t?, file?}, `image` {ord, h, file, cap}) and `stroke`s {blk, tool, color, size, o, pts}. Writing blocks and pictures are in Ink's units (2000 across, lines every 150); a drawing in its own (vb). Ids come from the page (`[ktib]…`), so the outbox's retries are idempotent; a block removed takes its strokes. Pictures are `STATE/sketchbook/<sha1>.<ext>` (not in cache/, so borg keeps them), sent once as a data: URL, then by name (`files` in the POST's answer).
- **Routes** (`sketchbook.router()`, included at the end of app.py): `GET /api/sketchbook/<item>?tab=` (tabs + that tab's marks + the Sketchbook note's path; first pulls Obsidian's edits, at most every 30 s an item), `POST /api/sketchbook/<item>` {tab, title, pos, add, remove, at} (in the page's outbox), `GET /api/sketchbook/img/<name>`, `POST /api/sketchbook/dictate` (the raw recording → `media.whisper`, small model, ~10 s for 25 s of speech), `POST /api/sketchbook/kindle/ack` (device token). The service worker keeps the GETs and the pictures.
- **Its size** (`pageW`, 2026-11-06): the page is `0.4 ×` the window's long side (clamped 300–720) less the padding, the same upright and sideways, never wider than the frame; wider frames get `.skpage.sheet` (centred, a sheet on a tinted desk). Phones (short side < 600) use the frame's width. While typing, `render()` lays the blocks out around the `<textarea>` without taking it out of the page (a detached textarea loses focus, and the Android keyboard's resize used to re-render it away), and `sideways()` measures the height from before the keyboard, so a portrait tablet doesn't flip to side mode when it comes up.
- **The page** is an iframe (about:blank, written with Daf's stylesheets and the theme's variables), so `Pens.listen(frameDoc, surface)` works as for a book's sections, and pens.js is unchanged. `Pens.use()` follows the pen: hovering or touching the frame gives it the Sketchbook's surface (its palette sits in the head, `.skpens`), hovering the reader (the main document, the book's section documents watched through foliate's `load`) gives it back. `html.skopen` with `--skr` / `--skb` / `--skt` shrinks `.app` and moves the fixed things (the manga reader, focus mode's bar, drawers and edges, the book's sheets, the palette, the player, toasts) out of its way; the book (`room()` for its columns and side taps) and the manga reader (`vw()`/`vh()`/`corner()`) lay out by the room they have. The PDF view re-lays its pages when the room changes (`resized`).
- **Handwriting read:** 2.5 s after the pen rests on a writing block, `Pens.readInk` (Grape; Hebrew through the app) reads it into the block's `transcript` (not undoable; sent as a block update).
- **Handwriting learned from your own writing** (`daf/hwrmodel.py`, `GET /api/hwr/model`, 2026-11-25): with `DAF_HWR_MODEL` in Daf's environment naming a Grape model file, the worker (`web/hwr-worker.js`) reads with it first and falls back to `web/vendor/hwr/grape-2.0.bin` when there's none, it doesn't answer or Grape can't read it. Point it at the file FineNotes' "Learn my handwriting" writes (its `personal.bin`), not a copy, since learning again replaces it. The route answers 404 when unset; the file is read each time with an ETag, and the service worker keeps the last copy for offline. Keep the path out of the repo: set it in a systemd drop-in.
- **The vault** (sketchvault.py, a write ≥ 6 s after the last change, at least every 45 s while writing, on a timer thread; and on GET): `<the item's note> — Sketchbook.md` beside the item's note (book: vaultnotes.write_book(create=True); doc: write_article, which now counts a Sketchbook as content; manga: manga-sync's `type: manga` note found by the MAL id in manga-sync's own state file, else by title, cached in kv `sketch_note:<item>`, else `🍙 <series> (Daf).md` without `type`), embedded there in a region `<!-- daf-sketchbook -->…<!-- daf-sketchbook-end -->` after vaultnotes' region. Its front matter is written once and then left alone. Body: `### <tab>` (none for General alone), text paragraphs with `^daf-t<sha1(id)[:8]>`, Ink embeds exactly as Ink 0.6 writes them (`␣![transcript](<path.svg>) [Edit Writing](https://youtu.be/2arL1jh8ihA?type=inkWriting&aspectRatio=…)`, drawings with `width/aspectRatio/viewBox*`), pictures as `![[path]]` (and their strokes as an Ink drawing under them). SVGs and pictures go in `_media/<note> · <sha1(id)[:8]>.svg|.jpg`. An SVG is Ink's ink-canvas format 0.5.0: viewBox, `<metadata><ink plugin-version="0.6.1" file-type="inkWriting" writing-line-height="150"/><transcript>…</transcript><ink-canvas version="0.5.0">{snapshot}</ink-canvas></metadata>`, ruled lines, and paths drawn by `daf/freehand.py` (perfect-freehand 1.2.3, ported line for line; checked against the JS to the last digit). Each pen's thinning/smoothing/streamline go in the stroke's style so Ink draws it alike.
- **Both ways, never over a change:** `sketch_notes` keeps each note's hash and `base` (each tab's [id, kind, text hash or path] as last written); `sketch_files` each SVG's and picture's hash and its stroke ids. A file whose hash differs was edited: the note is merged first (`pull`: an id'd paragraph changed there wins unless it's unchanged from base; new paragraphs, Ink embeds and pictures become blocks there; what base had and the note hasn't anywhere goes, unless Daf changed it since; the note's order wins, with Daf's newer blocks after what they followed; an unknown heading's paragraphs go to General under the heading as text), and an SVG's strokes (`_merge_ink`: new or moved in Ink taken, erased in Ink gone if they were there at the last write, Daf's newer kept). The note is read again just before writing; if it changed meanwhile (Syncthing), nothing is written and it tries again later. Syncthing's conflict copies are never read.
- **The Kindle:** `/api/kindle/book` → `sketchbook`: [{id `<item>|<tab>`, chapter, fraction, label "Sketchbook · <chapter>", text (typed + transcripts, "[Drawing in Daf]" for unread ink), hash}] the plugin doesn't have at that hash, and {id, remove} for emptied ones. main.lua `pushSketchbook`: a bookmark (an annotation without pos0/drawer) at the TOC entry with that title (nearest by fraction when several), else the page at its fraction (General: page 1), with the text as its note; changes update the note, removals delete it; acks to `/api/sketchbook/kindle/ack` (`sketch_kindle`). sources/highlights.py skips those bookmarks when the notes file comes back (label prefix, or a note whose hash Daf sent). Untested on the device itself: KOReader's `getPageXPointer` and `bookmark:removeItemByIndex` are used with fallbacks.
- **Android:** `MainActivity.Chrome.onPermissionRequest` → `askMic` grants `RESOURCE_AUDIO_CAPTURE` to Daf's own origin only, asking Android for RECORD_AUDIO once (manifest: RECORD_AUDIO, MODIFY_AUDIO_SETTINGS). Needs the next APK; until then the page says it can't use the microphone, and the keyboard's voice typing still works. Recording needs a secure page (https), so the sandbox on plain http has no microphone button.
- **Not yet:** the native Mac app has no Sketchbook (it shows in the vault and on the web there); FineNotes' full-page notebooks could come as "Open as notebook" on the same blocks.

## Lectures from a folder (`daf/lectures.py`, 2026-11-30)

- **Config:** `DAF_LECTURES` (the lectures root, e.g. a Jellyfin Lectures library's folder; unset = off) and, for streaming through the public proxy, Jellyfin: `DAF_JELLYFIN_URL` (from the server, e.g. `http://127.0.0.1:8096`), `DAF_JELLYFIN_PUBLIC` (its https address for the browser, not behind Cloudflare), and `DAF_JELLYFIN_USER` / `DAF_JELLYFIN_TOKEN` (a hidden Jellyfin user whose only library is the lectures one, so its token, which rides in the video's URL, opens nothing else). The addresses in a systemd drop-in, the user and token in `STATE/daf.env` (mode 600); never in the repo.
- **Scan** (`daf lectures-scan <folder>`, relative to the root or absolute inside it): each `*.mp4|m4v|mov|webm` → a doc `lec:<sha1(relative path)[:16]>`, kind video, Library › Later (`added` = now − index, so the course reads down in order), `ext_id` = the relative path. From `NN Title.nfo` (Kodi `<movie>`; one with a DOCTYPE or ENTITY is ignored): title ("N. Title"), plot → summary, director → author, set → source, studio → category, premiered → published, website → url. ffprobe: the chapters and the duration. `NN Title.en.srt` (or `.srt`, `.eng.srt`) → `srt_lines`: a paragraph a speaker ("Name:" alone on a line, or Student/Audience/Professor X: inline), else broken at the last sentence end past 15 s or 420 characters; → `media._blocks_from_lines` with the chapters as h3, so it's the same transcript as a YouTube video's (cues with ts, FTS, Learn's /t:). A rescan updates the details and blocks and keeps status, progress, note and added.
- **Playing:** `reader.get_doc` adds `lectures.player`: `lecture`, `media` (`/api/lectures/<id>/video`) and, when Jellyfin has the file, `media_jf` (`<public>/Videos/<item>/stream?static=true&api_key=<token>`: the original file, Range and all). `jellyfin_id(rel)`: the user's videos from `/Items` (`Fields=Path`), kept 10 minutes, asked again on a miss at most once a minute; the item is the one whose Jellyfin path ends in `/` + the lecture's relative path (Jellyfin may mount the folder elsewhere). `GET /api/docs/<id>` drops `media_jf` unless the request came through Cloudflare (`cf-ray` / `cf-connecting-ip`): on the tailnet or at home Daf's own file is nearer. reader.js `lectureHead`: the reel's `<video id="lvp">` in a wide frame, `src` = `media_jf || media`, and on the first `error` from Jellyfin's it switches to `media` at the same time; `startReel` (V.player shim; `t:` moments and `video_at`). `GET /api/lectures/<id>/video`: the cookie or a device token; only `path_of` (realpath inside the root, a video file); `Cache-Control: private, no-store`, and sw.js's patterns don't match it, so the service worker never keeps a video. `/poster`: the course's folder.jpg (or poster/cover).
- **A course in Learn** (`daf/courses.py`, 2026-12-01; Courses steps 2 and 3). `areas.course` (a migration) is JSON `{folder, lecturer, provider, url, readings: [lines]}`. `GET /api/courses` → `courses.folders`: every folder under the root with videos right in it (not its subfolders), with `area` when it's a course already; `GET /api/areas` says `courses: true` when there's a lectures root, which is what shows **New course**. `POST /api/courses {folder}` → `courses.add`: `lectures.scan`, then the area made (named for the course, colour by turn, suggestions off) or found by its folder, the lectures added as `doc:lec:…` items in order, the reading list's books Daf has as `book:` items. Lectures sort by the number their name starts with (`lectures.order_key`: 2 before 10), in the scan too.
  - `courses.parse_reading`: `Author, Title (publisher, year) - note`, or `Author, "Essay," in Book, ed. X (year)`; `book` is what to look for (the essay's book, "" when it names none). `_book_for`: the same `library.norm` title among Daf's books that aren't private, and the author's surname, except an essay's book with a title of three words or more (an anthology has an editor).
  - `areas.page` adds `course` (`courses.view`): the lectures of the folder that are still in the area, in order (`n`, title, len, st, pct, go), `watched`, `total`, `left`, `next` (the first not done), `poster`, and the readings each with `book` (the area row of the book, or null) and `find` (Shelfmark's query). `areaagent`: kinds `lectures` and `readings` (kept only for a course), and a course's plain Overview is `COURSE`, not `DEFAULT`.
  - learn.js: the band for a course (`.lncourse`: poster, lecturer · provider, bar, `watched of total`, `left`, and `.lnbgo` → the next lecture), `section()` kinds `lectures` and `readings`, `courseSheet()`.
  - A lecture's `docs.progress` is how far it has played: reader.js `keepAt` PUTs `floor(t / duration × 100)` (100 within 15 s of the end) for a doc with `lecture`, and `onScroll` leaves a lecture's progress alone. `home.shelves` keeps `lec:` docs out of Recently added, Quick reads and Long reads (one being watched is still in Continue).
  - **Pace** (Courses step 4, 2026-12-01). `course.pace = {days: [0 Sunday … 6], per, finish: "YYYY-MM-DD" | null, start, base}` (`PUT /api/areas/<id>/pace {days, per, finish?}` or `{clear: true}` → `courses.set_pace`; `per` 1–6, `finish` after today; `start` and `base` are the day it was set and how many were watched then). `courses._paced` gives each lecture not done `due` and `when` (Today, Tomorrow, a weekday within six days, else "Dec 8"), from today on: `per` on each study day, less `done_today` on today. With `finish`, `per` is `ceil(left / study days from today to it)` (from tomorrow if one was watched today). `pace` on the page: `per`, `ends` / `ends_iso`, `today` (how many are due today), `status` and `off`: `behind` or `ahead` against `base + per × study days since start` (by last night, and by tonight), `on`, or `late` by days when a finish day can't be met; `done_today` is on the course either way. When a lecture was watched to the end is kv `lecdone:<doc id>`, set once by `PUT /api/docs/<id>/progress` at 95 or more. learn.js: `.lnbpace` on the band (`paceWords`), `paceSheet()` with `paceEnds()` working out the same days for the preview, `when` beside each lecture's length, and the band button's small word.
  - **Courses has its own page** (2026-12-01): `#learn/courses` is `home()` with the areas that have `course`, and `#learn` the ones that don't; New course is on Courses only. look2.js `tabs()`: Learn's pages are Areas, Courses (when `Learn.courses`: a lectures root or a course already, remembered on the device as `daf.lncourses`), Highlights, Review; areas and courses are no longer rows under Learn in the side bar or the row of pages, and `isOn` puts a course's own page under Courses (`Learn.onCourses`). Moving a card sends the whole order with that page's cards in their new places (`orderWith`), since `areas.reorder` numbers what it's given. The old look has Courses as a tab on Areas home.
  - **Kept details** (2026-12-02): `lectures.extra(rel)` reads `<DAF_COURSE_EXTRA>/<folder>/course.json` (default `<state>/courses`; resolved and kept inside it) `{title, code, url, about, subjects, exam, related, syllabus, lectures: [{n, title, about, secs, readings}], readings: [lines]}`; `extra_picture` its `poster.jpg` (`poster_of` falls back to it). `scan`: a video without an .nfo takes its title and summary from the lecture with its leading number, the course's name and url from it. `courses.add`: `readings` there replaces the folder's file (`Recommended Reading.txt`, or the misspelt `Recomended`), and `code`, `about`, `subjects`, `exam` go into `areas.course`; `view` gives them back, and each lecture's `about` (its doc summary). `parse_reading` also takes `Title by Author` (not when the title has a comma and the name is one word: `Calomiris and Haber, Fragile by Design`), a link anywhere on the line (`url`; the row is a link with Open, no Find) and a bare link (its site as the title). The Peterson Academy courses' files were written from their public course pages (12 of them, 2026-12-02); Hicks's per-lecture texts are from his own syllabus.
  - **Transcripts for courses without subtitles** (2026-12-02): `tools/lecture_whisper.py <folder>…` (run through `heavy`, with `DAF_WHISPER_HELPER` = the GPU helper's address, never written in the repo) cuts each video's sound to 16 kHz mono Opus with ffmpeg, sends it to Tamlil's `tools/whisper-gpu` server (`POST /transcribe?lang=en&ext=.opus&prompt=…`, `X-Tamlil-Code` from its `/health`, settings beam 5, large-v3-turbo; one job at a time on its card, so Tamlil's own jobs wait their turn and nothing falls back to morten's CPU), and keeps the answer as `<COURSE_EXTRA>/<folder>/<name>.en.srt`. `lectures._subtitles` reads that when nothing sits beside the video; after a course the tool POSTs `/api/courses` so Daf reads it again. Log: wherever it was started (`/srv/docker/daf/courses/.whisper.log` for the Peterson run).
  - **The classroom** (2026-12-02, Courses step 5): `daf/classroom.py`, table `course_work (area_id, key, data, answers, state, error)`, keys `L<n>:notes` (`{ideas: [{text, t}], terms: [{term, def, t, card?}]}`), `L<n>:homework` (`{questions: [{q, t}], quiz: [{q, options[4], answer, why, t}]}`, answers `{q: {i: {text, state checking|checked|error, verdict good|almost|not yet, feedback, t}}, quiz: {i: choice}}`), `paper:1|2` (`{prompt, words, after, uses}`; after `ceil(n/2)` and `n`), `final` (`{quiz: [... lecture]}`, `min(40, max(12, exam questions or 20), 3n+6)` questions). Made by `ai.run` from the transcript (`transcript()`: `(t:SECONDS)` lines, 14,000 words at most; a check reads ±240 s around the question's `t`); making and checking run in threads (`_busy`), a row left `making` by a restart reads as an error with Again. `cards()`: each term → `reader.add_highlight` on the cue paragraph at its `t` + `cards.save(qa, term, def)`. `free()`: freebooks.search of each reading Daf lacks (no url), matched by 75% of the title's words and the surname (Gutenberg answered 503 from morten on 12-02). Routes `GET /api/areas/<id>/class` (summary), `GET|POST /api/areas/<id>/class/<key>` ({make} | {quiz, choice} | {answer, text} | {new_quiz} | {cards}), `GET /api/areas/<id>/class-free`. `courses.lecture_numbers(note)` ties a reading to lectures ("Lecture 2", "Lectures 5 and 6", "Lectures 1–3"). web/classroom.js renders a course's tabs for learn.js (`Classroom.tabs/body/after/askExtras/upto/keep`); Up to where I am turns the later lectures off in Ask's sources (`lnoff.<id>`).
  - **Listen, Timeline, Compare** (2026-12-03): more `course_work` keys. `listen:<n>` = a spoken recap of lectures 1..n (n = the lecture I'm on): `ai.run` gets each lecture's line (`_overview`: title, about, study-note ideas) and the latest lecture with a transcript in full (9,000 words), and answers `{parts: [{lecture, text}]}` at `min(900, 300 + 60n)` words; parts of the same lecture (or with none) join the one before; `edition_audio.speakable` + `voice()` in Listen's voice (`tts_voice`, `tts_speed`; Kokoro, restarts waited out) + `encode(..., artist="Daf")` → `STATE/class-audio/<area>-<n>-<when>.mp3` with a chapter a lecture; data `{file, upto, seconds, parts: [{lecture, title, start, end, lines: [[a, b, text]]}]}` (made again: the old MP3 goes). `GET /api/areas/<id>/class/listen:<n>/audio` serves it (FileResponse, Range). The page plays it with `C.Player.play` (id `recap:<area>:<file>`, chapters) and lights `.crline` by `Player.time()` on the audio's timeupdate. The first one (three lectures, made on a copy of the database) took 53 s with Kokoro on a GPU beside a Whisper run: 268 s of sound. `timeline` = `{events: [{year, when, who, what, lecture}]}` sorted by year (negative BC), at most 30, from every lecture's `_overview` line. `compare:<a>-<b>` (a < b, `check_key` refuses others) = `{a: {n, name, line}, b, rows: [{point, a, b, ta, tb}], agree, differ}`, from each lecture's about, ideas and up to 7,000 words of transcript; `make_start` refuses a lecture with nothing but its title. The sheets (`made()`) GET, POST {make} when there's nothing (Compare only on its button), and ask again every 3 s while the sheet is open on that key; a classroom sheet scrolls in itself (`#modal.crm`, max-height 86vh − 20px) and Compare's is 880 px wide (`.crx`), both removed when the modal hides (a MutationObserver), since app.js's closeModal doesn't know them.
  - **The rest of the classroom, and Get books on the Kindle (2026-12-03).** A course's readings have To the Kindle (courses.kindle_readings, run on every Kindle inbox call: the day before a lecture's paced day, or as soon as it's next without a pace; each book once per course, kv `kread:<area>:<book>`; shelf Courses/<course>). Today's Next lists each paced course's lecture for today (courses.due → /api/today "courses"). A video's View has Dim the room (html[data-vdim], tokens with !important since themes set theirs inline). The Kindle plugin has a Get tab (getbooks.lua → /api/kindle/library, /find, /releases, /get in kindlefetch.py): a book Daf has is queued and the inbox sync starts at once; a free book or a Shelfmark file gets a book_files row that importer/bookfiles tie to its Calibre book, then follow_up queues it, and the plugin asks the inbox every minute for ten minutes. Tested in the KOReader simulator against a stand-in for these routes (library read from the live database read-only, searches and writes faked).
  - **Details edited in Daf, on the Kindle (2026-12-03).** `GET /api/kindle/details?since=<sig>` (kindlefetch.details: each kindle_files book by md5 with Daf's title, authors, Calibre series and index, cover.jpg mtime; private books left out; `{same}` when the sig matches). The plugin's meta.lua runs after the inbox on each sync, keeps the last answer per md5 in settings/daf_meta.lua, notes a book the first time, and on a change sets custom_props (custom_metadata.lua) only where the Kindle showed Daf's old value, and a new cover via /api/cover/<id> → DocSettings:flushCustomCover, then Covers.forget(md5) and InvalidateMetadataCache/BookMetadataChanged. canvas.lua's C.bookInfo reads custom_props first. Tested in the simulator against a stand-in (an edit of title, authors, series and cover applied; a book whose old Daf title didn't match left alone).
- **Not yet:** the native Mac reader (it plays reels from `media`; a lecture needs `d.lecture` → `VideoPlayer` wide, with the device token header).

## The Notebook by itself (`#ebook/<id>/notes`, 2026-11-25)

- **The page:** book.js `openBook(id, null, true)` (`B.notes`, `body.booknotes`): the book opens as usual behind it, unseen (`.rvgrid` hidden), for its contents, its highlights and `relocate`; `savePosition`, `onRelocate`'s work (pages, the series and Hardcover offers), the beat, Sound, the margin, the bars' hiding, the keys and the book's clicks are all off, and nothing is offered on opening. `C.Sketch.attach({full: true, close})`: sketchbook.js mode `full` (`html.skfull`, the whole page under `#btop`, no grip or flip, ✕ calls `close` → `#book/<id>`, and the reader's remembered open state is left alone). The paper fills it (`pageW`: the room, with a mouse at most `MOUSE_W` 960 px; since 2026-11-25 everywhere, so writing scales with the Notebook's width). `#btop`: back, the title (the phone's `btitle2`), **Read** when there's a file. No file, or a PDF: `notesAlone` (General only, the title from `/api/books/<id>`).
- **Where it starts:** the newer of Daf's place (server or this device) and the Kindle's (`d.kindle`, with `text` when kv `kindle_page:<book>` is from that page), gone to by its words (`findText`), else its fraction.
- **Following:** every 20 s while shown, `POST /api/sketchbook/follow/<id>` marks kv `notes_open:<id>` and answers `{place: audiomap.reading_place}`; a place newer than the last moves the unseen book (`followTo`: Daf's by CFI, the Kindle's by its words or fraction), and the Notebook's own `relocate` follow (`S.follow`) takes it to the chapter. `sketchbook.following(conn, book)` is true for 10 min after the last ask (`FOLLOW`): `/api/kindle/book` → `follow`, `GET /api/kindle/follow?md5=` (the plugin on wake and on Wi-Fi), and `POST /api/kindle/where` → `follow`. The plugin's `sendWhere` (3 s after a page turn) runs when Sound is on or `self.follow`; `setFollow` posts the page at once when it turns on.
- **Tested** with `ndrive` (live Daf in the test Chrome, the changed web files served from the worktree through CDP Fetch, every non-GET `/api/` faked in the page, the follow answered with a made-up Kindle page) at 823×1317, 1317×823 and 412×915 as the Android app: the full page, the cards, a follow from Part II to Part III, a book with no file; `book_positions`, `sessions` and `ebook_pages` untouched.

## One Notebook (the Sketchbook with the highlights, 2026-11-11)

- **What changed:** the side panel's Notebook tab (book.js / reader.js `drawPanel`) is gone; the panel is Info / Ask (an article's Info has the document note and the vault line). Everything that opened it now opens the Sketchbook, called the Notebook in the app: `C.Sketch.reveal({hl, note, view})` (the highlight bar's View in notebook: its card; Note on a highlight: the List at its row, its `.hnote` editor open), `C.Sketch.list()` (Info's "See them"), `C.Sketch.toggle()` (… → Notebook, the ] key, the phone menu). `C.Sketch.hlChanged(id?)` after a highlight is made, changed or deleted (book.js `highlightSel`/`removeHighlight`/note on the passage; reader.js `highlight` and `drawToc`; pdfview.js) reloads the cards; a new id on the open page is scrolled to and lit (`focusCard`). `daf-hl-changed` (hl.js) does the same.
- **The reader's highlights:** `ctx.highlights()` → [{id, text, color, key, tab | tocItem, where, note, raw}] and `ctx.go(raw)`. book.js `notebookHls`: `allHighlights()` sorted by `_k` then `CFI.compare`, ties nudged by 1e-7; each one's contents entry from `view.getProgressOf(index, range)` (the range anchored in the shown section's document, else one made once per section with `sections[i].createDocument()`, `SECDOC`; Kindle ones by `sec` or their fraction), cached per highlight (`TOCAT`); sketchbook.js turns a tocItem into its tab with `chapterOf` (an entry found by itself before one at the same address). reader.js: tab '', key `b + s/1e7`. pdfview.js: key `page + y/10`. No highlights() (manga): no cards, no chips.
- **The page** (`render`/`grouped`): groups in key order: what's above the cards (blocks without `hl`, written before there were cards: shown only when it has something, or when there are no cards), then each card (`.skcard`, a box of its own in `S.boxes`, never written on: `surface.takes` skips it) with the blocks whose `hl` is its id, by `ord`. A block whose highlight is gone keeps its group at `hat` (a ghost group, no card). Each group but the last ends in `.skend.skgap` (one ruled line, two when it has no handwriting yet; data-g = its id): the pen there goes on with the group's last writing block or starts one with `{hl, hat}`, a tap types there (`typeAt(null, null, g)`). New blocks get `ordEnd(g)` (between the group's last block and the next group's first), so `ord` stays in display order and the vault note (which orders by `ord`) reads the same. Moving a block past the top or bottom of its group changes only its `hl`/`hat`.
- **The server:** blocks (not strokes) keep `hl` (`HL_ID`, ≤ 80 chars) and `hat` (a number) in `_clean`; the vault's merge passes them through. `GET /api/sketchbook/<item>/all` (`everything()`): every tab in reading order with its blocks, strokes left out (`n` = how many). Tests: tests/test_notebook.py.
- **The head:** General, the chapter button (`chapterShown()`: the open chapter, else where you are; tapping it on General goes there, on a chapter opens `.skpick`, every chapter from the book's contents at the chapter level (`bookChapters`, two entries at one address are one page named by the later) with its highlight count and a pen where there's writing), Pages / List (`daf.sketch.view`), flip (sheets, not phones), ✕. The tools (`.sktools`: the pens' palette `.skpens` and `.skown`) float at the foot of the page; the frame's body has 84 px at the bottom for them.
- **The List** (`.sklist`, in the main document so hl.js's row actions work): `H.row` for each highlight, without `open` (a tap on its words → `reveal`), with its blocks' words in `.sklpen` before `.hmeta`; a page's own blocks as `.skpg` (tap → that page); sections by chapter (`tabList()` titles); search over the words, notes and transcripts; chips All / Highlights / With notes. hl.js's Delete highlight in `.sklist` goes through the reader (`H.active.rm`) so the text loses it too.
- **Sizes:** a tablet's sheet starts at 0.56 of the height, a phone's at 0.6 (`sheetH`); a card tap on a phone's sheet closes it (keeping it open next time) so the book shows.

## Reader apps: the Google Reader API (`daf/greader.py`, `web/readerapps.js`, 2026-11-06)

- **What it is:** FreshRSS's `p/api/greader.php`, answered by Daf over its own Feed, so Read You, NetNewsWire, Reeder, FocusReader, Fluent Reader, newsboat and the rest work as they did with FreshRSS. Mounted at `/api/greader.php` and `/api/greader.php/{rest:path}` (GET, POST, OPTIONS; `greader.router()`, included at the end of app.py). A leading `/api` or `/greader.php` given twice is stripped, as FreshRSS forgives it, so the full API address works even in apps that append `/api/greader.php` themselves. newsboat 2.43 posts to `<freshrss-url>/accounts/ClientLogin`, so it needs the full address.
- **Endpoints:** `accounts/ClientLogin` (GET or POST, Email/Passwd → `SID=…\nLSID=null\nAuth=…`), `check/compatibility`, and under `reader/api/0/`: `token`, `user-info`, `tag/list`, `subscription/list|export|edit|quickadd`, `unread-count`, `stream/contents/<stream>` (or `?s=`, BazQux style), `stream/items/ids?s=`, `stream/items/contents` (repeated `i=`), `edit-tag`, `mark-all-as-read`, `rename-tag`, `disable-tag`. Anything else is FreshRSS's `Bad Request!` (400); no token is `Unauthorized!` (401) with `Google-Bad-Token: true`. Not done: `subscription/import`, labels on single items (accepted and dropped, as FreshRSS drops like/broadcast), FreshRSS's `org.freshrss/main|important` and `frss:priority`, and `ot` matching items whose state changed since (FreshRSS's lastModified OR; apps sync state through the id lists anyway).
- **Every answer** has `Cache-Control: private, no-cache` (Cloudflare keeps nothing), FreshRSS's CSP `default-src 'none'; frame-ancestors 'none'; sandbox` and its CORS (`*`, Authorization; harmless, since the token is a header no browser sends for another site). Bodies over 1 MB are refused (413). The work runs on a worker thread with its own connection (`db.connect()`), committed at the end.
- **Streams over docs** (`_scope`): reading-list (and `org.freshrss/main`) = the Feed's items that aren't deleted and whose feed is still followed (or that are starred; `_visible`); `starred` = docs.starred; `read`/`unread`; `feed/12` or `feed/<its url>`; `user/<anyone>/label/<folder>` = docs.category. Unread is Daf's Unseen: `status = 'unseen' AND added >= reader.expired_before()`, so the app's count is the sidebar's. `it`, `xt` (repeatable), `ot`/`nt` (seconds, on the id's microseconds), `r=o`, `n` (default 20; ids up to 100 000, contents up to 1000) and `c`.
- **Ids** (`greader_ids`: gid INTEGER PRIMARY KEY, doc UNIQUE): apps want a positive 64-bit number that grows with time (NetNewsWire parses the long form's hex into an Int, so nothing ≥ 2^63). An `fr:<hex>` item keeps FreshRSS's own id; an `rss:` one gets `added × 10^6`, one up while taken. `_assign` fills the table before every read (one indexed query when nothing's new; 10 ms for all 1,737 items the first time) and drops rows for forgotten docs, committing at once. The continuation is the last id of the page (`gid <` it, or `>` for r=o). Long form `tag:google.com,2005:reader/item/%016x`; incoming ids are read as FreshRSS reads them (all digits not starting with 0 = decimal, else the hex after the last /).
- **Items** are FreshRSS's "compat" shape: id, crawlTimeMsec and timestampUsec (strings, from the id), published and updated (ints), title (with FreshRSS's wide ＆ ＜ ＞), canonical and alternate, categories (reading-list, `user/-/label/<docs.category>`, read, starred), origin {streamId, htmlUrl, title} (from feeds), author, `summary.content` (doc_content's blocks as HTML through kindlesend._inline, so the full article once Daf has it; the summary when there are no blocks; cut at 500 kB), and `enclosure` for an episode's audio (type from its extension) and the post's kept picture. The picture also leads the HTML when the text has none, and an episode's `<audio>` ends it, as FreshRSS's content does.
- **Icons and pictures** go out without the token, as apps fetch them: `/api/greader.php/icon/<sig>/<icon key>` and `/pic/<sig>/<thumb name>`, sig = HMAC(secret, kind|name)[:32]. Removing the API password breaks them with it. `private, max-age=86400`, the icon route's sandbox CSP.
- **Writes:** read/unread set docs.status (`_read`; feedsrc.mark_read too, a no-op now). A **star is the Shortlist** (`_star`): docs.starred = 1 on the Feed item, `reader.save_to_library`, its read state put back (the app's to change), out of the Archive if it was there, `reader.set_starred` on the copy. Unstarring takes the Library copies (by norm_url) off the Shortlist and leaves them in the Library. `reader.set_starred` now sets docs.starred on Feed items with the same url, so Daf's Shortlist shows as starred in the app; `rss._forget` keeps starred Feed items for good. `mark-all-as-read` takes `ts` in µs (Google's), or s/ms/ns by size, 0 = now, and marks `gid <= ts` in the stream; an unknown feed or folder is a 400. `subscription/edit` (subscribe/unsubscribe/edit with t, a, r), `quickadd` (`rss.follow`, which `subscribe` now wraps, gives the id, title and feed url), `rename-tag` and `disable-tag` go through `reader.edit_feed` / `unfollow_feed`, so the posts move with their feed and kv feed_subs stays right. Following from an app only takes public addresses (kindlesend._public); Daf's own Add a feed doesn't ask.
- **Sign-in:** `STATE/greader.json` (mode 600): {salt, hash (auth._scrypt), secret, made, used}. Preferences → Reader apps (`GET /api/greader`, `POST /api/greader/password` → {password} once, `DELETE /api/greader/password`; all `no-store`, signed in with the cookie) shows the server, the API address, the username, made and last used (`_touch`: in memory, written at most every 10 minutes). A new password is four groups of five from an alphabet without 0/o/1/l/i and a new secret. Auth = `<user>/<HMAC-SHA256(secret, "auth|user")>`, T = HMAC(secret, "edit|user")[:57]; both stop when the password is replaced or removed, or the username changes. T is checked on edit-tag, rename-tag, disable-tag and mark-all-as-read (POST only there), with FreshRSS's allowance for "" (FeedMe) and "x" (Reeder); subscription/edit and quickadd don't check it, as in FreshRSS. ClientLogin's failures have their own counters (5 from one address in 15 minutes lock it for 15, 20 from anywhere in an hour pause it for 15 and `app._alert`), so the web sign-in isn't touched.
- **Tested** (sandbox on a copy, 2026-11-06): the request sequences of Read You, NetNewsWire and newsboat (login, token, user-info, subscription/list, tag/list, unread-count, ids with xt=read in one page and in pages of 100, items/contents with both id forms, edit-tag read/unread/star/unstar, a wrong T, mark-all-as-read, quickadd, subscription/edit, rename/disable-tag, export, the lockout, token invalidation); the same calls side by side with a throwaway `freshrss/freshrss` container (same shapes; FreshRSS adds `org.freshrss/main` and `frss:priority`, Daf adds `updated`); newsboat 2.43 in Alpine (reload, 107 feeds + Starred, open an article → seen in Daf, Ctrl-E s → on the Shortlist, A → the whole feed seen through mark-all-as-read); the card at 823×1317, 1317×823, a phone, and dark.
- **Not yet:** the native Mac app has no Reader apps card (the web one works there).

## The Edition (`daf/edition.py`, `web/edition.js`, 2026-11-09)

- **What:** a daily paper of `pieces` (10) chosen from the Feed's last 2 days (3 on Sunday), iv-suggest lane items added in the last 10 days (not the music lanes or genre Music), Invidious subscription uploads (3 min to `longest`, not live) and gpodder episodes (`candidates`). Videos in `users.watched` are left out. Already-opened titles (any feed's copy), muted sources (`settings.edition.sources[name] = "mute"`, `folder:Name` for a Feed folder), index pages and items longer than `longest` are left out.
- **Invidious** (`invidious()`, one read a build): history titles from `suggest.video_meta` (else channel_videos/videos), real plays a day from `suggest.plays` outcome 'watched' over 14 days (else `WATCHES_PER_DAY` = 7), the account's own playlists (not lanes), `suggest.items` × `suggest.lanes`, and the `topic-*` lanes' titles (`named`, given to the model).
- **Taste** (`taste()`): events (when, weight, source, text, fact) from docs opened/saved/starred, article/video sessions, highlights on docs, Invidious `users.watched` (no dates: place / plays a day = age; Music genre skipped), own playlists (+2 saved, +0.8 Watch Later, −3 a "Blocked" list), gp_actions plays, ABS podcast sessions, Kindle book sessions (light), edition_votes (±4) and skipped pieces (−0.5, shown ≥ 2 days ago, never opened). Each decays by `0.5 ** (age / halflife)`. Out: source weights (by `source_key`, which folds "X – Articles – The Conversation" and "Show | Platform"), word weights, per-source fact counts, topic weights with a 30-day trend.
- **Score** (`score`): (0.35 + 0.65·words, normalised to the day's 95th percentile, + 0.12 per rising word (≤ 2) + 0.18 for a lane video + 0.08·freshness) × the source's multiplier (iv-suggest's affinity: `FLOOR` 0.7 + (`BOOST` 2.0 − 0.7)·log1p(w)/log1p(top), FLOOR for an unknown source, 0.42 for one you turned down) × the topic's and the source's More (1.6) / Less (0.55), + 0.25 on this week's parasha. **Rising** (`rising`, iv-suggest's burst): words in ≥ 3 distinct things engaged with in the last 14 days and ≥ 3× commoner than in the 14–90 days before. `report()` (Taste's Last 2 weeks): shown / opened / read / thumbs. `torah` = the Divrei Torah folder or the parasha.
- **The pool** (2026-11-10): feeds whose folder starts with `rss.POOL` ("Pool · ") are read every `POOL_EVERY` (4 h) and their posts stored with `where_ = 'pool'`, so every Feed query (where_ = 'feed') leaves them out; `rss.subscriptions()` and `rss.folders()` skip them unless `pool=True` (the CLI asks for them). `_forget` deletes pool posts after `POOL_DAYS` (5) unless highlighted, sent to the Kindle or starred. The Edition reads where_ IN ('feed', 'pool'); `_materialize` turns a picked pool post into a seen Feed post. `daf pool-add FILE` follows a checked list (`/srv/docker/.changes/2026-11-09-daf-paper/verify_pool.py` makes one: alive in 60 days, ≥ 300 words from the feed or its page). Taste → Pool (`pool_page`): categories, feeds, posts in 2 days, mute = `folder:Pool · X`.
- **Text first** (2026-11-10): `videos` and `podcasts` default to 0, and then no Invidious or gpodder candidates are read. `with_text` runs on the shortlist: an article with ≥ `WHOLE` (400) words of body, or `docs.full` and ≥ `MIN_WORDS` (150), passes; any other is fetched (`fulltext.page_blocks`, 6 at a time, nothing open in the database) and kept with `fulltext._keep` if it gives ≥ 150 words, else dropped. Measured on 2026-11-09: 36 of 50 passed; HowStuffWorks (robot check), Chabad (403), Google News (redirects) and paid Substack posts don't. `[Sponsor]` posts are left out.
- **Choice:** `shortlist` (60 by score, ≤ 3 a source, + parasha posts + up to 8 "strangers" from unfamiliar sources, shuffled by the day) → `pick_ai` (ai.run, JSON {pieces: [{id, section, why}]}, checked against the caps; the wildcard is added if the model forgot it; fewer than half usable = failure) or `pick_local` (lead = best 4–25 min article, Torah, by score, wildcard). Reasons without the model: `fact_line`. Topics are named once by the model (`seed_topics`, settings `edition.topics` [{name, words, adj}]) when there are none.
- **Stored:** `editions` (day, made, items JSON, how = "model" | "rules (why)", kindle = file | '' failed | NULL not yet) and `edition_votes`. A chosen Invidious video or gpodder episode becomes a Feed doc (`yt:<id>`, `ep:<sha16>`) so it plays, gets its captions job and pictures (rss.keep_pictures) like any post.
- **When:** `sync.extras` starts `edition.maybe_build` on its own thread every loop: from `hour − 1` on the chosen `days`, three tries a day (kv `edition_tries`); the Kindle copy (`send_kindle` → `kindlesend.make_epub(title=, fname=, front=)`) once the edition's captions jobs are done or 25 min after it was made.
- **API:** `GET /api/edition?day=` (items with opened/done/vote, days, building), `POST /api/edition/build|kindle|vote`, `GET /api/edition/taste`, `PUT /api/edition/settings` (mix keys, `{topic|source: {name, adj}}`, `{topic_add: {name, words?}}`, `{topic_remove: name}`), `POST /api/edition/topics`. `/api/today` carries `edition: {on, total, done}` for the sidebar.
- **Invidious:** `DAF_INVIDIOUS_PSQL` (a psql command line, read with shlex; `-At -F '\t' -c SQL` is added) and `DAF_INVIDIOUS_USER` in daf.env. Read-only queries on `users`, `channel_videos` and `videos`; nothing is fetched from YouTube, so the VPN exit isn't touched.
- **Topics of your own** (2026-11-10): `add_topic(name, words)` puts `{name, words, adj: "more", mine: true}` at the end of `edition.topics` (the name one line, ≤ 40 characters, a capital if typed all small; the words through `words()`, ≤ 30). Without words, `words_for` asks the model once (`WORDS_PROMPT`, 90 s) and puts the name's own words first; with no model it's the name's words alone, and with none at all a 400. A name that's already a topic becomes `mine` instead of a second one. `remove_topic(name)` takes one off, the model's or yours, and keeps its name in `edition.topics_removed` (the last 200; adding the name again takes it off that list). `seed_topics` now replaces only the model's topics: `mine` ones stay as they are, after the model's, removed names are skipped, and the prompt tells the model about both (`_topics_also`). `build` names topics by itself only while there's nothing of the model's and nothing removed, so a list emptied by hand stays empty. Names compare without case. The PUT runs `add_topic` on a worker thread, since the model takes a few seconds; `topics`, `sources` and `topics_removed` (`edition.OWN`) are never taken as plain keys. `taste_page`'s topics carry `mine`. The page (`edition.js`) reads the taste again after an add or a remove, because one topic more or fewer moves what the others catch. Tests: `tests/test_edition_topics.py`, the model a stand-in.

- **CLI:** `daf edition [--date D] [--build | --dry-run [--json]] [--no-ai] [--kindle] [--audio [--minutes N]] [--taste] [--topics]`, `daf listen-feed`, `daf ride`.

## Sound (`daf/soundscape.py`, `web/sound.js`, 2026-11-09)

A bed of recorded sound under a book that follows its scenes. `soundscape.parts()` cuts the book's text (audiomap's stream, so places line up with the audiobook map) into the contents' chapters, joining ones under 3,000 characters to the next and cutting ones over 45,000 at a paragraph. The model (ai.run, the AI settings' model) reads one part with its paragraphs numbered and answers scenes as `[{from, scene, sounds: {id: level}}]` from the ids `offered()` lists (every one in `BORROWED`, and those in `OWN` whose file is in `STATE/sounds`), and anything else in its answer is dropped; they're kept in table `soundscapes` keyed by book, the file's `size:mtime` and the part's start, so a new edition is read again. A part is read in a background thread the first time a place in it is asked for, then the next part is read too, and again once you're past half of a part. A failed read is kept with its error and tried again after 10 minutes. About 20 seconds a part on Opus.

- `POST /api/ebooks/{id}/sound` {cfi, fraction, text} → {state: ready|reading|failed|none, scene, sounds, part}. The reader sends `C.BookPlace.here()` 1.2 s after the page settles.
- `POST /api/kindle/where` (device token) {md5, text, fraction}: the plugin's page, sent 3 s after a turn when its "sound" setting is on; kept in kv `kindle_where`. `GET /api/sound/kindle?after=&wait=` answers the scene there, and with `after` waits up to 25 s for a newer page (asyncio, no thread held), so Today's row listens without a timer.
- `GET /api/sounds/{id}.mp3`: the recordings, all CC0 loops with PAD 0.5 s of their own end before and of their start after, so `web/sound.js` loops `PAD … PAD + round(duration − 2·PAD)` with Web Audio and fades layers over 4 s. The 30 in `BORROWED` are Chataltul's, fetched once from `DAF_SOUNDS_URL` (default Chataltul's public `audio/` folder on stuffs) into `STATE/sounds`. The ones in `OWN` are Daf's and are never fetched: `tools/sounds.py make` builds them into `STATE/sounds` from Freesound originals (`PICKS`: the recording, the loop's start and length, the crossfade, and the kind, which sets the loudness from `LOUD` to match the borrowed sounds of that kind), and writes `STATE/sounds/sounds.json` with each one's Freesound id, name, author, URL and licence. It needs a Freesound key (`STATE/freesound.key` or `FREESOUND_KEY`, signed in with `auth` for originals), numpy, scipy and ffmpeg with libmp3lame; `check` reads the files back (loudness, peak, short-term spread, the loudest moment, the seam, silences) and `try <id>` suggests where a recording's loop should start. A copy of Daf without an own sound's file leaves it out of the prompt and `GET /api/sound/sounds`, and `GET /api/sounds/{id}.mp3` answers 404 for it. A different recording for a sound needs a new id, since browsers and the Mac app keep each sound by its id for good.
- Settings live on the device: `daf.soundOn` (on for books here) and `daf.soundVol`.
- Headless docker-chrome can't decode MP3 in Web Audio; check playback in the Playwright image (Chromium and WebKit both decode it).
- Not yet: the native Mac app's own player, and playing on with the Android app's screen off.

## Music (`daf/music.py`, `tools/music.py`, `web/music.js`, 2026-11-17)

Your own music under the page, beside Sound: whole tracks from a music folder you already keep, picked by mood. Daf never writes to that folder.

- **Where it is:** `DAF_MUSIC_DIR` (the environment or `STATE/daf.env`) names the folder. Without it, or without a catalogue, there's no Music and the menu doesn't show it.
- **The catalogue:** `STATE/music/catalogue.json`, `{moods: [their order], tracks: {id: {path, title, artist, album, by, n, disc, secs, moods, tags, energy, off, gone, said, lufs, peak, range}}}`. The id is the first 12 hex of the SHA-1 of the path inside the folder. `moods` are the broad kinds you pick between and `tags` the finer words under them, both free words, several to a track; `energy` is 1 to 3. Only a track with a mood that isn't `off` or `gone` is offered. It's private state and never goes in the repo; Borg backs it up with the rest of STATE.
- **Making it:** `tools/music.py scan` reads names and lengths with ffprobe (new tracks get no mood; a moved file is known by its title, album and whole seconds and keeps what was said about it; a sorted track whose file is away is kept and marked `gone`; an empty folder stops the scan). `tools/music.py tag FILE` puts moods, tags and energy on by place, `{"order": [...], "places": {"Folder/": {moods, tags, energy, off}}}`, the longer place winning field by field, and leaves alone a track you've corrected in Daf (`said`) unless `--over`. `tools/music.py measure` meters loudness (ffmpeg `ebur128`); run it as `heavy tools/music.py measure`. `tools/music.py show` counts what's there.
- **Playing:** `GET /api/music` → {on, moods: [{id, n, secs, tags: [{id, n}]}], albums}. `POST /api/music/queue` {moods, tags, album, recent, n, match: {tags, energy}} → {tracks}: an album in its order; else a shuffle of the tracks in any of the moods, kept to any of the tags, what played lately last and no two from one album in a row; with `match` the best fit first (a point a shared tag, less 0.75 a step of energy). `GET /api/music/tracks/{id}.mp3` is the listening copy, made the first time it's asked for into `STATE/cache/music` (MP3 V4, `volume` set so it lands at −20 LUFS without its peak passing −1 dBTP, at most 12 dB either way; measured first if it wasn't), served with Range. Two are made at a time, the queue's first two are started ahead, and the copies are kept under `DAF_MUSIC_CACHE_GB` (8), the ones played longest ago going first. `POST /api/music/tracks/{id}` {off, moods, tags, energy} is a correction from the menu.
- **In the reader:** the Sound menu's Music part (`web/music.js`): mood chips, the tags under the moods picked, Albums, Next, the playing track's moods and tags, Not for reading. Two `<audio>` elements take turns with 4 s fades, driven by a 100 ms timer on their `volume`. It plays while a book is open, waits under the bottom player's audiobook, podcast or video, and drops to 0.55 under read-aloud. On the device: `daf.musicOn`, `daf.musicVol`, `daf.musicPick` {moods, tags, album}, `daf.musicRecent` (150 ids).
- **Auto (the scene picks):** when there's a catalogue, `soundscape._ask` also asks each scene for `"music": {"tags": [up to four], "energy": 1–3}`, in the catalogue's own tag words (`music.vocabulary()`, the 60 most used on offered tracks), and keeps it with the scene; words outside the vocabulary are dropped. Without a catalogue the prompt is as it was and nothing about music is kept. `POST /api/ebooks/{id}/sound` takes `music: true` and answers `music` (the scene's) and `tunes` (those of its sounds that are Sound's own music loops). A part read before there was music has no `music` on any scene: with `music: true` it's read again in the background (`ensure(again=True)`, at most once per `RETRY`; a failed second reading leaves the kept scenes alone) and the answer says `music_soon`, so the reader asks again in 12 s. In the reader the Auto chip (`daf.musicAuto`) makes `music.js` send the scene's `music` as `match` to `/api/music/queue` (8 tracks at a time), within the moods picked; on a new scene the playing track stays if it shares a tag and is within one step of energy, else the next fades in after 1.5 s. The scene is asked for while Sound is on or the music follows it, and with Music playing the scene's `tunes` are left out of Sound's mix.
- **From Today, beside the Kindle or a paper book:** Today's Music row (`music.js` `todayNotice`, under Sound's Kindle row; shown when there's a catalogue): the playing track, the volume, Next, Moods (the Sound menu with Music's part alone, `Sound.menu(anchor, true)`) and Play / Stop. Three flags in `music.js`: `on` (wanted now), `open` (a book is open in the reader) and `beside` (started with no book open). Music started in a book stops with the book and is kept in `daf.musicOn` for the next one; music started from Today plays on across Daf's pages and through a book until it's stopped, and isn't kept. With Auto and no book open, `sound.js` listens for the Kindle's page for the music alone (`kindleLoop`, one loop at a time, the same long poll as Sound's row) and asks `GET /api/sound/kindle?…&music=1`, which reads a part again when it was read before there was music (`kindle_scene(conn, want_music)`). No Kindle page: the scene answers `none` and the music plays from the moods.
- **The Music page (`#music`, `web/musicpage.js`):** every album in the catalogue, sorted or not, from `GET /api/music/albums` → {albums: [{id, album, by, n, secs, sorted, off, moods: [{id, n}], tags: [{id, n}], energy}]}; reached from the menu's Albums › All albums. An album opens under its row (`GET /api/music/albums/{id}` adds `tracks`). Its chips are for the whole album: `POST /api/music/albums/{id}` {add: {moods, tags}, remove: {moods, tags}, energy} changes every track of it, each keeping what else it had, marks them `said`, and answers the album again; a chip is filled when every track has the word and ringed when some do, and a tap adds it to all unless all have it. Play hears the album whole through `music.js` (`M.hear`, kept apart from the pick as `M.aud`): `POST /api/music/queue` {album, all: true} gives every track not `gone`, the unsorted and the `off` ones too, and `GET /api/music/tracks/{id}.mp3` makes a copy of any catalogue track.
- **Radio:** `STATE/music/radio.json`, `{stations: [{id, name, url}]}` in the order they show (the id is the first 12 hex of the SHA-1 of the address; private, like the catalogue). `GET /api/music/radio` → {stations: [{id, name}]} (addresses stay on the server); `POST /api/music/radio` {name, url} adds one (http or https; the same address again renames it); `DELETE /api/music/radio/{id}`. `GET /api/music/radio/{id}/stream` passes the stream on as it comes (`music.tune`): only to an address on the web, by kindlesend's rule and through redirects too, a `.m3u`/`.pls` followed to the stream it names (three steps at most), HLS refused. In `music.js` a station is `M.rad`, apart from the pick like an album being heard: it plays as one endless track, is joined again when it drops (four tries, then "The station didn't answer" and Music turns off), has no Next and no track page, and its `<audio>` is emptied once faded out so the connection closes. Auto doesn't follow while a station plays.
- **In the other readers:** `C.Music.button()` is a note button that opens Music's menu alone, in the article reader's bar (`reader.js`; on a phone it's Music in the … menu instead) and the PDF viewer's (`pdfview.js`). It's hidden until `GET /api/music` says there's Music (asked 1.5 s after the app loads) and lit while music plays. Music started there is the same as from Today's row.
- **Tests:** `tests/test_music.py`, made-up names and sine-wave WAVs (the ones that need ffmpeg skip without it); scene music in `tests/test_sounds.py`.

## What shows where in the Feed (`rss.py` Show, `web/feeds.js`, 2026-11-10)

- **Show** per folder (table `feed_folders`, name → all | folder | hidden) and per feed (`feeds.show`, NULL = its folder's); `rss.shows()` resolves them (`COALESCE(f.show, ff.show, 'all')`).
- **Hidden** = the Edition's pool: `_take` stores a hidden feed's posts with `where_ = 'pool'`, so no list, count, reader app or digest needs to know. `rss.set_show` / `rss.resettle` move a feed's posts between `feed` and `pool` when it changes, keeping highlighted, starred and Kindle-sent ones in the Feed, and set `every` to POOL_EVERY. Moving a feed in or out of a hidden folder (reader.edit_feed) resettles too; a folder renamed from a reader app takes its Show along (`rss.rename_folder`, before the feeds move).
- **Its folder** is a filter, `rss.IN_ALL`, on All feeds (reader._all_feeds, not with a search), the Feed's count, the morning email's Feed part, the Kindle Home's Feed row and /api/tools/feed without a folder.
- **migrate_pool** (once, kv `feed_show_v1`, at the start of rss.sync): "Pool · X" folders became X set to hidden, docs' category and the Edition's `folder:` mutes renamed. `daf pool-add` now names the folder by its category and makes a new one hidden (a feed added into a visible folder is hidden on its own).
- **Pins**: settings `feed_pins` (["folder:Name", "feed/12"], ordered; missing = every visible folder, as before) and `feed_pins_hide_empty`; /api/docs/counts gives `feed_pins` with counts.
- **News desks** (2026-11-20): settings `edition.desks` (none built in; `DESK_KEYS`, normalised by `_desk`). `desk_of` puts an article on a desk by its source, by its folder (any post for `any`, else when its title or summary names the place) or by its title; `lean` is a closer place named in the headline, and `desk_rank` = score + 0.3 lean + 0.4 freshness. The shortlist adds each desk's best six (two a source); the prompt's rule comes from `_desks_rule`, `pick_ai` makes a desk piece's section its desk's name and fills a desk the model missed in the weakest unclaimed place (the wildcard after it), `pick_local` takes them after Torah, and `paper_order` lays it out: lead, desks, the rest by section, Torah, Wildcard. Each desk's `at_least` (0–3) is its Mix row: the page gets `settings.desks` (key, name, at_least) and saves with PUT `{"desk": {key, at_least}}` (`set_desk`).
- **Second look** (2026-11-23): settings `edition.callback` (0–3, default 2). `callbacks()` gathers the pieces of editions 2–30 days old (`CALLBACK_DAYS`, today's own left out so "Make it again" doesn't count it) that nobody `touched` (opened, a session here or on the Kindle, a thumb), leaving out desk pieces, the Torah column, video/podcast when the mix has none, deleted docs, articles under `MIN_WORDS`, titles opened in the last 90 days, and any id that was a callback before (item field `callback` = the day it first ran). They're re-scored with today's taste and ranked by `gold` = score × 1.3 when that whole edition went unopened ("missed") × 1.15 for a former lead × 0.5^(age/21). `build` takes `n = min(callback, found, pieces // 3)` off the fresh pick (the model and the rules see `pieces - n`), then `take_callbacks` adds them after `paper_order` with section `CALLBACK` ("Second look"), one a source and inside `PER_SOURCE`, why = `callback_line` ("Missed on Tuesday · <the first why>"). `--dry-run --json` lists the top twelve as `second_look`. Since the same change, `skipped()` (the −0.5 for a piece left alone) only counts editions with at least one touched piece.
- **The Kindle's morning wake** (2026-11-20): `/api/kindle/today` (and `/home`) carry `wake`, from `edition.kindle_wake`: a quarter past `hour` on the next edition day, or in 30 min while today's copy isn't delivered (`kindle_queue.delivered`) until 4 h after `hour`; None when the Edition or its Kindle copy is off. The plugin keeps it in `cache.wake`, and `onSuspend` → `scheduleMorning` puts one task on KOReader's `Device.wakeup_mgr` (the Kindle sets powerd's `rtcWakeup` from it at ReadyToSuspend). The task (`morningFetch`, run by powerd.checkUnexpectedWakeup ~15 s after the RTC wake, in the screenSaver state) holds suspend off with `lipc-set-prop -i com.lab126.powerd deferSuspend 240` (seconds), turns Wi-Fi on with `restoreWifiAsync` only if it was off (and off again after), runs `send(true)`, waits for the inbox's download, fetches the next `wake`, and releases with `deferSuspend 1`. `inbox.landed` shows no message while `daf.morning`. `edition.public` has `on_kindle` (when it was delivered).
- **The Kindle copy's front page and cover** (2026-11-24): `edition.front_page` returns a `frontpage.Paper` (items with publication and dek, the issue's number, the Hebrew date in Latin letters for the page and Hebrew for the cover, and each piece's own thumbnail bytes from `pages.THUMBS`). `make_epub(front=callable)` calls it after the chapters are built with `{"href": {id: "cN.xhtml"}, "images", "blocks"}`; it returns `(xhtml, cover_jpeg)`. The picture: the first image of each piece (already fetched by `_Images`) or its thumbnail, in paper order, the first with `photo_score` ≥ `PHOTO` (greys spread over the range, not a logo or card; banners and small images score 0), cut 2:1 and grey by `wide()` and stored with `_Images.put("front:<id>")`. The page (`frontpage.page`) links every headline the book has; the cover (`frontpage.cover`, 1264 × 1680 greyscale JPEG, Daf's web fonts via Pillow with FreeSerif for missing glyphs, Hebrew right to left through raqm) goes in as `images/cover.jpg` with `properties="cover-image"` and `<meta name="cover">`, outside the spine. With a front page every chapter ends with `<p class="back">` linking `c1.xhtml`. `record()` still maps the front chapter to `["", 0]`. Checked in koreader-emu at 1264 × 1680: the links, the back link and `getCoverPageImage()`.
- **The Torah column** (2026-11-24): `pick_local` (the rules, when the model fails) now takes at most `max(1, torah)` Torah pieces in all; before, the fill by score could add two or three more under section "Torah".
- **The wider taste** (2026-11-24): `elsewhere.things(conn, now)` gathers `{kind, title, when, w, text, verb, by?}` for what's read, watched and heard away from the Feed, and `taste()` adds each as an event with no source (words only, fact = kind: `book`, `audiobook`, `manga`, `screen`, `requested`, the Taste page's counts). Books: `sessions` of source `kindle` (not a manga volume in `manga_books`) and `ebook` in the last 180 days, joined to `books` through `book_keys`, private ones and peeks under 10 minutes left out, w = 0.4 + 0.3 × hours (at most 5), text = title, author, Calibre's tags and description (`comments`, HTML taken out). Audiobooks: `sessions` source `audio` from Audiobookshelf, with its `books.genres/tags/description`. Hardcover: the `kv` copy `hardcover.fetch` keeps (want 0.2, reading 0.6, read 0.3, a rating of 4.5+ +0.6, 4+ +0.3, 2 or less −0.9), not a private entry (privacy 3, or a Daf book marked private), not a book already counted by `key()` (so "Some Series 01 - The Title" and "The Title" are one), with Calibre's tags by title. Manga: `sessions` source `manga` and the Kindle's manga volumes, by series, with Komga's genres/tags/summary (`manga.library` now keeps genres and tags) or AniList's (the id from manga-track's `track-map.json`, `DAF_MANGA_TRACK_MAP`; kept in `kv` `anilist:<id>`). Jellyfin (`JELLYFIN_URL`, `JELLYFIN_API_KEY`, `JELLYFIN_USER`): played Movie/Episode/Video items per library (music, playlists and the like skipped), a show once (0.4 an episode up to 2.4 when it's a documentary or a lecture, 0.1 up to 0.8 when it's fiction), a film 1.2 or 0.4; fiction's text is its genres and TMDB keywords only. Seerr (`DAF_SEERR_KEY` / `HOMEPAGE_VAR_JELLYSEERR_KEY`, `DAF_SEERR_URL`): requests by the accounts named like `JELLYFIN_USER` (else the key's owner), the newest 40 looked up for genres, keywords and (documentaries only) the overview, 1.0 or 0.35. Jellyfin and Seerr are cached three hours in the process (ten minutes after a failure), since the Taste page asks each time it opens; cold, the whole gather took 2.7 s. On the first real run it moved the top words only a little; most of the books were a Hardcover import months old, which the half-life has faded. `elsewhere.lately` keeps the ten strongest of the last 45 days (not a want-to-read) with their names (title, short title, a book's author), for the model's taste text ("away from the paper lately") and `score()`, which sets `c["near"]` when a candidate's title or summary names one, as written and whole (`matchers`: a name found in 3 or more of the day's candidates is just a phrase there). `fact_line` uses it after a 👍 ("Goes with Middlemarch, which you're reading"), and the facts tell the model. Shared words were tried first and were wrong 6 times in 6 (a war film tied to veterans' news, a thriller to police news); names caught 1 post in 30 days (6,993), rightly.
- **Read aloud** (2026-11-24, `daf/edition_audio.py`): settings `edition.audio` (default off) and `edition.audio_minutes` (5–45, default 20); the voice is Listen's (`tts_voice`, `tts_speed`). `sync.extras` starts `edition_audio.maybe_make` on its own thread: once today's edition is there and not building, unless `STATE/edition-audio/<day>-<made>.json` and `.mp3` exist (a remade edition gets a new episode and the old files go), three tries per key (kv `edition_audio_tries`). `script()`: `ai.run(prompt, timeout=900)` answers `=== intro ===`, `=== N ===` per piece and `=== end ===` (`parse`: a piece it left out gets the rules' lines; no intro or under half the pieces is a failure), else `script_rules` (the headlines, then each piece's opening at its share of the minutes, `WPM` 170). `speakable()` strips markup, links, brackets and slashes, since Kokoro reads every character (the running kokoro-fastapi does NOT take `[word](/phonemes/)`: it says "slash custom phonemes"). `voice()`: one Kokoro request per paragraph with `response_format: pcm` (24 kHz s16 mono; its WAV carries a fake length), cached in `STATE/edition-audio/parts` for 2 days so a retry picks up where it stopped; gaps 0.45 s between paragraphs, 1.6 s between pieces. `encode()`: ffmpeg loudnorm to −16 LUFS, 64k mono MP3, ID3 chapters (Headlines, then one a piece; the closing lines join the last). Reading takes about the episode's own length on this CPU, Kokoro's restarts included (the first: 28.5 minutes read in 27, with three restarts).
- **The morning ride** (2026-11-30, `daf/ride.py`, `tools/language_span.py`): settings `edition.ride` (`ride.settings` checks it: sources are `bulletin` {feed, label, language?} or `clip` {feed | from: subscriptions, label, minutes, brief, skip}; `program` keeps only "song", "open", "paper", "close" and source keys; off without a program). `sync.extras` starts `ride.maybe_make` on its own thread: once today's edition is there and not building, after `after` if set, unless `ride.made(day)`, three tries a day (kv `ride_tries`). `gather` per source: a bulletin's newest episode (`latest`: feedparser over `episodes._get`, public addresses only), downloaded with `episodes._download` into `STATE/edition-audio/ride-work/<day>/<key>/audio`; with a language, `language_span` runs `tools/language_span.py` at nice 19 (faster-whisper `detect_language` on 10 s windows, then 2 s at the edges) and keeps only that stretch. NOTE: whisper on such a file takes it all for the ads' language and writes none of the news, which is why it's windows. A clip: the feed's episodes within `NEWEST_DAY` (30 h) of its newest, or `subscription_episodes` (gp_subs' new episodes from 12 days, 15 min or longer, not skipped, not the Edition's own, not one a ride already used: chapters carry `episode`); `choose_episode` (model, by titles and notes) then `transcript` (media.whisper low, first `CLIP_MAX` 40 min, kept in `ride-work/tx` 3 days) then `choose_stretch` (model; refused outside the episode or more than a minute off the length asked). `host_lines`: one model call with the facts (date, Hebrew date, parasha, Open-Meteo weather, each part's label, episode, day and what it's about, the paper less `quiet` sections) for `open`, `before[key]`, `paper`, `close`; any missing line comes from `fallback_lines`. `choose_songs`: catalogue tracks of the energies asked, `seconds` long, none from a ride in the last `SONG_REST` days (`ride-songs.json`), one per album, shuffled by the day. `assemble`: every part levelled (−16 LUFS, songs −18 with fades), the host through `edition_audio.speak` (Kokoro, restarts waited out), a hand-over line joins the chapter before it; `encode`: 128k stereo MP3 with ID3 chapters. The episode is `<day>-<when>` with `"kind": "ride"` in the edition-audio folder, so it's in the same feed; `edition_audio.get` and its clean-up leave ride episodes alone. CLI `daf ride [--date D] [--no-ai]`. Tests: `tests/test_ride.py`.
- **Two or three hosts** (2026-11-24): settings `edition.audio_hosts` = `[{name, voice, speed}]` (`edition._host` keeps a plain name, a Kokoro voice id like `bf_emma` and a speed 0.5–2; at most three; fewer than two means one voice, Listen's). `prompt(..., hosts)` asks for a conversation, every turn a line `Name: words`; `_turns` puts each turn in its own paragraph and drops stage directions and bold names; `voice()` reads a turn in its host's voice and speed (`who()`; a paragraph with no name is the last speaker's), 0.3 s between speakers and 0.45 s when one carries on. `lines` are `[start, end, text, name]`, so the transcript JSON has `speaker` and Daf's cues `spk`. Word budgets go by the hosts' average speed (`words_for`: 155 a minute at 1.0, so 186 at 1.2; the first two-host episode at 1.2 came out at 16 minutes of a 20 asked). Each made episode has its own key, `<day>-<when it was made>`, so an app sees a remake as a new episode; the script waiting to be read is `<day>-<edition made>.script.json` and is thrown away if the length or the hosts change.
- **Its feed:** `GET|HEAD /api/edition/listen/{token}/feed.xml`, and `/{token}/{key}.mp3`, `.chapters.json` (Podcasting 2.0, each piece's link `#read/<id>`) and `.transcript.json` (a segment a paragraph, times from the voice itself), all `Cache-Control: private, no-store`. The token is the device named `listen` (`daf listen-feed` deletes it and makes another); any other token is a 404. Kept `KEEP_DAYS` (14).
- **Back in Daf:** `gpodder.actions_upload`, for these episodes' addresses: `edition_audio.remember` (a checked gp_episodes row from the saved facts, with its transcript and chapters addresses, so Daf never reads its own feed over the tunnel for names) and `heard` (a piece's chapter covered at least 60% by [started, position] sets `docs.opened` if it's empty). `episodes.transcribe` stores the script as the transcript (`store_transcript`) instead of running whisper. The taste leaves out plays of these episodes, and the candidates leave out this feed. Tests: `tests/test_edition_audio.py`.
- **Edition dial** on the Feeds page writes `edition.sources` (a folder as "folder:Name", a feed by its title). A folder's More/Less now counts in the score too, on top of the feed's or its publication's.
- **Routes**: GET /api/feed/manage (everything, with posts a week from the posts' dates: the Feed's last four weeks, the pool's last five days × 7/5), PUT /api/feed/show {keys, show}, GET /api/feed/folders?hidden=1 (Follow a site; the reader apps never get the hidden ones).

## Calibre in Daf (`daf/catalog.py`, `daf/calibrewrite.py`, `daf/calibrefind.py`, `web/catalog.js`, `web/bookedit.js`, 2026-11-10)

- **Reading.** `catalog.py` reads `CALIBRE_DBS[0]` read-only (custom columns included) and caches it by the file's mtime and size; Daf's own side (status, progress, highlights, shelves) is joined on each request. The search parser is Calibre's language; `tests/test_catalog.py` covers it. Saved views are `settings.catalog_views`.
- **Writing.** Never sqlite. `calibrewrite.run(ops)` pipes a JSON job into `calibre-debug -c SCRIPT` inside Daf's own Calibre container (`DAF_CALIBRE_RUN`, default `docker exec -i -u abc -e CALIBRE_CONFIG_DIRECTORY=/config/.daf-calibre daf-calibre`; the library is `DAF_CALIBRE_LIB`, default `/calibre-library`) and reads the answer from the line starting `DAFRESULT`. The script uses Calibre's `new_api` (`set_field`, `set_cover`, `add_format`, `remove_formats`, `ebook-convert` then `add_format`), then `dump_metadata()`. Everything in the script is inside `main()`, because `calibre-debug -c` runs it with separate globals and locals. One job at a time (a lock). After a change Daf updates its `books` rows (title, author, `calibre_path`) itself, so covers and the book page are right before the next sync.
- **Daf's Calibre container** (2026-11-30; before that Daf ran in Calibre-Web Automated's). `tools/calibre/Dockerfile`: Ubuntu 24.04, Calibre's own build unpacked in `/app/calibre` (the version is the `CALIBRE` build arg, default 9.1.0), the Qt libraries it needs to run headless (`QT_QPA_PLATFORM=offscreen`; PDF output works), user `abc` with the library owner's uid (`UID`/`GID`, 1000), `HOME=/config/home`, and `sleep infinity`: nothing listens. Build `docker build -t daf-calibre:<version> tools/calibre`. In compose: `container_name: daf-calibre`, `init: true`, the library at `/calibre-library`, and `DAF_CALIBRE_HOME` (default `/srv/docker/daf-calibre`) at `/config`, which holds `.daf-calibre` (the settings and plugins below) and `.daf-edit` (Edit book). Give it the network the metadata lookups should leave by (here a VPN container's, `network_mode: service:<vpn>`, and restart it when that one is recreated). To update Calibre, build the new version, change the tag, `docker compose up -d daf-calibre`.
- **Covers.** `/api/cover/<id>` is cached for a week, so the table asks for `?v=<cover file mtime>` (`cover_v`), and after a cover change the sheet deletes the service worker's copy and fetches it again with `cache: 'reload'`.
- **Find details.** `calibrefind.py` runs Calibre's `identify()` in the same container (Google, Amazon.com, Edelweiss, Open Library; 10–40 s) and Hardcover's search plus `books_by_pk` at the same time, as a job (`/api/catalog/jobs/<id>`), because Cloudflare cuts a request at 100 s. Found covers reach the browser through `/api/catalog/coverproxy`, which refuses private and tailnet addresses.
- **Daf's own Calibre settings and plugins.** `CALIBRE_CONFIG_DIRECTORY=/config/.daf-calibre` gives Daf's runs a Calibre settings folder of their own inside the container (without it, `abc` has no writable home and Calibre makes a throwaway one each run), so the container's own Calibre is untouched. The metadata-source plugins Find details uses live there: Goodreads (1.10.0 from the author's GitHub releases, kiwidude68/calibre_plugins; 1.8.x can no longer read Goodreads' search), Goodreads More Tags (with its shelf → tag mappings in `plugins/goodreads-more-tags.json`) and Apple Books covers; and two that aren't metadata sources, KFX Input (2.34.2: `ebook-convert` in the convert op reads KFX through it, and adding a KFX reads its details) and EpubMerge (3.3.0), both from calibre's plugin index on 2026-11-13 (the zips are in `/config/.daf-calibre/dl/`). **EpubMerge** is calibrewrite's `epubmerge` op (`POST /api/catalog/epubmerge`, a job whose `done` is the new book's id): `import calibre.customize.ui` loads the plugins so `calibre_plugins.epubmerge.epubmerge.doMerge` imports, and the op follows the plugin's own `_start_merge`: each EPUB copied to a temp folder with its Calibre details set inside (the plugin's keepmeta, so its UnMerge could take the book apart again), the new book made first (title: the shared series, else the first title + " Anthology"; every author; the publisher when they all have the same one; tags and languages together; the description "Anthology containing:" and the titles), the first book's cover, then `doMerge` with that cover and the EPUB added. If anything fails, the new book is removed for good (not to the trash). To add or update one: `docker cp plugin.zip calibre-web-automated:/tmp/p.zip`, then `docker exec -u abc -e CALIBRE_CONFIG_DIRECTORY=/config/.daf-calibre calibre-web-automated /app/calibre/calibre-customize -a /tmp/p.zip`. Identify sources are used as Calibre has them enabled (`QUICK = None`: Find details for many books asks all of them too, like Calibre's bulk download). Every script calls `patch_plugins()` first, so Calibre's built-in sources are the ones `update_sources` last fetched from calibre's server (`calibrefind.UPDATE`, run once a day from `calibrekeep.run`, kv `calibre_sources_updated`; the code lands in `/config/.daf-calibre/metadata-sources-cache.json`). Covers are `calibrefind.COVERS`: Calibre's `run_download` over every cover source (or `download_cover`, Calibre's own best pick, for many books), sorted by `msprefs['cover_priorities']` then size; each image and a 360×540 copy go to `/config/.daf-calibre/found/<job>/` (= `DAF_CALIBRE_HOME/.daf-calibre/found/`, `DAF_CALIBRE_FOUND` / `DAF_CALIBRE_FOUND_IN`), kept a day. The page shows them from `GET /api/catalog/found/<job>/<name>?thumb=1` and takes one with `PUT …/cover {found: "<job>/<name>"}` (or `fill.cover = "found:<job>/<name>"`).
- **Metadata download** (`web/dlprefs.js`, `daf/calibreprefs.py`, 2026-11-14). Calibre 9.1's Preferences → Metadata download (`gui2/preferences/metadata_sources.py`) for `/config/.daf-calibre`: `calibreprefs.READ` and `WRITE` run in calibre-debug with the same objects the dialog uses, `msprefs` (`metadata_sources/global.json`: txt_comments, swap_author_names, append_comments, keep_dups, fewer_tags, max_tags, the two waits, ignore_fields, tag_map_rules, cover_priorities) and `calibre.customize.ui`'s `enable_plugin` / `disable_plugin` / `is_disabled` (`customize.py.json` enabled_plugins / disabled_plugins), after `patch_plugins()`. WRITE changes a source only when its state differs, writes cover_priorities as the dialog does (1 taken out, Calibre's defaults kept), sets only msprefs keys whose value changed, and checks every matches / not_matches tag rule with the tag mapper's `compile_pat` first (nothing is written if one fails). `calibreprefs.clean` is the allow-list (the dialog's keys and spin-box ranges 0–99, cover priority 1–99, fields as Calibre's names, rules as {action, match_type, query, replace}). IDENTIFY needs no change to use them (identify() reads the sources, waits, max_tags, swap, txt_comments, fewer_tags, keep_dups and tag_map_rules; COVERS the cover wait and priorities); it now also returns `prefs` {ignore_fields, append_comments}, which `find()` passes to the page. As in Calibre, ignore_fields only decides what is taken, not what the one-book picker shows. Since 2026-11-14 also each source's own settings, Calibre's Configure selected source (`gui2/metadata/config.py`): READ gives each source a `config` with its fields (touched_fields minus title, authors and identifiers), its own `ignore_fields` and its `Option` list with the values in its prefs (`metadata_sources/<name>.json`); WRITE checks each option against that list (type, Calibre's spin-box range `[min(0, 20×current), max(99, 20×current)]`, a key the choices offer, None included) and writes `p.prefs[name]`, and a source's ignore_fields only for the fields its page shows. The Goodreads plugin's own dialog keeps `plugins/Goodreads.json` {Options: getAllAuthors, getAsin, firstPublished, getRating, getVotes, mapGenres, genreMappings}, written whole as its commit does; Goodreads More Tags keeps `plugins/goodreads-more-tags.json` (thresholds absolute / percentage / percentageOf, goodreadsPluginIntegration enabled / timeout, shelfMappings) through its NestingJSONConfig `set`, then `commit()`, since a nested set doesn't write by itself (its own dialog never saves enabled and timeout; Daf does). READ walks those settings itself, because the plugin's `get` writes a default into the file when it's missing. Author, publisher and series rules (`author_map_rules`, `publisher_map_rules`, `series_map_rules`) are checked with `author_mapper.compile_rules` and the tag mapper's `matcher(rule, '')` before anything is written. Not here: id link rules (they only make Calibre's book-details links, and Daf makes its own) and Set as default / Select default for fields.
- **The sandbox never changes the real library.** `tools/sandbox.py` replaces `calibrewrite.run` with a stand-in that prints each change and writes it to `DAF_STATE/sandbox-calibre.jsonl`, and sets `calibrewrite.RUN` to `false` as a backstop. Find details' `identify()` keeps the real runtime (`calibrefind.RUN`), because it reads only the web. A sandbox changes Calibre only when `DAF_CALIBRE_RUN` starts with `docker run` (the copy below).
- **Testing on a copy.** `rsync -a /srv/docker/cwa-library/ ~/.cache/daf-calibre-test/lib/`, then run the sandbox with `DAF_CALIBRE_DB=~/.cache/daf-calibre-test/lib/metadata.db` and `DAF_CALIBRE_RUN="docker run --rm -i -u abc -e CALIBRE_CONFIG_DIRECTORY=/tmp/cal -v ~/.cache/daf-calibre-test/lib:/calibre-library daf-calibre:9.1.0"`. Quicker for one change: copy `metadata.db` and a book's folder into `/tmp/daftest` inside the running container (`docker exec -u abc daf-calibre cp …`), then call `calibrewrite` with `DAF_CALIBRE_LIB=/tmp/daftest` and `DAF_STATE` set to a scratch folder (its `_follow` writes Daf's `books` rows).
- **Tidying.** `duplicate` is computed in `calibre_rows` (same `library.norm` title and author surname). The script's `merge` op copies the others' missing formats with `add_format(replace=False)`, unions tags, adds missing identifier kinds, fills the kept book's empty fields and cover, then `remove_books` (Calibre's trash). `/api/catalog/merge` then runs `library.rekey(cal:old → cal:kept)` and rebuilds Daf's book list in a thread under `sync._lock`. `authors_flip` turns "Last, First" around per book. Trash: `list_trash_entries()` and `move_book_from_trash()` (`/api/catalog/trash`, `/api/catalog/trash/restore`); private titles only with `?private=1`.
- **Names across the library.** `catalog.items(field)` counts every name (sqlite, read-only), and `alike()` groups look-alikes: authors by their sorted words, other fields by their words joined with a plural s dropped. The script's `rename_items` / `remove_items` ops use Calibre's own `rename_items` (renaming onto an existing name merges) and `remove_items`.
- **Find details for many.** `calibrefind.fill_start` runs 4 books at a time: Hardcover (by `hardcover-book` id, else ISBN edition, else a search hit that `same_book()` accepts; calls 1.1 s apart) and `identify()` limited to Google, Open Library and Edelweiss (`allowed_plugins`; Amazon starts a browser per book). Only answers that pass `same_book()` (the `library.norm` title plus the author's surname) are used, and `proposals()` fills only empty fields. Apply is a job, ten books per Calibre run, with covers fetched through `_remote_image`.
- **Details into files.** After any `set`, `tags`, `cover`, `merge`, `rename_items`, `remove_items` or `restore`, `calibrewrite.embed_later(ids)` queues the touched books, and a worker thread runs Calibre's `embed_metadata` 25 at a time under the same lock (`GET /api/catalog/embed` shows how many are left). The rewritten files sync to the Mac like any other change.
- **Import list** (`daf/importlist.py`, `web/importlist.js`, 2026-11-13). Calibre's Import List plugin (kiwidude's, GPL) in Daf. `GET /api/catalog/importlist` gives the sheet its sites, my Hardcover lists and shelves (`hardcover.gql`; null without a key), the Read column's To read choice (`calibrekeep.read_choices`) and the shelves that aren't the Kindle's. `POST /api/catalog/importlist/read {source: text|table|web|hardcover, …}` returns rows already matched, or `{table}` (the first rows and a guess at the columns) when a file or pasted columns need their columns chosen first; `POST …/match {rows}` matches rows edited by hand; `GET …/search?q=` is the pick-by-hand search (private titles left out). `POST …/apply` is a job (`calibrewrite.start_job`, polled at `/api/catalog/job/<id>`): one Calibre run with the new `add_empty` op (a `Metadata` per book through `create_book_entry`, as Calibre's Add empty book does it, then custom fields such as `#read` with `set_field`; every value goes through `val()` before the first book is made, so a wrong choice makes none) and a `tags` op for the books already there; `run()` returns the new ids as `added`. Then `importlist.add_daf_rows` puts in `cal:<id>` rows so the shelf can be done at once (`_shelf_put`), and `_after_removal({})` rebuilds Daf's book list in the background, as after a restore.
  - Matching is the plugin's `algorithms.py`: identifiers first (ISBN-10 and -13 both as 13 digits, `hardcover-book`, `goodreads`, `amazon`), then (identical, identical), (similar, identical), (identical, similar), (similar, similar), (fuzzy, similar) title × author hashes with both name orders, title alone for a row without an author, and `calibrefind.same_book`'s test (`library.norm` and the surname) last. A dash line whose order isn't clear (`alt`) is turned round when only that way matches, or names an author the library has. An ISBN alone that the library doesn't have is looked up in Hardcover's editions (`isbn_13 _in`, one query).
  - Web pages: urllib with `Daf/1.0 (personal reading app)`, a cookie jar per fetch (Goodreads' search sets a cookie and redirects to itself), gzip whether asked or not (Amazon), private and tailnet addresses refused, no script run. lxml doesn't add the `<tbody>` a browser does, so the XPaths don't use it. Checked live on 2026-11-13: Amazon US and UK bestsellers and new releases (30 of the 50 rows come without script), Goodreads' table pages and shelves (50; Best Books Ever 100), Goodreads' new React pages (`popular_by_date`, 15), the NYT (schema.org markup; DataDome answers 403 to some fetches), Wikipedia's award tables (`wikitable`). Fantastic Fiction is dropped: AWS WAF's human check, 405. Page ranges are capped at 10, so the answer comes back inside Cloudflare's 100 seconds.
- **Imports** (`daf/importer.py`, 2026-11-30, replacing Calibre-Web Automated's ingest). `DAF_INBOX` (default `/srv/docker/daf-inbox`), which Daf's Calibre container mounts as `DAF_INBOX_IN` (`/inbox`) and Shelfmark as its `/books`. `importer.queue(conn, name, raw, source, …hints)` writes a file there (hidden `.part`, then renamed) with a `book_imports` row (`queued`); a thread (`importer.start`, beside the sync loop; `DAF_IMPORT=0` turns it off) runs `scan` every 15 s: each file not hidden, not a partial download name, seen at the same size and mtime twice and 10 s old gets a row (source `folder` if nobody queued it), moves to `.working/<id>-<name>` and goes to Calibre as one `import` op:
  - Calibre's `get_metadata` reads the file. When it found nothing inside (title Unknown, or only what Calibre's own filename pattern reads), `fallback` comes from the name (`importer.from_name`: Shelfmark's "Author - Title (Publisher) (Year)" for folder files, "Title - Author" for Daf's own). Then `meta` (a file sent for a Daf book: its title, authors, ISBN, `hardcover-book`) wins.
  - Unless `force` or `into`: `find_identical_books(mi)` (Calibre's Add books test), plus any book with the same ISBN or `hardcover-book`, minus those in another language → `{dup: id}`, and the file moves to `.held/` (status `held`, `dup_of`).
  - `add_books([(mi, {fmt: path})], add_duplicates=True)`, or `add_format(into, …)` for Add to that book. Anything but EPUB and PDF (`importer.KEEP`) then gets `ebook-convert` → EPUB added beside it, unless the book has one; a failed conversion is a `note` ("No EPUB: …"), not a failure. `import` is in `EMBED_AFTER`.
  - Added: the file is deleted, the row is `added` with `cal_id`, `book_files` is settled, and `_details_later` runs `calibrefind.fill_one` (Find details for many's lookup: only `same_book` answers, only empty fields, a cover when it has none) and `app.fill_ops` in a background thread, two at a time (1–3 min a book). The pass ends with `library.rebuild` under `sync._lock`.
  - A `CalibreError` → `.failed/` with the reason (status `failed`; `book_files.error` too). Not a book format (`importer.FORMATS`) or over 500 MB → `.failed/` without asking Calibre.
  - `GET /api/catalog/imports` → `{need: held + failed, waiting, done: last 30}`; `POST /api/catalog/imports/<id> {do}` (not `/api/imports`: that's Preferences → Import's): `add` (force), `format` (into `dup_of`), `retry`, `drop` (delete the file, status `gone`). UI: All books ⋯ › Imports (`catalog.js importsSheet`, refreshed every 5 s while something is waiting).
  - Tested on a copy of the library inside the Calibre container: a new EPUB added; the same again and a library book's EPUB held as duplicates; a MOBI added with its EPUB; a title and ISBN from `meta`; another title with the same ISBN held; a MOBI into an existing book; a DJVU with a text layer added as DJVU + EPUB with title and author from its name; Find details on it filled description, tags, ISBN, date and cover in 155 s.
- **Edit book** (`daf/ebookedit.py`, `web/ebookedit.js`, CodeMirror 6 in `web/vendor/codemirror`, loaded on first open). The working copy is `DAF_EDIT_DIR/<calibre id>/` (default `DAF_CALIBRE_HOME/.daf-edit`, which calibre-debug sees as `DAF_EDIT_DIR_IN`, default `/config/.daf-edit`; the container's `abc` and the host's `lander` are both uid 1000): `meta.json` (format, Calibre file's size and mtime when opened, `changed`), `book/` (an EPUB folder), `checkpoints/<n>/` + `checkpoints.json` (the last ten), `out.<fmt>` while saving. Open copies Calibre's file into the folder and runs `ebookedit.SCRIPT` op `open`: an EPUB or KEPUB is unzipped with Calibre's ZipFile and opened with `get_container(folder, tweak_mode=True)` (a book Calibre can't open, or one with DRM, stops there); a KEPUB then goes through `unkepubify_container` and `commit()`; an AZW3 is opened by `get_container` (AZW3Container explodes it) and its root copied with a `META-INF/container.xml` and `mimetype` added. Every later Calibre op opens the folder with `get_container` (an `is_dir` EpubContainer copies it to a temp dir, and `commit()` copies it back, re-obfuscating fonts) under a per-book lock, which text saves also take. Daf itself lists files (the OPF's manifest and spine, read with ElementTree), reads and writes text (`\r\n` → `\n`, the file's own encoding kept), serves `/api/ebookedit/<id>/raw/<name>` for the preview (`no-store`, CSP `sandbox allow-same-origin; script-src 'none'`, and the iframe is sandboxed without scripts) and does find and replace with the `regex` module and Edit book's flags (`VERSION1 | WORD | FULLCASE | MULTILINE | UNICODE`, `re` when it's missing), returning offsets in UTF-16 units for CodeMirror. Calibre ops: `check` (`run_checks`), `fix` (`fix_errors`), `toc` (`get_toc`), `toc_generate` (`from_xpaths` h1–h3 or h1–h6 with `prefer_title`, `from_files`, `from_links`; it commits the ids it adds), `toc_save` (`TOC` built from the tree, `commit_toc` with the old `lang`/`uid`), `polish` (`tweak_polish(c, {tool: True}, CUSTOMIZATION)`: `subset`, `compress_images`, `remove_unused_css`, `smarten_punctuation`, `upgrade_book`), `remove` (`remove_item` + `remove_names_from_toc`), `rename` (`rename_files`), `add` (`get_recommended_folders`, `add_file(modify_name_if_needed=True)`), `build` (`zip_rebuilder` for EPUB; for KEPUB a zipped copy through `kepubify_container` and `commit(out)`; for AZW3 `epub_to_azw3`). Save = `build`, then calibrewrite's `add_format` op with the bytes (so Calibre records the file and `_follow` runs), then `meta.src` is the new file's stamp. `status()` drops a copy whose Calibre file changed when it has no changes, and reports `stale` when it has. All of it is a job (`calibrewrite.start_job`, `/api/catalog/jobs/<id>`). Tested on copies: open/check/TOC/generate/save TOC/every polish tool/rename/remove/add/fix/build on an EPUB, open and build on an AZW3 and a KEPUB (Kobo spans gone in the copy, back in the build), and Save into a copied library (`DAF_CALIBRE_LIB`).
- **Edit book's Check spelling and Reports** (`daf/ebooktools.py`, `web/ebooktools.js`, 2026-11-14). Their own calibre-debug script on the working copy (the same `dir`/`book`/`tmp-` layout as `ebookedit.SCRIPT`, under the book's lock): `spell` is `calibre.ebooks.oeb.polish.spell.get_all_words` with `calibre.spell.dictionary.Dictionaries` (the default locale from the OPF's language, as Edit book's `set_book_locale`; `recognized`, `word_in_user_dictionary`, `dictionary_for_locale`), words as `[word, lang key, count, ok, user, [file index, line, …]]` misspelled first (500 places for a misspelled word, 20 for the others); `suggest` is `Dictionaries.suggestions`; `add_word` is `add_to_user_dictionary` on the first active user dictionary ("Default"), stored in Daf's Calibre settings, `/config/.daf-calibre/dictionaries/prefs.json` = `DAF_CALIBRE_HOME/.daf-calibre/dictionaries/prefs.json`; `change` re-reads the words and runs `replace_word` for every locale entry of that word (key `langcode[-COUNTRY]`), then `commit()`, after `ebookedit.checkpoint("Change all")` (dropped when nothing changed); `reports` is `calibre.ebooks.oeb.polish.report.gather_data` (character names from `calibre.utils.unicode_names`). The dictionaries are Calibre's bundled en-US, en-GB and es-ES; Calibre's online catalog (`resources/dictionaries/online-catalog.json`) has 72 more, Hebrew (he-IL) among them, which would go in `/config/.daf-calibre/dictionaries/<name>/` (the .dic, the .aff and a `locales` file, as Calibre's own Manage dictionaries does). Hebrew was added on 2026-11-14 with Calibre's own `calibre.spell.import_from.import_from_online('he_IL', 'Hebrew')` run in calibre-debug with `CALIBRE_CONFIG_DIRECTORY=/config/.daf-calibre` (it fetches LibreOffice's dictionaries from GitHub into `dictionaries/dic-*/`); another language goes in the same way. Tested on a scratch copy (`DAF_EDIT_DIR=/srv/docker/cwa/.daf-edit-test`, `DAF_EDIT_DIR_IN=/config/.daf-edit-test`, a scratch `CALIBRE_CONFIG_DIRECTORY` through `DAF_CALIBRE_RUN`): a made-up EPUB with English, Spanish and Hebrew parts, and a public-domain novel (131,000 words: spelling 0.8 s, reports 1.3 s).
- **More metadata sources** (2026-11-14, his OK): Evrit 2.0.1, Kobo Metadata 1.14.0, Barnes & Noble 1.5.8 and StoryGraph 2.0.9 from Calibre's plugin index (`https://plugins.calibre-ebook.com/<thread id>.zip`, copies in `DAF_CALIBRE_HOME/.daf-calibre/dl/`), added with `calibre-customize -a` under `CALIBRE_CONFIG_DIRECTORY=/config/.daf-calibre`. Evrit is on (3 of 3 Hebrew books found with description, tags, publisher, date, series, cover). Kobo, Barnes & Noble and StoryGraph are switched off (`calibre-customize --disable-plugin`): from morten they hit Cloudflare/Akamai bot walls ("Could not defeat cloudflare protection" in Calibre's log) and added 20–40 s to every search; turn them on in Metadata download to try again.
- **Edit book's other tools** (`daf/ebookmore.py`, `web/ebookmore.js`, 2026-11-14). Their own calibre-debug script (`ebookmore.TOOLS_SCRIPT`, run through `ebookedit._run(..., script=)` on the same working copy), each change after `ebookedit.checkpoint`. Split: `split_point` finds the start tag the cursor is in, or the next one inside <body> (not html/head/body/title/meta/link/style/script/base), the host writes ` data-daf-split=""` into it, and the script runs `calibre.ebooks.oeb.polish.split.split(c, name, '//*[@data-daf-split]')` (links in every file, the NCX included, and the spine follow) and removes the mark from both halves; if Calibre refuses (inside a table, say) the file's bytes go back and the checkpoint is dropped. The cursor comes as characters (code points), not CodeMirror's UTF-16 offsets. Merge: `split.merge(c, category, names, master)`, names in the file list's order. Beautify: `pretty.pretty_all`, or for one file what pretty_all does to it (`pretty_html_tree`, a CSS file reparsed and reserialized, `pretty_opf` + `pretty_xml_tree`). Insert special character: Calibre's character-map categories (`char_select.CategoryModel`) and default favourites (`tprefs['charmap_favorites']`) copied into `ebookmore.CATEGORIES` / `FAVORITES`; the names and the search are Python's `unicodedata` on the host (GET /api/charmap). Check external links: the script collects http(s) links as Calibre's `check_external_links` does (`container.iterlinks` over HTML and CSS), and the host checks them, 4 at a time, 8 s each, 400 at most: `ebookmore.public` refuses any name that resolves to a private, loopback, link-local, reserved, multicast or 100.64/10 address, also at every redirect (`_Hops`, 5 at most); HEAD, then GET when HEAD is turned away (not when there's no answer at all), and GET with up to 2 MB read when there's a #fragment, which must be an id or a name on the page. Snippets are left out: the vendored CodeMirror bundle has no `snippet` (it would need @codemirror/autocomplete's snippet in entry.js and a rebuild).
- **Polish books** (`web/polish.js`, calibrewrite's `polish` op, `POST /api/catalog/polish`, 2026-11-14). Calibre 9.1's PolishAction and `gui_polish` job, a book a run (`calibrewrite.start_polish_many` → `start_each`, 1800 s each; `GET /api/catalog/jobs/<id>` has done, total, failed). The op takes every EPUB, AZW3 and KEPUB the book has, each from `ORIGINAL_<fmt>` when that exists (Calibre's `get_supported_books`), copies them to a temp folder as `<id>.<fmt>`, writes `metadata.opf` the way `create_opf_file` does (`get_metadata`, cover `None`, `application_id = uuid`, `metadata_to_opf`) and `cover.jpg` with `copy_cover_to`, and calls `gui_polish` with the dialog's keys (`metadata` and `do_cover` decide whether `opf` and `cover` go in; `jacket` forces `metadata`, as the dialog does). Only when every file is polished does anything go back: `save_original_format` first when `keep_original` and the source wasn't an ORIGINAL_ (Calibre's tweak `save_original_format_when_polishing`), then `add_format(..., run_hooks=False)` like the legacy API. So the library gains `ORIGINAL_EPUB` (etc.) files, which sync to the Mac with the rest; calibrewrite's `restore_original` op puts them back with Calibre's `restore_original_format` (`POST /api/catalog/restore-original {ids}`, a `start_each` job, every ORIGINAL_ of each book; `POST /api/catalog/book/<id>/files/ORIGINAL_<FMT>/restore`, one file): it checks every original is on disk, copies the files they replace to a temp folder, and if a restore fails, saves the restored ones as ORIGINAL_ again and puts the copies back (tested on a copy with a failure forced halfway). calibre-debug's stderr after a polish ends with a BrokenPipeError from Calibre's page_count worker, which the run leaves behind when it exits; the result is fine. Tested on a copy (`DAF_CALIBRE_LIB`-style job on `/tmp/daftest-polish` in the container): EPUB, AZW3 + EPUB, KEPUB + EPUB-from-ORIGINAL, Update metadata, and a broken AZW3 leaving both files and no ORIGINAL_.
- **Convert settings** (`web/convertsheet.js`, `daf/convertopts.py`, 2026-11-14). The sheet's options are Calibre 9.1's own names, defaults and choices (the Plumber's pipeline options and each output plugin's), an allow-list in `convertopts.PIPE` and `OUT`: `clean(opts, to)` drops unknown keys and bad values, clamps numbers and caps text; `flags(opts, to)` makes ebook-convert's arguments, one list item each (`--name=value`, a switch only when it differs from the default, `--disable-…` for the ones on by default; `base_font_size` and `line_height` as whole numbers because the command line types them as int). `extra_css` goes as a file the convert op writes in its temp folder, so its text is never taken for a path. With opts the convert op first saves `to_save(opts, to)` (every option the sheet shows for that format, Calibre's default where it was left alone) into the book's `conversion_options` row with Calibre's `load_specifics`/`save_specifics` on the legacy db (merged, so keys Daf doesn't show stay; `gui_preferred_input_format` set), as Calibre's Convert dialog and bulk convert do. The row is `format='PIPE'`, a protocol-2 pickle of one byte string `json:{…}`; `convertopts.book_opts` reads it straight from metadata.db without pickle (older rows hold a Python literal). Daf's defaults are settings `convert_opts`. Without opts (the Mac app) the convert op runs as before. Search & replace is kept as Calibre's dialog keeps it, `search_replace` = JSON text `[[regex, replacement], …]` (a row with only the older `sr1_search`…`sr3_replace` is read as those pairs), but ebook-convert's `--search-replace` takes a file of alternating lines (regex, then replacement; a JSON file is silently ignored), so `convertopts.files()` hands the pairs to the op as `sr` and the op writes `search-replace.txt` beside `extra.css`. Pairs with line breaks are dropped, and every regex is checked with Python's `re` first (`bad_regex`, a 400), which is what ebook-convert uses too: it stops on an invalid one, and `\p{…}` classes count as invalid. `page_breaks_before`, `start_reading_at`, `custom_size` + `unit`, `epub_max_image_size` / `kepub_max_image_size` (none, profile or WxH pixels) and the PDF header and footer templates (HTML, up to 5,000 characters, one argument each) go as flags. Transform HTML/CSS rules are left out (they need Calibre's rule builder); rows that have them keep them.
- **Jobs** (`web/jobs.js`, `calibrewrite.jobs_list`/`name`/`stop`, `GET /api/catalog/jobs`, `POST /api/catalog/jobs/<id>/stop`, 2026-11-14). Jobs live in `calibrewrite._jobs` (in memory: a restart forgets them) in two shapes, `{running, done, error}` (`start_job`, `start_each`) and `{state, error}` (`start_convert`, calibrefind's, isbnadd's, Find details' apply), and the pages poll `/api/catalog/jobs/<id>` as before. An endpoint that starts one a person would want to see calls `calibrewrite.name(jid, kind, one, many, ids)`; only named jobs are listed (Edit book's steps and a book's own Find details and covers aren't, as in Calibre). The label is made when the list is read (one book by its title from `catalog.calibre_rows`, several by count). Finished jobs are dropped a day after they end (`_prune`, on every start and list), stuck ones after two. `start_each` jobs are `stoppable`: Stop sets `stop`, the loop checks it before each book, and the job ends `stopped` with `done` books done, so the toasts count `done`, not `total`. `api()` in app.js fires `daf:job` when a write answers with a `job`, which is how the Jobs button learns one started. Since 2026-11-14 the named jobs' rows are kept in Daf's own database too (kv `calibre_jobs`, `{id: row}`, written by `name()` and by `finished()`, which every named job's loop calls when it ends: `start_job`, `start_each`, `start_convert`, calibrefind's fill, isbnadd's look-up and Find details' apply); `stored()` reads them once a process, and `jobs_list` adds those not in memory, a `running` one as `interrupted`. Rows older than a day (ended) or two (started) are dropped on every write. Find details for many (`calibrefind.fill_start`) and Import list (`start_job(work, stoppable=True)`: `work(stop)` adds the empty books `IMPORT_BATCH` = 10 per run) stop between books too. The small Jobs button elsewhere is `C.Jobs.corner()` in look2.js's corner and `#jbfloat` (phone, old look), shown while something runs or for `RECENT` = 5 minutes after a job ended; jobs.js asks for the list once 1.5 s after Daf opens.
- **Syncthing.** The library is also the Mac's "Calibre Library" folder (`/Users/Shared/Books/LIBROS`, send and receive), and Calibre on the Mac opens it. Two writers through a sync tool make conflict copies of `metadata.db`, so the Mac's copy should only receive.
