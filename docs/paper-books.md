<sub>[Daf docs](README.md) › Using Daf</sub>

# Paper books

Paper books are the one kind of reading Daf can't see by itself, so this page covers how you tell it about them: which books you have on paper, logging a sitting with its pages, and photographing the pages you marked so the lines become highlights. Paper is often what gets read when there are no screens, on Shabbat for one, so all of this is built to be done afterwards, in a minute.

## Your paper books

Daf keeps a list of the books I have on paper. Any book can be one, whether Daf has its file or not. On a book's page, **Paper copy** puts it on the list, and **Reading on paper** says I'm in the middle of it. **Add a paper book** on the **On paper** page searches the books Daf already knows and, when the book isn't there, adds it from Hardcover. **Add a book** asks about a paper copy too, so a book I just bought goes on the list as I add it.

**On paper** is in the sidebar under Books. At the top are the paper books I'm reading now, each with the page I got to and the day I last read it, and below them is the rest of the shelf. **Finished** takes a book off the Reading list and leaves it on the shelf. The Books page has the same Reading list in a card under the nightstand, so the paper books I'm in the middle of sit right next to the ones on screen.

![The On paper page](images/onpaper.png)
*On paper: what I'm reading on paper now, then the rest of the shelf.*

In **All Books**, the **Paper** button shows only the books I have on paper. The search `paper:true` does the same, so it can be a saved view.

A book note in the vault that says `format: paper` (or `physical`, `hardcover`, `paperback`) goes on the list by itself, the first time Daf looks.

## Logging a sitting

Press **Log paper** at the top of Today, on a paper book's page, or next to the book on On paper. You can also find it with ⌘K. The dialog asks for:

- the **book**: the paper books I'm reading are buttons at the top, **Another book** searches the rest of the library, and **No book** is for a magazine or anything else;
- **From page** and **To page**. From page starts where I stopped last time, so usually I only type where I stopped now, and Daf counts the pages;
- **Minutes**, which Daf fills in from the pages at my own pace until I type my own, with quick buttons for 15, 30, 45, 60 and 90;
- **Which day**: **Today**, **Yesterday**, or **Shabbat** with its date;
- a **Note** (optional).

Press **Log it**, and the minutes show up on Today under "Paper", and on the book's page with the page I got to.

![The Log paper dialog](images/paper.png)
*Log paper, with the book I'm reading already picked and From page where I stopped last time.*

Each sitting becomes one line in a reading log note in the vault (`Reference/reading/Reading Log 2026.md` for this year), with the pages and the book:

    - 2026-12-21 · paper · 35 min · 24 pages · p. 88–112 · *The Odyssey*

A book with a note in the vault gets a link to that note instead of the plain title. That note is the real record, because these minutes exist nowhere else, and Daf reads them back from it. If you fix a line there in Obsidian, Daf follows your fix.

## From a text message

I log paper with my Signal bot, Ezer, which runs the `daf` command line on the server, so I never open anything:

- "read 40 paper" or "paper 40" logs 40 minutes today;
- "shabbat 60" logs an hour on Saturday.

On the server it's `daf log-paper 40`, with `--yesterday`, `--shabbat` or `--date 2026-10-10` for another day, `--pages 32` for a page goal and `--note "Middlemarch"` for a note. If you have your own way of sending a message to a script, that's the command to call.

## Shabbat

Daf counts days in your home time zone, so an hour read on Shabbat afternoon belongs on Saturday. Logging it with "shabbat", or choosing **Shabbat** in the dialog, puts it there even if you log it after havdalah, or on Sunday morning. On Friday, Today reminds you of exactly this.

## Paper pages: pencil marks into highlights

If you mark the lines you like in pencil, the old way, photograph the page afterwards, and Daf reads it and keeps the marked lines as highlights in that book, the same as a Kindle highlight.

There are three ways to send a photo:

- Text it to Ezer with the caption **page**, or **page 112 middlemarch**, which names the page and the book.
- Share it to Daf from the phone's gallery, with "Save to Daf".
- Open **Paper pages** in the sidebar and press **Add a page**. You can pick several photos at once.

Daf reads the page in about fifteen seconds, in English or in Hebrew, line by line. It notices which lines you marked and copies anything you wrote in the margin. The marked lines are kept right away: each run of lines next to each other becomes one highlight with its page number, and a margin note beside it becomes that highlight's note. They go into the review and into the book's note in the vault, under Daf's part of it.

## Fixing what Daf read

**Paper pages** has a search at the top, for a page by its book, its author or its page number. Open the page in **Paper pages** to check it. "Tap the lines to keep" shows every line, with ✎ next to the ones Daf saw marked, and you can tap more lines in or out, then press **Save**. **Read again** reads the photo again from scratch, and **Delete** removes the page and its highlights.

Daf finds the book from the caption first, then from the running head at the top of the page, then from the last paper page you sent in the past two weeks. If it still can't tell, the page says **Which book?**, and you can search your books or type a new title. A paper book that isn't in Calibre or the vault gets a small note of its own.

The reading itself is done by Claude, on my subscription, with nothing but the photo. The photos stay on the server.

Basically, instead of copying out the lines by hand after Shabbat, you take one photo a page and Daf does the copying.

<sub>Next: [The reader](reader.md) →</sub>
