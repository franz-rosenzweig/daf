<sub>[Daf docs](README.md) › Using Daf</sub>

# Books and shelves

This page covers the **Books** page and a book's own page: the nightstand, your shelves, what you want to read next on Hardcover, and everything Daf knows about one book. A book in Daf is one work, whatever form it comes in: the Kindle copies, the EPUB in Calibre, the audiobook and the note in the vault are matched up into one row, so the time and the highlights from all of them land in one place.

## The nightstand

The nightstand is the three books you're reading now. It sits at the top of **Books** and on Today, it decides which books lean into the daily review, and it's what the Kindle's Daf tab and the phone show. Each book has **Read** and **Take off the nightstand**.

Putting a fourth book on asks "Which one steps off?", which is the whole point: three books is a promise you can keep. When you've been reading something that isn't on the nightstand, Today asks whether to **Swap it in**. If the nightstand is empty, Daf suggests three from what you've read lately, with **Use these three**.

![The Books page](images/books.png)
*Books: the nightstand, then the shelves.*

## Adding a book

**Add a book**, at the top of **Books**, searches Hardcover by title, author or ISBN. Each result says what I already have of it: "In your library" (Calibre has the file), "In Daf, no file yet", and its Hardcover shelf if it's on one. Study guides and "summary of" knock-offs sink to the bottom, because the results go by how many people read them. Picking one I already have just opens it.

**Public domain**, another side of Add a book, searches Standard Ebooks and Project Gutenberg together, for the classics and anything old enough to be free. Standard Ebooks comes first, since its editions are proofread and typeset; a Gutenberg result that's the same book is left out. **Add** puts the book's EPUB straight into Calibre, the way a dropped EPUB goes, and it shows up in Books once Calibre has filed it, ready to read in Daf or send to the Kindle. A book Calibre has already says **Open** instead; one that looks like a book I have asks before adding another edition.

**Another Calibre library** on the same server can be one more side of Add a book, for a big collection I don't want mixed in with my own shelves. I put its folder in `DAF_OTHER_LIBRARY` (in Daf's environment or its `daf.env`), and it shows up under the folder's name. It searches titles, authors and tags, and **Add** copies the book's EPUB, or its PDF when that's all there is, into my own library. Daf only reads the other one. It also gets a page of its own under Books, which is further down, in [The other library](#the-other-library).

**Shelfmark** is there too. In Universal mode it searches the book metadata I've set up in Shelfmark, and picking a book shows the releases Shelfmark can get. In Direct mode the results are releases already, with **Download** right beside them. Format, language, size and source show either way. **Download** puts the one I pick in Shelfmark's queue. It lands in the same Calibre import folder as a dropped EPUB, so it comes into Books ready to read, with Shelfmark still handling the sources and the download itself. A book Calibre has already says **Open**.

For a new one I choose where it goes on Hardcover (**Want to read**, **Reading**, or **Not on Hardcover**), and I can give it its file right there. Then:

- It's in Daf at once, with its cover, and its Hardcover status is set, privately if the title is on my private list. Its 📚 note in the vault comes from the Hardcover sync within half an hour, the same way as a book added on Hardcover itself.
- The file goes into Calibre through Daf's own import (below). Daf gives Calibre the book's title, author, Hardcover id and ISBN with it, so Calibre ends up with the right book. Within a minute or so the book opens in Daf's reader.
- Everything that brings a book in goes through that same import: a file added on a book's page, a file dropped on Daf, a free book, a Shelfmark download, or a file I put in the import folder on the server myself. Calibre adds it, an EPUB is made from anything that isn't an EPUB or a PDF (the original stays in the book too), and Find details fills in whatever is still empty, the cover included. A book Calibre already has, or a file it can't take, waits in **All books → ⋯ → Imports**, where I can add it anyway, add the file to the book it matches, try again or let it go.
- When the file arrives, the book in Daf becomes the Calibre one and keeps everything: its shelves, its place on the nightstand, where I am in it and my notes. It's still one book, not two.
- If Calibre already has the book, Daf says so instead of sending it a second time.

A book without its file has **The book's file** on its page: **Find with Shelfmark** searches for that title and author right there, so a Want to read book can get its file without going back to Books. **Add the file** sends one yourself, and the card says how it's going ("Sent 2 minutes ago", "Calibre has it now", or why Calibre-Web couldn't take it).

## The Kindle

On a book's page, **The Kindle** has **Put it on the Kindle** and a shelf to put it on (Books, Nightstand, Ivrit…, the Kindle's own shelves). The Kindle downloads it on its next Wi-Fi sync. A book still waiting for its file goes once Calibre has it, and **Add a book** asks for the shelf as soon as I give it a file. The card then says where it went and when, with **Send it again**.

## The rest of the Books page

- **Shelves:** your own groups of books, with **New shelf** to make one, and the Kindle's shelves, marked "Kindle". A shelf's page has **Rename** and **Delete**, except for the Kindle's, which I rename and remove on the Kindle.
- **Want to read:** your Want to read shelf on Hardcover, with **Read in Daf** under the ones Calibre has a file for.
- **Opened lately:** the books you've had open recently, on the Kindle or in Daf, each with **Put on the nightstand**.
- **Your library:** every book in Calibre, with **Show all** for the full list.

**All books**, at the top of the page, is the whole library as a spreadsheet, with Calibre's search. It has its own page: [Calibre in Daf](calibre.md).

Manga volumes leave this page and live on their own, under [Manga](manga.md).

## Dragging books onto shelves

Books can be dragged onto shelves, on Books, on a shelf's page and in All books. With a mouse I just drag a book. With a finger or the pen I hold it for a moment until the phone or tablet buzzes, then drag. As soon as a drag starts, **Put on** opens at the side with every shelf: my own, my Hardcover lists and the Kindle's. Under them are Calibre's **Collections**, for a book in Calibre. Dropping a book on a shelf puts it there the same way the book's page would: a Hardcover list changes on Hardcover too, and a Kindle shelf moves or sends the book to the Kindle at its next sync. **New shelf** and **New collection** at the bottom make one and put the book in it. On Books, the shelf tiles themselves take a drop as well. A book only has one collection in Calibre, so dropping it on another one moves it there.

In All books, dragging a row that's one of the chosen ones carries every chosen book, and the label beside the pointer says how many. Holding a row and letting go without moving still opens its menu. For when dragging isn't handy, **Shelves** in the bar at the bottom (and **Shelves and collection** in a row's menu) lists the same shelves to tick. A ✓ means every chosen book is on that shelf and a – means some are, and ticking a ✓ takes them all off.

## Searching my books

The magnifying glass at the top of **Books** opens a search right in the bar. It finds a book by its title, its author, its series in Calibre or the name of a shelf it's on, so "craft" brings up everything on my Craft shelf. Each result says its series and its shelves, with **Read** when Daf has the file. A shelf's own page has the same search for the books on it. × clears it, and Esc, the arrow or the phone's Back closes it.

## The other library

When `DAF_OTHER_LIBRARY` names another Calibre library, that library gets a page of its own under Books, next to All Books, called by its folder's name. Its books never mix into my shelves or into All Books, and Daf never changes anything in it. A book from it only becomes mine when I press **Add to my books**.

The page starts with the library's tags. A tag written as a path, like "The Industrial Age / Britain / The Victorians", turns into a group, so I can go from an age to a country to a period and see the covers on each. The tags that aren't paths, like a publisher's series, sit together at the end, and **All** shows every book. A list sorts by author, by title or by when the book came into the library.

The search at the top looks inside the books, not just at their titles. Daf reads every EPUB in the library, and every PDF that has words in it, and keeps their text in an index of its own, so a search through thousands of books comes back in a moment. It brings up the books where the words come up most, with a few passages from each and the words marked. Quotes keep words together as a phrase, a star finds every word that starts that way ("chivalr*"), and a minus leaves a word out ("love -god"). Accents don't matter, so "corazon" finds "corazón". **Titles** turns the same box into a search of titles, authors and tags.

Pressing a passage opens it with the text around it, and **Earlier** and **Later** keep reading in the book. If I already have the book, **Open at this passage** opens my copy right there, an EPUB at the words and a PDF at the page. If I don't, **Add to my books** puts it into my library the same way Add a book does, and once Calibre has filed it, a few seconds later, the button becomes **Open at this passage**. Pressing a book opens its details, its tags and its description, with a search inside just that book.

Reading the whole library takes a few hours the first time, most of it the PDFs, and until it's done the page says how far it has got. After that Daf only reads the books that are new or changed. A scanned PDF with no words in it can't be searched, and its sheet says so.

## Shelves and Hardcover lists

On a book's page, the **Shelves** card has a chip for each shelf, and tapping one puts the book on it or takes it off. **+ New shelf** makes a new one with the book already on it.

Every list you made on Hardcover comes into Daf as a shelf, marked "Hardcover list", and it works both ways: putting a book on that shelf in Daf adds it to the list on Hardcover at once, and the same for taking it off or renaming the shelf. Daf never makes a Hardcover list itself, because lists there can be public, and private books never go up.

## The Kindle's shelves

The Kindle's shelves (the folders on its Shelves screen: Books, Nightstand, Recovery and the rest) are shelves in Daf too, marked "Kindle", with the books that are on them. Every time the Kindle syncs over Wi-Fi it tells Daf what's where, so moving a book on the Kindle moves it in Daf.

It works the other way as well. Putting a book on a Kindle shelf in Daf moves it there on the Kindle at its next sync, with its highlights and its place, the same as **Move to shelf…** on the Kindle. If the book isn't on the Kindle yet, it gets sent there, onto that shelf. Taking a book off a Kindle shelf moves it to the Kindle's home folder, off every shelf. A book is only ever on one Kindle shelf at a time, because on the Kindle it's a file in one folder, so turning on another one moves it.

New shelves for the Kindle are made on the Kindle (**Files ▾ → New shelf here…**), and renamed or removed there too; Daf picks it up on the next sync. My own shelves in Daf stay Daf's.

## A book's page

Click any book, anywhere, and you get its page.

![A book's page](images/book.png)
*A book's page: the time with it, its shelves and Hardcover; the highlights are further down.*

Under the book's head, a book from Calibre has its **details**: the description from Calibre (bold, italics and lists as Calibre keeps them; a long one is cut to a few lines with **More**), then its series and its number in it, its tags, who published it and when, its pages, its rating, its language, the formats Calibre has it in, and links out to Hardcover, Goodreads, Amazon or Google Books by the identifiers Calibre keeps for it, with its ISBN. Tapping the series or a tag opens All books searched for just that series or tag. They're changed with **Edit details**, as before.

At the top: the progress on the Kindle, in Daf and in the audiobook, when you last opened it, **Read in Daf** (or **Continue in Daf** with the percent), **Notebook** (the book's Notebook by itself, for writing about it while I read it on paper or on the Kindle: [The Notebook](sketchbook.md#by-itself)), **Shortlist** (★, which puts the book in the row of covers at the top of the Shortlist), and **Put on the nightstand** or **Take off the nightstand**. A book with its audiobook in Audiobookshelf also has **Listen** and **Listen from here** (see below).

The **Reading** card adds up the time across the Kindle, Daf and the audiobook, the number of sittings and on how many days, how many Kindle pages you read in an hour, and the time left, with a finish date at your recent pace. Under it is a bar for each of the last 30 days.

**A note on this book** is for a thought while reading that isn't about one line. **Save** files it under the book in the vault, the same as a voice note from the Kindle.

The **Highlights** card lists the book's highlights in reading order, under chapter headings, with **Review these**, **Export**, and how often they come up in the daily review: **More**, **As usual**, **Less** or **Never**.

## The audiobook

Some of my books are in Audiobookshelf too, and Daf knows which audiobook is which book. Then the two keep each other's place.

### Which audiobook is which book

Daf pairs them up by itself every time it builds the library. First it goes by the title, the same way it matches the Kindle's copies, with the subtitle, "The" and the punctuation left out, so "Daring Greatly" finds "Daring Greatly: How the Courage to Be Vulnerable…". When that finds nothing, it takes a second look: the same ISBN or ASIN, or the title written another way. That covers a series in front of the title (my Calibre has "The Lord of the Rings, Vol. 2 - The Two Towers", and the audiobook is just "The Two Towers"), "Book 1" or "Unabridged" on the end, "Frankenstein; or, The Modern Prometheus", "&" for "and", and a short list of books that have a different title in the UK and the US, like Harry Potter and the Philosopher's Stone and the Sorcerer's Stone. The second look only counts when the author's name agrees too, because a wrong pair is worse than none.

When it still gets one wrong, or misses one, I set it myself. On the audiobook's page, **⋯** has **The same book as…**, which opens a search of my books (it starts with the audiobook's title already typed in), and picking one pairs them. **Not the same book** takes it apart again, and then the audiobook is a book of its own. The book's page has the same thing in its **Audiobook** card: an audiobook that's a book of its own has **The same book as…** there, and a book with its audiobook has **Not the same book**. Whatever I pick is kept, Daf builds the library again with it right away, and it wins over the automatic pairing from then on. If the book later gets its file in Calibre or its note in the vault, the pairing follows it there.

When an audiobook joins a book, everything it had as a book of its own goes with it: its notes, its bookmarks and the highlights they made. When I take it apart, its bookmarks and their highlights come back with it on the next sync.

An audiobook with no book file still gets a book note in the vault, the same way a highlight in an EPUB makes one. It happens the first time there's something of mine in it: a note on the book, a note on one of its highlights, a bookmark titled with a quote, or a bookmark I named myself. A bookmark that only has its chapter's name, which is what **Bookmark** gives it, isn't enough on its own. The note says `format: audiobook` and has the title without "(Unabridged)", and from then on the audiobook is that note's book. If I pair it with a book that has no note of its own, that book takes the audiobook's note.

### Listening and reading

- **Listen** on the book's page plays the audiobook in Daf's player from where I am in it, and it says how far that is.
- **Listen from here** starts it where I'm reading instead: in Daf or on the Kindle, whichever I read last. In the book itself, the **…** menu has **The audiobook from here**, for the page I'm on.
- When I open the book after listening, Daf says "In the audiobook you're at" and the chapter, with **Go there** and **Stay here**, the same way it offers the Kindle's page. The Kindle asks the same when I open the book there ([The Kindle](kindle.md#your-place-both-ways)).

Where I stop listening goes back to Audiobookshelf as I go, so its app carries on from the same place.

To find the place, Daf first goes by the book's chapters, taking the front matter, the notes and the index out of the count, and guesses how far into the chapter I am. That alone is usually within a few minutes. Then it listens to about twenty seconds of the audiobook there and finds those words in the book, which takes a few seconds, and that puts it within a sentence or so. Every place it finds that way it remembers for the book, so its guesses get closer the more I use it.

When the two don't line up, like an audiobook of a different translation than my EPUB, the words aren't in the book and Daf goes with the chapter guess. That can be a few minutes out, so I listen for a moment and skip. The audiobook's own chapter numbers don't count for much, because they're often its own: the credits or a prologue as "Chapter 1", or a long chapter split in two.

### Reading along with the audiobook

The book's page also has **Prepare the audiobook**. Pressing it has Daf listen to the whole recording once, in the background, and write down where every sentence is in the book. It runs at the lowest priority so nothing else on the server waits for it, one book at a time, and it takes about seven or eight minutes for every hour of audio, so a long novel is ready in a couple of hours. The button shows how far along it is, and if the server restarts in the middle it picks up where it stopped.

Once it's done, **Listen** in the book itself plays the real audiobook instead of the generated voice. It starts from the page I'm on, the sentence the narrator is reading is marked the same way the voice marks it, and the page turns with the narrator, into the next chapter too. The timing is within about half a second of the narrator, which is close enough that the mark moves with the voice. If I tap a sentence while it plays, the audiobook jumps there. If I turn back a page to look at something, Daf leaves me there for a few seconds and then catches up again. Pausing and closing keep my place in the book and in Audiobookshelf, the same way **The audiobook from here** does, and when I open the book again while it's still playing, the page follows it without asking.

The listening time counts once, as Audiobookshelf's listening time, so Daf doesn't also count those minutes as reading.

If I'd rather have the voice for a book even though its audiobook is ready, **Themes & Settings** has **Listen** with **Audiobook** and **Voice**.

Bits of the recording that aren't in the book, like the opening credits, music or a foreword the EPUB doesn't have, simply get no mark, and Daf goes back to marking as soon as the narrator is back in the text. An abridged recording works too: when the narrator skips ahead, Daf finds where they went on and keeps going from there. A recording of a different translation is the one thing it can't do, because the sentences aren't the same words. Daf checks for that first, by listening to a few places across the recording, and then the button says **The audiobook is another text** instead of spending hours on it. Listen stays the voice for that book, and the chapter guess above still works for finding my place.

## Hardcover

The **Hardcover** card shows the book's status there: **Want to read**, **Reading**, **Read**, **Paused** or **Did not finish**, and the stars once it's read. **Finished** opens a small dialog with **Your rating** (or **No rating**) and **Finished on**, then **Mark it read**. **Open on Hardcover** opens the book there, and a book Daf can't match gets **Find it on Hardcover** instead.

Daf also keeps Hardcover up to date on its own, and **Preferences → Hardcover** has the two switches for it:

- **Send progress from Daf's reader:** the page you're on in Daf goes to Hardcover every half hour, only forward, and never to a book you finished.
- **Start books as Reading:** a Want to read book you start in Daf moves to Reading.

When the Kindle reaches the end of a book, Today asks whether to mark it read, and at the end of a book in Daf the reader asks the same.

One thing to know about Hardcover itself: it marks a book Read, dated today, the moment you rate it, so Daf only rates books that are already Read.

<sub>Next: [The Torah shelf](torah.md) →</sub>
