'use strict';
const $ = (s, e = document) => e.querySelector(s), main = $('#main');
const COLOR = {travel:'#96a0af',bus:'#e88c28',bike:'#26a678',parking:'#5878dc',bus_stop:'#f4d03f',loading:'#aa5ac8',crosswalk:'#f5f5f5',junction:'#d2c83c'};
const TYPE = {travel:'Travel lane',bus:'Bus lane',bike:'Bike lane',parking:'Parking',bus_stop:'Bus stop',loading:'Loading bay',crosswalk:'Crosswalk',junction:'Keep-clear box'};
const DIR = {away:'Away from the camera',toward:'Toward the camera',left:'To the left',right:'To the right',both:'Both ways',none:'None'};
const STATE = {draft:'Only the network has drawn this.', agent:'Drawn by an AI. No person has checked it.', person:'Checked by a person.'};
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
let toastT; const toast = s => { const t = $('#toast'); t.textContent = s; t.classList.add('on'); clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove('on'), 4000) };
async function api(path, body) {
  const r = await fetch('/api/' + path, body ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : undefined);
  const j = await r.json(); if (!r.ok) throw Error(j.error || 'Something went wrong.'); return j;
}
let Q = [], c = null, E = null, svg = null, saving = false;
const left = () => Q.filter(q => q.state !== 'person');

async function show(id) {
  Q = await api('label'); if (!Q.length) return main.innerHTML = '<h1>Check lanes</h1><p class="soft" style="margin-top:8px">There are no pictures to check yet.</p>';
  id = id && Q.some(q => q.id === id) ? id : (left()[0] || Q[0]).id; if (location.hash !== '#' + id) history.replaceState(null, '', '#' + id);
  c = await api('label/' + id); E = {lanes:structuredClone(c.lanes), sel:null, undo:[], hide:false};
  const n = Q.length - left().length;
  const first = Q.filter(q => q.first), done = first.filter(q => q.state === 'person').length;
  main.innerHTML = `<div class="top"><div><h1>Check lanes</h1><p class="soft" id="how">${first.length && done < first.length ? `Start with these ${first.length} pictures: they help most. ${done} of ${first.length} checked.` : `${n} of ${Q.length} pictures checked by a person. The least certain come first.`}</p></div>
    <div class="row"><button id="prev">Previous</button><button id="next">Skip</button></div></div>
  <div class="view"><div><div class="stage" style="aspect-ratio:${c.width}/${c.height}"><img alt="Street to label" src="/media/label/${encodeURIComponent(id)}"><svg viewBox="0 0 ${c.width} ${c.height}" style="touch-action:none"><g id="gl"></g><g id="gk"></g></svg></div>
    <div class="controls"><button id="hide" aria-pressed="false">Hide lanes</button><span class="soft small">${esc(STATE[c.state])}</span></div>
    <p class="soft small" style="margin-top:8px">Picture: ${esc(c.credit)}${c.license ? ', ' + esc(c.license) : ''}${/^https:/.test(c.source) ? ` <a href="${esc(c.source)}" target="_blank" rel="noopener" style="color:inherit">Source</a>` : ''}</p></div><div id="side"></div></div>`;
  svg = $('.stage svg'); svg.onpointerdown = down;
  $('#hide').onclick = e => { E.hide = !E.hide; e.target.textContent = E.hide ? 'Show lanes' : 'Hide lanes'; e.target.setAttribute('aria-pressed', E.hide); redraw() };
  const at = Q.findIndex(q => q.id === id); $('#next').onclick = () => go(Q[(at + 1) % Q.length].id); $('#prev').onclick = () => go(Q[(at + Q.length - 1) % Q.length].id);
  redraw();
}
const dirty = () => JSON.stringify(E.lanes) !== JSON.stringify(c.lanes);
const go = id => { if (dirty() && !confirm('Leave without saving your changes?')) return; show(id).catch(e => toast(e.message)) };
const snap = () => E.undo.push(JSON.stringify(E.lanes));
const undo = () => { if (E.undo.length) { E.lanes = JSON.parse(E.undo.pop()); if (!E.lanes.some(l => l.id === E.sel)) E.sel = null; redraw() } };

function draw() {
  $('#gl').innerHTML = E.hide ? '' : (c.skip || []).map(a => `<polygon points="${a.map(p => p.join()).join(' ')}" fill="none" stroke="#e36bd0" stroke-dasharray="6 5" vector-effect="non-scaling-stroke"/>`).join('') + E.lanes.map(l => `<polygon class="lane ${l.id === E.sel ? 'hot' : ''}" data-l="${l.id}" points="${[...l.left, ...l.right.slice().reverse()].map(p => p.join()).join(' ')}" fill="${COLOR[l.type]}" stroke="${COLOR[l.type]}"/>`).join('');
  const l = E.lanes.find(l => l.id === E.sel), k = c.width / 352;
  $('#gk').innerHTML = !l || E.hide ? '' : ['left', 'right'].map(s => l[s].slice(1).map((p, i) => `<circle class="plus" data-s="${s}" data-m="${i + 1}" cx="${(p[0] + l[s][i][0]) / 2}" cy="${(p[1] + l[s][i][1]) / 2}" r="${2.2 * k}"/>`).join('') + l[s].map((p, i) => `<circle class="knob" data-s="${s}" data-i="${i}" cx="${p[0]}" cy="${p[1]}" r="${3 * k}"/>`).join('')).join('');
}
function side() {
  const l = E.lanes.find(l => l.id === E.sel), opt = (o, v) => Object.entries(o).map(([k, n]) => `<option value="${k}" ${k === v ? 'selected' : ''}>${n}</option>`).join('');
  $('#side').innerHTML = `<div class="edit"><h2>${l ? esc(TYPE[l.type]) : 'Are these lanes right?'}</h2>
    <p class="soft" style="margin-top:6px">${l ? 'Drag the white dots. Click a faint dot to add one, double-click a dot to remove it.' : 'Edges belong on the painted lines or the curb. Click a lane to change it.'}</p>
    ${l ? `<label>Used for<select id="ty">${opt(TYPE, l.type)}</select></label><label>Direction<select id="di">${opt(DIR, l.dir)}</select></label>` : `<div class="key">${[...new Set(E.lanes.map(l => l.type))].map(t => `<span><i style="border-color:${COLOR[t]};background:${COLOR[t]}55"></i>${TYPE[t]}</span>`).join('')}</div>`}
    <div class="row" style="margin-top:16px"><button id="add">Add a lane</button>${l ? '<button id="del">Remove this lane</button>' : ''}<button id="un" ${E.undo.length ? '' : 'disabled'}>Undo</button></div>
    <div class="row" style="margin-top:20px"><button class="main" id="ok" ${E.lanes.length ? '' : 'disabled'}>${dirty() ? 'Save and go on' : 'All correct'}</button><button id="bad">Can't be labeled</button></div>
    <p class="soft small" style="margin-top:12px">Enter saves, Esc lets go of a lane, Ctrl+Z undoes. If you're not sure what a lane is for, skip the picture.</p></div>`;
  if (l) { $('#ty').onchange = e => { snap(); l.type = e.target.value; if (['crosswalk', 'junction', 'bus_stop'].includes(l.type)) l.dir = 'none'; redraw() }; $('#di').onchange = e => { snap(); l.dir = e.target.value; redraw() }; $('#del').onclick = remove }
  $('#add').onclick = () => { snap(); const W = c.width, H = c.height, i = Math.max(0, ...E.lanes.map(l => l.id)) + 1; E.lanes.push({id:i, type:'travel', dir:'away', left:[[W * .4, H * .85], [W * .46, H * .5]], right:[[W * .6, H * .85], [W * .54, H * .5]]}); E.sel = i; redraw() };
  $('#un').onclick = undo; $('#ok').onclick = () => save(true); $('#bad').onclick = () => save(false);
}
const remove = () => { snap(); E.lanes = E.lanes.filter(x => x.id !== E.sel); E.sel = null; redraw() };
const redraw = () => { draw(); side() };
async function save(usable) {
  if (saving || usable && !E.lanes.length) return; saving = true;
  try {
    const at = Q.findIndex(q => q.id === c.id); await api('label/' + c.id, {lanes:E.lanes, usable, notes:c.notes}); toast('Saved.');
    const rest = Q.slice(at + 1).concat(Q.slice(0, at)).find(q => q.state !== 'person'); await show(rest ? rest.id : c.id); if (!rest) toast('Saved. That was the last one.');
  } catch (e) { toast(e.message) } finally { saving = false }
}
onkeydown = e => {
  if (!E || /SELECT|INPUT|BUTTON|A/.test(document.activeElement?.tagName) && e.key === 'Enter') return;
  if ((e.ctrlKey || e.metaKey) && e.key === 'z') { e.preventDefault(); undo() } else if (e.key === 'Escape') { E.sel = null; redraw() } else if (e.key === 'Enter') save(true); else if (e.key === 'Delete' && E.sel) remove();
};
const xy = e => { const r = svg.getBoundingClientRect(); return [Math.min(c.width, Math.max(0, (e.clientX - r.left) / r.width * c.width)), Math.min(c.height, Math.max(0, (e.clientY - r.top) / r.height * c.height))].map(v => Math.round(v * 10) / 10) };
const near = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]) < 1.6 * c.width / 352;
let lastTap = 0;
function down(e) {
  const k = e.target.closest('.knob'), m = e.target.closest('.plus'), p = e.target.closest('.lane'), l = E.lanes.find(l => l.id === E.sel);
  if (!k && !m) { E.sel = p ? +p.dataset.l : null; return redraw() }
  e.preventDefault(); const s = (k || m).dataset.s; let i;
  if (k && Date.now() - lastTap < 350) { lastTap = 0; i = +k.dataset.i; if (l[s].length > 2) { snap(); l[s].splice(i, 1); redraw() } return } lastTap = Date.now();
  snap(); if (m) { i = +m.dataset.m; l[s].splice(i, 0, xy(e)) } else i = +k.dataset.i;
  const from = l[s][i], mates = m ? [] : E.lanes.flatMap(o => o === l ? [] : [o.left, o.right].flatMap(a => a.flatMap((q, j) => near(q, from) ? [[a, j]] : [])));   // neighbors that share this edge move along
  let moved = false; svg.setPointerCapture(e.pointerId);
  svg.onpointermove = v => { const q = xy(v); if (!moved && Math.hypot(q[0] - from[0], q[1] - from[1]) < c.width / 440) return; moved = true; l[s][i] = q; for (const [a, j] of mates) a[j] = q.slice(); draw() };
  svg.onpointerup = svg.onpointercancel = () => { svg.onpointermove = svg.onpointerup = null; if (!moved && !m) E.undo.pop(); redraw() };
}
onhashchange = () => { const id = decodeURIComponent(location.hash.slice(1)); if (id && id !== c?.id) show(id).catch(e => toast(e.message)) };
onbeforeunload = e => { if (E && dirty()) e.preventDefault() };
show(decodeURIComponent(location.hash.slice(1))).catch(e => main.innerHTML = `<h1>Check lanes</h1><p style="margin-top:8px">${esc(e.message)}</p>`);
