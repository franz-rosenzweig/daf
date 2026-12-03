<sub>[Daf docs](README.md) › Devices</sub>

# The Mac app

The Mac app is Daf in a proper Mac window, with Daf's own menus, today's minutes in the menu bar, "Save to Daf" in the share menu, and the Safari extension inside it. The page in the window is the same live site as in a browser, so everything in these docs works the same there. What the app adds is the part of a Mac app a web page can't be. It runs on macOS 13 or newer, and you build it from the repository (see [Install](install.md#the-mac-app)).

## The window

The window looks like Readwise Reader's Mac app: a plain title bar with the traffic lights and "Daf", in the page's own color, which follows the theme, Paper and Black included. You can drag the window from any empty part of a top bar, and double-click to zoom it. It remembers its size and place.

Only Daf loads in the window. Any other link opens in your browser, `obsidian://` links open in Obsidian, and Daf's own files, like a PDF as printed, open in a window of their own. When the window is minimized, hidden or covered, the page knows it's hidden, so it never counts minutes nobody read.

## The sidebar

The sidebar is the page's map turned on its side (see [Getting around](new-look.md#getting-around)). The page's six tabs are its headings, in the same order, and each tab's pages are the rows under it:

- **Today:** Today, the **Edition** (once it's on, with how many of its pieces I've read), **Recents**, and **Recovery** while it's pinned.
- **Books:** Books with my shelves under it, **All Books**, and **Manga** and **Torah** while they're pinned.
- **Library:** the Library with its kinds and my saved views under it, and the **Shortlist** while it's pinned.
- **Feed:** the Feed with the folders and feeds I've pinned under it, and **Feeds**.
- **Learn:** **Highlights** and **Review**, and **Paper Pages** while it's pinned.
- **Listen**, while Podcasts is pinned: **Listening**, **Shows**, **Episodes**, **Recordings**, **Audiobooks** and **Clips**, each a row of its own.

**Preferences** is at the bottom; Search, Stats and Sources are in [the toolbar](#the-toolbar). A kind of the Library (Articles, Videos and the rest) has **Inbox**, **Later** and **Archive** at the top of its list.

⌘\ and the button at the top left show and hide it. When it shows, it's full or mini (the icons, each with its name under it, Listen as one icon, and ☰ at the top for the full one): **View → Sidebar** picks which, and so does **Settings → General**, along with the pins, which Daf keeps for every device. A right-click on a pinned row unpins it. The Mac remembers how I left it. Opening something to read leaves it where it is, since the list stays beside the article anyway. For nothing but the page, there's Focus Mode.

## The toolbar

Every screen has the same few things in its toolbar, around its own. Beside the sidebar's button are **Back** and **Forward** (⌘[ and ⌘]). They step through where I've been, Listen's pages and a show's page included, the way a browser's do on the page.

At the far end, after the screen's own buttons and before its search, are **+** (Add to Daf, ⌘L), the **⋯** menu, and today's minutes as a ring with the number beside it. A click on the ring opens Stats. All Books keeps its own **⋯**, with these at the bottom of it. Today, the Edition, Recents, Review and Recovery have no search of their own, so there a **Search** button opens ⌘K's.

The **⋯** menu has what the screen can do that has no button of its own: Goals on Today, Log Paper Minutes and Goals on Stats, New Shelf on Books, Check for New Posts, Follow a Site and What Shows Where in the Feed, Review More on Review, Sync Now in the Library. Under those it has **Search Everything**, **Stats**, **Sources** and **Preferences**, as the page's does (see [The corner's ⋯ menu](new-look.md#the-corners--menu)).

## Recents

**Recents**, under Today, is the page's log (see [Getting around](new-look.md#getting-around)): everything I've read, watched, listened to or opened, newest first and a day at a time. A row opens what it was: a book's page on Books, an article, a video or a manga volume in a window of its own, a podcast or an audiobook in Listen. A private sitting is listed without a link. **More** at the bottom asks for the week before.

## The Edition

When the Edition is on (see [The Edition](edition.md)), it sits under Today in the sidebar with how many of its pieces I've read. It's the page's paper: the date with the Hebrew date and the issue number, a mark for each piece as I get to it and the time left, the lead with its opening lines and the day's list beside it, then the rest as cards, each with why it's there and 👍 and 👎. A piece opens in a window of its own. The toolbar has the past editions, **Taste**, **Kindle** to send it there, and the arrow to make it again. **Taste** shows what Daf thinks I like, and there I turn a topic or a source up, down or off, set the mix, and mute a part of the pool.

## What shows where in the Feed

As on the page (see [What shows where](feed-and-library.md#what-shows-where)), only the folders and feeds I've pinned sit under Feed in the sidebar, in my order, and **Feeds** under them opens the Feeds page with all of them, the hidden ones too. It's a table: each folder opens on its feeds, with how many posts a week each one gives, **Show** (Everywhere, Its folder or Hidden), the pin, the **Edition** dial and a **…** menu. The chips at the top narrow it to what's Everywhere, in Its folder, Hidden, Quiet or giving Problems, the search in the toolbar finds a feed by its name, folder or site, and a double-click opens a folder's or a feed's posts. Picking several rows gives a bar to change their Show or Edition, move them to a folder (a new one too) or unfollow them. Right-clicking a pinned folder or feed in the sidebar, or a row on the Feeds page, gives the same choices in a menu, and **Settings → General → Under Feed** has the pins' order and **Hide pins with nothing new**.

## All Books

**All Books**, under **Books** in the sidebar (⇧⌘6), is the whole Calibre library as a spreadsheet, the same one as on the page (see [Calibre in Daf](calibre.md)). On the Mac it's a real Mac table. Clicking a column's name sorts by it and clicking again turns the order around, dragging a column's name moves the column, and dragging its edge makes it wider or narrower. Right-clicking the column names lists every column there is, to tick on or off, and so does **Columns** in the toolbar, where I can also drag the ones showing into a new order. The search in the toolbar is Calibre's search, just like on the page, and when Daf can't read it, a red line over the table says what it didn't understand. The window's title says how many books there are, or how many of them the search found.

**Filter** opens the tag browser on the left: **Added** and **Missing**, then every status, tag, author, series and the rest, each with how many books have it. Clicking a value puts it into the search, a second click makes it "not that", and a third takes it out again, and **Clear** empties the search. **Views** keeps the search, the order and the columns under a name on the server, so the Mac, the tablet and the phone all have the same ones, and **…** has **Export as CSV…** (it's in the File menu too) and **Show Private Books**.

Double-clicking a book, or pressing Return, opens its page in Books. When I come back to All Books, the table is where I left it, with the same book picked.

To change a book's details in Calibre, I pick it and press ⌘I, or right-click it and choose **Edit Details…**, and the book's own page has an **Edit Details…** button too. The sheet has the cover (**Change Cover…** from a file, **Cover from a Link…**), the files with their sizes (each one downloads, and its **…** menu converts it to EPUB, AZW3, KEPUB, MOBI or PDF, or removes it), **Add a File…**, and every field: the title, authors, series and its number, tags, rating, publisher, the date it was published, languages, identifiers, the description and my own Calibre columns. The fields suggest what Calibre already has as I type. Only what I changed is sent, with **Save** or ⌘↩, and Esc asks before it throws changes away.

**Find Details…** at the top asks Hardcover and Calibre's own sources about the book. I pick one of the answers to see it next to what the book has now, a field a row, with a box to tick for each. What the book is missing comes ticked already. **Use These** puts the ticked ones into the form, and nothing is saved until I press Save, except a ticked cover, which goes on right away.

Choosing several books (⌘-click, ⇧-click, or ⌘A) brings up a bar under the table with **Edit N Books…**. That sheet changes them all at once: authors, a series (numbered in the table's order if I like), tags to add and tags to take away, rating, publisher, date, languages and my own columns. Whatever I leave empty stays as each book has it. There's also **Turn “Last, First” names around**, for authors Calibre has backwards.

For tidying, **Filter** has a **Tidy** group: **Possible duplicates**, **Odd characters** in a title, and **Last name first**. With two or more copies of a book chosen, **Merge…** (in the bar, or the right-click menu) asks which one to keep, starting with the one that has a cover and the most files. The kept book takes the others' files, tags, identifiers and anything it's missing, the others go to Calibre's trash, and their highlights, shelves and places in Daf move to the kept one. **Remove…** (also ⌘⌫, or **Remove from Calibre…** at the bottom of Edit Details) sends books to Calibre's trash after asking, and says how many highlights they have in Daf. **… → Calibre's Trash…** lists what was removed lately, each with **Put Back**.

**… → Tags, Authors and Series…** lists every tag, author, series, publisher and my own name columns across the library, a field at a time, each name with how many books have it. **Look Alike** at the top groups names that are probably one thing written two ways, and **Combine** puts each group under the name I pick, the most used one to start with. To rename a name I double-click it (or press Return, or right-click it) and type, and if I rename it to a name that's already there, Daf asks and then combines them. With several chosen (⌘-click, ⇧-click), the bar at the bottom has **Combine…** and **Delete…**; an author can only be renamed. Clicking a name's number closes the sheet and shows those books in All Books.

**Find Details…**, in the bar when I've chosen several books (or in the right-click menu), looks them all up at once and fills in only what each one is missing, from answers that are surely the same book. I untick what I don't want filled in, press **Look Up**, and get a list of the books with what would go in, a box for each line. A line I untick is crossed out and stays as the book has it. **Save** writes the ticked ones into Calibre.

Calibre also writes a book's details into its files after every change, in the background. **… → Write Details into Every File…** does the whole library once, and while Calibre is working, that menu says how many books are left.

## Reading

An article's toolbar has **Themes & Settings** (Aa), **Listen**, **Save to Library** for something from the Feed, **Done**, the **…** menu and the **Notebook**. The **…** menu has the rest: the Shortlist, Read Later, the original, Focus Mode, the next or previous one in the list, and so on. The time left sits quietly under the text.

A book opens the way Apple Books does it: two pages side by side when the window is wide, the title in the middle of the toolbar, and **Contents**, **Aa**, **Search**, **Bookmark**, **Sound** and **…** beside it. Contents and search slide over the pages from the left, and the notebook, the book's details and Ask from the right; a click beside them puts them away. Under the pages is the status bar, set up like KOReader's: **Themes & Settings → Status Bar** (or a right-click on it) picks what's on it, one at a time or all at once, and the line beside it, of the book with its chapters marked or of the chapter. A click on it goes on to the next thing.

**Themes & Settings** is the same for both: two A buttons for smaller and bigger, Pages or Scroll for a book, six looks (Daf, Paper and E-ink for the day; Dusk, Night and Black for the night), Auto, Light or Dark, and under them the typeface and the spacing, the line width and justifying. A day look while it's dark switches to light, and a night look while it's light to dark. **All Themes…** opens Settings → Appearance.

In a window the toolbars stay where they are, the way a Mac window keeps its toolbar. In full screen the toolbar hides until the pointer goes to the top of the screen, so the page goes right to the top. For nothing but the page, there's Focus Mode.

**Sound** (the wave in a book's toolbar) plays a quiet bed of recorded sound that follows the scene I'm in, as on the page (see [Sound](sound.md)), with its volume above **Turn Off Sound**. It stays on for books on this Mac until I turn it off, and stops when the book closes. When I read on the Kindle with the Mac beside me, Today has a **Sound** row for the Kindle's book, and the Mac goes on playing the Kindle's scene with its window in the background.

## Focus mode

**Focus Mode** (⇧⌘F, in the **…** menu, F in a book and Shift F in an article) puts what you're reading on the whole screen, as the page's does: the window goes full screen, the sidebar and the list go, the side panels close, and the menu bar and the toolbar hide until the pointer goes to the top of the screen. The same again, or Esc, leaves it.

## Videos, reels and podcasts

A YouTube video and a reel play in the Mac's own player above the transcript, the same as on the page (see [Videos and podcasts](videos-and-podcasts.md)). A reel stands up, or keeps its own shape when it's square or wide.

Podcast episodes, Audiobookshelf's recordings and audiobooks, and anything read aloud play in Daf's player, a bar along the bottom of the window that keeps playing wherever I go. A click on it opens the whole player: the picture, the time to scrub, the speed, a sleep timer (in minutes, or at the end of the chapter), the chapters, and **Go to It**. An episode starts where I last stopped, in Daf or in AntennaPod; its page has −15 and +30 (← and →), the speed, its chapters, **Clip 30s** and **Show Notes**, and its transcript follows the player. P plays and pauses, and what's playing shows in Now Playing, so the keyboard's media keys and Control Center work too. A book read aloud goes on after I close its window.

**Listen** in the sidebar is the page's Listen tab: Listening, Shows, Episodes, Recordings, Audiobooks and Clips, each a row of its own and each page named for itself, a show's page with **Follow**, and a search that finds shows in Apple's directory too. With the sidebar mini or hidden, the six are a row at the top of the page instead. A book that has its audiobook in Audiobookshelf has **Listen** and **Listen from Here** on its page.

## Manga's Sources

**Sources** sits next to **Library** at the top of Manga, the same as on the page (see [Sources](manga.md#sources)), and it's also in the Go menu as **Manga Sources**. It's a page of its own: what's downloading, the series I follow with how many chapters I haven't read, and my sources. **Extensions** in the toolbar has the repos, the extensions and the settings for languages, 18+ and new chapters.

A source opens on **Popular**, with **Latest** beside it in the toolbar, and the search field searches that source. On the Sources page the search field searches every source at once. A series has **Read** or **Keep Reading**, **Follow** and **Download**, and its chapters newest or oldest first, each with its download arrow and a **…** menu (a right-click has the same). The window's **⋯** menu has **Check for New Chapters**, **Mark All Read**, **Open on the Web** and the AniList link. A chapter opens in the manga reader in a window of its own, and closing it shows on the series where I got to. Back and Forward step through Sources' pages like everywhere else in Daf.

## Searching

Every list and page has a search in its toolbar. In the Library and the Feed it asks Daf, which reads the text too, and the Inbox, Later and Archive (or Unseen and Seen) say how many it found; inside a kind or a folder it can widen to **All of the Library** or **All Feeds**. Books looks through titles, authors, series and shelves, Home through the whole Library, and the rest filter as I type. ⌘K still searches everything at once.

**Settings → Connections** has **AniList**, for the manga tracker, and **Reader Apps**, where I make the password an outside RSS app signs in to my Feed with (see [Reader apps](reader-apps.md)). Daf doesn't sign in to Instagram any more: a reel I share stays its link and opens on Instagram, and the ones Daf kept whole before still play here.

## With no connection

The app keeps its OWN copy of Daf on the Mac, which means it opens and works with no connection at all, on a plane or when the server is down. While it's online it saves Daf's screens and fonts, your lists, the articles you're reading with their pictures and the books you're reading, and it only fetches a file again when it changes. When Daf doesn't answer, the window moves to that copy on the same page, and what you do there (your place, highlights, notes) waits and goes to Daf when it's back. The app looks for Daf every 30 seconds and when the Mac wakes, and then goes back to the live site by itself, which is also where videos play.

You can keep more for the road, like on the phone. An article's **⋯** menu and a book's menu have **Keep on this device**, and a manga series has a download button on each volume, so whatever you pick opens with no connection too, PDFs as printed included. **Daf → Settings… → With no connection** shows how much is on the Mac and when it last updated, with **Update Now**. Anything nothing needs any more goes by itself after three weeks, so the copy doesn't keep growing.

## The menus

Every menu item calls the same command as the page's own buttons, and items that don't apply where you are are greyed out.

- **Daf:** **Settings…** (⌘,), **Reading Goals…** and **Safari Extension…**.
- **File:** **New Window** (⌘N), **Add to Daf…** (⌘O), **Save a Link…** (⇧⌘S), **Log Paper Minutes…** (⇧⌘P) and **Export Highlights…** (⇧⌘E).
- **View:** Today ⌘1, Review ⌘2, Library ⌘3, Feed ⌘4, Highlights ⌘5, Books ⌘6 and Stats ⌘7, then **Shortlist**, **Torah**, **Paper Pages**, **Hide Sidebar** (⌃⌘S), **Contents**, **Side Panel**, **Typography**, zoom, **Reload Page** (⌘R), full screen and **Focus Mode** (⇧⌘F).
- **Go:** **Back** (⌘[), **Forward** (⌘]) and **Search** (⌘K).
- **Reader:** **Highlight**, **Highlight with a Note**, **Bookmark This Page**, **Listen**, **Add to Shortlist**, **Tags…**, **Delete**, **Next** and **Previous**, and **Next in the List** and **Previous in the List**.
- **Help:** **Keyboard Shortcuts** and **Send Feedback…**.

The page hears every key first, so Daf's single-letter keys (h, n, b, j and k, the arrows in a book) work exactly as in a browser, and typing an "h" in a note stays an "h".

## Today in the menu bar

The menu bar shows today's minutes, "38′", and "60′ ✓" once the hour is done. Click it for the ring with "38 of 60 minutes today · Year 30, day N", the day's highlight with its book, and **Open Daf**, **Review**, **Save a Link…**, **Log Paper Minutes…** and **Settings…**. It checks every five minutes while the Mac is awake, on wake, and when you open it, and with no connection it shows what it last knew, greyed after twenty minutes.

## Save to Daf

"Save to Daf" is in the share menu of Safari, Zen and any app that shares a link, and the link goes to the Library, with "Saved" in the menu bar. If it doesn't show up, turn it on in **System Settings → General → Login Items & Extensions → Sharing** (on macOS 13, **Privacy & Security → Extensions → Sharing**).

Two links work from anywhere on the Mac, which makes them good for Shortcuts: `daf://save?url=…&title=…` saves a link, and `daf://go/review` (or any other page) opens Daf there.

## Safari

The browser extension's Safari version comes inside the app, so there's nothing to download and no token to paste. Open **Daf → Safari Extension…**, tick **Daf** in Safari's extensions, and allow it on every website. Each account on the Mac connects its own, so setting it up in a second account doesn't disconnect the first. See [The browser extension](browser-extension.md) for what it does.

## Settings

**Daf → Settings…** has the address of your Daf, **Connect This Mac**, which gives the menu bar and "Save to Daf" a device token of their own, the menu bar switch, and **Open at login**, where Daf starts quietly in the menu bar without a window. **Preferences → Account** in the page lists the Mac as "Daf for Mac", with **Disconnect**.

## Notifications

If a feed is set to **Notify me of new posts** (in the Feed's sources, see [The Feed and the Library](feed-and-library.md)), the Mac app shows a notification for each new post, and clicking it opens the post in Daf. It looks for new posts with the menu bar's five-minute check.

Basically, the Mac app is the web app with a real window and the minutes in sight all day. If you only install one of the apps, I'd make it this one if you work at a Mac, and the [Android app](android.md) if your phone is where the distractions are.

<sub>Next: [The Android app](android.md) →</sub>
