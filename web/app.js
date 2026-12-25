'use strict';
const $ = (s, e = document) => e.querySelector(s), main = $('#main');
const COLOR = {travel:'#96a0af',bus:'#e88c28',bike:'#26a678',parking:'#5878dc',bus_stop:'#f4d03f',loading:'#aa5ac8',crosswalk:'#f5f5f5',junction:'#d2c83c'};
const TYPE = {travel:'Travel lane',bus:'Bus lane',bike:'Bike lane',parking:'Parking',bus_stop:'Bus stop',loading:'Loading bay',crosswalk:'Crosswalk',junction:'Keep-clear box'};
const IN = {travel:'a travel lane',bus:'the bus lane',bike:'the bike lane',parking:'a parking space',bus_stop:'the bus stop',loading:'the loading bay',crosswalk:'the crosswalk',junction:'the keep-clear box'};
const WHAT = {stood:'Something stands in the lane', stayed:'The same vehicle stays', blocked:'Judged blocked'};
const GROUPS = [['blocking','Blocked'],['maybe','Perhaps blocked'],['regular','Regularly parked'],['unsure',"Can't tell"],['waiting','Waiting'],['ok','In its place']];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const cap = s => s[0].toUpperCase() + s.slice(1);
const THING = {cone:'Traffic cone', barrel:'Construction barrel', bin:'Dumpster or trash can', cart:'Cart', box:'Box'};
// a camera's name, linked to its place on Google Maps when that is known
const place = c => { const q = c.lat != null && c.lon != null ? c.lat + ',' + c.lon : c.map && encodeURIComponent(c.map); return q ? `<a class="map" href="https://www.google.com/maps/search/?api=1&query=${q}" target="_blank" rel="noopener" title="Open in Google Maps">${esc(c.name)}</a>` : esc(c.name) };
const pct = p => p === 0 ? '0%' : p < .01 ? 'under 1%' : Math.round(p * 100) + '%';
const store = {get: (k, d) => { try { return JSON.parse(localStorage[k]) ?? d } catch { return d } }, set: (k, v) => { try { localStorage[k] = JSON.stringify(v) } catch {} }};
let stop = () => {}, turn = 0;

async function api(path, body) {
  const r = await fetch('/api/' + path, body ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : undefined);
  const j = await r.json(); if (!r.ok) throw Error(j.error || 'Something went wrong.'); return j;
}
let toastT; const toast = s => { const t = $('#toast'); t.textContent = s; t.classList.add('on'); clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove('on'), 4000) };
const long = c => c.clock === false;
function clock(c, t, o = {hour:'numeric', minute:'2-digit'}) {
  if (long(c)) { const l = c.looks.findLast(l => l.t <= t + .5) || c.looks[0], s = Math.max(0, Math.round(t - l.t)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0') }
  return new Date(t * 1000).toLocaleString('en-US', {timeZone:c.tz, ...o});
}
const day = (c, t) => clock(c, t, {weekday:'long', month:'long', day:'numeric'});
const lasted = s => s < 90 ? Math.max(1, Math.round(s)) + ' s' : Math.round(s / 60) + ' min';

// where a vehicle is at one moment of a clip, and whether two boxes show the same one
const at = (k, t) => { const T = k.t; if (t < T[0] - .1 || t > T.at(-1) + .15) return null; let a = 0, b = T.length - 1; while (b - a > 1) { const m = a + b >> 1; T[m] <= t ? a = m : b = m }
  const f = Math.min(1, Math.max(0, (t - T[a]) / (T[b] - T[a] || 1))); return k.box[a].map((v, i) => v + (k.box[b][i] - v) * f) };
const same = (p, q) => { const w = Math.min(p[2], q[2]) - Math.max(p[0], q[0]), y = Math.min(p[3], q[3]) - Math.max(p[1], q[1]); return w > 0 && y > 0 && w * y > .5 * (p[2] - p[0]) * (p[3] - p[1]) };

// ---------- streets
async function streets(my) {
  const L = await api('cameras'); if (my !== turn) return; document.title = 'LaneWatch';
  main.innerHTML = `<div class="top"><div><h1>Streets</h1><p class="soft">${L.length} cameras. Pick one to see its lanes and what blocks them.</p></div><div class="row"><input type="search" id="find" placeholder="Find a street" aria-label="Find a street"><a class="btn" href="#/analyze">Analyze a street</a></div></div><div class="streets"></div>`;
  const draw = () => {
    const q = $('#find').value.toLowerCase(), R = L.filter(c => c.name.toLowerCase().includes(q));
    $('.streets').innerHTML = R.map(c => c.busy ? `<div class="street"><div class="pic busy"><span>${esc(c.state)}</span></div><b>${place(c)}</b><span class="soft small">Just added</span></div>` : `<div class="street"><a class="go" href="#/c/${encodeURIComponent(c.id)}" aria-label="${esc(c.name)}"><div class="pic"><img loading="lazy" alt="" src="/media/empty/${encodeURIComponent(c.id)}">${c.now ? `<span class="flag">${c.now === 1 ? 'Blocked' : c.now + ' blockages'} at last look</span>` : ''}</div></a><b>${place(c)}</b><span class="soft small">${c.blockages ? c.blockages + (c.blockages === 1 ? ' blockage' : ' blockages') + ' logged' : 'No blockage logged'}${c.regular ? ', regular parking' : ''}</span></div>`).join('') || '<p class="soft">No street by that name.</p>';
  };
  $('#find').oninput = draw; draw();
}

// ---------- one street
async function street(id, my) {
  const fix = id.endsWith('/lanes'); if (fix) id = id.slice(0, -6); const want = location.hash;
  let c = await api('camera/' + id); if (my !== turn) return; id = c.id; document.title = c.name + ' · LaneWatch';
  const S = {seg:0, look:null, ev:null, filter:store.get('filter', 'blocking'), lanes:store.get('lanes', true), boxes:store.get('boxes', true), edit:null, tr:null};
  let raf, timer, segs, cache = {};
  stop = () => { cancelAnimationFrame(raf); clearInterval(timer); onkeydown = null };
  const media = k => `/media/clip/${id}/${k}.mp4`, group = e => e.verdict === 'bus_stop' || e.verdict === 'allowed' ? 'ok' : e.verdict === 'regular' && e.why.startsWith('this looks like a bike lane') ? 'maybe' : e.verdict;
  const good = l => l.status === 'ok' || l.status === 'poor';
  const lane = i => c.lanes.find(l => l.id === i);

  main.innerHTML = `<div class="top" style="margin:0"><div><h1>${place(c)}</h1><p class="soft" id="sub"></p></div><div class="row">${c.side ? `<select id="sd" aria-label="Period"><option value="before" ${c.side === 'before' ? 'selected' : ''}>Before the redesign</option><option value="after" ${c.side === 'after' ? 'selected' : ''}>After the redesign</option></select>` : ''}${c.study ? `<a class="btn" href="#/analyze/${encodeURIComponent(id.replace(/\.(before|after)$/, ''))}">Results</a>` : ''}<button id="fix">Fix lanes</button><select id="save" aria-label="Export"><option value="">Export</option><option value="events">What stood in the road (CSV)</option><option value="passes">Vehicles passed (CSV)</option><option value="hours">Time blocked per hour (CSV)</option></select></div></div>
  <div class="view"><div><div class="stage" style="aspect-ratio:${c.width}/${c.height}"><video muted playsinline loop autoplay></video><img alt="The road without traffic" hidden><svg viewBox="0 0 ${c.width} ${c.height}" preserveAspectRatio="none"><g id="glanes"></g><g id="gbox"></g><g id="gedit"></g></svg><div class="msg" hidden></div></div>
  <div class="controls" id="ctl"><button id="prev" aria-label="Earlier look">‹</button><button id="play">Pause</button><button id="next" aria-label="Later look">›</button><input type="range" id="scrub" aria-label="Look" min="0"><span id="when"></span></div>
  <div class="key" id="key"></div></div><aside id="side"></aside></div>
  <section class="lanes" id="tls"></section><p class="foot" id="foot"></p>`;
  const vid = $('video'), svg = $('.stage svg'), G = $('#glanes'), B = $('#gbox'), msg = $('.stage .msg');

  function cut() {                       // days, or one part per video
    segs = []; const m = new Map();
    for (const l of c.looks) { const k = long(c) ? l.key : day(c, l.t); if (!m.has(k)) { m.set(k, {name:long(c) ? 'Video ' + (m.size + 1) : k, looks:[]}); segs.push(m.get(k)) } m.get(k).looks.push(l) }
    for (const s of segs) { s.ok = s.looks.filter(good); s.a = s.looks[0].t; const z = s.looks.at(-1); s.b = Math.max(z.t + (z.s || 10), s.a + (long(c) ? 1 : 1800)) }
  }
  const seg = () => segs[S.seg];
  const bay = l => l.type === 'parking' || l.type === 'loading';
  const say = v => { const b = v.blocked; if (!b.n) return '<span class="soft">Not seen yet</span>';
    const n = long(c) ? lasted(b.watched) + ' watched' : b.n + ' looks';
    if (b.eff < 5) return `<span class="soft">Too early for a share<br>${n}</span>`;
    const g = b.stood, more = [['same vehicle stays', b.stayed.p], ...(bay(v) ? [] : [['blocked', b.p]])].map(([k, p]) => `${k} ${pct(p)}`).join(', ') + (b.regular?.p ? `<br>${v.doubt ? 'blocked, if this is a bike lane' : 'regularly parked'} ${pct(b.regular.p)}` : '');
    return `<b>${g.p ? 'Occupied ' + pct(g.p) : 'Never seen occupied'}</b><br><span class="soft">${g.p ? g.lo < .01 ? `likely up to ${pct(g.hi)}` : `likely ${pct(g.lo)} to ${pct(g.hi)}` : `likely under ${pct(g.hi)}`}, ${n}${more ? '<br>' + more : ''}</span>` };

  const OCC = 'Occupied means that a vehicle stands in the lane, also in a queue. It stays when it is still there in the next look, or when others go past it with nothing ahead of it. Blocked is a judgment that also depends on what the lane is for. ';
  function sub() {
    const w = {hand:'Lanes drawn by an AI agent.', fixed:'Lanes fixed by you.', found:'Lanes found by the system, not checked.', copied:'Lanes copied from before the redesign, not checked.', none:'No lanes for this side yet.', user:'Lanes checked by you.'}[c.source] || '';
    $('#sub').textContent = (long(c) ? c.about + ' ' : c.place === 'London' ? 'The camera shows about 10 seconds every 5 minutes. ' : 'Continuous video. ') + w + (!long(c) && c.clips > c.looks.length ? ` ${c.looks.length} of ${c.clips} recordings checked so far.` : '');
    $('#foot').textContent = OCC + (long(c) ? '' : 'Between looks nobody is watching, so times are "at least" and shares are estimates from many looks. The range allows for that, not for mistakes by the system. ') + 'Vehicles are never recognized from one street to another, and plates and faces are not read. ' + (c.credit || '');
    const t = [...new Set(c.lanes.map(l => l.type))]; $('#key').innerHTML = t.map(t => `<span><i style="border-color:${COLOR[t]};background:${COLOR[t]}55"></i>${TYPE[t]}</span>`).join('') + `<button class="push small" id="tg" style="min-height:32px;padding:4px 10px 2px">${S.lanes ? 'Hide lanes' : 'Show lanes'}</button>`;
    $('#tg').onclick = () => { S.lanes = !S.lanes; store.set('lanes', S.lanes); sub(); lanes() };
  }
  const pts = l => [...l.left, ...l.right.slice().reverse()].map(p => p.join()).join(' ');
  function lanes(hot) {
    const H = S.tr?.H; let m = '';
    if (H && !S.edit) { const [a, b, e, d, f, g] = H, D = a * f - b * d; m = `matrix(${f / D} ${-d / D} ${-b / D} ${a / D} ${(b * g - e * f) / D} ${(d * e - a * g) / D})` }
    G.setAttribute('transform', m);
    const on = S.ev && !S.edit ? S.ev.lanes : null;
    G.innerHTML = (S.lanes || hot || S.edit) ? (S.edit?.lanes || c.lanes).map(l => `<polygon class="lane ${hot === l.id || S.edit?.sel === l.id ? 'hot' : on && !on.includes(l.id) || S.edit?.sel != null ? 'dim' : ''}" data-l="${l.id}" points="${pts(l)}" fill="${COLOR[l.type]}" stroke="${COLOR[l.type]}"><title>${esc(l.name || TYPE[l.type])}</title></polygon>`).join('') : '';
  }
  // vehicles over the video
  const back = b => { const H = S.tr?.H; if (!H) return b; const [a, h, e, d, f, g] = H, D = a * f - h * d, X = (x, y) => [(f * (x - e) - h * (y - g)) / D, (a * (y - g) - d * (x - e)) / D]; return [...X(b[0], b[1]), ...X(b[2], b[3])] };
  function frame() {
    raf = requestAnimationFrame(frame); if (!S.tr || S.edit || !vid.videoWidth) return; const t = vid.currentTime; let h = '';
    const st = S.tr.stops.filter(s => t >= s.a - .2 && t <= s.b + .2).map(s => ({...s, box:back(s.box)}));
    const R = (b, k) => `<rect class="box ${k}" x="${b[0]}" y="${b[1]}" width="${Math.max(0, b[2] - b[0])}" height="${Math.max(0, b[3] - b[1])}" rx="1.5"/>`;
    for (const k of S.tr.tracks) { const b = at(k, t); if (b && !st.some(s => same(b, s.box))) h += R(b, '') }
    for (const s of st) h += R(s.box, s.verdict);
    if (h !== frame.h) B.innerHTML = frame.h = h;
    const u = $('#tls .cur'); if (u && long(c)) for (const x of document.querySelectorAll('#tls .cur')) x.style.left = pos(S.look.t + t) + '%';
  }
  const pos = t => 100 * (t - seg().a) / (seg().b - seg().a);
  async function show(l, t0 = 0) {
    if (!l) return; S.look = l; S.tr = null; B.innerHTML = frame.h = ''; msg.hidden = true; vid.hidden = false;
    vid.poster = `/media/still/${id}/${l.key}.jpg`; vid.src = media(l.key) + (t0 ? '#t=' + t0 : ''); if ($('#play').textContent === 'Pause') vid.play().catch(() => {});
    const i = seg().ok.indexOf(l); $('#scrub').max = Math.max(0, seg().ok.length - 1); $('#scrub').value = i; $('#prev').disabled = i <= 0; $('#next').disabled = i >= seg().ok.length - 1; $('#scrub').hidden = seg().ok.length < 2;
    const last = S.seg === segs.length - 1 && i === seg().ok.length - 1; $('#when').textContent = long(c) ? seg().name : clock(c, l.t) + (last ? ', newest look' : '');
    for (const x of document.querySelectorAll('#tls .cur')) x.style.left = pos(l.t + t0) + '%';
    try { const r = cache[l.key] ??= await api('tracks/' + id + '/' + l.key); if (S.look === l) { S.tr = r; B.setAttribute('transform', `scale(${c.width / r.size[0]} ${c.height / r.size[1]})`); lanes() } } catch {}
  }
  vid.onerror = async () => {                // is the recording gone, or does the page's program not answer?
    if (!vid.src || S.edit) return; const l = S.look, r = await fetch(media(l.key), {method:'HEAD'}).catch(() => null); if (S.look !== l || my !== turn) return; msg.hidden = false;
    if (r?.status === 404) return msg.textContent = 'This recording is no longer kept. The log entry and one still picture remain.';
    msg.textContent = r ? "This recording can't be played." : "LaneWatch isn't running right now. The recording is still there and loads by itself once LaneWatch is back."; if (!r) setTimeout(() => { if (S.look === l && my === turn && !S.edit) show(l) }, 4000);
  };

  const perhaps = e => group(e) === 'maybe';
  const answered = e => e.why.startsWith('you said that parking') ? (e.verdict === 'allowed' ? 'allowed' : 'blocked') : null;
  function timelines() {
    const s = seg(), tick = [], span = s.b - s.a;
    if (long(c)) { const st = [15, 30, 60, 120, 300, 600].find(x => span / x <= 8) || 1200; for (let t = 0; t <= span; t += st) tick.push([s.a + t, Math.floor(t / 60) + ':' + String(t % 60).padStart(2, '0')]) }
    else { const st = [600, 1800, 3600, 7200, 10800].find(x => span / x <= 8) || 14400; for (let t = Math.ceil(s.a / st) * st; t < s.b; t += st) tick.push([t, clock(c, t)]) }
    const ax = `<div class="gap"></div><div class="axis">${tick.map(([t, n]) => { const p = pos(t); return p < 3 || p > 97 ? '' : `<span style="left:${p}%">${n}</span>` }).join('')}</div><div class="gap"></div>`;
    const rows = c.lanes.filter(l => !['crosswalk', 'junction', 'bus_stop'].includes(l.type)).map(l => {
      const E = c.events.filter(e => e.lanes.includes(l.id) && e.last >= s.a && e.first <= s.b && e.check !== 'no' && (bay(l) ? e.verdict === 'allowed' : ['blocking', 'unsure', 'regular'].includes(e.verdict) || answered(e)));
      const W = long(c) ? '' : `<svg viewBox="0 0 1000 10" preserveAspectRatio="none"><path d="${s.ok.filter(k => (k.seen[l.id] ?? 0) >= .5).map(k => `M${(pos(k.t + 5) * 10).toFixed(1)} 0V10`).join('')}" stroke="var(--soft)" stroke-opacity=".55" stroke-width="1" vector-effect="non-scaling-stroke"/><path d="${s.ok.filter(k => l.stood[k.key]).map(k => `M${(pos(k.t + 5) * 10).toFixed(1)} 0V10`).join('')}" stroke="var(--ink)" stroke-opacity=".6" stroke-width="3" vector-effect="non-scaling-stroke"/></svg>`;
      const bars = E.map(e => { const y = e.verdict === 'blocking' || e.check === 'yes', a = Math.max(0, pos(e.first)), b = Math.min(100, pos(e.last)), P = e.verdict === 'allowed', Q = e.verdict === 'regular' && e.check !== 'yes', p = Math.max(0, pos(e.begin_lo ?? e.first)), q = Math.min(100, pos(e.end_hi ?? e.last));
        return ((y || P || Q) && !long(c) ? `<a class="may${P ? ' use' : Q ? (perhaps(e) ? ' mb' : ' reg') : ''}" style="left:${p}%;width:${q - p}%"></a>` : '') + `<a class="${P ? 'use' : y ? 'yes' : Q ? (perhaps(e) ? 'mb' : 'reg') : 'un'} ${S.ev?.id === e.id ? 'on' : ''}" data-e="${e.id}" role="button" tabindex="0" aria-label="${esc(title(e))}" title="${esc(title(e) + ', ' + time(e))}" style="left:${a}%;width:${b - a}%"></a>` }).join('');
      const v = l.passed.reduce((a, p) => a + p.n, 0), d = {away:'away from the camera', toward:'toward the camera'}[l.dir];
      return `<div class="n" data-l="${l.id}"><span class="sw" style="background:${COLOR[l.type]}"></span><span>${esc(l.name)}<br><span class="soft small">${v ? v + ' passed' : d ? cap(d) : ''}${l.doubt ? `<br>Not certain that this is a bike lane. <a class="yes1" data-sure="${l.id}" role="button" tabindex="0">It is one</a>` : ''}</span></span></div><div class="bar" data-l="${l.id}"><div class="bg">${W}</div>${bars}<span class="cur" style="left:${S.look ? pos(S.look.t) : 0}%"></span></div><div class="v">${say(l)}</div>` }).join('');
    $('#tls').innerHTML = `<div class="row"><h2>Lanes over time</h2>${c.updating ? '<span class="soft">Updating</span>' : ''}${segs.length > 1 ? `<select id="seg" aria-label="Day">${segs.map((x, i) => `<option value="${i}" ${i === S.seg ? 'selected' : ''}>${x.name}</option>`).join('')}</select>` : `<span class="soft">${segs[0].name}</span>`}<span class="key push" style="margin-top:0"><span><i style="border:0;background:var(--red)"></i>blocked</span>${c.lanes.some(bay) || c.events.some(answered) ? '<span><i style="border:0;background:#5878dc"></i>parked</span>' : ''}${c.events.some(perhaps) ? '<span><i style="border:0;background:#e59a8f"></i>perhaps blocked</span>' : ''}${c.events.some(e => e.verdict === 'regular' && !perhaps(e)) ? '<span><i style="border:0;background:#c98a00"></i>regularly parked</span>' : ''}<span><i style="border:0;background:repeating-linear-gradient(135deg,var(--hatch) 0 3px,transparent 3px 6px)"></i>can't tell</span>${long(c) ? '' : '<span><i style="border-width:0 0 0 2px;width:4px;border-color:var(--soft);border-radius:0"></i>a look</span><span><i style="border-width:0 0 0 4px;width:5px;border-color:var(--ink);opacity:.6;border-radius:0"></i>occupied</span>'}</span></div><div class="tl">${rows}${ax}</div>`;
    if ($('#seg')) $('#seg').onchange = e => { S.seg = +e.target.value; S.ev = null; show(seg().ok.at(long(c) ? 0 : -1)); side(); timelines() };
  }
  const title = e => { const l = lane(e.lane), k = e.lanes.map(lane).find(x => x && ['bike', 'bus'].includes(x.type)) || l; return (THING[e.type] || cap(e.type)) + ' in ' + (e.verdict === 'bus_stop' ? 'its stop' : IN[(e.verdict === 'blocking' ? k : l)?.type] || 'the road') };
  const time = e => { const a = clock(c, e.first), b = clock(c, e.last), d = e.last - e.first; if (long(c)) return `${a} to ${b}, ${lasted(d)}`; return e.looks > 1 ? `${a} to ${b}, at least ${lasted(d)}` : `${a}, seen once` };
  function crop(e) { const [x1, y1, x2, y2] = e.box, w = 92, h = 70, k = Math.min(w / ((x2 - x1) * 1.5), h / ((y2 - y1) * 1.4), 2.2 * 352 / c.width); return `background-image:url(/media/still/${id}/${e.key}.jpg);background-size:${c.width * k}px ${c.height * k}px;background-position:${w / 2 - (x1 + x2) / 2 * k}px ${h / 2 - (y1 + y2) / 2 * k}px` }
  function around(e) {
    if (long(c)) return ''; const k = c.looks.filter(l => l.status === 'ok' || l.status === 'poor'), a = k.filter(l => l.t < e.first - 1).at(-1), m = k.find(l => l.key === e.key), b = k.find(l => l.t > e.last + 1);
    return `<div class="near">${[['Before', a], ['Event', m], ['After', b]].map(([n, l]) => l ? `<button data-k="${l.key}"><span class="crop" style="${crop({...e, key:l.key})}"></span><span class="small">${n}, ${clock(c, l.t)}</span></button>` : `<span class="soft small">${n}: no look</span>`).join('')}</div>`;
  }
  function side() {
    if (S.edit) return editor();
    const s = seg(), E = c.events.filter(e => e.last >= s.a && e.first <= s.b), F = E.filter(e => group(e) === S.filter);
    if (long(c)) F.sort((a, b) => a.first - b.first);
    $('#side').innerHTML = `<h2>What stood in the road</h2><div class="chips">${GROUPS.filter(([k]) => !['maybe', 'regular'].includes(k) || k === S.filter || E.some(e => group(e) === k)).map(([k, n]) => `<button data-f="${k}" class="${k === S.filter ? 'on' : ''}">${n} ${E.filter(e => group(e) === k).length}</button>`).join('')}</div><div class="list">${F.map(e => `<div class="ev ${S.ev?.id === e.id ? 'on' : ''}" data-e="${e.id}" role="button" tabindex="0"><div class="crop" style="${crop(e)}"></div><div><b>${esc(title(e))}</b><span class="small">${time(e)}</span><br><span class="soft small">${esc(cap(e.why))}.${e.same === 'maybe' && e.looks > 1 ? ' It may be two different vehicles.' : ''}</span>${S.ev?.id === e.id ? around(e) : ''}${S.ev?.id === e.id || e.check ? `<div class="ask">${perhaps(e) ? `<button data-sure="${e.lane}">It is a bike lane</button><button data-sure="${e.lane}" data-not="1">It isn't</button>` : e.verdict === 'regular' || answered(e) ? `<button data-p="allowed" class="${answered(e) === 'allowed' ? 'on' : ''}">Parking is allowed here</button><button data-p="blocked" class="${answered(e) === 'blocked' ? 'on' : ''}">Not allowed</button>` : e.verdict === 'blocking' || e.verdict === 'unsure' ? `<button data-a="yes" class="${e.check === 'yes' ? 'on' : ''}">Blocked</button><button data-a="no" class="${e.check === 'no' ? 'on' : ''}">Not blocked</button>` : ''}</div>` : ''}</div></div>`).join('') || `<p class="empty">${{blocking:'No blockage seen in this stretch.', maybe:'No lane that is uncertain was in use.', regular:'No place where vehicles park all day.', unsure:'Nothing was left open.', waiting:'No queue or red light seen.', ok:'Nothing parked or at a stop.'}[S.filter]}</p>`}</div>`;
  }
  function pick(e) {
    S.ev = e; const i = segs.findIndex(s => e.last >= s.a && e.first <= s.b); if (i >= 0 && i !== S.seg) S.seg = i; if (group(e) !== S.filter) S.filter = group(e);
    const l = c.looks.find(l => l.key === e.key); side(); timelines(); $('.ev.on')?.scrollIntoView({block:'nearest'}); show(l, long(c) ? Math.max(0, e.first - l.t - 3) : 0);
  }
  $('#side').onclick = async x => {
    const f = x.target.closest('[data-f]'), a = x.target.closest('[data-a]'), v = x.target.closest('.ev'); if (S.edit) return;
    const nk = x.target.closest('[data-k]'); if (nk) return show(c.looks.find(l => l.key === nk.dataset.k));
    if (f) { S.filter = f.dataset.f; store.set('filter', S.filter); side(); return }
    const e = v && c.events.find(e => e.id == v.dataset.e); if (!e) return;
    const su = x.target.closest('[data-sure]'); if (su) return sure(su);
    const sp = x.target.closest('[data-p]');
    if (sp) { const now = answered(e), ans = now === sp.dataset.p ? 'undo' : sp.dataset.p; for (const b of v.querySelectorAll('button')) b.disabled = true; sp.textContent = 'Saving'; try { fresh(await api('spot/' + id, {lane:e.lane, box:e.box, answer:ans})); if (S.ev) { S.filter = group(S.ev); side(); $('.ev.on')?.scrollIntoView({block:'nearest'}) } toast(ans === 'undo' ? 'Answer removed.' : 'Saved for this whole row.') } catch (r) { toast(r.message); side() } return }
    if (a) { const ans = e.check === a.dataset.a ? 'undo' : a.dataset.a; try { fresh(await api('check/' + id, {first:e.first, lane:e.lane, box:e.box, answer:ans})); toast(ans === 'undo' ? 'Answer removed.' : 'Saved. The shares now use your answer.') } catch (r) { toast(r.message) } return }
    pick(e);
  };
  async function sure(u) {
    const i = +u.dataset.sure, ln = u.dataset.not ? c.lanes.map(l => l.id === i ? {...l, type:'travel'} : l) : c.lanes; u.textContent = 'Saving';
    try { fresh(await api('lanes/' + id, {lanes:ln, sure:i})); toast('Saved.') } catch (r) { toast(r.message); side(); timelines() }
  }
  $('#tls').onclick = x => { const u = x.target.closest('[data-sure]'); if (u) return sure(u);
    const a = x.target.closest('[data-e]'); if (a) return pick(c.events.find(e => e.id == a.dataset.e)); const b = x.target.closest('.bar'); if (!b) return;
    const r = b.getBoundingClientRect(), t = seg().a + (x.clientX - r.left) / r.width * (seg().b - seg().a); if (long(c)) { vid.currentTime = t - S.look.t; return } show(seg().ok.reduce((p, q) => Math.abs(q.t - t) < Math.abs(p.t - t) ? q : p)) };
  main.onkeydown = x => { if ((x.key === 'Enter' || x.key === ' ') && x.target.matches('[data-e]')) { x.preventDefault(); x.target.click() } };
  $('#tls').onmouseover = x => { const l = x.target.closest('[data-l]'); lanes(l ? +l.dataset.l : undefined) }; $('#tls').onmouseleave = () => lanes();
  $('#play').onclick = () => { if (vid.paused) { vid.play(); $('#play').textContent = 'Pause' } else { vid.pause(); $('#play').textContent = 'Play' } };
  const step = n => { const k = seg().ok, i = k.indexOf(S.look) + n; if (k[i]) { S.ev = null; side(); show(k[i]) } };
  $('#prev').onclick = () => long(c) ? vid.currentTime -= 10 : step(-1); $('#next').onclick = () => long(c) ? vid.currentTime += 10 : step(1); $('#scrub').oninput = e => show(seg().ok[+e.target.value]);
  $('#save').onchange = e => { if (e.target.value) location.href = `/api/export/${id}/${e.target.value}`; e.target.value = '' };

  // ---------- fixing lanes
  const near = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]) < 2.2 * c.width / 352;
  const snap = () => S.edit.undo.push(JSON.stringify(S.edit.lanes));
  function editor() {
    const E = S.edit, l = E.lanes.find(l => l.id === E.sel);
    $('#side').innerHTML = `<div class="edit"><h2>Fix lanes</h2><p class="soft" style="margin-top:6px">${l ? 'Drag the white dots. Click a faint dot to add one, double-click a dot to remove it.' : 'Click a lane in the picture, or add one.'}</p>
    ${l ? `<label>Used for<select id="ty">${Object.entries(TYPE).map(([k, n]) => `<option value="${k}" ${k === l.type ? 'selected' : ''}>${n}</option>`).join('')}</select></label><label>Direction<select id="di">${[['away', 'Away from the camera'], ['toward', 'Toward the camera'], ['both', 'Both ways'], ['none', 'None']].map(([k, n]) => `<option value="${k}" ${k === l.dir ? 'selected' : ''}>${n}</option>`).join('')}</select></label>` : ''}
    <div class="row" style="margin-top:16px"><button id="add">Add a lane</button>${l ? '<button id="del">Remove this lane</button>' : ''}<button id="un" ${E.undo.length ? '' : 'disabled'}>Undo</button></div>
    <div class="row" style="margin-top:20px"><button class="main" id="ok">Save</button><button id="no">Cancel</button>${c.can_undo && c.source !== 'found' ? '<button id="found">Use the found lanes</button>' : ''}</div><p class="soft small" style="margin-top:12px">Saving judges the whole log for this camera again with the new lanes.</p></div>`;
    if (l) { $('#ty').onchange = e => { snap(); l.type = e.target.value; redraw() }; $('#di').onchange = e => { snap(); l.dir = e.target.value; redraw() }; $('#del').onclick = () => { snap(); E.lanes = E.lanes.filter(x => x !== l); E.sel = null; redraw() } }
    $('#add').onclick = () => { snap(); const W = c.width, H = c.height, i = Math.max(0, ...E.lanes.map(l => l.id)) + 1; E.lanes.push({id:i, type:'travel', dir:'away', left:[[W * .4, H * .85], [W * .46, H * .5]], right:[[W * .6, H * .85], [W * .54, H * .5]]}); E.sel = i; redraw() };
    $('#un').onclick = undo; $('#no').onclick = () => close(); $('#ok').onclick = async () => { const b = $('#ok'); b.disabled = true; b.textContent = 'Saving'; try { const r = await api('lanes/' + id, {lanes:E.lanes}); close(); fresh(r); toast('Lanes saved. The log is being updated.') } catch (e) { toast(e.message); b.disabled = false; b.textContent = 'Save' } };
    if ($('#found')) $('#found').onclick = async () => { try { const r = await api('found/' + id, {}); close(); fresh(r); toast('Back to the lanes the system found.') } catch (e) { toast(e.message) } };
  }
  function knobs() {
    const E = S.edit, l = E && E.lanes.find(l => l.id === E.sel), k = c.width / 352, g = $('#gedit'); if (!l) return g.innerHTML = '';
    g.innerHTML = ['left', 'right'].map(s => l[s].slice(1).map((p, i) => `<circle class="plus" data-s="${s}" data-m="${i + 1}" cx="${(p[0] + l[s][i][0]) / 2}" cy="${(p[1] + l[s][i][1]) / 2}" r="${2.6 * k}"/>`).join('') + l[s].map((p, i) => `<circle class="knob" data-s="${s}" data-i="${i}" cx="${p[0]}" cy="${p[1]}" r="${3.6 * k}"/>`).join('')).join('');
  }
  const redraw = () => { lanes(); knobs(); editor() };
  const undo = () => { const E = S.edit; if (E?.undo.length) { E.lanes = JSON.parse(E.undo.pop()); if (!E.lanes.some(l => l.id === E.sel)) E.sel = null; redraw() } };
  onkeydown = e => { if (S.edit && (e.ctrlKey || e.metaKey) && e.key === 'z') { e.preventDefault(); undo() } };
  $('#fix').onclick = () => { if (S.edit) return close(); S.edit = {lanes:JSON.parse(JSON.stringify(c.lanes)).map(({id, type, dir, left, right}) => ({id, type, dir, left, right})), sel:null, undo:[]}; vid.pause(); const im = $('.stage img'); im.src = `/media/empty/${id}`; im.hidden = false; vid.hidden = msg.hidden = true; B.innerHTML = ''; $('#ctl').style.visibility = 'hidden'; $('#fix').disabled = true; redraw() };
  function close() { S.edit = null; $('.stage img').hidden = true; vid.hidden = false; $('#gedit').innerHTML = ''; $('#ctl').style.visibility = ''; $('#fix').disabled = false; frame.h = null; side(); lanes(); vid.play().catch(() => {}); $('#play').textContent = 'Pause' }
  const xy = e => { const r = svg.getBoundingClientRect(); return [Math.min(c.width, Math.max(0, (e.clientX - r.left) / r.width * c.width)), Math.min(c.height, Math.max(0, (e.clientY - r.top) / r.height * c.height))].map(v => Math.round(v * 10) / 10) };
  let lastTap = 0;
  svg.onpointerdown = e => {
    const E = S.edit; if (!E) return; const k = e.target.closest('.knob'), m = e.target.closest('.plus'), p = e.target.closest('.lane'); let l = E.lanes.find(l => l.id === E.sel);
    if (p) { E.sel = +p.dataset.l; return redraw() } if (!k && !m) { E.sel = null; return redraw() }
    e.preventDefault(); const s = (k || m).dataset.s; let i;
    if (k && Date.now() - lastTap < 350) { lastTap = 0; i = +k.dataset.i; if (l[s].length > 2) { snap(); l[s].splice(i, 1); redraw() } return } lastTap = Date.now();
    snap(); if (m) { i = +m.dataset.m; l[s].splice(i, 0, xy(e)) } else i = +k.dataset.i;
    const from = l[s][i], mates = m ? [] : E.lanes.flatMap(o => o === l ? [] : [o.left, o.right].flatMap(a => a.flatMap((q, j) => near(q, from) ? [[a, j]] : [])));   // neighbors that share this edge move along
    let moved = false; svg.setPointerCapture(e.pointerId);
    svg.onpointermove = v => { const q = xy(v); if (!moved && Math.hypot(q[0] - from[0], q[1] - from[1]) < .8) return; moved = true; l[s][i] = q; for (const [a, j] of mates) a[j] = q.slice(); lanes(); knobs() };
    svg.onpointerup = svg.onpointercancel = () => { svg.onpointermove = svg.onpointerup = null; if (!moved && !m) E.undo.pop(); redraw() };
  };

  function fresh(n) { const old = S.look?.key, e = S.ev; c = n; cache = {}; cut(); S.seg = Math.min(S.seg, segs.length - 1); S.ev = e && c.events.find(x => Math.abs(x.first - e.first) < 1 && x.lane === e.lane) || null; S.look = c.looks.find(l => l.key === old) || seg().ok.at(-1); sub(); side(); timelines(); show(S.look); wait() }
  let poll; function wait() { clearTimeout(poll); if (c.updating) poll = setTimeout(async () => { if (location.hash !== want) return; if (S.edit) return wait(); try { const n = await api('camera/' + id); if (!n.updating) fresh(n); else wait() } catch { wait() } }, 2000) }
  if ($('#sd')) $('#sd').onchange = e => location.hash = '#/c/' + encodeURIComponent(id.replace(/\.(before|after)$/, '')) + '.' + e.target.value;
  if (!c.looks.some(good)) { sub(); $('#side').innerHTML = '<p class="soft">No footage that can be judged from this period yet.</p>'; $('.view > div').hidden = true; return }
  cut(); S.seg = long(c) ? 0 : segs.length - 1; while (S.seg > 0 && !segs[S.seg].ok.length) S.seg--;
  if (!c.events.some(e => group(e) === S.filter)) S.filter = 'blocking';
  sub(); side(); timelines(); const b = c.events.filter(e => e.verdict === 'blocking' && e.last >= seg().a && e.first <= seg().b); show(seg().ok.at(long(c) ? 0 : -1)); lanes(); frame(); if (fix) $('#fix').click();
  if (!long(c)) timer = setInterval(async () => {                      // follow the camera while the newest look is on screen
    if (S.edit || document.hidden) return; try { const n = await api('camera/' + id); if (n.looks.at(-1).key === c.looks.at(-1).key) return; const at_end = S.look === seg().ok.at(-1) && S.seg === segs.length - 1 && !S.ev; fresh(n); if (at_end) { S.seg = segs.length - 1; timelines(); side(); show(seg().ok.at(-1)) } } catch {} }, 30000);
}

// ---------- live: Seattle cameras that play without a break, and the newest clip of every London camera
const JUDGED = {blocking:'Blocked', regular:'Regularly parked', unsure:"Can't tell", waiting:'Waiting', bus_stop:'Bus at its stop', allowed:'In its place'};
const VEHICLE = {car:'Car', van:'Van', truck:'Truck', bus:'Bus', motorcycle:'Motorcycle', bicycle:'Bicycle'};
const ago = t => { const m = Math.round((Date.now() / 1000 - t) / 60); return m < 1 ? 'just now' : m < 90 ? m + ' min ago' : Math.round(m / 60) + ' hours ago' };
const OFF = {offline:'This camera is off right now', frozen:'The picture is frozen', corrupt:"This clip can't be read", missing:'No clip from this camera right now'};
async function live(one, my) {
  const V = await api('streams'), L = (await api('cameras')).filter(c => c.place === 'London' && !c.busy); if (my !== turn) return; if (one && ![...V, ...L].some(c => c.id === one)) throw Error('There is no such camera.');
  document.title = 'Live · LaneWatch'; const T = new Map(), S = {cams:{}, only:false, lanes:store.get('lanes', true)}; let raf, timer, io, off = false;
  stop = () => { off = true; cancelAnimationFrame(raf); clearTimeout(timer); io?.disconnect(); clearTimeout(pull.t); for (const t of T.values()) if (t.vid) { t.vid.removeAttribute('src'); t.vid.load() } };
  const flow = V.find(c => c.id === one), tile = c => V.includes(c) ? `<div class="stage" style="aspect-ratio:352/${one ? 230 : 198}"><canvas style="background:url(/media/road/${encodeURIComponent(c.id)}) center/100% 100%"></canvas><svg viewBox="0 0 704 396" preserveAspectRatio="none"><g class="gl"></g><g class="gb"></g></svg><span class="flag" hidden></span></div>` : `<div class="stage" style="aspect-ratio:352/288"><video muted playsinline loop poster="/media/empty/${encodeURIComponent(c.id)}"></video><svg viewBox="0 0 352 288" preserveAspectRatio="none"><g class="gl"></g><g class="gb"></g></svg><span class="flag" hidden></span></div>`;
  const about = flow ? 'Live video. It runs a few seconds late, because the system checks it on the way.' : 'Each camera sends about 10 seconds of video roughly every 5 minutes. You see the newest clip in a loop, with what the system found in it.';
  if (one) { const c = flow || L.find(c => c.id === one); document.title = c.name + ' · Live · LaneWatch';
    main.innerHTML = `<div class="top" style="margin:0"><div><h1>${place(c)}</h1><p class="soft">${about}</p></div><div class="row"><a class="btn" href="#/live">All live cameras</a>${flow ? '' : `<a class="btn" href="#/c/${encodeURIComponent(one)}">Open the log</a>`}</div></div><div class="view"><div class="cam" data-id="${esc(one)}">${tile(c)}<div class="controls"><button id="play">Pause</button><button id="tg"></button><span class="soft when">${flow ? 'Connecting' : 'Getting the newest clip'}</span></div><div class="key" id="key"></div></div><aside><h2>Standing in the road</h2><div class="list" id="found"></div></aside></div>${foot(c)}`;
    const name = () => $('#tg').textContent = S.lanes ? 'Hide lanes' : 'Show lanes'; name(); $('#tg').onclick = () => { S.lanes = !S.lanes; store.set('lanes', S.lanes); name(); draw(T.get(one)) };
    $('#play').hidden = !!flow; $('#play').onclick = () => { const v = T.get(one).vid; v.paused ? v.play().catch(() => {}) : v.pause(); $('#play').textContent = v.paused ? 'Play' : 'Pause' };
  } else {
    main.innerHTML = `<div class="top"><div><h1>Live</h1><p class="soft" id="note" role="status">Starting</p></div><div class="row"><input type="search" id="find" placeholder="Find a street" aria-label="Find a street"><button id="only" aria-pressed="false">Blocked now</button></div></div>${V.length ? `<section><h2>Seattle, continuous</h2><p class="soft gap">Live video with detection. It runs a few seconds late, because the system checks it on the way.</p><div class="streets wide">${V.map(card).join('')}</div></section>` : ''}<section><h2>London, newest clips</h2><p class="soft gap" style="max-width:80ch">${about}</p><div class="streets">${L.map(card).join('')}</div></section><p class="soft" id="none" hidden></p>${foot(L[0] || {})}`;
    $('#find').oninput = sift; $('#only').onclick = () => { S.only = !S.only; $('#only').classList.toggle('on', S.only); $('#only').setAttribute('aria-pressed', S.only); sift() };
  }
  function card(c) { return `<div class="street cam" data-id="${esc(c.id)}"><a class="go" href="#/live/${encodeURIComponent(c.id)}" aria-label="${esc(c.name)}">${tile(c)}</a><b>${place(c)}</b><span class="soft small when">${V.includes(c) ? 'Connecting' : 'Getting the newest clip'}</span></div>` }
  function foot(c) { return `<p class="foot">Red is judged blocked, dashed can't be told, yellow is waiting, blue is in its place, orange is regularly parked, thin white is moving. One short clip often can't show whether a vehicle is waiting or parked, and the system makes mistakes. The three streets with recorded US video are only under Streets. What you see here isn't saved or added to the log. ${esc(one ? c.credit || '' : [V[0]?.credit, c.credit].filter(Boolean).join('. '))}</p>` }
  const blocked = i => S.cams[i]?.stands?.blocking || T.get(i)?.stands?.filter(s => s.verdict === 'blocking').length || 0;
  function sift() { const q = $('#find').value.toLowerCase(); let n = 0; for (const c of [...V, ...L]) { const h = !c.name.toLowerCase().includes(q) || S.only && !blocked(c.id); T.get(c.id).el.hidden = h; n += !h } for (const s of document.querySelectorAll('#main section')) s.hidden = !s.querySelector('.cam:not([hidden])'); $('#none').hidden = !!n; $('#none').textContent = S.only ? 'No camera shows a blocked lane right now.' : 'No street by that name.' }
  io = new IntersectionObserver(E => { let more = false; for (const e of E) { const t = T.get(e.target.dataset.id); t.on = e.isIntersecting; more ||= t.on; if (!t.vid) { if (!t.on) { t.buf = []; t.zero = null } } else if (t.on) fill(t); else t.vid.pause() } if (more) { clearTimeout(timer); timer = setTimeout(poll, 250) } }, {rootMargin:'120px'});
  for (const el of document.querySelectorAll('.cam')) { const t = {id:el.dataset.id, el, vid:$('video', el), gl:$('.gl', el), gb:$('.gb', el), on:false}; T.set(t.id, t); io.observe(el); if (!t.vid) { Object.assign(t, {can:$('canvas', el), n:0, buf:[], zero:null, stands:[]}); continue } t.vid.onerror = () => { if (t.vid.getAttribute('src')) { t.key = t.r = null; t.gl.innerHTML = t.gb.innerHTML = t.last = '' } } }
  function draw(t) {
    const r = t.r; t.gl.innerHTML = r && S.lanes ? r.lanes.map(l => `<polygon class="lane" points="${l.points.map(p => p.join()).join(' ')}" fill="${COLOR[l.type]}" stroke="${COLOR[l.type]}"><title>${esc(l.name)}</title></polygon>`).join('') : '';
    if (r) $('svg', t.el).setAttribute('viewBox', `0 0 ${r.size[0]} ${r.size[1]}`);
    if (!one) return; const has = r ? [...new Set(r.lanes.map(l => l.type))] : []; $('#key').innerHTML = has.map(k => `<span><i style="border-color:${COLOR[k]};background:${COLOR[k]}55"></i>${TYPE[k]}</span>`).join('');
    const order = Object.keys(JUDGED), lane = i => r.lanes.find(l => l.id === i)?.name || ''; $('#found').innerHTML = !r ? '<p class="empty">Not checked yet.</p>' : !r.lined && !OFF[r.status] ? "<p class=\"empty\">The picture can't be lined up with this camera's lanes, because it is turned or too dark. Vehicles are marked, but not judged.</p>" : r.stops.slice().sort((a, b) => order.indexOf(a.verdict) - order.indexOf(b.verdict)).map(s => `<div class="ev still"><i class="mark ${s.verdict}"></i><span><b>${JUDGED[s.verdict]}: ${VEHICLE[s.type] || s.type}, ${esc(s.lanes.map(lane).filter(Boolean).join(' and ') || lane(s.lane))}</b><span class="soft small">${esc(cap(s.why))}${s.since ? `. There for ${lasted(Date.now() / 1000 - s.since)}` : ''}</span></span></div>`).join('') || `<p class="empty">Nothing stands in a lane ${flow ? 'right now' : 'in this clip'}.</p>`;
  }
  // continuous cameras: about a second of pictures at a time, played from a short buffer so that the picture doesn't stutter
  async function pull() {
    clearTimeout(pull.t); if (off) return; const Q = [...T.values()].filter(t => t.can && t.on && !t.el.hidden);
    if (Q.length && !document.hidden) try {
      const x = await api('stream/' + Q.map(t => t.id + ':' + t.n).join()); if (off) return;
      for (const t of Q) { const r = x[t.id]; if (!r) continue; const key = JSON.stringify([r.lanes, r.size]);
        if (r.size && key !== t.shape) { t.shape = key; t.r = {...r, stops:t.stands, status:'ok'}; t.can.width = r.size[0]; t.can.height = r.size[1]; if (one) t.can.parentNode.style.aspectRatio = r.size.join('/'); draw(t) }
        for (const b of r.batches) { if (b.n <= t.n) continue; t.n = b.n; for (const f of b.frames) t.buf.push({...f, stands:b.stands}) }
        t.info = r.note || (!r.lined ? 'Live, but this camera is turned, so no lanes' : 'Live' + (r.sure ? '' : ', lanes may be off')); if (!t.buf.length && t.zero === null && r.note) $('.when', t.el).textContent = r.note + (t.drawn ? '' : '. This is an old still picture') }
    } catch {}
    if (!off) pull.t = setTimeout(pull, 400);
  }
  function play(t, now) {
    const B = t.buf; if (!B.length) { t.zero = null; return }
    if (t.zero === null) { if (B.at(-1).t - B[0].t < 2.5) return; t.zero = now / 1000 - B[0].t }
    if (B.at(-1).t - (now / 1000 - t.zero) > 14) t.zero = now / 1000 - B.at(-1).t + 5;            // too far behind: jump ahead
    let f; while (B.length && B[0].t <= now / 1000 - t.zero) f = B.shift(); if (!f || t.decoding) return; t.decoding = true;
    const im = new Image(); im.onload = () => { t.decoding = false; if (off) return; t.drawn = true; t.can.getContext('2d').drawImage(im, 0, 0, t.can.width, t.can.height);
      t.gb.innerHTML = f.b.filter(b => !f.stands.some(s => same(b, s.box))).map(b => rect(b, '')).join('') + f.stands.map(s => rect(s.box, s.verdict)).join('');
      if (f.stands !== t.stands) { t.stands = f.stands; if (t.r) t.r.stops = f.stands; told(t) } else if (t.info !== t.said) told(t) }; im.onerror = () => t.decoding = false; im.src = 'data:image/jpeg;base64,' + f.j;
  }
  const rect = (b, k) => `<rect class="box ${k}" x="${b[0]}" y="${b[1]}" width="${Math.max(0, b[2] - b[0])}" height="${Math.max(0, b[3] - b[1])}" rx="1.5"/>`;
  function told(t) { const n = {}, f = $('.flag', t.el); for (const s of t.stands) n[s.verdict] = (n[s.verdict] || 0) + 1; t.said = t.info; $('.when', t.el).textContent = t.info + (one || !tally(n) ? '' : ', ' + tally(n)); f.hidden = !n.blocking; f.textContent = n.blocking === 1 ? 'Blocked' : n.blocking + ' blockages'; if (one) draw(t) }
  const tally = n => Object.entries(n).filter(([k]) => k !== 'blocking').sort((a, b) => Object.keys(JUDGED).indexOf(a[0]) - Object.keys(JUDGED).indexOf(b[0])).slice(0, 2).map(([k, v]) => v + ' ' + ({regular:'regularly parked', unsure:'unclear', waiting:'waiting', bus_stop:'at a bus stop', allowed:'in place'})[k]).join(', ');
  async function fill(t) {                       // put the newest clip and its boxes on a tile
    const s = S.cams[t.id]; if (!s) return; const w = $('.when', t.el), f = $('.flag', t.el), n = s.stands || {};
    const more = tally(n); w.textContent = OFF[s.status] || `Filmed ${ago(s.t)}` + (!s.ready ? ', not checked yet' : !s.lined ? ', camera turned or too dark for lanes' : more && !one ? ', ' + more : '');
    f.hidden = !n.blocking; f.textContent = n.blocking === 1 ? 'Blocked' : n.blocking + ' blockages';
    if (!t.on || !s.key) return;
    if (t.key !== s.key) { t.key = s.key; t.r = null; t.gb.innerHTML = t.last = ''; draw(t); t.vid.src = `/media/live/${t.id}/${s.key}.mp4` }
    if (t.vid.paused && !(one && $('#play').textContent === 'Play')) t.vid.play().catch(() => {});
    if (s.ready && !t.r && t.asking !== s.key) { const k = t.asking = s.key; try { const r = await api(`live/${t.id}/${k}`); if (t.key === k) { t.r = r; draw(t) } } catch {} finally { t.asking = null } }
  }
  async function poll() {
    clearTimeout(timer); if (off) return;
    if (!document.hidden) try {
      const see = [...T.values()].filter(t => t.on && !t.el.hidden).map(t => t.id), x = await api('live?see=' + see.join()); if (off) return; S.cams = x.cams;
      if (!one) { const C = Object.values(S.cams), done = C.filter(s => s.ready).length, b = [...V, ...L].filter(c => blocked(c.id)).length; $('#note').textContent = x.note ? x.note + '. This can take a minute.' : done < L.length ? `${done} of ${L.length} London cameras checked so far. The ones on screen go first.` : `All ${L.length} London cameras checked.`; $('#only').textContent = `Blocked now (${b})`; if (S.only) sift() }
      else if (x.note) $('.when').textContent = x.note + '. This can take a minute.';
      for (const t of T.values()) if (!t.vid) { if (x.note && !t.stands.length && !t.info) $('.when', t.el).textContent = x.note } else if (!(one && x.note && !S.cams[one])) fill(t);
    } catch (e) { const w = one ? $('.when') : $('#note'); if (w && !off) w.textContent = "LaneWatch doesn't answer. Is it still running?" }
    clearTimeout(timer); if (!off) timer = setTimeout(poll, 3000);
  }
  let tick = 0; (function frame(now) { raf = requestAnimationFrame(frame); if (tick++ % 3) return; for (const t of T.values()) if (t.can && t.on) play(t, now ?? performance.now());       // boxes follow the video about 20 times a second
    for (const t of T.values()) { if (!t.vid || !t.on || !t.r || t.el.hidden) continue; const s = t.vid.currentTime; let h = '';
      const st = t.r.stops.filter(x => s >= x.a - .2 && s <= x.b + .2); const R = rect;
      for (const k of t.r.tracks) { const b = at(k, s); if (b && !st.some(x => same(b, x.box))) h += R(b, '') } for (const x of st) h += R(x.box, x.verdict);
      if (h !== t.last) t.gb.innerHTML = t.last = h } })();
  poll(); pull();
}

// ---------- before and after
async function compare(my) {
  document.title = 'Before and after · LaneWatch'; const L = (await api('cameras')).filter(c => c.clock !== false && !c.study); if (my !== turn) return; const cams = {}, get = async i => cams[i] ??= await api('camera/' + i);
  const iso = t => { const d = new Date(t * 1000), p = Object.fromEntries(new Intl.DateTimeFormat('en-CA', {timeZone:'Europe/London', hour12:false, year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit'}).formatToParts(d).map(x => [x.type, x.value])); return `${p.year}-${p.month}-${p.day}T${p.hour === '24' ? '00' : p.hour}:${p.minute}` };
  const un = s => { let t = Date.parse(s + 'Z') / 1000; const d = Date.parse(iso(t) + 'Z') / 1000 - t; return t - d };
  if (!L.length) return main.innerHTML = '<h1>Before and after</h1><p class="soft">There is no dated footage yet.</p>';
  const a = Math.min(...L.map(c => c.first)), b = Math.max(...L.map(c => c.last)) + 60, mid = (a + b) / 2;
  const F = store.get('compare', null) || {s:'', l:null, c:'', k:null, d:[iso(a), iso(mid), iso(mid), iso(b)]};
  const opt = (v, none) => (none ? `<option value="">None</option>` : '') + L.slice().sort((x, y) => x.name.localeCompare(y.name)).map(c => `<option value="${c.id}" ${c.id === v ? 'selected' : ''}>${esc(c.name)}</option>`).join('');
  main.innerHTML = `<h1>Before and after</h1><p class="soft" style="max-width:68ch;margin-top:4px">Measures how much of the time a lane was occupied before and after a change, and takes away what happened on a street where nothing changed. This is for the London cameras. For a street of your own, set the redesign date on <a href="#/analyze" class="yes1">its page under Analyze</a>.</p>
  <div class="cmp"><form><fieldset><legend>Measure</legend><select id="wh" aria-label="Measure">${Object.entries(WHAT).map(([k, n]) => `<option value="${k}" ${k === (F.w || 'stood') ? 'selected' : ''}>${n}</option>`).join('')}</select></fieldset><fieldset><legend>Street that changed</legend><select id="cs" aria-label="Street"><option value="">Pick a street</option>${opt(F.s)}</select><select id="cl" aria-label="Lane"></select></fieldset><fieldset><legend>Control street</legend><select id="cc" aria-label="Control street">${opt(F.c, true)}</select><select id="ck" aria-label="Control lane"></select></fieldset>
  <fieldset><legend>Before</legend><div class="two"><label>From<input type="datetime-local" id="d0" value="${F.d[0]}"></label><label>To<input type="datetime-local" id="d1" value="${F.d[1]}"></label></div></fieldset><fieldset><legend>After</legend><div class="two"><label>From<input type="datetime-local" id="d2" value="${F.d[2]}"></label><label>To<input type="datetime-local" id="d3" value="${F.d[3]}"></label></div></fieldset><p class="soft small">London time. Footage runs from ${new Date(a * 1000).toLocaleString('en-US', {timeZone:'Europe/London', month:'short', day:'numeric', hour:'numeric', minute:'2-digit'})} to ${new Date(b * 1000).toLocaleString('en-US', {timeZone:'Europe/London', month:'short', day:'numeric', hour:'numeric', minute:'2-digit'})}. Only the same times of day are compared.</p></form><section id="res" aria-live="polite"></section></div>`;
  const typeOf = async () => $('#cs').value && (await get($('#cs').value)).lanes.find(l => l.id == $('#cl').value)?.type;
  const fill = async (s, l, v, type) => { const i = $(s).value, e = $(l); e.hidden = !i; if (!i) return; const c = await get(i); e.innerHTML = c.lanes.filter(l => type ? l.type === type : ['travel', 'bus', 'bike'].includes(l.type)).map(l => `<option value="${l.id}" ${l.id == v ? 'selected' : ''}>${esc(l.name)}</option>`).join('') || '<option value="">No lane of this type</option>' };
  async function run() {
    F.w = $('#wh').value; F.s = $('#cs').value; F.l = $('#cl').value; F.c = $('#cc').value; F.k = $('#ck').value; F.d = [0, 1, 2, 3].map(i => $('#d' + i).value); store.set('compare', F); const T = F.d.map(un), R = $('#res'); if (!F.s) return R.innerHTML = '<p class="soft">Pick the street that changed, and a control street where nothing changed.</p>';
    if (T.some(isNaN) || T[0] >= T[1] || T[2] >= T[3]) return R.innerHTML = '<p class="soft">Each period needs a start before its end.</p>';
    let r; try { r = await api('compare', {lanes:[[F.s, +F.l]], control:F.c && F.k ? [[F.c, +F.k]] : [], before:T.slice(0, 2), after:T.slice(2), what:F.w}) } catch (e) { return R.textContent = e.message }
    if (!r.ok) return R.innerHTML = `<p class="say">Nothing to compare yet</p><p class="soft" style="margin-top:8px">${esc(r.say)}</p>`;
    if (!r.enough) return R.innerHTML = `<p class="say">${esc(r.say)}</p><p style="margin-top:12px">${esc(r.more)}</p><p class="soft" style="margin-top:6px">So far there are ${r.street.looks[0]} looks before and ${r.street.looks[1]} after at the same times of day.</p>`;
    const rows = [['Street', r.street], ...(r.control ? [['Control', r.control]] : [])], W = 720, x0 = 90, x1 = 700, top = Math.max(.1, ...rows.flatMap(([, s]) => [s.before, s.after])) * 1.25, X = v => x0 + (x1 - x0) * Math.min(1, v / Math.min(1, top)); let y = 20, h = '';
    const max = Math.min(1, top), st = [.02, .05, .1, .2, .25].find(s => max / s <= 6) || .25; for (let v = 0; v <= max + 1e-9; v += st) h += `<line class="g" x1="${X(v)}" x2="${X(v)}" y1="8" y2="${rows.length * 92 + 8}"/><text class="s" x="${X(v)}" y="${rows.length * 92 + 28}" text-anchor="middle">${Math.round(v * 100)}%</text>`;
    for (const [n, s] of rows) { h += `<text x="0" y="${y + 38}" font-weight="600">${n}</text>`; for (const [k, v, q] of [['before', s.before, .45], ['after', s.after, 1]]) { h += `<rect x="${x0}" y="${y}" width="${Math.max(2, X(v) - x0)}" height="28" rx="2" fill="var(--red)" fill-opacity="${n === 'Street' ? q : 0}"/>` + (n === 'Street' ? '' : `<rect x="${x0}" y="${y}" width="${Math.max(2, X(v) - x0)}" height="28" rx="2" fill="var(--hatch)" fill-opacity="${q}"/>`) + `<text x="${X(v) + 8}" y="${y + 19}">${pct(v)} ${k}</text>`; y += 32 } y += 28 }
    const p = v => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v * 100).toFixed(1);
    R.innerHTML = `<p class="say">${esc(r.say)}</p><svg class="plot" viewBox="0 0 ${W} ${rows.length * 92 + 36}" role="img" aria-label="Share of time before and after">${h}</svg><p style="margin-top:20px">Change on the street${r.control ? ' minus change on the control' : ''}: ${p(r.effect)} points, likely between ${p(r.lo)} and ${p(r.hi)}.</p><table class="oth"><tr><th></th><th>Before</th><th>After</th><th>Change</th></tr>${Object.entries(r.others).map(([k, o]) => `<tr><td>${WHAT[k] || 'Regularly parked, may not be allowed'}</td><td>${pct(o.before)}</td><td>${pct(o.after)}</td><td>${p(o.effect)} points, ${p(o.lo)} to ${p(o.hi)}</td></tr>`).join('')}</table><p class="soft" style="margin-top:6px">Based on ${r.street.looks[0]} looks before and ${r.street.looks[1]} after, over ${r.street.hours} hours of the day seen in both periods.${r.control ? '' : ' Without a control street, anything else that changed in that time is counted too.'}</p>${r.more ? `<p class="soft" style="margin-top:6px">${esc(r.more)}</p>` : ''}<p class="soft" style="margin-top:6px">The range covers chance in what was filmed, not mistakes in the log. Those cancel out only if they are as common before as after.</p>`;
  }
  await fill('#cs', '#cl', F.l); await fill('#cc', '#ck', F.k, await typeOf()); if (my !== turn) return;
  const same = async v => { await fill('#cc', '#ck', v, await typeOf()); run() }; $('#cs').onchange = async () => { await fill('#cs', '#cl'); same() }; $('#cl').onchange = () => same(F.k); $('#cc').onchange = () => same(); for (const i of ['wh', 'ck', 'd0', 'd1', 'd2', 'd3']) $('#' + i).onchange = run; run();
}

async function route() {
  stop(); stop = () => {}; const my = ++turn, h = decodeURIComponent(location.hash.slice(2)); $('#nav-compare').classList.toggle('on', h === 'compare'); const lv = h === 'live' || h.startsWith('live/'); $('#nav-live').classList.toggle('on', lv); const an = h === 'analyze' || h.startsWith('analyze/'); $('#nav-analyze').classList.toggle('on', an); $('#nav-streets').classList.toggle('on', h !== 'compare' && !lv && !an); scrollTo(0, 0);
  try { if (h === 'compare') await compare(my); else if (an) await analyze(h.slice(8), my); else if (lv) await live(h.slice(5), my); else if (h.startsWith('c/')) await street(h.slice(2), my); else await streets(my) } catch (e) { main.innerHTML = `<h1>That didn't work</h1><p class="soft">${esc(e.message)}</p>` }
}
addEventListener('hashchange', route); route();
