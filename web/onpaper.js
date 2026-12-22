/* Books on paper (paperbooks.py, /api/onpaper): the copies on my shelves, the ones I'm reading now and
   where I stopped in each.

   Log paper opens a sheet that starts from those books: tap one, give the pages (from where I started
   to where I stopped) or the minutes, a note, and Log it. The line goes into the vault's reading log
   with the book and the pages on it (sources/paper.py), and the book's next sitting starts where this
   one stopped. Minutes left out come from the pages at my own pace on paper.

   On paper (#onpaper, a place for the sidebar): Reading, then the rest of the paper copies. A book's
   page has Paper copy, and with it Reading on paper and Log paper. All books has a Paper button.
   C.OnPaper.log(id?), .section(r), .bookButtons(b), .bookLine(b) */
(() => {
'use strict';
const C = window.DafCore, { api, esc, toast, $, $$ } = C;
const P = { list: null, pace: 2, pick: null, picked: null, minTyped: false, found: [], timer: 0 };
const MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December'];
const CHECK = '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 10.5l3.5 3.5 7.5-8"/></svg>';
const BOOK = '<svg width="18" height="18" viewBox="0 0 20 20" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><path d="M10 5.5C8.4 4.3 6.2 3.8 3.5 4v11c2.7-.2 4.9.3 6.5 1.5 1.6-1.2 3.8-1.7 6.5-1.5V4c-2.7-.2-4.9.3-6.5 1.5z"/><path d="M10 5.5v11"/></svg>';
C.icons = Object.assign(C.icons || {}, { onpaper: BOOK });

const dayOf = s => { const [y, m, d] = String(s).split('-').map(Number); return new Date(y, m - 1, d); };
const iso = d => d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
const where = p => !p ? '' : p.page != null ? 'p. ' + p.page + (p.total ? ' of ' + p.total : '') : p.total ? p.total + ' pages' : '';
const pct = p => p && p.page != null && p.total ? Math.min(100, Math.round(p.page / p.total * 100)) : null;

async function fetchList(){
  try { const r = await api('/api/onpaper'); P.list = r; P.pace = r.pace || 2; } catch(e){ P.list = P.list || { reading: [], shelf: [] }; }
  return P.list;
}
const all = () => P.list ? P.list.reading.concat(P.list.shelf) : [];
const redraw = () => window.dispatchEvent(new HashChangeEvent('hashchange'));      // the page I'm on, drawn again
const byId = id => all().find(b => b.id === id) || (P.picked && P.picked.id === id ? P.picked : null);

/* ---------- the sheet ---------- */
async function log(id){
  const S = C.S, d = S.data;
  const sat = (() => { const t = d ? dayOf(d.today) : new Date(); const back = (t.getDay() + 1) % 7; const s = new Date(t); s.setDate(t.getDate() - back); return s; })();
  const def = d && d.shabbat && new Date().getDay() === 6 ? 'shabbat' : 'today';
  P.pick = id || null; P.minTyped = false; P.found = [];
  $('#scrim').hidden = false; const m = $('#modal'); m.hidden = false; m.classList.add('plog');
  m.innerHTML = '<h2>Log paper</h2><div class="pbooks" id="pbooks" role="radiogroup" aria-label="Book"><span class="mute tiny">Loading…</span></div>' +
    '<div class="pfind" id="pfindbox" hidden><input class="field" id="pfind" type="search" placeholder="Search books" autocomplete="off" aria-label="Search books"><div class="pfound" id="pfound"></div></div>' +
    '<div class="prange"><label><span class="mute tiny">From page</span><input class="field" id="pfrom" type="number" inputmode="numeric" min="0" max="9999"></label>' +
    '<label><span class="mute tiny">To page</span><input class="field" id="pto" type="number" inputmode="numeric" min="0" max="9999"></label><span class="tiny mute" id="ppages"></span></div>' +
    '<label for="pmin" class="mute tiny">Minutes</label><div class="pminrow"><input class="field" id="pmin" type="number" inputmode="numeric" min="1" max="720" value="30">' +
    '<div class="quick">' + [15,30,45,60,90].map(n => '<button class="btn sm" type="button" data-pmin="' + n + '">' + n + '</button>').join('') + '</div></div>' +
    '<span class="mute tiny">Which day</span><div class="seg" role="radiogroup">' + [['today','Today'],['yesterday','Yesterday'],['shabbat','Shabbat, ' + MONTHS[sat.getMonth()] + ' ' + sat.getDate()]].map(x => '<button type="button" role="radio" data-day="' + x[0] + '" class="' + (x[0] === def ? 'on' : '') + '" aria-checked="' + (x[0] === def) + '">' + esc(x[1]) + '</button>').join('') + '</div>' +
    '<label for="pnote" class="mute tiny">Note</label><input class="field" id="pnote">' +
    '<div class="pacts"><button class="btn" data-act="close">Cancel</button><button class="btn primary" data-act="savepaper">Log it</button></div>';
  if (!P.list) await fetchList(); else fetchList().then(() => { if ($('#pbooks')) drawChips(); });
  if (id && !byId(id)) { try { const b = await api('/api/books/' + encodeURIComponent(id)); P.picked = { id: b.id, title: b.title, author: b.author, has_cover: b.has_cover, paper: b.paper }; } catch(e){ P.pick = null; } }
  if (!$('#pbooks')) return;
  if (!P.pick && P.list.reading.length === 1) P.pick = P.list.reading[0].id;
  drawChips(); pickBook(P.pick, true);
  const f = !P.pick ? $('#pmin') : $('#pfrom').value === '' ? $('#pfrom') : $('#pto'); if (f) { f.focus(); if (f.select) f.select(); }
}
function chip(b, on){
  return '<button type="button" role="radio" class="pchip' + (on ? ' on' : '') + '" aria-checked="' + !!on + '" data-pbook="' + esc(b.id) + '">' + C.cover(b, 'cv xs') +
    '<span><b>' + esc(C.shortTitle(b.title)) + '</b>' + (where(b.paper) ? '<span class="tiny mute">' + esc(where(b.paper)) + '</span>' : '') + '</span></button>';
}
function drawChips(){
  const box = $('#pbooks'); if (!box) return;
  const reading = (P.list && P.list.reading) || [];
  const list = reading.slice();
  const extra = P.pick && !list.some(b => b.id === P.pick) ? byId(P.pick) : null;
  if (extra) list.unshift(extra);
  box.innerHTML = list.map(b => chip(b, b.id === P.pick)).join('') +
    '<button type="button" class="pchip plain" data-pother aria-expanded="' + !$('#pfindbox').hidden + '">' + BOOK + '<span><b>Another book</b></span></button>' +
    '<button type="button" role="radio" class="pchip plain' + (!P.pick ? ' on' : '') + '" aria-checked="' + !P.pick + '" data-pbook=""><span><b>No book</b></span></button>';
}
function pickBook(id, first){
  P.pick = id || null;
  $$('#pbooks [data-pbook]').forEach(x => { const on = (x.dataset.pbook || null) === P.pick; x.classList.toggle('on', on); x.setAttribute('aria-checked', on); });
  const b = P.pick ? byId(P.pick) : null, from = $('#pfrom'), to = $('#pto');
  if (from && (first || !from.dataset.typed)) { from.value = b && b.paper && b.paper.page != null ? b.paper.page : ''; delete from.dataset.typed; }
  if (to && !first) to.value = '';
  pagesChanged();
}
function pagesChanged(){
  const a = parseInt(($('#pfrom') || {}).value, 10), z = parseInt(($('#pto') || {}).value, 10), out = $('#ppages');
  const n = a >= 0 && z >= a ? z - a : null;
  if (out) out.textContent = n != null && $('#pto').value !== '' ? n + (n === 1 ? ' page' : ' pages') : '';
  if (n && !P.minTyped && $('#pmin')) $('#pmin').value = Math.max(1, Math.min(720, Math.round(n * P.pace)));
}
async function find(q){
  const box = $('#pfound'); if (!box) return;
  if (!q.trim()) { box.innerHTML = ''; return; }
  let r; try { r = await api('/api/books/search?q=' + encodeURIComponent(q)); } catch(e){ return; }
  if (($('#pfind') || {}).value !== q) return;
  P.found = r.books.slice(0, 8);
  box.innerHTML = P.found.length ? P.found.map(b => '<button type="button" class="pfrow" data-pfound="' + esc(b.id) + '">' + C.cover(b, 'cv xs') + '<span><b>' + esc(C.shortTitle(b.title)) + '</b><span class="tiny mute">' + esc(b.author || '') + '</span></span></button>').join('')
    : '<span class="mute tiny">Nothing by that name</span>';
}
async function save(btn){
  const minutesRaw = ($('#pmin').value || '').trim(), a = $('#pfrom').value.trim(), z = $('#pto').value.trim();
  const day = ($('#modal .seg .on') || {}).dataset, note = $('#pnote').value.trim();
  if ((a === '') !== (z === '')) { toast(a === '' ? 'From which page?' : 'To which page?'); return; }
  const body = { note };
  if (a !== '') {
    const fa = parseInt(a, 10), fz = parseInt(z, 10);
    if (!(fa >= 0 && fz >= fa && fz <= 9999)) { toast('The last page should come after the first'); return; }
    body.from = fa; body.to = fz;
  }
  const minutes = parseInt(minutesRaw, 10);
  if (minutesRaw !== '' && !(minutes >= 1 && minutes <= 720)) { toast('Minutes should be between 1 and 720'); return; }
  if (minutesRaw === '' && body.from == null) { toast('Minutes or pages'); return; }
  if (minutesRaw !== '') body.minutes = minutes;
  if (P.pick) body.book = P.pick;
  if (day && day.day === 'shabbat') { body.shabbat = true; if (!note) body.note = 'Shabbat'; }
  if (day && day.day === 'yesterday') { const t = dayOf(C.S.data.today); t.setDate(t.getDate() - 1); body.date = iso(t); }
  btn.disabled = true;
  let r;
  try { r = await api('/api/paper', { method:'POST', body:JSON.stringify(body) }); }
  catch(e){ btn.disabled = false; toast(e.message || 'Couldn’t log that'); return; }
  C.closeModal();
  const mins = r.minutes || body.minutes;
  toast('Logged ' + [mins ? mins + ' min' : '', body.from != null ? 'p. ' + body.from + '–' + body.to : ''].filter(Boolean).join(' · ') + (r.date ? ' for ' + C.shortDate(r.date) : ''));
  P.list = null;
  await C.load();
  if (['onpaper', 'book', 'books'].includes(C.S.route[0])) redraw();
}

document.addEventListener('click', e => {
  const m = $('#modal'); if (!m || m.hidden || !m.classList.contains('plog')) return;
  const t = e.target;
  const pb = t.closest('[data-pbook]'); if (pb) { pickBook(pb.dataset.pbook || null); const f = P.pick && ($('#pfrom').value === '' ? $('#pfrom') : $('#pto')); if (f) f.focus(); return; }
  if (t.closest('[data-pother]')) { const box = $('#pfindbox'); box.hidden = !box.hidden; t.closest('[data-pother]').setAttribute('aria-expanded', !box.hidden); if (!box.hidden) $('#pfind').focus(); return; }
  const pf = t.closest('[data-pfound]');
  if (pf) {
    const b = P.found.find(x => x.id === pf.dataset.pfound); if (!b) return;
    const known = byId(b.id);
    P.picked = known || { id: b.id, title: b.title, author: b.author, has_cover: b.has_cover, paper: null };
    $('#pfindbox').hidden = true; $('#pfind').value = ''; $('#pfound').innerHTML = '';
    P.pick = b.id; drawChips(); pickBook(b.id, true); ($('#pfrom').value === '' ? $('#pfrom') : $('#pto')).focus(); return;
  }
  const q = t.closest('[data-pmin]'); if (q) { $('#pmin').value = q.dataset.pmin; P.minTyped = true; return; }
  const dd = t.closest('#modal .seg [data-day]'); if (dd) { $$('#modal .seg [data-day]').forEach(x => { x.classList.toggle('on', x === dd); x.setAttribute('aria-checked', x === dd); }); return; }
  const sv = t.closest('[data-act="savepaper"]'); if (sv) { e.stopImmediatePropagation(); save(sv); }
}, true);
document.addEventListener('input', e => {
  const m = $('#modal'); if (!m || m.hidden || !m.classList.contains('plog')) return;
  if (e.target.id === 'pfrom' || e.target.id === 'pto') { if (e.target.id === 'pfrom') e.target.dataset.typed = '1'; pagesChanged(); }
  else if (e.target.id === 'pmin') P.minTyped = e.target.value !== '';
  else if (e.target.id === 'pfind') { clearTimeout(P.timer); const q = e.target.value; P.timer = setTimeout(() => find(q), 200); }
});

/* ---------- On paper (#onpaper) ---------- */
function card(b){
  const p = b.paper || {}, f = pct(p);
  return '<div class="pcard">' + C.bookRow(Object.assign({}, b, { progress: null, audio_note: null }), '<span class="tiny mute">' + [where(p), p.last_day ? 'last ' + C.shortDate(p.last_day) : ''].filter(Boolean).map(esc).join(' · ') + '</span>' + (f != null ? '<span class="tiny mute">' + C.bar(f) + ' ' + f + '%</span>' : '')) +
    '<span class="rowacts"><button class="btn sm primary" data-plog="' + esc(b.id) + '">Log</button>' +
    (p.reading ? '<button class="btn sm" data-pdone="' + esc(b.id) + '">Finished</button>' : '') + '</span></div>';
}
function shelfCell(b){
  return '<div class="pshelf">' + '<a class="libcard" href="#book/' + encodeURIComponent(b.id) + '" title="' + esc(b.title) + '">' + C.cover(b, 'cv lib') + '<b>' + esc(C.shortTitle(b.title)) + '</b><span class="mute tiny">' + esc(b.author || '') + '</span>' +
    (b.paper && b.paper.finished ? '<span class="tiny mute">Finished</span>' : where(b.paper) ? '<span class="tiny mute">' + esc(where(b.paper)) + '</span>' : '') + '</a>' +
    '<button class="btn sm" data-plog="' + esc(b.id) + '">Log</button></div>';
}
C.views.onpaper = async () => {
  $('#main').innerHTML = '<div class="top"><h1>On paper</h1><span class="spacer"></span>' + C.Find.html('onpaper', 'Search paper books', drawPage, 150) +
    '<button class="btn sm" data-act="paper">Log paper</button><button class="btn sm primary" data-padd>Add a paper book</button></div><div class="page" id="onp"><span class="mute">Loading…</span></div>';
  await fetchList();
  drawPage();
};
function drawPage(){
  const page = $('#onp'); if (!page || C.S.route[0] !== 'onpaper' || !P.list) { if (page && !P.list) fetchList().then(drawPage); return; }
  const q = C.Find.q('onpaper'), F = C.Find;
  const match = b => F.match(q, b.title, b.author);
  const reading = P.list.reading.filter(match), shelf = P.list.shelf.filter(match);
  if (q && !reading.length && !shelf.length) { page.innerHTML = F.none(); return; }
  page.innerHTML = '<section class="card"><div class="cardh"><h2>Reading</h2></div>' + (reading.length ? '<div class="brows pcards">' + reading.map(card).join('') + '</div>' : '<p class="mute" style="margin:0">None now</p>') + '</section>' +
    '<section class="card"><div class="cardh"><h2>On the shelf</h2><span class="mute tiny">' + shelf.length + '</span></div>' + (shelf.length ? '<div class="libgrid opgrid">' + shelf.map(shelfCell).join('') + '</div>' : '<p class="mute" style="margin:0">None</p>') + '</section>';
}

/* Add a paper book: one Daf already has (search), or a new one through Add a book. */
function addSheet(){
  $('#scrim').hidden = false; const m = $('#modal'); m.hidden = false; m.classList.add('padd');
  m.innerHTML = '<h2>Add a paper book</h2><input class="field" id="paddq" type="search" placeholder="Search your books" autocomplete="off" aria-label="Search your books"><div class="pfound" id="paddfound"></div>' +
    '<div class="pacts"><button class="btn" data-act="close">Cancel</button>' + (C.AddBook ? '<button class="btn" data-paddnew>Add a new book</button>' : '') + '</div>';
  $('#paddq').focus();
}
async function addFind(q){
  const box = $('#paddfound'); if (!box) return;
  if (!q.trim()) { box.innerHTML = ''; return; }
  let r; try { r = await api('/api/books/search?q=' + encodeURIComponent(q)); } catch(e){ return; }
  if (($('#paddq') || {}).value !== q) return;
  const have = new Set(all().map(b => b.id));
  box.innerHTML = r.books.length ? r.books.slice(0, 10).map(b => '<button type="button" class="pfrow" data-paddid="' + esc(b.id) + '"' + (have.has(b.id) ? ' disabled' : '') + '>' + C.cover(b, 'cv xs') + '<span><b>' + esc(C.shortTitle(b.title)) + '</b><span class="tiny mute">' + esc([b.author || '', have.has(b.id) ? 'On paper' : ''].filter(Boolean).join(' · ')) + '</span></span></button>').join('')
    : '<span class="mute tiny">Nothing by that name</span>';
}
async function setPaper(id, body){
  const r = await api('/api/books/' + encodeURIComponent(id) + '/paper', { method:'PUT', body:JSON.stringify(body) });
  P.list = null;
  return r.paper;
}
document.addEventListener('click', async e => {
  const t = e.target;
  const lg = t.closest('[data-plog]'); if (lg) { e.preventDefault(); log(lg.dataset.plog); return; }
  const dn = t.closest('[data-pdone]');
  if (dn) { dn.disabled = true; try { await setPaper(dn.dataset.pdone, { on: true, finished: true }); toast('Finished'); await fetchList(); if (C.S.route[0] === 'onpaper') drawPage(); else redraw(); } catch(err){ dn.disabled = false; toast(err.message); } return; }
  if (t.closest('[data-padd]')) { addSheet(); return; }
  if (t.closest('[data-paddnew]')) { const q = ($('#paddq') || {}).value || ''; C.closeModal(); C.AddBook.open(q, 'hc', true); return; }
  const ad = t.closest('[data-paddid]');
  if (ad) { ad.disabled = true; try { await setPaper(ad.dataset.paddid, { on: true }); C.closeModal(); toast('On paper'); await fetchList(); drawPage(); } catch(err){ ad.disabled = false; toast(err.message); } return; }
  const pt = t.closest('[data-ptoggle]');
  if (pt) {
    const id = pt.dataset.ptoggle, k = pt.dataset.pk, on = pt.getAttribute('aria-pressed') !== 'true';
    pt.disabled = true;
    try {
      const body = k === 'copy' ? { on } : { on: true, reading: on };
      await setPaper(id, body);
      toast(k === 'copy' ? (on ? 'Paper copy' : 'No paper copy') : (on ? 'Reading on paper' : 'Not reading on paper now'));
      redraw();
    } catch(err){ toast(err.message); pt.disabled = false; }
  }
});
document.addEventListener('input', e => {
  if (e.target.id !== 'paddq') return;
  clearTimeout(P.timer); const q = e.target.value; P.timer = setTimeout(() => addFind(q), 200);
});

/* ---------- Books, a book's page ---------- */
// Books: the paper copies I'm reading, under the Nightstand.
function section(r){
  const list = r.paper || [];
  if (!list.length && !r.paper_count) return '';
  return '<section class="card" id="onpsec"><div class="cardh"><h2>On paper</h2><a class="tiny" href="#onpaper">' + (r.paper_count ? 'All ' + r.paper_count : 'All') + '</a></div>' +
    (list.length ? '<div class="brows pcards">' + list.map(card).join('') + '</div>' : '<p class="mute" style="margin:0">None now</p>') + '</section>';
}
// A book's page: the buttons in its row, and a line under its head.
function bookButtons(b){
  if (b.kind !== 'book') return '';
  const p = b.paper;
  return '<button class="btn" data-ptoggle="' + esc(b.id) + '" data-pk="copy" aria-pressed="' + !!p + '">' + (p ? CHECK : BOOK) + 'Paper copy</button>' +
    (p ? '<button class="btn" data-ptoggle="' + esc(b.id) + '" data-pk="reading" aria-pressed="' + !!p.reading + '">' + (p.reading ? CHECK : '') + 'Reading on paper</button><button class="btn primary" data-plog="' + esc(b.id) + '">Log paper</button>' : '');
}
function bookLine(b){
  const p = b.paper; if (!p) return '';
  const bits = [where(p) ? 'On paper · ' + where(p) : 'On paper', p.minutes ? p.minutes + ' min on paper' : '', p.last_day ? 'last ' + C.shortDate(p.last_day) : '', p.finished ? 'finished' : ''].filter(Boolean);
  return '<span class="tiny mute opline">' + esc(bits.join(' · ')) + ' <button class="linkbtn tiny" data-ptotal="' + esc(b.id) + '" data-total="' + (p.total || '') + '">' + (p.total ? p.total + ' pages' : 'Page count') + '</button></span>';
}
// How many pages the paper copy has (for where I am in it): a small sheet, not the browser's prompt,
// which the Android app doesn't show.
document.addEventListener('click', async e => {
  const tb = e.target.closest('[data-ptotal]');
  if (tb) {
    $('#scrim').hidden = false; const m = $('#modal'); m.hidden = false; m.classList.add('padd');
    m.innerHTML = '<h2>Pages in the paper copy</h2><input class="field" id="ptotal" type="number" inputmode="numeric" min="1" max="9999" value="' + esc(tb.dataset.total || '') + '">' +
      '<div class="pacts"><button class="btn" data-act="close">Cancel</button><button class="btn primary" data-ptotalsave="' + esc(tb.dataset.ptotal) + '">Save</button></div>';
    const f = $('#ptotal'); f.focus(); f.select(); return;
  }
  const sv = e.target.closest('[data-ptotalsave]'); if (!sv) return;
  const v = $('#ptotal').value.trim(), n = parseInt(v, 10);
  if (v !== '' && !(n >= 1 && n <= 9999)) { toast('Pages should be a number'); return; }
  sv.disabled = true;
  try { await setPaper(sv.dataset.ptotalsave, { on: true, total: v === '' ? 0 : n }); C.closeModal(); redraw(); } catch(err){ sv.disabled = false; toast(err.message); }
});

C.OnPaper = { log, section, bookButtons, bookLine, refresh: () => { P.list = null; } };
})();
