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
const S = { pending: null, doc: null, q: '', find: null, findT: 0, findN: 0 };

// The Torah page's two halves, in its bar.
const tabs = on => '<div class="seg sm sftabs" role="tablist" aria-label="Torah">' + [['week', 'This week', '#torah'], ['lib', 'Library', '#torah/library']]
  .map(t => '<button type="button" role="tab" data-sfgo="' + t[2] + '" class="' + (on === t[0] ? 'on' : '') + '" aria-selected="' + (on === t[0]) + '">' + t[1] + '</button>').join('') + '</div>';

function top(on, extra){
  return '<div class="top"><h1>Torah</h1>' + tabs(on) + '<span class="spacer"></span>' + (extra || '') + '</div>';
}
const crumbs = path => '<nav class="sfcrumbs" aria-label="Library">' + ['<a href="#torah/library">Library</a>'].concat(path.map((p, i) =>
  '<a href="' + libHash(path.slice(0, i + 1).map(x => x.c || x)) + '">' + esc(p.c || p) + '</a>')).join('<span aria-hidden="true">›</span>') + '</nav>';

async function view(args){
  if (args[0] === 'book') return bookView(decodeURIComponent(args.slice(1).join('/')));
  return libView(args.slice(1).map(decodeURIComponent).filter(Boolean));
}

/* ---------- the contents ---------- */
async function libView(path){
  $('#main').innerHTML = top('lib') + '<div class="page sfpage" id="sfpage">' +
    '<div class="sffind"><input class="field" id="sfq" type="search" placeholder="Search Sefaria" aria-label="Search Sefaria" autocomplete="off" enterkeyhint="go" value="' + esc(S.q) + '"></div>' +
    '<div id="sfbody"><span class="mute">Loading…</span></div></div>';
  if (S.q) { runFind(S.q); return; }
  let t;
  try { t = await C.swr('/api/sefaria/toc?path=' + enc(path.join('/'))); }
  catch(e){ const b = $('#sfbody'); if (b) b.innerHTML = '<p class="mute">' + esc(e.message) + '</p>'; return; }
  drawLib(t);
}
function drawLib(t){
  const b = $('#sfbody'); if (!b) return;
  let h = '';
  if (!t.path.length) {
    if (t.recent && t.recent.length) h += '<section class="card"><h2>Recent</h2>' + t.recent.map(r => '<a class="nrow tr sfrow" href="#read/' + enc(r.id) + '"><b>' + esc(r.title) + '</b>' + heSpan(r.he) +
      (r.progress ? '<span class="mute tiny">' + Math.round(r.progress) + '%</span>' : '') + '</a>').join('') + '</section>';
    h += '<div class="sfcats">' + t.items.filter(x => x.c).map(x => '<a class="sfcat" href="' + libHash([x.c]) + '"><b>' + esc(x.c) + '</b>' + heSpan(x.he) + '</a>').join('') + '</div>';
  } else {
    h += crumbs(t.path.slice(0, -1)) + '<h2 class="sfh">' + esc(t.path[t.path.length - 1].c) + heSpan(t.path[t.path.length - 1].he) + '</h2>';
    const here = t.path.map(p => p.c);
    h += '<section class="card sflist">' + t.items.map(x => x.c
      ? '<a class="nrow tr sfrow" href="' + libHash(here.concat(x.c)) + '"><b>' + esc(x.c) + '</b>' + heSpan(x.he) + '<span class="mute tiny">' + x.count + '</span><span class="sfchev" aria-hidden="true">›</span></a>'
      : '<a class="nrow tr sfrow" href="' + bookHash(x.b) + '"><b>' + esc(x.b) + '</b>' + heSpan(x.he) + '</a>').join('') + '</section>';
  }
  h += '<p class="mute tiny">Sefaria</p>';
  b.innerHTML = h;
}

/* ---------- searching ---------- */
function runFind(q){
  S.q = q; clearTimeout(S.findT);
  if (!q.trim()) { S.find = null; const p = C.S.route.slice(2).map(decodeURIComponent); C.swr('/api/sefaria/toc?path=' + enc(p.join('/'))).then(drawLib).catch(() => {}); return; }
  const n = ++S.findN;
  S.findT = setTimeout(async () => {
    try { const r = await api('/api/sefaria/find?q=' + enc(q)); if (n !== S.findN) return; S.find = r; drawFind(r); }
    catch(e){ if (n === S.findN) { const b = $('#sfbody'); if (b) b.innerHTML = '<p class="mute">' + esc(e.message) + '</p>'; } }
  }, 220);
}
function drawFind(r){
  const b = $('#sfbody'); if (!b) return;
  const rows = [];
  if (r.ref) rows.push('<button class="nrow tr sfrow sfgo" data-sfref="' + esc(r.ref) + '"><b>' + esc(r.ref) + '</b><span class="mute tiny">Read</span></button>');
  if (r.book) rows.push('<a class="nrow tr sfrow" href="' + bookHash(r.book) + '"><b>' + esc(r.book) + '</b><span class="sfchev" aria-hidden="true">›</span></a>');
  if (r.go) rows.push('<button class="nrow tr sfrow sfgo" data-sfnode="' + esc(r.go) + '"><b>' + esc(r.go) + '</b><span class="mute tiny">Read</span></button>');
  for (const x of r.hits) {
    if (x.path) rows.push('<a class="nrow tr sfrow" href="' + libHash(x.path) + '"><b>' + esc(x.t) + '</b><span class="mute tiny">' + esc(x.path.join(' › ')) + '</span></a>');
    else if (x.ref !== r.book && x.ref !== r.go) rows.push('<button class="nrow tr sfrow" data-sfnode="' + esc(x.ref) + '"><b' + (isHe(x.t) ? ' lang="he" dir="rtl"' : '') + '>' + esc(x.t) + '</b>' + (x.t !== x.ref ? '<span class="mute tiny">' + esc(x.ref) + '</span>' : '') + '</button>');
  }
  b.innerHTML = rows.length ? '<section class="card sflist">' + rows.join('') + '</section>' : '<p class="mute">Nothing on Sefaria by that name</p>';
}
document.addEventListener('input', e => { if (e.target.id === 'sfq') runFind(e.target.value); });
document.addEventListener('keydown', e => {
  if (e.target.id !== 'sfq' || e.key !== 'Enter') return;
  e.preventDefault();
  const first = $('#sfbody .sfrow'); if (first) first.click();
});

/* ---------- a book ---------- */
async function bookView(title){
  $('#main').innerHTML = top('lib') + '<div class="page sfpage" id="sfpage"><span class="mute">Loading…</span></div>';
  let b;
  try { b = await C.swr('/api/sefaria/book?title=' + enc(title)); }
  catch(e){ $('#sfpage').innerHTML = '<p class="mute">' + esc(e.message) + '</p>'; return; }
  const p = $('#sfpage'); if (!p) return;
  p.innerHTML = crumbs(b.cats) + '<h2 class="sfh sfbook">' + esc(b.title) + heSpan(b.he) + '</h2>' + nodeHTML(b.node, b.read || {}, 0) + '<p class="mute tiny">Sefaria</p>';
}
function nodeHTML(n, read, depth){
  if (n.kids) {
    const inner = n.kids.map(k => nodeHTML(k, read, depth + 1)).join('');
    if (!n.t) return inner;
    return depth <= 1 ? '<section class="card sfnode"><h3>' + esc(n.t) + heSpan(n.he) + '</h3>' + inner + '</section>'
      : '<div class="sfsub"><h4>' + esc(n.t) + heSpan(n.he) + '</h4>' + inner + '</div>';
  }
  if (n.open) {
    const pr = read[n.ref];
    return '<button class="nrow tr sfrow" data-sfref="' + esc(n.ref) + '"><b>' + esc(n.t || n.ref) + '</b>' + heSpan(n.he) + (pr != null ? '<span class="mute tiny">' + (pr ? Math.round(pr) + '%' : '') + '</span>' : '') + '</button>';
  }
  const grid = '<div class="sfsecs" role="list">' + (n.secs || []).map(s => {
    const ref = n.ref + ' ' + s, pr = read[ref];
    return '<button role="listitem" class="sfsec' + (pr != null ? ' read' : '') + (pr >= 95 ? ' done' : '') + '" data-sfref="' + esc(ref) + '" aria-label="' + esc(ref) + '">' + esc(s) + '</button>';
  }).join('') + '</div>';
  if (!n.t) return '<section class="card sfnode">' + (n.name ? '<h3 class="sfname">' + esc(n.name) + '</h3>' : '') + grid + '</section>';
  return depth <= 1 ? '<section class="card sfnode"><h3>' + esc(n.t) + heSpan(n.he) + '</h3>' + grid + '</section>' : '<div class="sfsub"><h4>' + esc(n.t) + heSpan(n.he) + '</h4>' + grid + '</div>';
}

/* ---------- opening a text ---------- */
async function open(ref, how, el){
  if (el) el.disabled = true;
  try {
    const r = await api('/api/sefaria/open?ref=' + enc(ref));
    S.pending = r.at != null ? { id: r.id, at: r.at } : null;
    closePop();
    const h = '#read/' + enc(r.id);
    if (location.hash === h && S.doc && S.doc.id === r.id) { S.pending = null; if (r.at != null) toVerse(r.at); }   // already open: just go to the verse
    else if (how === 'replace') location.replace(h); else location.hash = h;
  } catch(e){ toast(e.message); }
  if (el) el.disabled = false;
}
async function goNode(ref, el){
  if (el) el.disabled = true;
  try {
    const r = await api('/api/sefaria/go?ref=' + enc(ref));
    if (r.book) location.hash = bookHash(r.book);
    else { S.pending = r.at != null ? { id: r.id, at: r.at } : null; location.hash = '#read/' + enc(r.id); }
  } catch(e){ toast(e.message); }
  if (el) el.disabled = false;
}
document.addEventListener('click', e => {
  const t = e.target;
  const g = t.closest('[data-sfgo]'); if (g) { location.hash = g.dataset.sfgo; return; }
  const r = t.closest('[data-sfref]'); if (r) { e.preventDefault(); open(r.dataset.sfref, r.dataset.sfhow, r); return; }
  const n = t.closest('[data-sfnode]'); if (n) { e.preventDefault(); goNode(n.dataset.sfnode, n); return; }
});

/* ---------- in the reader ---------- */
// The reader calls this once a Sefaria doc is on the page: the chapters on either side under the
// text, the versions it's from, and the verse numbers open their connections.
function opened(d){
  S.doc = d; closePop();
  const m = d.sefaria, body = $('#docbody'), art = $('#main .rv .doc'); if (!m || !body || !art) return;
  body.classList.add('sfvn');
  if (!m.parasha) {
    const credit = (m.credit || []).map(c => c.title).filter((x, i, a) => x && a.indexOf(x) === i).join(' · ');
    art.insertAdjacentHTML('beforeend', '<nav class="sfnav" aria-label="Chapters">' +
      (m.prev ? '<button class="btn sm" data-sfref="' + esc(m.prev) + '" data-sfhow="replace">‹ ' + esc(m.prev) + '</button>' : '<span></span>') +
      (m.book ? '<a class="btn sm" href="' + bookHash(m.book) + '">' + esc(m.book) + '</a>' : '') +
      (m.next ? '<button class="btn sm" data-sfref="' + esc(m.next) + '" data-sfhow="replace">' + esc(m.next) + ' ›</button>' : '<span></span>') + '</nav>' +
      (credit ? '<p class="mute tiny sfcredit">Sefaria · ' + esc(credit) + '</p>' : ''));
  }
  const p = S.pending; S.pending = null;
  if (p && p.id === d.id) setTimeout(() => toVerse(p.at), 120);     // after the reader has put you back where you were
}
function toVerse(i){
  const el = $('#docbody [data-i="' + i + '"]'); if (!el) return;
  el.scrollIntoView({ block: 'center' }); el.classList.add('sfat'); setTimeout(() => el.classList.remove('sfat'), 2400);
}
const verseRef = (d, b) => b.ref || (d.sefaria && d.sefaria.book && b.n ? d.sefaria.book + ' ' + b.n : null);

// A verse's connections: the categories, a category's books, then a book's words on this verse.
const P = { ref: null, data: null, cat: null, book: null, rect: null };
function pop(html){
  let p = $('#sfpop');
  if (!p) { p = document.createElement('div'); p.id = 'sfpop'; p.className = 'sfpop'; p.setAttribute('role', 'dialog'); p.setAttribute('aria-label', 'Connections'); document.body.appendChild(p); }
  p.innerHTML = html; p.hidden = false;
  const r = P.rect, w = Math.min(440, window.innerWidth - 16), phone = window.innerWidth <= 600;
  p.style.width = w + 'px';
  if (phone || !r) { p.classList.add('sheet'); p.style.left = ((window.innerWidth - w) / 2) + 'px'; p.style.top = ''; }
  else {
    p.classList.remove('sheet');
    p.style.left = Math.max(8, Math.min(window.innerWidth - w - 8, r.right + 10)) + 'px';
    const hgt = Math.min(p.offsetHeight, window.innerHeight * 0.7);
    p.style.top = Math.max(8, Math.min(window.innerHeight - hgt - 8, r.top - 12)) + 'px';
  }
  return p;
}
function closePop(){ const p = $('#sfpop'); if (p) p.hidden = true; P.ref = null; }
const head = (title, back) => '<div class="sfph">' + (back ? '<button class="ib" data-sfp="' + back + '" aria-label="Back">‹</button>' : '') +
  '<b' + (isHe(title) ? ' lang="he" dir="rtl"' : '') + '>' + esc(title) + '</b><span class="spacer"></span><button class="ib" data-sfp="close" aria-label="Close">×</button></div>';
async function connections(ref, rect){
  Object.assign(P, { ref, data: null, cat: null, book: null, rect });
  pop(head(ref) + '<p class="mute">Loading…</p>');
  try { const r = await api('/api/sefaria/links?ref=' + enc(ref)); if (P.ref !== ref) return; P.data = r; drawCats(); }
  catch(e){ if (P.ref === ref) pop(head(ref) + '<p class="mute">' + esc(e.message) + '</p>'); }
}
function drawCats(){
  const cats = P.data.cats;
  pop(head(P.ref) + (cats.length ? '<div class="sfplist">' + cats.map((c, i) => '<button class="sfprow" data-sfcat="' + i + '"><b>' + esc(c.cat) + '</b><span class="mute tiny">' + c.n + '</span><span class="sfchev" aria-hidden="true">›</span></button>').join('') + '</div>'
    : '<p class="mute">No connections</p>'));
}
function drawBooks(){
  const c = P.data.cats[P.cat];
  pop(head(c.cat, 'cats') + '<div class="sfplist">' + c.books.map((b, i) => '<button class="sfprow" data-sfbook="' + i + '"><b>' + esc(b.t) + '</b>' + heSpan(b.he) + '<span class="mute tiny">' + b.refs.length + '</span><span class="sfchev" aria-hidden="true">›</span></button>').join('') + '</div>');
}
async function drawBook(){
  const b = P.data.cats[P.cat].books[P.book], refs = b.refs.slice(0, 8), key = P.ref + '|' + P.cat + '|' + P.book;
  pop(head(b.t, 'books') + '<p class="mute">Loading…</p>');
  const got = await Promise.all(refs.map(r => api('/api/sefaria/text?ref=' + enc(r[0])).catch(() => null)));
  if (P.ref + '|' + P.cat + '|' + P.book !== key) return;
  const tl = document.body.dataset.tl || 'both';
  pop(head(b.t, 'books') + '<div class="sfptexts">' + got.map((x, i) => {
    if (!x) return '';
    const showHe = x.he && (tl !== 'en' || !x.en), showEn = x.en && (tl !== 'he' || !x.he);
    return '<div class="sfpt"><div class="sfptref"><span class="mute tiny">' + esc(x.ref) + '</span><button class="btn sm" data-sfref="' + esc(refs[i][0]) + '">Open</button></div>' +
      (showHe ? '<p class="sfpthe" lang="he" dir="rtl">' + x.he + '</p>' : '') + (showEn ? '<p class="sfpten">' + x.en + '</p>' : '') + '</div>';
  }).join('') + (b.refs.length > refs.length ? '<p class="mute tiny">' + (b.refs.length - refs.length) + ' more in the text</p>' : '') + '</div>');
}
document.addEventListener('click', e => {
  const t = e.target;
  const vn = t.closest('#docbody.sfvn .verse .vn');
  if (vn && S.doc && C.S.route[0] === 'read') {
    const v = vn.closest('.verse'), b = S.doc.blocks[+v.dataset.i], ref = b && verseRef(S.doc, b);
    if (ref && vn.textContent.trim()) { e.preventDefault(); connections(ref, vn.getBoundingClientRect()); }
    return;
  }
  const a = t.closest('[data-sfp]');
  if (a) { if (a.dataset.sfp === 'close') closePop(); else if (a.dataset.sfp === 'cats') drawCats(); else if (a.dataset.sfp === 'books') drawBooks(); return; }
  const c = t.closest('[data-sfcat]'); if (c && P.data) { P.cat = +c.dataset.sfcat; drawBooks(); return; }
  const bk = t.closest('[data-sfbook]'); if (bk && P.data) { P.book = +bk.dataset.sfbook; drawBook(); return; }
  if (!t.closest('#sfpop')) closePop();
});
document.addEventListener('keydown', e => { if (e.key === 'Escape') closePop(); });
window.addEventListener('hashchange', () => { closePop(); if (!/^#(torah|read)\b/.test(location.hash)) S.q = ''; });   // a search stays while you read what it found

C.Sefaria = { view, tabs, opened };
})();
