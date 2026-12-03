<sub>[Daf docs](README.md) › Devices</sub>

# The Kindle

The Kindle is where I read most of my books, in KOReader, and the Daf plugin for KOReader is what connects it to everything else. It sends the reading time and my highlights, puts today's minutes on the sleep screen, gives KOReader a Home page, Shelves and a Daf tab with the review and the nightstand, and carries my place and my highlights between the Kindle and Daf. To install it, see [Install](install.md#the-kindle-plugin).

## What it sends

The plugin sends KOReader's page turns to Daf when the Kindle goes to sleep, when you close a book, and when Wi-Fi connects. With Wi-Fi off they wait on the Kindle and go next time, so nothing is lost. A sitting shows up on Today a few seconds after the Kindle sleeps, which is the easiest way to check that everything works.

The highlights go with the reading time. KOReader keeps them in a notes file next to each book, and the plugin sends each book's highlights and notes whenever that file has changed, plus the book that's open, straight from memory. The first time, it sends every book in the history at once, a few dozen per send. A highlight you delete on the Kindle goes from Daf too. (Before October 2026 Daf read the notes files from a Syncthing copy and from KoInsight; the highlights KoInsight collected still fill in older books.)

## The menu

Everything is under **Tools → Daf**:

- **Home:** opens Home, below.
- **Open Home when KOReader starts and after a book:** on or off.
- **Open Daf:** the Daf tab, below.
- **Get my place and highlights from Daf:** for the book that's open, does by hand what normally happens when you open it.
- **Today: 38 of 60 minutes:** the count, at a glance.
- **Send reading time and highlights now:** sends the page turns and any changed highlights right away. It says "Sent N page turns to Daf" or "Daf is up to date", and how many books' highlights went.
- **Show today's minutes on the sleep screen:** on or off. Turning it off puts back the screensaver message you had before.
- **Sound in Daf:** sends the page to Daf a few seconds after each page turn, so a phone or a computer beside me can play the scene's sound. See [Sound](sound.md#beside-the-kindle). Off unless I turn it on.
- **Open Daf on the first wake of the morning:** the first time you wake the Kindle each morning, it opens on the Daf tab.
- **About me:** **Show**, **Edit** and **On the sleep screen**. See [About me](#about-me), below.

Three actions are also in KOReader's gestures, under **Gestures → pick a gesture → General**: "Daf: open Home", "Daf: open the Daf screen" and "Daf: send reading time".

## Home

Home is what the Kindle opens to: when KOReader starts and whenever I close a book. It's drawn for e-ink in black and white, and in night mode it's white on black like the rest of KOReader, with the book covers keeping their own look.

- **The top line:** the time, the date with the Hebrew date (like "9 Cheshvan"), and the battery.
- **Today:** today's minutes toward my goal in Daf ("2 of 90 minutes") with a bar under it, how many are left, and Year 30 so far. The goal is whatever the main minutes goal is in Daf's Goals, and the Kindle picks up a change the next time it's on Wi-Fi. Tap it for the Daf tab. On the right, "Shabbat: Lech-Lecha ›" opens the Torah shelf.
- **Continue reading:** the book I was in last, big, with how far I am, when I last read it, and **Resume**.
- **Lately:** the next five books from KOReader's history, with how far I am in each, and **History ›**.
- **The bar at the bottom:** Home, **Shelves**, **History**, **Daf** (the review and the nightstand), **Get** (books from Daf, below) and **Search**.

That's all on purpose: the review lives on the Daf tab and the shelves on Shelves. The house icon at the top of KOReader's file browser opens Home too, so it's always one tap away.

### Gestures

KOReader's gestures work on Home, Shelves and the Daf tab the way they do in the file browser: the edge swipes for the frontlight and its warmth, two-finger swipes, multiswipes, holding a corner, and tapping a corner. The one exception is a tap on the bar at the bottom: the Home and Search buttons sit in the bottom corners, so a tap there is the button. Over a book, the book's own gestures apply.

### KOReader's menu, with everything in it

On Home, Shelves and the Daf tab, KOReader's menu is where it always is: swipe down from the top edge, or tap the line with the time. It's the whole menu, with every plugin's settings in it.

Some of KOReader's settings normally only show up while a book is open, even though they're for every book. The plugin puts them in the menu outside a book too, in the same places: **Settings → Status bar**; **Settings → Taps and gestures → Links**, **Page turns** and **Long-press on text**; and **Search → Settings → Translation settings** and **Fulltext search settings**. What you change there is what the next book opens with. Things that really are about one book (fonts, margins, the table of contents) are still only in the book.

### Shelves

**Shelves** shows the folders in the home folder as big tiles with their drawings and how many books each has, the Nightstand first. A folder opens as its books, three across and two down, a page at a time: swipe, or tap ‹ and ›. A folder inside it shows first, as a tile, and opens the same way. Each book has its cover, its title, and either a dot for New, how far I am, or ✓ Finished. At the top are the order (Newest first, Title, Author, Last read; tap to change it), **All**, **Reading**, **New** and **Finished**. ‹ at the top goes back up, and from the top back to Home.

The covers come up with the page, all at once. Most of them come from the ones Project: Title already saved on the Kindle, which means nothing has to open the books, and while I'm looking at a page the next one gets its covers ready, so swiping is instant too. A book nothing has a cover for yet (a new download, say) gets opened ONCE in the background to find it, and its cover shows up a moment later while I can keep tapping around. After that the Kindle keeps it, even if I move the book to another shelf.

Everything KOReader's file browser does with files works here too:

- **Hold a book or a shelf** for KOReader's own dialog: Cut, Copy, Paste, Rename, Delete, Select, the book's status (Reading, On hold, Finished), Collections, Book information, the cover and the description.
- **Move to shelf…**, at the bottom of that dialog, lists every shelf (shelves inside shelves are indented); tap one and the book goes there, with its highlights and its place. It's in the dialog in KOReader's own file browser, history and search too.
- **After Cut or Copy**, every shelf you open shows a bar, "Moving: Meditations", with **Put it here** and **Cancel**.
- **Files ▾** has **New shelf here…**, **Select several…** (KOReader's browser at that folder, ready to pick several books and move or delete them together) and **Open in the file browser**.

These shelves are Daf's too. Each Wi-Fi sync tells Daf which book is on which shelf, and brings back the moves I made in Daf: a book I put on another Kindle shelf in Daf moves there, with its notes, its place in the history and its collections. See [The Kindle's shelves](books-and-shelves.md#the-kindles-shelves).

A book on my private list never shows on Home, in Continue reading or in Lately, and on a shelf it's just its file name with no cover. A few seconds after Home comes up, the Kindle quietly gets every book's shelf cover ready, a few at a time between taps, and it waits whenever I'm reading. Basically, after the first day, every shelf opens with its covers already there. It works with Wi-Fi off from the last answer Daf gave; the Hebrew date and the parasha show once Daf has answered that day.

## The sleep screen

When the Kindle sleeps, the screensaver message becomes three lines: "Daf", then today's minutes, like "38 of 60 minutes today" or "That's the hour: 64 minutes today", then "Year 30, day N · H hours so far". It counts the Kindle's own minutes even with Wi-Fi off, plus what Daf said about the rest of the day the last time it had a connection.

Under those lines goes my About me note, unless I've turned that off.

## About me

If I ever lose the Kindle, I want whoever picks it up to know whose it is and how to reach me. So there's a short note, ABOUT ME.txt, in the Kindle's documents folder: my name, my phone number and my email. Because it sits in documents, the Kindle's own library lists it too, and it's the first thing anyone sees if they plug the Kindle into a computer and open that folder.

The plugin shows the same note at the foot of the sleep screen, which is what a stranger sees when they find the Kindle lying somewhere. **Tools → Daf → About me → Show** puts it on the screen, and **Edit** opens it in KOReader's text editor (if the file isn't there yet, it starts one with the lines to fill in). The sleep screen picks up an edit the next time the Kindle sleeps. **On the sleep screen** turns that part off and on.

The note lives only in that file on the Kindle. Neither the plugin nor Daf keeps a copy, so my number never ends up in this repository or on the server.

## The Daf tab

The Daf tab is Daf drawn for e-ink, in black and white, like Home, with the bar at the bottom:

- **Today:** the minutes "of 60 minutes today" with "That's the hour." or how many to go, then the Kindle's share and everything else, and Year 30 so far. A line says when it last heard from Daf, with **Refresh**.
- **Review:** today's highlights one at a time, with **‹**, **Less often**, **Keep** and **›**, or swipe across it. It says "N of M done", and what you do here counts exactly like the review in Daf. A short highlight gets bigger type.
- **Nightstand:** the three books on your nightstand, or the books lately on the Kindle if it's empty. Tap one to open it.

It draws from the last answer it got, so it works with Wi-Fi off too, and taps made offline are sent on the next sync.

## Your place, both ways

When you open a book in KOReader, the plugin asks Daf about it. If you read further in Daf's own reader since the last page turn on the Kindle, and it's more than a percent away, the Kindle asks "You read further in Daf: 45%, “Chapter 4” (Oct 11, 21:40). Go there?", with **Go there** and **Stay here**. **Stay here** is remembered, so it won't ask again for that spot.

It works the other way in Daf: if the Kindle is further along, Daf's reader offers to go to the Kindle's page.

The audiobook counts too. If I listened to the book after I last turned a page on the Kindle, the Kindle asks "You listened further in the audiobook: 60%, “Chapter Six” (Nov 23, 21:53). Go there?" when I open it, and **Go there** puts me on the page with the sentence the narrator was reading. Daf finds that place by listening to the twenty seconds before where I stopped and looking for those words in the book. That takes a few seconds, so the question can come a little after the book opens. With a prepared audiobook it comes right away. If I listened and also read further in Daf, whichever I did last is the one it offers. **Stay here** is remembered for that spot, the same as before.

If I have a book's Notebook open by itself in Daf (on the tablet, say) while I read the book on the Kindle, the Kindle sends Daf each page as I turn it, so the Notebook keeps up with the chapter I'm in. It starts when the book opens or the Kindle wakes in it, and stops about ten minutes after I close the Notebook.

And the other way: when I close a book that has an audiobook, or the Kindle goes to sleep in it, the plugin tells Daf the page I'm on, so **Listen from here** on the book's page starts the audiobook where I stopped reading on the Kindle.

## Highlights, both ways

Highlights you make in Daf's reader are added to the book on the Kindle as KOReader highlights, with their notes, the next time you open it, and the Kindle says "Added 3 highlights you made in Daf". KOReader draws every color gray, so on the Kindle they all look the same. If an edition is different enough that a highlight can't be found, it says so.

Highlights you make on the Kindle come into Daf, into the review, the book's Notebook and the vault. A voice note or a "n:" text to my Signal bot while I'm reading goes under the book that's open on the Kindle, at the page I'm on.

## Books from Daf

Syncthing is off on the Kindle, so the Kindle picks up new books from Daf by itself. When I put a book on the Kindle from Daf, it waits there until the next time the Kindle syncs over Wi-Fi: when Wi-Fi comes on, when I close a book, when Home refreshes, or when I press **Send reading time and highlights now** in Tools → Daf. Then the Kindle downloads it into the shelf I picked, makes that shelf if it isn't there yet, and a short message says "Daf put 2 books on your Kindle." Any shelf I have open updates by itself, and the new book gets its cover a moment later.

The download happens in the background, which means I can keep reading or tapping around while a big file comes in, and it never downloads while the Kindle is going to sleep. If the book is already on that shelf, the Kindle just tells Daf it's there. If a DIFFERENT file by that name is already there, it leaves the one on the Kindle alone, and the same goes for a file over 200 MB, one there isn't room for, or one that comes in broken: Daf gets told why, and the book's page in Daf has **Try again**. If the Wi-Fi just drops in the middle, the Kindle quietly tries again on the next sync, and only tells Daf if it fails three times in a row.

The Kindle also tells Daf which shelves it has, so the shelf list in Daf is the Kindle's real one.

One copy is enough. If the Kindle already has a book, under any file name (an older copy from before Daf sent books has a different name), Daf won't send it again. The book's page says "On the Kindle, in Recovery." instead, and picking another shelf there with **Move** moves the copy that's there, with its place and highlights.

## Details edited in Daf

When I change a book's title, authors, series or cover in Daf, the Kindle follows. Daf's edit goes into Calibre's copy of the file, not the Kindle's, so on each sync the Kindle asks Daf what it calls each of its books, and a book that changed gets the new details as its own details in KOReader, the way Book information → Set custom does. The file itself isn't touched, so my place, highlights and reading time stay as they are, and Reset in Book information goes back to the file's own.

It only follows changes: the first sync just notes how Daf has every book. And a detail only changes on the Kindle if the Kindle was showing what Daf had before, so a book I've renamed on the Kindle myself keeps my name for it.

## Get books

I can also ask for a book from the Kindle itself. **Get** in the bar (or Tools → Daf → Get books) opens a page with four places across the top, and a search under them.

**Not on this Kindle** is every book in Daf with a file that isn't on the Kindle, the ones I'm reading and want to read first. **Hardcover**, **Free** and **Shelfmark** search the same places as Add a book in Daf: Hardcover's books, the public-domain ones at Standard Ebooks and Project Gutenberg, and Shelfmark's downloads. What I typed stays when I switch places, so one search can be tried in all of them.

Tapping a book asks which shelf, and then:

- a book Daf already has starts downloading right away;
- a free book, or a file from Shelfmark (a Shelfmark book shows its files first, under **Files**), goes into Calibre first, and the Kindle keeps checking every minute for ten minutes, so it usually arrives within a couple of minutes; otherwise it comes with the next sync;
- a Hardcover book Daf has no file for goes into Daf on Want to read, and comes to the Kindle once Daf gets its file.

Searches run in the background behind a small message, and tapping the message stops one that's taking too long. Everything here needs Wi-Fi, and the page asks to turn it on if it's off.

## Articles on the Kindle

**The morning's Edition** comes in by itself: going to sleep, the Kindle sets an alarm for just after the [Edition](edition.md#on-the-kindle) is ready, wakes behind the sleep screen to bring it in, and sleeps again. Its lines in KOReader's log start with `[Daf] morning:`.

**Send to the Kindle** in Daf makes an EPUB of one article or a digest of several, and it comes in with the Kindle's next Wi-Fi sync, into a "Daf" shelf (see [The Feed and the Library](feed-and-library.md#send-to-kindle)). Reading it counts as reading those articles, and highlights come back to them.

If something seems stuck, wake the Kindle with Wi-Fi on, open **Tools → Daf**, and press **Send reading time now**.

<sub>Next: [The Mac app](mac.md) →</sub>
