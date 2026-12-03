/* Manga: Komga's library, read in Daf (daf/manga.py). Sources, its other half, is msources.js.
   #manga            every series, and the ones under way
   #manga/<series>   its volumes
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
// A series' volumes, and the bar's search over their names.
async function seriesView(sid){
  const fk = 'manga:' + sid;
  $('#main').innerHTML = '<div class="top"><a class="btn sm" href="#manga">' + C.I.back + '</a><h1>Manga</h1><span class="spacer"></span>' + C.Find.html(fk, 'Search the volumes', vq => {
    $$('.mvols > *').forEach(v => { v.hidden = !C.Find.match(vq, v.textContent); });
    const none = $('.mvols + .findnone'); if (none) none.remove();
    if (vq && !$$('.mvols > :not([hidden])').length) $('.mvols').insertAdjacentHTML('afterend', C.Find.none());
  }) + '</div><div class="page"><span class="mute">Loading…</span></div>';
  let s;
  try { s = await C.swr('/api/manga/series/' + encodeURIComponent(sid)); }
  catch(e){ $('#main .page').innerHTML = '<p class="mute">' + esc(e.message) + '</p>'; return; }
  $('#main .top h1').textContent = s.name;
  let row = b => '<a class="mvol' + (b.completed ? ' done' : '') + '" href="#mread/' + encodeURIComponent(b.id) + '"><img src="' + thumb('b', b.id) + '" alt="" loading="lazy">' +
    '<span class="mvt"><b>' + esc(b.name) + '</b><span class="mute tiny">' + (b.completed ? 'Read' : b.page ? 'Page ' + b.page + ' of ' + b.pages : b.pages + ' pages') + (b.ok ? '' : ' · Komga can’t open this file') + '</span>' +
    (b.page && !b.completed ? '<span class="mbar"><i style="width:' + pct(b.page, b.pages) + '%"></i></span>' : '') + '</span></a>';
  const keep = keeps(), row0 = row;
  if (keep) row = b => '<div class="mvrow">' + row0(b) + '<button class="ib mdl" data-mdl="' + esc(b.id) + '" aria-label="Download for reading without Wi-Fi" title="Download for reading without Wi-Fi">' + DL.get + '</button></div>';
  $('#main .page').innerHTML = '<section class="card mhead"><img src="' + thumb('s', s.id) + '" alt="">' +
    '<div><div class="mute tiny">' + (s.read ? s.read + ' of ' + volWord(s.count) + ' read' : volWord(s.count)) + (s.status && s.status !== 'ONGOING' ? ' · ' + esc(s.status.toLowerCase()) : '') + '</div>' +
    (s.summary ? '<p class="msum">' + esc(s.summary.slice(0, 600)) + (s.summary.length > 600 ? '…' : '') + '</p>' : '') +
    (s.next ? '<a class="btn primary" href="#mread/' + encodeURIComponent(s.next.id) + '">' + (s.next.page ? 'Keep reading ' : 'Read ') + esc(s.next.name) + '</a>' : '') + '</div></section>' +
    '<section class="card"><div class="mvols">' + s.books.map(row).join('') + '</div></section>';
  if (C.Find.q(fk)) $$('.mvols > *').forEach(v => { v.hidden = !C.Find.match(C.Find.q(fk), v.textContent); });
  if (keep) drawDownloads();
}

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
