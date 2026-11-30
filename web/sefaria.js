/* Sefaria's library (daf/sefaria.py): the Torah page's Library half, a book's chapters, and in the
   reader a verse's connections and the chapters on either side. A chapter opens in the reader as the
   week's parasha does, so highlights, the Notebook and reading time work the same. */
(() => {
const C = window.DafCore, { api, esc, toast, $ } = C;
const enc = encodeURIComponent;
const isHe = s => /[֐-׿]/.test(s || '');
const heSpan = s => s ? '<span class="sfhe" lang="he" dir="rtl">' + esc(s) + '</span>' : '';
const libHash = path => '#torah/library' + path.map(p => '/' + enc(p)).join('');
const bookHash = t => '#torah/book/' + enc(t);
const S = { doc: null, q: '', qAt: '', find: null, findQ: null, findT: 0, findN: 0, enter: null, lastLib: '', scroll: {}, fold: {} };
const libRoute = h => /^#torah\/(library|book)\b/.test(h || '');

// The Torah page's two halves, in its bar. Library goes back to the shelf or book you were on;
// pressed again there, to the Library's first page.
const tabs = on => '<div class="seg sm sftabs" role="tablist" aria-label="Torah">' + [['week', 'This week'], ['lib', 'Library']]
  .map(t => '<button type="button" role="tab" data-sfgo="' + t[0] + '" class="' + (on === t[0] ? 'on' : '') + '" aria-selected="' + (on === t[0]) + '">' + t[1] + '</button>').join('') + '</div>';

function top(on, extra){
  return '<div class="top"><h1>Torah</h1>' + tabs(on) + '<span class="spacer"></span>' + (extra || '') + '</div>';
}
const crumbs = path => '<nav class="sfcrumbs" aria-label="Library">' + ['<a href="#torah/library">Library</a>'].concat(path.map((p, i) =>
  '<a href="' + libHash(path.slice(0, i + 1).map(x => x.c || x)) + '">' + esc(p.c || p) + '</a>')).join('<span aria-hidden="true">›</span>') + '</nav>';

async function view(args){
  S.lastLib = location.hash;
  const want = S.scroll[location.hash] || 0;        // read now: drawing the page scrolls it to the top
  if (args[0] === 'book') await bookView(decodeURIComponent(args.slice(1).join('/')));
  else await libView(args.slice(1).map(decodeURIComponent).filter(Boolean));
  if (want && S.lastLib === location.hash) requestAnimationFrame(() => { $('#main').scrollTop = want; });
}
// Where each shelf and book was scrolled to, so Back (or coming back later) lands there again.
document.addEventListener('scroll', e => { if (e.target.id === 'main' && libRoute(location.hash)) S.scroll[location.hash] = e.target.scrollTop; }, true);

/* ---------- the contents ---------- */
async function libView(path){
  const keep = S.q && S.qAt === location.hash;       // the search you left to read something, or none
  if (!keep) S.q = '';
  $('#main').innerHTML = top('lib') + '<div class="page sfpage" id="sfpage">' +
    '<div class="sffind"><input class="field" id="sfq" type="search" dir="auto" placeholder="Search Sefaria" aria-label="Search Sefaria" autocomplete="off" enterkeyhint="go" value="' + esc(S.q) + '"></div>' +
    '<div id="sfbody"><span class="mute">Loading…</span></div></div>';
  if (keep) { if (S.find && S.findQ === S.q) drawFind(S.find); else runFind(S.q); return; }
  await drawShelf(path);
}
async function drawShelf(path){
  let t;
  try { t = await C.swr('/api/sefaria/toc?path=' + enc(path.join('/'))); }
  catch(e){ const b = $('#sfbody'); if (b) b.innerHTML = crumbs([]) + '<p class="mute">' + esc(e.message) + '</p>'; return; }
  if (!S.q) drawLib(t);
}
const row = (href, label, he, tail, attr) => (href ? '<a class="nrow tr sfrow" href="' + href + '"' : '<button class="nrow tr sfrow"' + (attr || '')) + '>' +
  '<b' + (isHe(label) ? ' lang="he" dir="rtl" class="sfheb"' : '') + '>' + esc(label) + '</b>' + heSpan(he) + '<span class="spacer"></span>' + (tail || '') + (href ? '</a>' : '</button>');
const chev = '<span class="sfchev" aria-hidden="true">›</span>';
function drawLib(t){
  const b = $('#sfbody'); if (!b) return;
  let h = '';
  if (!t.path.length) {
    if (t.recent && t.recent.length) h += '<section class="card sflist sfrecent"><h2>Recent</h2>' + t.recent.map(r =>
      row('#read/' + enc(r.id), r.title, r.he, r.progress ? '<span class="mute tiny">' + Math.round(r.progress) + '%</span>' : '')).join('') + '</section>';
    h += '<div class="sfcats">' + t.items.filter(x => x.c).map(x => '<a class="card sfcat" href="' + libHash([x.c]) + '"><b>' + esc(x.c) + '</b>' + heSpan(x.he) + '</a>').join('') + '</div>';
  } else {
    h += crumbs(t.path.slice(0, -1)) + '<h2 class="sfh">' + esc(t.path[t.path.length - 1].c) + heSpan(t.path[t.path.length - 1].he) + '</h2>';
    const here = t.path.map(p => p.c);
    h += '<section class="card sflist">' + t.items.map(x => x.c ? row(libHash(here.concat(x.c)), x.c, x.he, '<span class="mute tiny">' + x.count + '</span>' + chev)
      : row(bookHash(x.b), x.b, x.he, chev)).join('') + '</section>';
  }
  h += '<p class="mute tiny">Sefaria</p>';
  b.innerHTML = h;
}

/* ---------- searching ---------- */
// What's typed is searched after a pause; Enter opens the first answer to what's in the box, once
// it's here (never an older answer, or the shelf underneath).
function runFind(q){
  S.q = q; S.qAt = location.hash; clearTimeout(S.findT);
  const n = ++S.findN, body = $('#sfbody');
  if (!q.trim()) {
    S.find = S.findQ = S.enter = null; if (body) body.classList.remove('busy');
    drawShelf(C.S.route.slice(2).map(decodeURIComponent).filter(Boolean));
    return;
  }
  if (body) body.classList.add('busy');
  S.findT = setTimeout(async () => {
    try {
      const r = await api('/api/sefaria/find?q=' + enc(q)); if (n !== S.findN) return;
      S.find = r; S.findQ = q; drawFind(r);
      if (S.enter === q) { S.enter = null; const first = $('#sfbody .sfrow'); if (first) first.click(); }
    } catch(e){ if (n === S.findN) { S.enter = null; const b = $('#sfbody'); if (b) b.innerHTML = '<p class="mute">' + esc(e.message) + '</p>'; } }
    finally { const b = $('#sfbody'); if (b && n === S.findN) b.classList.remove('busy'); }
  }, 220);
}
function drawFind(r){
  const b = $('#sfbody'); if (!b) return;
  const rows = [];
  if (r.ref) rows.push(row(null, r.ref, null, '<span class="mute tiny">Read</span>', ' data-sfref="' + esc(r.ref) + '"'));
  if (r.book) rows.push(row(bookHash(r.book), r.book, null, chev));
  if (r.go) rows.push(row(null, r.go, null, chev, ' data-sfnode="' + esc(r.go) + '"'));
  for (const x of r.hits) {
    if (x.path) rows.push(row(libHash(x.path), x.t, null, '<span class="mute tiny sfpath">' + esc(x.path.slice(0, -1).join(' › ')) + '</span>' + chev));
    else if (x.ref !== r.book && x.ref !== r.go) rows.push(row(null, x.t, null, (x.t !== x.ref && !isHe(x.t) ? '<span class="mute tiny sfpath">' + esc(x.ref) + '</span>' : '') + chev, ' data-sfnode="' + esc(x.ref) + '"'));
  }
  b.innerHTML = rows.length ? '<section class="card sflist">' + rows.join('') + '</section>' : '<p class="mute">Nothing on Sefaria by that name</p>';
}
document.addEventListener('input', e => { if (e.target.id === 'sfq') runFind(e.target.value); });
document.addEventListener('keydown', e => {
  if (e.target.id !== 'sfq' || e.key !== 'Enter') return;
  e.preventDefault();
  const q = e.target.value; if (!q.trim()) return;
  if (S.findQ === q && S.find && !$('#sfbody.busy')) { const first = $('#sfbody .sfrow'); if (first) first.click(); }
  else { S.enter = q; if (S.q !== q) runFind(q); }
});

/* ---------- a book ---------- */
async function bookView(title){
  $('#main').innerHTML = top('lib') + '<div class="page sfpage" id="sfpage"><span class="mute">Loading…</span></div>';
  let b;
  try { b = await C.swr('/api/sefaria/book?title=' + enc(title)); }
  catch(e){ const p = $('#sfpage'); if (p) p.innerHTML = crumbs([]) + '<p class="mute">' + esc(e.message) + '</p>'; return; }
  const p = $('#sfpage'); if (!p) return;
  const fold = b.node.kids && b.node.kids.length > 1 && size(b.node) > 80;        // a long book (the Siddur, the Zohar): its parts fold
  p.innerHTML = crumbs(b.cats) + '<h2 class="sfh sfbook">' + esc(b.title) + heSpan(b.he) + '</h2>' + nodeHTML(b.node, b.read || {}, 0, fold && b.title) + '<p class="mute tiny">Sefaria</p>';
}
const size = n => n.kids ? n.kids.reduce((a, k) => a + size(k), 0) : n.open ? 1 : (n.secs || []).length;
// A book's parts, in cards: a part of parts gets a heading, a part with chapters a grid, a part that's
// one text a row; rows in a row of their own share one card.
function nodeHTML(n, read, depth, fold){
  if (n.kids) {
    let inner = '', rows = [];
    const flush = () => { if (rows.length) { inner += depth < 1 || (depth === 1 && !n.t) ? '<section class="card sflist sfnode">' + rows.join('') + '</section>' : '<div class="sfrows">' + rows.join('') + '</div>'; rows = []; } };
    for (const k of n.kids) {
      if (k.open) rows.push(nodeHTML(k, read, depth + 1));
      else { flush(); inner += nodeHTML(k, read, depth + 1, depth === 0 ? fold : null); }
    }
    flush();
    if (!n.t) return inner;
    return card(n, inner, depth, fold);
  }
  if (n.open) {
    const pr = read[n.ref];
    return row(null, n.t || n.ref, n.he, pr != null ? '<span class="mute tiny">' + (pr ? Math.round(pr) + '%' : '·') + '</span>' : '', ' data-sfref="' + esc(n.ref) + '"');
  }
  const secs = n.secs || [], daf = secs.length && secs.every(x => /^\d+[ab]$/.test(x));
  const btn = s => { const ref = n.ref + ' ' + s, pr = read[ref];
    return '<button class="sfsec' + (pr != null ? ' read' : '') + (pr >= 95 ? ' done' : '') + '" data-sfref="' + esc(ref) + '" aria-label="' + esc(ref) + (pr >= 95 ? ', read' : pr != null ? ', opened' : '') + '">' + esc(s) + '</button>'; };
  let grid;
  if (daf) {                                        // a tractate: each daf's two sides together, 7a beside 7b
    const by = new Map();
    for (const s of secs) { const k = parseInt(s, 10); if (!by.has(k)) by.set(k, {}); by.get(k)[s.slice(-1)] = s; }
    grid = '<div class="sfsecs daf">' + [...by.values()].map(d => '<div class="sfdaf">' + (d.a ? btn(d.a) : '<span></span>') + (d.b ? btn(d.b) : '<span></span>') + '</div>').join('') + '</div>';
  } else grid = '<div class="sfsecs">' + secs.map(btn).join('') + '</div>';
  if (!n.t) return '<section class="card sfnode">' + (n.name ? '<h2>' + esc(n.name) + '</h2>' : '') + grid + '</section>';
  return card(n, grid, depth, fold);
}
function card(n, inner, depth, fold){
  const h = esc(n.t) + heSpan(n.he);
  if (depth > 1) return '<div class="sfsub"><h4>' + h + '</h4>' + inner + '</div>';
  if (fold) {
    const open = (S.fold[fold] || []).includes(n.ref);
    return '<details class="card sfnode sffold" data-sffold="' + esc(n.ref) + '"' + (open ? ' open' : '') + '><summary><h3>' + h + '</h3><span class="mute tiny">' + size(n) + '</span><span class="sfchev" aria-hidden="true">›</span></summary>' + inner + '</details>';
  }
  return '<section class="card sfnode"><h3>' + h + '</h3>' + inner + '</section>';
}
document.addEventListener('toggle', e => {
  const d = e.target; if (!d.matches || !d.matches('details[data-sffold]')) return;
  const title = decodeURIComponent((location.hash.split('/')[2] || '')), set = new Set(S.fold[title] || []);
  if (d.open) set.add(d.dataset.sffold); else set.delete(d.dataset.sffold);
  S.fold[title] = [...set];
}, true);

/* ---------- opening a text ---------- */
// A text opens at the verse asked for through the reader's own paragraph link (#read/<id>/p:<i>);
// the chapters before and after take the chapter's place in Back (C.swap), so Back stays the book.
const readHash = r => '#read/' + enc(r.id) + (r.at != null ? '/p:' + r.at : '');
async function open(ref, how, el){
  if (el) { el.disabled = true; el.classList.add('sfbusy'); }
  try {
    const r = await api('/api/sefaria/open?ref=' + enc(ref));
    closePop(true);
    if (how === 'replace') C.swap('#read/' + enc(r.id)); else location.hash = readHash(r);
  } catch(e){ toast(e.message); }
  if (el) { el.disabled = false; el.classList.remove('sfbusy'); }
}
async function goNode(ref, el){
  if (el) { el.disabled = true; el.classList.add('sfbusy'); }
  try {
    const r = await api('/api/sefaria/go?ref=' + enc(ref));
    location.hash = r.book ? bookHash(r.book) : readHash(r);
  } catch(e){ toast(e.message); }
  if (el) { el.disabled = false; el.classList.remove('sfbusy'); }
}
document.addEventListener('click', e => {
  const t = e.target;
  const g = t.closest('[data-sfgo]');
  if (g) { location.hash = g.dataset.sfgo === 'week' ? '#torah' : libRoute(location.hash) || !S.lastLib ? '#torah/library' : S.lastLib; return; }
  const r = t.closest('[data-sfref]'); if (r) { e.preventDefault(); open(r.dataset.sfref, r.dataset.sfhow, r); return; }
  const n = t.closest('[data-sfnode]'); if (n) { e.preventDefault(); goNode(n.dataset.sfnode, n); return; }
});

/* ---------- in the reader ---------- */
// The reader calls this once a Sefaria doc is on the page: the verse numbers open their connections
// (buttons, for the keyboard and TalkBack too), and under the text the chapters on either side, the
// book, and the versions it's from.
const short = r => r && r.length > 26 && r.includes(', ') ? r.split(', ').pop() : r;     // "…, Preparatory Prayers, Netilat Yadayim" → its last part
function opened(d){
  S.doc = d; closePop();
  const m = d.sefaria, body = $('#docbody'), art = $('#main .rv .doc'); if (!m || !body || !art) return;
  body.classList.add('sfvn');
  const he = d.blocks.filter(b => b.t === 'verse' && !b.h).length, both = d.blocks.filter(b => b.t === 'verse' && b.h && b.he).length;
  body.classList.toggle('sfmixed', !!(he && both));          // some verses in English: the Hebrew-only ones keep the Hebrew column
  body.querySelectorAll('.verse > .vn').forEach(vn => {
    const b = d.blocks[+vn.parentNode.dataset.i], ref = b && verseRef(d, b);
    if (!ref || !vn.textContent.trim()) return;
    vn.setAttribute('role', 'button'); vn.tabIndex = 0; vn.setAttribute('aria-label', ref); vn.setAttribute('aria-haspopup', 'dialog');
  });
  if (!m.parasha) {
    const credit = (m.credit || []).map(c => c.title).filter((x, i, a) => x && a.indexOf(x) === i).join(' · ');
    const nav = (ref, dir) => '<button class="btn sm sf' + dir + '" data-sfref="' + esc(ref) + '" data-sfhow="replace" aria-label="' + esc(ref) + '">' +
      (dir === 'prev' ? '‹ ' : '') + '<span>' + esc(short(ref)) + '</span>' + (dir === 'next' ? ' ›' : '') + '</button>';
    art.insertAdjacentHTML('beforeend', '<nav class="sfnav" aria-label="Chapters">' + (m.prev ? nav(m.prev, 'prev') : '<span></span>') +
      (m.book ? '<a class="btn sm sfbookbtn" href="' + bookHash(m.book) + '"><span>' + esc(m.book) + '</span></a>' : '') +
      (m.next ? nav(m.next, 'next') : '<span></span>') + '</nav>' +
      (credit ? '<p class="mute tiny sfcredit">Sefaria · ' + esc(credit) + '</p>' : ''));
  }
}
const verseRef = (d, b) => b.ref || (d.sefaria && d.sefaria.book && b.n ? d.sefaria.book + ' ' + b.n : null);

// A verse's connections, three levels: the categories, a category's books, a book's words on the verse.
// Beside the verse on a tablet (below it, or above when there's no room), a sheet on a phone with the
// verse scrolled above it; it follows the page as it scrolls. Back and Esc go up a level, then close.
const P = { ref: null, data: null, cat: null, book: null, verse: null, level: 0, y: {}, shown: 8, from: null };
const phone = () => window.innerWidth <= 600;
function popEl(){
  let p = $('#sfpop');
  if (!p) { p = document.createElement('div'); p.id = 'sfpop'; p.className = 'sfpop'; p.setAttribute('role', 'dialog'); p.setAttribute('aria-label', 'Connections'); p.tabIndex = -1; p.hidden = true; document.body.appendChild(p); }
  return p;
}
function place(){
  const p = $('#sfpop'); if (!p || p.hidden) return;
  const W = window.innerWidth, H = window.innerHeight, w = Math.min(460, W - 16);
  const v = P.verse && P.verse.isConnected ? P.verse.getBoundingClientRect() : null;
  p.style.width = w + 'px';
  const below = v ? H - v.bottom - 16 : 0, above = v ? v.top - 76 : 0;
  if (phone() || !v || Math.max(below, above) < 220) {
    p.classList.add('sheet'); p.style.left = ((W - w) / 2) + 'px'; p.style.top = ''; p.style.maxHeight = Math.round(H * (phone() ? .56 : .5)) + 'px'; return;
  }
  p.classList.remove('sheet');
  p.style.left = Math.max(8, Math.min(W - w - 8, v.left)) + 'px';
  if (below >= 300 || below >= above) { p.style.maxHeight = Math.min(560, below) + 'px'; p.style.top = (v.bottom + 8) + 'px'; }
  else { const mh = Math.min(560, above); p.style.maxHeight = mh + 'px'; p.style.top = (v.top - 8 - Math.min(p.scrollHeight, mh)) + 'px'; }
}
function show(html, keepY){
  const p = popEl(), first = p.hidden;
  p.innerHTML = html; p.hidden = false; place();
  p.scrollTop = keepY || 0;
  if (first) p.focus({ preventScroll: true });
}
function closePop(going){
  const p = $('#sfpop'); if (!p || p.hidden) return false;
  p.hidden = true; P.ref = null; P.level = 0;
  if (!going && P.from && P.from.isConnected && document.activeElement && p.contains(document.activeElement)) P.from.focus({ preventScroll: true });
  return true;
}
// Back and Esc: up a level, or closed. True when there was something to do.
function back(){
  const p = $('#sfpop'); if (!p || p.hidden) return false;
  if (P.level === 2) drawBooks(); else if (P.level === 1) drawCats(); else closePop();
  return true;
}
const head = (title, sub, up) => '<div class="sfph">' + (up ? '<button class="ib" data-sfp="back" aria-label="Back">‹</button>' : '') +
  '<div class="sfpt1"><b' + (isHe(title) ? ' lang="he" dir="rtl"' : '') + '>' + esc(title) + '</b>' + (sub ? '<span class="mute tiny">' + esc(sub) + '</span>' : '') + '</div>' +
  '<button class="ib" data-sfp="close" aria-label="Close">×</button></div>';
async function connections(ref, verse, from){
  Object.assign(P, { ref, data: null, cat: null, book: null, verse, level: 0, y: {}, from });
  // room for it: the verse near the top (a phone's sheet covers the lower half)
  const main = $('#main'), r = verse.getBoundingClientRect(), H = window.innerHeight;
  if (phone() ? r.top > H * .3 || r.top < 60 : H - r.bottom < 300 && r.height < H * .45) {
    if (C.keepBar) C.keepBar();
    main.scrollTop += r.top - (phone() ? 64 : 96);
  }
  show(head(ref) + '<p class="mute">Loading…</p>');
  try { const d = await api('/api/sefaria/links?ref=' + enc(ref)); if (P.ref !== ref) return; P.data = d; drawCats(); }
  catch(e){ if (P.ref === ref) show(head(ref) + '<p class="mute">' + esc(e.message) + '</p>'); }
}
const prow = (attr, label, he, n) => '<button class="sfprow" ' + attr + '><b>' + esc(label) + '</b>' + heSpan(he) + '<span class="spacer"></span><span class="mute tiny">' + n + '</span><span class="sfchev" aria-hidden="true">›</span></button>';
function remember(){ const p = $('#sfpop'); if (p) P.y[P.level] = p.scrollTop; }
function drawCats(){
  const cats = P.data.cats; P.level = 0;
  show(head(P.ref) + (cats.length ? '<div class="sfplist">' + cats.map((c, i) => prow('data-sfcat="' + i + '"', c.cat, null, c.n)).join('') + '</div>' : '<p class="mute">No connections</p>'), P.y[0]);
}
function drawBooks(){
  const c = P.data.cats[P.cat]; P.level = 1;
  show(head(c.cat, P.ref, true) + '<div class="sfplist">' + c.books.map((b, i) => prow('data-sfbook="' + i + '"', b.t, b.he, b.refs.length)).join('') + '</div>', P.y[1]);
}
async function drawBook(more){
  const b = P.data.cats[P.cat].books[P.book], key = P.ref + '|' + P.cat + '|' + P.book;
  P.level = 2; if (!more) P.shown = 8;
  const refs = b.refs.slice(0, P.shown);
  if (!more) show(head(b.t, P.ref, true) + '<p class="mute">Loading…</p>');
  const got = await Promise.all(refs.map(r => api('/api/sefaria/text?ref=' + enc(r[0])).catch(() => null)));
  if (P.ref + '|' + P.cat + '|' + P.book !== key || P.level !== 2) return;
  const tl = document.body.dataset.tl || 'both', y = more ? ($('#sfpop') || {}).scrollTop : 0;
  show(head(b.t, P.ref, true) + '<div class="sfptexts">' + got.map((x, i) => {
    if (!x) return '';
    const showHe = x.he && (tl !== 'en' || !x.en), showEn = x.en && (tl !== 'he' || !x.he);
    return '<div class="sfpt"><div class="sfptref"><span class="mute tiny">' + esc(x.ref) + '</span><button class="btn sm" data-sfref="' + esc(refs[i][0]) + '">Open</button></div>' +
      (showHe ? '<p class="sfpthe" lang="he" dir="rtl">' + x.he + '</p>' : '') + (showEn ? '<p class="sfpten">' + x.en + '</p>' : '') + '</div>';
  }).join('') + (b.refs.length > refs.length ? '<button class="btn sm sfmore" data-sfmore>' + (b.refs.length - refs.length) + ' more</button>' : '') + '</div>', y);
}
// A verse number: a tap, or Enter or Space on it. Taken before the reader sees the tap (it would open a
// highlight's bar under the sheet when the number is inside one).
function vnFrom(t){ const vn = t.closest && t.closest('#docbody.sfvn .verse > .vn'); return vn && vn.getAttribute('role') === 'button' && S.doc && C.S.route[0] === 'read' ? vn : null; }
function openVn(vn){ const v = vn.parentNode, b = S.doc.blocks[+v.dataset.i], ref = b && verseRef(S.doc, b); if (ref) connections(ref, v, vn); }
document.addEventListener('click', e => {
  const vn = vnFrom(e.target);
  if (vn) { e.preventDefault(); e.stopPropagation(); openVn(vn); }
}, true);
document.addEventListener('click', e => {
  const t = e.target;
  const a = t.closest('[data-sfp]');
  if (a) { if (a.dataset.sfp === 'close') closePop(); else back(); return; }
  const c = t.closest('[data-sfcat]'); if (c && P.data) { remember(); P.cat = +c.dataset.sfcat; P.y[1] = 0; drawBooks(); return; }
  const bk = t.closest('[data-sfbook]'); if (bk && P.data) { remember(); P.book = +bk.dataset.sfbook; drawBook(); return; }
  if (t.closest('[data-sfmore]') && P.data) { P.shown += 8; drawBook(true); return; }
  if (!t.closest('#sfpop') && t.isConnected) closePop();
});
window.addEventListener('keydown', e => {
  const vn = (e.key === 'Enter' || e.key === ' ') && vnFrom(e.target);
  if (vn) { e.preventDefault(); e.stopPropagation(); openVn(vn); return; }
  if (e.key === 'Escape' && back()) { e.preventDefault(); e.stopPropagation(); }     // before focus mode and the reader take Esc
}, true);
document.addEventListener('scroll', e => { if (e.target.id === 'main') place(); }, true);
window.addEventListener('resize', place);
// A search stays while you read what it found and come back; going anywhere else from it leaves it.
window.addEventListener('hashchange', e => {
  closePop(true);
  const to = '#' + (e.newURL.split('#')[1] || ''), from = '#' + (e.oldURL.split('#')[1] || '');
  if (!to.startsWith('#read/') && !(from.startsWith('#read/') && to === S.qAt)) { S.q = ''; S.find = S.findQ = S.enter = null; }
});

C.Sefaria = { view, tabs, opened, back };
})();
