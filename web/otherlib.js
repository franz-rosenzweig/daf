/* The other Calibre library's own shelf (otherlibrary.py, booktext.py): #otherlibrary, under Books,
   called after the library's folder. Daf only reads that library; a book from it is read once it's
   been added to my own (Add to my books, the way Add a book does it).

   The search at the top looks inside the books (every passage Daf has read of them) or at their
   titles, authors and tags. Inside answers with the books whose passages fit best, a few passages
   each with the words marked. A passage opens in a sheet with the text around it, Earlier and Later
   to read on, and Open (my copy, at that place) or Add to my books. Under the search: the library's
   tags as groups (an age, then its countries), each opening its books (#otherlibrary/t/<tag>, or
   #otherlibrary/all), and a book opens a sheet with its details and a search inside it alone.
   C.OtherLib.name() */
(() => {
'use strict';
const C = window.DafCore, { api, esc, toast, $, $$ } = C;
const ss = { get(k, d){ try { const v = sessionStorage.getItem('daf.ol.' + k); return v == null ? d : JSON.parse(v); } catch(e){ return d; } },
             set(k, v){ try { sessionStorage.setItem('daf.ol.' + k, JSON.stringify(v)); } catch(e){} } };
const P = { shelf: null, q: ss.get('q', ''), mode: ss.get('mode', 'inside'), res: null, n: 0, timer: 0, tag: null, books: [], total: 0,
  sort: ss.get('sort', 'author'), pass: null, adding: {} };
const ICON = '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"><path d="M3 16.5h14M4.5 16.5V7M8 16.5V7M12 16.5V7M15.5 16.5V7M2.5 7 10 3l7.5 4z"/></svg>';
C.icons = Object.assign(C.icons || {}, { otherlibrary: ICON });
const name = () => (C.S.data && C.S.data.other_library) || (P.shelf && P.shelf.name) || '';
const num = n => (n || 0).toLocaleString();
const plural = (n, one, many) => num(n) + ' ' + (n === 1 ? one : many);

/* ---------- small pieces ---------- */
const coverImg = (b, cls) => b.cover ? '<img class="' + cls + ' olcv" src="' + esc(b.cover) + '?w=' + (cls.includes('lib') ? 240 : 120) + '" alt="" loading="lazy" data-t="' + esc(b.title) + '">' : C.cover({ title: b.title }, cls);
// A cover that's blank (or gone) is its title on a tile, as Daf draws a book without one.
document.addEventListener('error', e => {
  const i = e.target;
  if (i && i.tagName === 'IMG' && i.classList.contains('olcv')) i.outerHTML = C.cover({ title: i.dataset.t }, i.className.replace(' olcv', ''));
}, true);
// Text with its marks ([[start, end]]), a paragraph for each line.
function marked(text, marks){
  let at = 0;
  const lines = String(text || '').split('\n');
  return lines.map(line => {
    const s0 = at, e0 = at + line.length; at = e0 + 1;
    let h = '', i = s0;
    for (const [s, e] of marks || []) {
      const a = Math.max(s, s0), b = Math.min(e, e0);
      if (b <= a || a < i) continue;
      h += esc(line.slice(i - s0, a - s0)) + '<mark class="olm">' + esc(line.slice(a - s0, b - s0)) + '</mark>';
      i = b;
    }
    return h + esc(line.slice(i - s0));
  });
}
const snip = h => '<span class="olsnip">' + marked(h.text, h.marks).join(' ') + '</span>';
const where = h => [h.chapter, h.page ? 'p. ' + h.page : ''].filter(Boolean).join(' · ');
const card = b => '<button class="libcard olcard" data-olbook="' + b.id + '" title="' + esc(b.title) + '">' + coverImg(b, 'cv lib') +
  '<b>' + esc(C.shortTitle(b.title)) + '</b><span class="mute tiny">' + esc(b.author || '') + '</span>' + (b.have ? '<span class="tiny olhave">In my books</span>' : '') + '</button>';

/* ---------- the page ---------- */
C.views.otherlibrary = async args => {
  if (args[0] === 't' || args[0] === 'all') return tagPage(args[0] === 'all' ? '' : decodeURIComponent(args.slice(1).join('/')));
  $('#main').innerHTML = '<div class="top"><h1>' + esc(name() || 'Library') + '</h1><span class="spacer"></span><span class="tiny mute" id="olcount"></span></div>' +
    '<div class="page ol" id="olp"><div class="olsearch"><input class="field olq" id="olq" type="search" placeholder="Search" autocomplete="off" enterkeyhint="search" value="' + esc(P.q) + '">' +
    '<div class="seg olmode" role="radiogroup" aria-label="Search">' + [['inside', 'Inside the books'], ['titles', 'Titles']].map(m =>
      '<button type="button" role="radio" data-olmode="' + m[0] + '" class="' + (P.mode === m[0] ? 'on' : '') + '" aria-checked="' + (P.mode === m[0]) + '">' + m[1] + '</button>').join('') + '</div></div>' +
    '<div id="olstate" class="tiny mute"></div><div id="olres"></div><div id="olshelf"><span class="mute">Loading…</span></div></div>';
  if (P.q) runSearch(true);
  try { P.shelf = await api('/api/otherlibrary/shelf'); } catch(e){ const s = $('#olshelf'); if (s) s.innerHTML = '<p class="mute">' + esc(e.message) + '</p>'; return; }
  if (C.S.route[0] !== 'otherlibrary' || C.S.route[1]) return;
  const h = $('#main .top h1'); if (h) h.textContent = P.shelf.name;
  drawShelf(); drawState(P.shelf.inside);
};

function drawState(inside){
  const s = $('#olstate'), c = $('#olcount'); if (!s) return;
  if (c && P.shelf) c.textContent = plural(P.shelf.total, 'book', 'books');
  const i = inside || {};
  s.textContent = !i.total ? '' : i.building ? 'Reading the books · ' + num(i.books) + ' of ' + num(i.total)
    : i.books < i.total ? 'Inside: ' + num(i.books) + ' of ' + num(i.total) + ' books' : '';
}

function drawShelf(){
  const box = $('#olshelf'); if (!box || !P.shelf) return;
  box.hidden = !!P.q;
  const sh = P.shelf;
  box.innerHTML = sh.groups.map(g => '<section class="card olgroup"><div class="cardh"><h2>' + esc(g.name) + '</h2><a class="tiny" href="#otherlibrary/t/' + encodeURIComponent(g.name) + '">All ' + num(g.count) + '</a></div>' +
      '<div class="olkids">' + g.kids.map(k => '<a class="olchip" href="#otherlibrary/t/' + encodeURIComponent(k.path) + '">' + esc(k.name) + ' <span class="mute">' + num(k.count) + '</span></a>').join('') + '</div></section>').join('') +
    '<section class="card olgroup"><div class="cardh"><h2>Tags</h2><a class="tiny" href="#otherlibrary/all">All ' + num(sh.total) + '</a></div><div class="olkids">' +
      sh.tags.map(t => '<a class="olchip" href="#otherlibrary/t/' + encodeURIComponent(t.name) + '">' + esc(t.name) + ' <span class="mute">' + num(t.count) + '</span></a>').join('') + '</div></section>';
}

/* ---------- searching ---------- */
async function runSearch(now){
  clearTimeout(P.timer);
  const q = P.q.trim(), res = $('#olres'), shelf = $('#olshelf');
  ss.set('q', P.q);
  if (shelf) shelf.hidden = !!q;
  if (!q) { if (res) res.innerHTML = ''; return; }
  if (!now) { P.timer = setTimeout(() => runSearch(true), 380); return; }
  const n = ++P.n, mode = P.mode;
  if (res && !res.firstChild) res.innerHTML = '<p class="mute">Searching…</p>';
  try {
    const r = mode === 'inside' ? await api('/api/otherlibrary/inside?q=' + encodeURIComponent(q))
      : await api('/api/otherlibrary/books?n=120&q=' + encodeURIComponent(q));
    if (n !== P.n || C.S.route[0] !== 'otherlibrary') return;
    P.res = Object.assign(r, { mode });
    if (r.inside) drawState(r.inside);
    drawResults();
  } catch(e){ if (n === P.n && $('#olres')) $('#olres').innerHTML = '<p class="mute">' + esc(e.message) + '</p>'; }
}
function bookResult(b){
  return '<article class="olbook"><button class="olbhead" data-olbook="' + b.id + '">' + coverImg(b, 'cv sm') +
    '<span class="olbt"><b>' + esc(b.title) + '</b><span class="mute tiny">' + esc(b.author || '') + '</span>' +
    '<span class="tiny mute">' + plural(b.found, 'passage', 'passages') + (b.have ? ' · <span class="olhave">In my books</span>' : '') + '</span></span></button>' +
    b.hits.map(h => '<button class="olhit" data-olpart="' + h.id + '" data-olfrom="' + b.id + '">' + (where(h) ? '<span class="tiny mute olwhere">' + esc(where(h)) + '</span>' : '') + snip(h) + '</button>').join('') +
    (b.found > b.hits.length ? '<button class="linkbtn tiny olall" data-olin="' + b.id + '">All ' + plural(b.found, 'passage', 'passages') + ' in this book</button>' : '') + '</article>';
}
function drawResults(){
  const res = $('#olres'), r = P.res; if (!res || !r) return;
  if (r.mode === 'titles') {
    res.innerHTML = r.books.length ? '<p class="tiny mute olsum">' + plural(r.total, 'book', 'books') + '</p><div class="libgrid">' + r.books.map(card).join('') + '</div>' : '<p class="mute">Nothing found</p>';
    return;
  }
  if (r.ready === false) { res.innerHTML = '<p class="mute">Not read yet</p>'; return; }
  res.innerHTML = r.books.length ? '<p class="tiny mute olsum">' + (r.more ? num(r.count) + '+ passages' : plural(r.count, 'passage', 'passages')) + '</p>' +
    '<div class="olbooks">' + r.books.map(bookResult).join('') + '</div>' + (r.more_books ? '<button class="btn" data-olmore>More books</button>' : '') : '<p class="mute">Nothing found</p>';
}
async function moreBooks(btn){
  const r = P.res; if (!r || r.mode !== 'inside') return;
  btn.disabled = true;
  try {
    const more = await api('/api/otherlibrary/inside?q=' + encodeURIComponent(r.q) + '&offset=' + r.books.length);
    r.books = r.books.concat(more.books); r.more_books = more.more_books;
    drawResults();
  } catch(e){ btn.disabled = false; toast(e.message); }
}

/* ---------- a tag's books ---------- */
async function tagPage(tag){
  P.tag = tag; P.books = [];
  const parts = tag ? tag.split(' / ') : [];
  const crumbs = '<a href="#otherlibrary">' + esc(name() || 'Library') + '</a>' + parts.slice(0, -1).map((p, i) => ' › <a href="#otherlibrary/t/' + encodeURIComponent(parts.slice(0, i + 1).join(' / ')) + '">' + esc(p) + '</a>').join('');
  $('#main').innerHTML = '<div class="top"><h1>' + esc(parts[parts.length - 1] || 'All books') + '</h1><span class="spacer"></span>' +
    '<select class="field olsort" id="olsort" aria-label="Sort">' + [['author', 'Author'], ['title', 'Title'], ['added', 'Added']].map(s => '<option value="' + s[0] + '"' + (P.sort === s[0] ? ' selected' : '') + '>' + s[1] + '</option>').join('') + '</select></div>' +
    '<div class="page ol"><nav class="olcrumbs tiny">' + crumbs + '</nav><div class="olkids" id="olkids"></div><div id="olgrid"><span class="mute">Loading…</span></div></div>';
  await loadBooks(true);
}
async function loadBooks(fresh){
  const tag = P.tag;
  try {
    const r = await api('/api/otherlibrary/books?n=90&tag=' + encodeURIComponent(tag) + '&sort=' + P.sort + '&offset=' + (fresh ? 0 : P.books.length));
    if (P.tag !== tag || C.S.route[0] !== 'otherlibrary') return;
    P.books = fresh ? r.books : P.books.concat(r.books); P.total = r.total;
    const home = $('.olcrumbs a'); if (home && name()) home.textContent = name();
    const k = $('#olkids'); if (k && fresh) { k.innerHTML = r.kids.map(x => '<a class="olchip" href="#otherlibrary/t/' + encodeURIComponent(x.path) + '">' + esc(x.name) + ' <span class="mute">' + num(x.count) + '</span></a>').join(''); k.hidden = !r.kids.length; }
    const g = $('#olgrid'); if (!g) return;
    g.innerHTML = '<p class="tiny mute olsum">' + plural(r.total, 'book', 'books') + '</p><div class="libgrid">' + P.books.map(card).join('') +
      (P.books.length < P.total ? '<button class="btn" data-olmorebooks>More</button>' : '') + '</div>';
  } catch(e){ const g = $('#olgrid'); if (g) g.innerHTML = '<p class="mute">' + esc(e.message) + '</p>'; }
}

/* ---------- sheets: a book, a passage ---------- */
function sheet(html){
  $('#scrim').hidden = false; const m = $('#modal'); m.hidden = false; m.classList.add('olsh'); m.innerHTML = html; m.scrollTop = 0;
  return m;
}
const addBtn = (b, part) => {
  const a = P.adding[b.id];
  if (b.have) return part ? openBtn(b, part) : '<a class="btn primary" href="#book/' + encodeURIComponent(b.have) + '" data-act="close">Open</a>';
  if (a === 'held') return '<a class="btn" href="#catalog" data-act="close">In All Books’ imports</a>';
  if (a) return '<button class="btn primary" disabled>Adding…</button>';
  return '<button class="btn primary" data-oladd="' + b.id + '">Add to my books</button>';
};
// My copy, at the passage: an EPUB finds its words (book.js q:), a PDF opens at the page.
const openBtn = (b, part) => '<a class="btn primary" href="' + (part.page ? '#pdf/book/' + encodeURIComponent(b.have) + '/pg:' + part.page
  : '#ebook/' + encodeURIComponent(b.have) + (part.find ? '/q:' + encodeURIComponent(part.find) : '')) + '" data-act="close">Open at this passage</a>';

async function bookSheet(id, found){
  sheet('<div class="olsk"><span class="mute">Loading…</span></div>');
  let b;
  try { b = await api('/api/otherlibrary/book/' + id); } catch(e){ toast(e.message); C.closeModal(); return; }
  P.book = b;
  const meta = [b.author, b.year, b.publisher].filter(Boolean).map(esc).join(' · ');
  const words = b.words ? (b.words.error ? 'No words to search' : '') : 'Not read yet';
  sheet('<div class="olbk">' + coverImg(b, 'cv lg') + '<div class="olbkt"><h2>' + esc(b.title) + '</h2>' + (meta ? '<span class="mute">' + meta + '</span>' : '') +
      (b.series ? '<span class="tiny mute">' + esc(b.series.name) + (b.series.index ? ' #' + esc(String(b.series.index).replace(/\.0$/, '')) : '') + '</span>' : '') +
      '<span class="tiny mute">' + esc(b.formats.join(', ')) + '</span><div class="olacts" id="olacts">' + addBtn(b) + '</div></div></div>' +
    (b.tags.length ? '<div class="olkids">' + b.tags.map(t => '<a class="olchip" href="#otherlibrary/t/' + encodeURIComponent(t) + '" data-act="close">' + esc(t) + '</a>').join('') + '</div>' : '') +
    (b.description ? '<div class="oldesc">' + b.description + '</div>' : '') +
    '<div class="olin"><input class="field" id="olbq" type="search" placeholder="Search this book" autocomplete="off" enterkeyhint="search"' + (words ? ' disabled' : '') + ' value="' + esc(found && !words && P.mode === 'inside' ? P.q : '') + '">' +
      (words ? '<span class="tiny mute">' + words + '</span>' : '') + '<div id="olbres"></div></div>' +
    '<div class="pacts"><button class="btn" data-act="close">Close</button></div>');
  if (found && !words && P.q.trim() && P.mode === 'inside') searchBook(b.id, P.q);
}
async function searchBook(id, q){
  const box = $('#olbres'); if (!box) return;
  if (!q.trim()) { box.innerHTML = ''; return; }
  const n = ++P.n;
  box.innerHTML = '<p class="tiny mute">Searching…</p>';
  try {
    const r = await api('/api/otherlibrary/inside?book=' + id + '&q=' + encodeURIComponent(q.trim()));
    if (n !== P.n || !$('#olbres')) return;
    const b = r.books[0];
    box.innerHTML = b && b.hits.length ? '<p class="tiny mute">' + plural(b.found, 'passage', 'passages') + '</p>' +
      b.hits.map(h => '<button class="olhit" data-olpart="' + h.id + '" data-olfrom="' + id + '" data-olq="' + esc(q.trim()) + '">' + (where(h) ? '<span class="tiny mute olwhere">' + esc(where(h)) + '</span>' : '') + snip(h) + '</button>').join('')
      : '<p class="tiny mute">Nothing found</p>';
  } catch(e){ if ($('#olbres')) $('#olbres').innerHTML = '<p class="tiny mute">' + esc(e.message) + '</p>'; }
}

async function passageSheet(part, q){
  sheet('<div class="olsk"><span class="mute">Loading…</span></div>');
  let r;
  try { r = await api('/api/otherlibrary/passage/' + part + '?before=1&after=1&q=' + encodeURIComponent(q || '')); } catch(e){ toast(e.message); C.closeModal(); return; }
  P.pass = Object.assign(r, { q: q || '', hit: part });
  const b = r.book;
  sheet('<div class="olph"><button class="olbhead" data-olbook="' + b.id + '">' + coverImg(b, 'cv xs') + '<span class="olbt"><b>' + esc(b.title) + '</b><span class="mute tiny">' + esc(b.author || '') + '</span></span></button></div>' +
    '<div class="oltext" id="oltext"></div>' +
    '<div class="pacts"><button class="btn" data-act="close">Close</button><span id="olpact">' + addBtn(b, hitPart()) + '</span></div>');
  drawPassage(true);
}
const hitPart = () => { const r = P.pass || {}; return { page: r.at ? r.at.page : null, find: r.find }; };
function drawPassage(first){
  const r = P.pass, box = $('#oltext'); if (!r || !box) return;
  let last = null;
  const body = r.parts.map(p => {
    const head = p.chapter !== last ? '<div class="tiny mute olwhere">' + esc(where(p)) + '</div>' : '';
    last = p.chapter;
    return '<div class="olpart' + (p.id === r.hit ? ' hit' : '') + '" data-n="' + p.n + '">' + head + marked(p.text, p.marks).map(l => '<p>' + l + '</p>').join('') + '</div>';
  }).join('');
  box.innerHTML = (r.prev ? '<button class="linkbtn tiny olnear" data-olnear="prev">Earlier</button>' : '') + body +
    (r.next ? '<button class="linkbtn tiny olnear" data-olnear="next">Later</button>' : '');
  if (first) {
    const m = box.querySelector('.olpart.hit mark') || box.querySelector('.olpart.hit');
    if (m) box.scrollTop = Math.max(0, m.offsetTop - box.clientHeight * 0.3);
  }
}
async function near(which, btn){
  const r = P.pass; if (!r || !r[which]) return;
  btn.disabled = true;
  try {
    const more = await api('/api/otherlibrary/passage/' + r[which] + '?before=' + (which === 'prev' ? 2 : 0) + '&after=' + (which === 'next' ? 2 : 0) + '&q=' + encodeURIComponent(r.q));
    const box = $('#oltext'), h0 = box ? box.scrollHeight : 0, t0 = box ? box.scrollTop : 0;
    if (which === 'prev') { r.parts = more.parts.concat(r.parts); r.prev = more.prev; }
    else { r.parts = r.parts.concat(more.parts); r.next = more.next; }
    drawPassage(false);
    if (box && which === 'prev') box.scrollTop = t0 + (box.scrollHeight - h0);      // the words I was reading stay where they were
  } catch(e){ btn.disabled = false; toast(e.message); }
}

/* ---------- Add to my books, then Open ---------- */
async function add(id, force, btn){
  if (btn) { btn.disabled = true; btn.textContent = 'Adding…'; }
  let r, j;
  try {
    r = await fetch('/api/otherlibrary/add', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: +id, force: !!force }) });
    j = await r.json().catch(() => ({}));
  } catch(e){ if (btn) { btn.disabled = false; btn.textContent = 'Add to my books'; } toast(e.message); return; }
  if (r.status === 409) {        // my library has it already (another edition, perhaps)
    const box = btn && btn.parentNode;
    if (box) box.innerHTML = '<a class="btn" href="#book/' + encodeURIComponent(j.book) + '" data-act="close">Open mine</a><button class="btn" data-oladd="' + id + '" data-olforce="1">Add this one too</button>';
    toast(j.detail || 'Already in my books');
    return;
  }
  if (!r.ok) { if (btn) { btn.disabled = false; btn.textContent = 'Add to my books'; } toast(typeof j.detail === 'string' ? j.detail : r.statusText); return; }
  P.adding[id] = j.name;
  toast('Adding');
  follow(+id, j.name);
}
// The import folder takes a few seconds: once Calibre has the book, Open (at the passage) takes Add's place.
async function follow(id, file){
  for (let i = 0; i < 60 && P.adding[id] === file; i++) {
    await new Promise(r => setTimeout(r, i < 5 ? 2000 : 4000));
    let l; try { l = await api('/api/catalog/imports'); } catch(e){ continue; }
    const row = l.done.find(x => x.name === file), held = l.need.find(x => x.name === file);
    if (held) { P.adding[id] = 'held'; break; }
    if (row && row.cal_id) {
      delete P.adding[id];
      const have = 'cal:' + row.cal_id;
      [P.book, P.pass && P.pass.book, ...(P.res ? P.res.books : []), ...P.books].forEach(b => { if (b && b.id === id) b.have = have; });
      break;
    }
  }
  const acts = $('#olacts'); if (acts && P.book && P.book.id === id) acts.innerHTML = addBtn(P.book);
  const pa = $('#olpact'); if (pa && P.pass && P.pass.book.id === id) pa.innerHTML = addBtn(P.pass.book, hitPart());
}

/* ---------- what's pressed ---------- */
document.addEventListener('input', e => {
  if (e.target.id === 'olq') { P.q = e.target.value; runSearch(false); }
  else if (e.target.id === 'olbq' && P.book) { clearTimeout(P.btimer); const v = e.target.value; P.btimer = setTimeout(() => searchBook(P.book.id, v), 380); }
});
document.addEventListener('keydown', e => {
  if (e.key !== 'Enter') return;
  if (e.target.id === 'olq') { e.preventDefault(); P.q = e.target.value; runSearch(true); e.target.blur(); }
  else if (e.target.id === 'olbq' && P.book) { e.preventDefault(); clearTimeout(P.btimer); searchBook(P.book.id, e.target.value); }
});
document.addEventListener('change', e => {
  if (e.target.id === 'olsort') { P.sort = e.target.value; ss.set('sort', P.sort); loadBooks(true); }
});
document.addEventListener('click', e => {
  const t = e.target.closest && e.target.closest('[data-olmode],[data-olbook],[data-olpart],[data-olin],[data-olmore],[data-olmorebooks],[data-oladd],[data-olnear]');
  if (!t) return;
  const d = t.dataset;
  if (d.olmode) {
    P.mode = d.olmode; ss.set('mode', P.mode); P.res = null;
    $$('[data-olmode]').forEach(b => { b.classList.toggle('on', b === t); b.setAttribute('aria-checked', b === t); });
    const r = $('#olres'); if (r) r.innerHTML = '';
    runSearch(true);
  } else if (d.olpart) passageSheet(+d.olpart, d.olq || P.q);
  else if (d.olin) bookSheet(+d.olin, true);
  else if (d.olbook) bookSheet(+d.olbook, !!t.closest('#olres, .olph'));
  else if ('olmore' in d) moreBooks(t);
  else if ('olmorebooks' in d) { t.disabled = true; loadBooks(false); }
  else if (d.oladd) add(d.oladd, d.olforce, t);
  else if (d.olnear) near(d.olnear, t);
});

C.OtherLib = { name, icon: ICON };
})();
