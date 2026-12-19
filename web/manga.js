/* Manga: Komga's library, read in Daf (daf/manga.py). Sources, its other half, is msources.js.
   #manga            every series, and the ones under way
   #manga/<series>   its volumes, each with a … to mark it read or unread, and Select for several
   #mread/<book>[/<page>]   the reader, full screen: right to left (manga), left to right, or one
                     long strip (webtoons); two pages side by side when the screen is wide.
   Progress goes to Komga as the Kindle's account, so the Kindle and AniList follow; the time
   counts as "Manga in Daf". */
(() => {
const C = window.DafCore, { api, esc, toast, $, $$ } = C;
const M = C.Manga = {};
const thumb = (k, id) => '/api/manga/thumb/' + k + '/' + encodeURIComponent(id);
const store = { get(k, d){ try { const v = localStorage.getItem('daf.manga.' + k); return v == null ? d : JSON.parse(v); } catch(e){ return d; } },
  set(k, v){ try { localStorage.setItem('daf.manga.' + k, JSON.stringify(v)); } catch(e){} } };
const volWord = n => n === 1 ? '1 volume' : n + ' volumes';
const pct = (a, b) => b ? Math.round(100 * a / b) : 0;

/* ---------- the shelf ---------- */
function seriesCard(s){
  const p = s.count ? pct(s.read, s.count) : 0;
  return '<a class="mcard" href="#manga/' + encodeURIComponent(s.id) + '"><span class="mcov"><img src="' + thumb('s', s.id) + '" alt="" loading="lazy"></span>' +
    '<b>' + esc(s.name) + '</b><span class="mute tiny">' + (s.read ? s.read + ' of ' + volWord(s.count) + ' read' : volWord(s.count)) + '</span>' +
    (s.read ? '<span class="mbar"><i style="width:' + p + '%"></i></span>' : '') + '</a>';
}
function continueCard(s){
  const n = s.next, where = n.page ? 'page ' + n.page + ' of ' + n.pages : 'not started';
  return '<a class="mcont" href="#mread/' + encodeURIComponent(n.id) + '"><img src="' + thumb('b', n.id) + '" alt="" loading="lazy">' +
    '<span class="mct"><b>' + esc(s.name) + '</b><span class="mute tiny">' + esc(n.name) + '</span><span class="mute tiny">' + where + '</span>' +
    (n.page ? '<span class="mbar"><i style="width:' + pct(n.page, n.pages) + '%"></i></span>' : '') + '</span></a>';
}
// The search in the bar finds a series by its name, on the page (every series is here already).
let shelf = null;
async function shelfView(){
  $('#main').innerHTML = '<div class="top"><h1>Manga</h1>' + (M.tabs ? M.tabs('manga') : '') + '<span class="spacer"></span>' + C.Find.html('manga', 'Search manga', drawShelf) + '</div><div class="page"><span class="mute">Loading…</span></div>';
  try { shelf = await C.swr('/api/manga'); }
  catch(e){ $('#main .page').innerHTML = '<p class="mute">Komga didn’t answer: ' + esc(e.message) + '</p>'; return; }
  drawShelf();
}
function drawShelf(){
  const r = shelf, page = $('#main .page'); if (!r || !page || C.S.route[0] !== 'manga') return;
  const q = C.Find.q('manga'), F = C.Find;
  const cont = r.continue.filter(s => F.match(q, s.name, s.next && s.next.name)), series = r.series.filter(s => F.match(q, s.name));
  page.innerHTML =
    (cont.length ? '<section class="card"><div class="cardh"><h2>Keep reading</h2></div><div class="mconts">' + cont.map(continueCard).join('') + '</div></section>' : '') +
    (series.length || !q ? '<section class="card"><div class="cardh"><h2>' + (q ? 'Series' : 'All series') + '</h2><span class="mute tiny">' + series.length + '</span></div><div class="mgrid">' + series.map(seriesCard).join('') + '</div></section>' : '') +
    (q && !cont.length && !series.length ? F.none() : '');
}

/* ---------- one series ---------- */
// A series' volumes, and the bar's search over their names. A volume's … marks it read or unread, or
// every one before it read; Select (or holding a volume) chooses several for the bar at the bottom.
const DOTS = '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><circle cx="4.5" cy="10" r="1.6" fill="currentColor"/><circle cx="10" cy="10" r="1.6" fill="currentColor"/><circle cx="15.5" cy="10" r="1.6" fill="currentColor"/></svg>';
let cur = null;                  // the series on the page
const findVols = vq => {
  $$('.mvols > *').forEach(v => { v.hidden = !C.Find.match(vq, v.textContent); });
  const none = $('.mvols + .findnone'); if (none) none.remove();
  if (vq && !$$('.mvols > :not([hidden])').length) $('.mvols').insertAdjacentHTML('afterend', C.Find.none());
  PK.paint();
};
async function seriesView(sid){
  const fk = 'manga:' + sid;
  cur = null;
  $('#main').innerHTML = '<div class="top"><a class="btn sm" href="#manga">' + C.I.back + '</a><h1>Manga</h1><span class="spacer"></span>' + C.Find.html(fk, 'Search the volumes', findVols) +
    '<button class="ib" data-mv="smore" aria-label="More" title="More">' + DOTS + '</button></div><div class="page"><span class="mute">Loading…</span></div>';
  let s;
  try { s = await C.swr('/api/manga/series/' + encodeURIComponent(sid)); }
  catch(e){ $('#main .page').innerHTML = '<p class="mute">' + esc(e.message) + '</p>'; return; }
  if (C.S.route[0] !== 'manga' || decodeURIComponent(C.S.route[1] || '') !== sid) return;
  drawSeries(s);
}
function volRow(b){
  const keep = keeps();
  return '<div class="mvrow' + (PK.has(b.id) ? ' picked' : '') + '" data-pk="' + esc(b.id) + '"><span class="pick" aria-hidden="true"></span>' +
    '<a class="mvol' + (b.completed ? ' done' : '') + '" href="#mread/' + encodeURIComponent(b.id) + '"><img src="' + thumb('b', b.id) + '" alt="" loading="lazy">' +
    '<span class="mvt"><b>' + esc(b.name) + '</b><span class="mute tiny">' + (b.completed ? 'Read' : b.page ? 'Page ' + b.page + ' of ' + b.pages : b.pages + ' pages') + (b.ok ? '' : ' · Komga can’t open this file') + '</span>' +
    (b.page && !b.completed ? '<span class="mbar"><i style="width:' + pct(b.page, b.pages) + '%"></i></span>' : '') + '</span></a>' +
    (keep ? '<button class="ib mdl" data-mdl="' + esc(b.id) + '" aria-label="Download for reading without Wi-Fi" title="Download for reading without Wi-Fi">' + DL.get + '</button>' : '') +
    '<button class="ib mvmore" data-mv="vmore" data-id="' + esc(b.id) + '" aria-label="More" title="More">' + DOTS + '</button></div>';
}
function drawSeries(s){
  cur = s;
  const fk = 'manga:' + s.id;
  $('#main .top h1').textContent = s.name;
  PK.use('manga:' + s.id, LIB);
  $('#main .page').innerHTML = '<section class="card mhead"><img src="' + thumb('s', s.id) + '" alt="">' +
    '<div><div class="mute tiny">' + (s.read ? s.read + ' of ' + volWord(s.count) + ' read' : volWord(s.count)) + (s.status && s.status !== 'ONGOING' ? ' · ' + esc(s.status.toLowerCase()) : '') + '</div>' +
    (s.summary ? '<p class="msum">' + esc(s.summary.slice(0, 600)) + (s.summary.length > 600 ? '…' : '') + '</p>' : '') +
    (s.next ? '<a class="btn primary" href="#mread/' + encodeURIComponent(s.next.id) + '">' + (s.next.page ? 'Keep reading ' : 'Read ') + esc(s.next.name) + '</a>' : '') + '</div></section>' +
    '<section class="card"><div class="cardh"><h2>Volumes</h2><span class="spacer"></span>' + PK.button() + '</div>' +
    '<div class="mvols">' + s.books.map(volRow).join('') + '</div>' + PK.bar() + '</section>';
  if (C.Find.q(fk)) findVols(C.Find.q(fk)); else PK.paint();
  if (keeps()) drawDownloads();
}
// Marked read or unread: Komga hears it, and the page (and swr's copy of it) comes back as it now is.
async function markVols(ids, read){
  const s = cur; if (!s || !ids.length) return;
  await api('/api/manga/read', { method: 'POST', body: JSON.stringify({ ids, read }) });
  const path = '/api/manga/series/' + encodeURIComponent(s.id), d = await api(path);
  C.swrPut(path, d);
  if (cur && cur.id === s.id && C.S.route[0] === 'manga') drawSeries(d);
}
const LIB = {
  acts(ids){
    const bs = ids.map(id => cur && cur.books.find(b => b.id === id)).filter(Boolean);
    return [bs.some(b => !b.completed) && ['read', 'Mark read', true], bs.some(b => b.completed || b.page) && ['unread', 'Mark unread']].filter(Boolean);
  },
  run: (act, ids) => markVols(ids, act === 'read'),
};
window.addEventListener('daf-fresh', e => {
  if (cur && !PK.on && e.detail.path === '/api/manga/series/' + encodeURIComponent(cur.id) && C.S.route[0] === 'manga') drawSeries(e.detail.data);
});
document.addEventListener('click', async e => {
  const t = e.target.closest && e.target.closest('[data-mv]'); if (!t || !cur) return;
  e.preventDefault();
  const s = cur, bs = s.books;
  const go = (ids, read) => markVols(ids, read).catch(err => toast(err.message));
  if (t.dataset.mv === 'vmore') {
    const b = bs.find(x => x.id === t.dataset.id); if (!b) return;
    const before = bs.slice(0, bs.indexOf(b)).filter(x => !x.completed).map(x => x.id);
    M.menu(t, [['Select', () => PK.start(b.id)], '-',
      !b.completed && ['Mark read', () => go([b.id], true)],
      (b.completed || b.page) && ['Mark unread', () => go([b.id], false)],
      before.length && ['Mark the ones before read', () => go(before, true)]]);
  }
  else if (t.dataset.mv === 'smore') {
    const unread = bs.filter(x => !x.completed).map(x => x.id), read = bs.filter(x => x.completed || x.page).map(x => x.id);
    M.menu(t, [['Select', () => PK.start()],
      (unread.length || read.length) && '-',
      unread.length && ['Mark all read', () => go(unread, true)],
      read.length && ['Mark all unread', () => { if (confirm('Mark every volume unread?')) go(read, false); }]]);
  }
});

/* ---------- a small menu by a button: [label, fn] items, '-' between groups, false ones left out ---------- */
M.menu = (at, items) => {
  items = items.filter(Boolean).filter((x, i, a) => x !== '-' || (i > 0 && i < a.length - 1 && a[i - 1] !== '-'));
  const p = $('#pop'), r = at.getBoundingClientRect();
  M.menu.items = items;
  p.innerHTML = '<div class="menu">' + items.map((x, i) => x === '-' ? '<hr>' : '<button data-mmenu="' + i + '">' + esc(x[0]) + '</button>').join('') + '</div>';
  p.hidden = false; p.style.right = 'auto'; p.style.bottom = 'auto';
  p.style.left = Math.max(8, Math.min(r.right - p.offsetWidth, innerWidth - p.offsetWidth - 8)) + 'px';
  p.style.top = Math.max(8, Math.min(r.bottom + 6, innerHeight - p.offsetHeight - 8)) + 'px';
};
document.addEventListener('click', e => {
  const b = e.target.closest && e.target.closest('[data-mmenu]'); if (!b) return;
  $('#pop').hidden = true;
  const x = (M.menu.items || [])[+b.dataset.mmenu]; if (x && x[1]) x[1]();
});

/* ---------- choosing several: a series' volumes here, a source's chapters in msources.js ---------- */
// As in Suwayomi: Select, or holding a row, starts it; a tap takes a row or leaves it; holding another
// row, or a shift-click, takes every row between it and the last one taken; the bar at the bottom
// acts on them. A page hands over ctx = { acts(ids) -> [[act, label, primary]], run(act, ids) }.
const PK = M.pick = { on: false, ids: new Set(), anchor: null, key: null, ctx: null, ate: 0 };
PK.has = id => PK.on && PK.ids.has(String(id));
PK.use = (key, ctx) => { if (PK.key !== key) { PK.on = false; PK.ids.clear(); PK.anchor = null; } PK.key = key; PK.ctx = ctx; };
PK.button = () => '<button class="btn sm' + (PK.on ? ' on' : '') + '" data-mpk="mode">' + (PK.on ? 'Done' : 'Select') + '</button>';
PK.bar = () => '<div class="bulkbar mpkbar" id="mpkbar" hidden></div>';
const shown = () => $$('.mvols .mvrow[data-pk]').filter(r => !r.hidden).map(r => r.dataset.pk);
PK.start = id => { PK.on = true; if (id != null) { PK.ids.add(String(id)); PK.anchor = String(id); } PK.paint(); };
PK.stop = () => { PK.on = false; PK.ids.clear(); PK.anchor = null; PK.paint(); };
PK.toggle = (id, range) => {
  id = String(id);
  const rows = shown(), i = rows.indexOf(PK.anchor), j = rows.indexOf(id);
  if (range && i >= 0 && j >= 0) rows.slice(Math.min(i, j), Math.max(i, j) + 1).forEach(x => PK.ids.add(x));
  else if (PK.ids.has(id)) PK.ids.delete(id);
  else PK.ids.add(id);
  PK.anchor = id; PK.paint();
};
PK.paint = () => {
  const list = $('.mvols'); if (!list) return;
  list.classList.toggle('picking', PK.on);
  $$('.mvols .mvrow[data-pk]').forEach(r => r.classList.toggle('picked', PK.has(r.dataset.pk)));
  $$('[data-mpk="mode"]').forEach(b => { b.textContent = PK.on ? 'Done' : 'Select'; b.classList.toggle('on', PK.on); });
  const bar = $('#mpkbar'); if (!bar) return;
  if (!PK.on) { bar.hidden = true; bar.innerHTML = ''; return; }
  const ids = [...PK.ids], all = shown(), acts = ids.length && PK.ctx ? PK.ctx.acts(ids) : [];
  bar.innerHTML = '<b>' + ids.length + ' selected</b><span class="spacer"></span>' +
    acts.map(a => '<button class="btn sm' + (a[2] ? ' primary' : '') + '" data-mpk="' + a[0] + '">' + esc(a[1]) + '</button>').join('') +
    (all.some(x => !PK.ids.has(x)) ? '<button class="btn sm" data-mpk="all">Select all</button>' : '') + '<button class="btn sm" data-mpk="none">Clear</button>';
  bar.hidden = false;
};
const buzz = kind => { try { if (window.dafShell && dafShell.can && dafShell.can('haptic')) dafShell.haptic(kind).catch(() => {}); } catch(e){} };
document.addEventListener('click', async e => {
  const t = e.target.closest && e.target.closest('[data-mpk]'); if (!t) return;
  e.preventDefault();
  const a = t.dataset.mpk;
  if (a === 'mode') return PK.on ? PK.stop() : PK.start();
  if (a === 'none') return PK.stop();
  if (a === 'all') { shown().forEach(x => PK.ids.add(x)); return PK.paint(); }
  const ids = [...PK.ids]; if (!ids.length || !PK.ctx) return;
  $$('#mpkbar button').forEach(b => { b.disabled = true; });
  try { await PK.ctx.run(a, ids); PK.stop(); }
  catch(err){ toast(err.message); PK.paint(); }
});
// While choosing, a tap on a row takes it (or leaves it) instead of opening it; a shift-click takes the
// rows between; ⌘- or Ctrl-click starts choosing. A hold has just chosen: its click goes nowhere.
document.addEventListener('click', e => {
  const row = e.target.closest && e.target.closest('.mvols .mvrow[data-pk]'); if (!row) return;
  if (Date.now() - PK.ate < 450) { e.preventDefault(); e.stopPropagation(); return; }
  if (!PK.on && !(e.target.closest('a.mvol') && (e.shiftKey || e.metaKey || e.ctrlKey))) return;
  e.preventDefault(); e.stopPropagation();
  if (!PK.on) return PK.start(row.dataset.pk);
  PK.toggle(row.dataset.pk, e.shiftKey);
}, true);
const HOLD = { row: null };
document.addEventListener('pointerdown', e => {
  if (e.pointerType !== 'touch') return;
  const row = e.target.closest && e.target.closest('.mvols .mvrow[data-pk]'); if (!row || e.target.closest('.ib')) return;
  Object.assign(HOLD, { row, x: e.clientX, y: e.clientY, id: e.pointerId });
  clearTimeout(HOLD.t);
  HOLD.t = setTimeout(() => {
    if (HOLD.row !== row) return;
    HOLD.row = null; PK.ate = Date.now(); buzz('long');
    if (!PK.on) PK.start(row.dataset.pk); else PK.toggle(row.dataset.pk, true);
  }, 520);
}, { passive: true });
document.addEventListener('pointermove', e => {
  if (HOLD.row && e.pointerId === HOLD.id && Math.hypot(e.clientX - HOLD.x, e.clientY - HOLD.y) > 10) { HOLD.row = null; clearTimeout(HOLD.t); }
}, { passive: true });
['pointerup', 'pointercancel'].forEach(k => document.addEventListener(k, () => { HOLD.row = null; clearTimeout(HOLD.t); }, { passive: true }));
// A right-click on a row opens its …; a finger's long press is the hold above, not the browser's menu.
document.addEventListener('contextmenu', e => {
  const row = e.target.closest && e.target.closest('.mvols .mvrow[data-pk]'); if (!row) return;
  e.preventDefault();
  if (matchMedia('(pointer:coarse)').matches || PK.on) return;
  const m = row.querySelector('.mvmore'); if (m) m.click();
});
document.addEventListener('keydown', e => { if (e.key === 'Escape' && PK.on && $('#pop').hidden && $('.mvols')) PK.stop(); });

/* ---------- downloads, in the Android app: a volume kept on the device, for reading with no Wi-Fi ---------- */
// The app (Offline.java) fetches every page at the size this screen's reader asks for and answers
// the reader from its copy; the page and reading time made offline wait in app.js's outbox.
const keeps = () => !!(window.dafShell && dafShell.can && dafShell.can('offline'));
const DL = {
  get: '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 3.5v9M6 9l4 4 4-4M4 16.5h12" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  done: '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true"><path d="M4.5 10.5l3.5 3.5 7.5-8" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>',
};
let dlT = 0;
async function drawDownloads(){
  clearTimeout(dlT);
  if (!keeps() || !$('[data-mdl]')) return;
  let l; try { l = await dafShell.offline({ op: 'list' }); } catch(e){ return; }
  const have = new Map((l.manga || []).map(x => [x.id, x]));
  let busy = false;
  $$('[data-mdl]').forEach(b => {
    const x = have.get(b.dataset.mdl), st = x ? x.state : '';
    b.dataset.state = st;
    if (st === 'done') { b.innerHTML = DL.done; b.title = 'On this device · ' + Math.round(x.bytes / 1048576) + ' MB. Tap to remove it.'; }
    else if (st === 'loading' || st === 'waiting') { busy = true; b.innerHTML = '<span class="mdlp">' + (x.total ? Math.floor(100 * x.done / x.total) : 0) + '%</span>'; b.title = 'Downloading'; }
    else if (st === 'failed') { b.innerHTML = DL.get; b.title = 'It stopped: ' + (x.error || 'no answer') + '. Tap to carry on.'; b.classList.add('mdlbad'); }
    else { b.innerHTML = DL.get; b.title = 'Download for reading without Wi-Fi'; b.classList.remove('mdlbad'); }
  });
  if (busy) dlT = setTimeout(drawDownloads, 1500);
}
document.addEventListener('click', async e => {
  const b = e.target.closest && e.target.closest('[data-mdl]'); if (!b) return;
  e.preventDefault(); e.stopPropagation();
  const id = b.dataset.mdl, st = b.dataset.state;
  if (st === 'loading' || st === 'waiting') return;
  if (st === 'done' && !confirm('Remove this volume from the device?')) return;
  try {
    await dafShell.offline({ op: 'manga', id, on: st !== 'done', size: M.downloadSize() });
    toast(st === 'done' ? 'Removed from this device' : 'Downloading');
  } catch(err){ toast(err.message); }
  drawDownloads();
});
C.views.manga = args => {
  const sid = args && args[0] ? decodeURIComponent(args[0]) : null;
  if (sid && sid.startsWith('src-')) { location.replace('#msrc/m/' + sid.slice(4)); return; }   // a series from a source (msources.js)
  return sid ? seriesView(sid) : shelfView();
};

/* The reader is web/mreader.js. */
})();
