'use strict';
// ---------- analyze a street: start, watch, stop, results, saved video, redesign
const DUR = s => s == null ? '' : s < 90 ? Math.round(s) + ' s' : s < 5400 ? Math.round(s / 60) + ' min' : (s / 3600).toFixed(1) + ' h';
const SIZE = b => b >= 2 ** 30 ? (b / 2 ** 30).toFixed(1) + ' GB' : b < 2 ** 20 ? (b ? 'under 1' : '0') + ' MB' : Math.round(b / 2 ** 20) + ' MB';
const PC = p => p == null ? '' : p === 0 ? '0%' : p < .001 ? 'under 0.1%' : (p * 100).toFixed(1) + '%';
const THINGS = {cone:'traffic cone', barrel:'barrel', bin:'dumpster or bin', cart:'cart', box:'box'};
const DONE = {done:'Finished', failed:'Failed', interrupted:'Interrupted', starting:'Starting', running:'Running', stopping:'Stopping'};
const live_ = s => ['starting', 'running', 'stopping'].includes(s.state);
const stamp = (t, tz, o = {month:'short', day:'numeric', hour:'numeric', minute:'2-digit'}) => new Date(t * 1000).toLocaleString('en-US', {timeZone:tz, ...o});
const iso_ = (t, tz) => { const p = Object.fromEntries(new Intl.DateTimeFormat('en-CA', {timeZone:tz, hourCycle:'h23', year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit'}).formatToParts(new Date(t * 1000)).map(x => [x.type, x.value])); return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}` };
const ask = (el, f) => async e => { e?.preventDefault?.(); const b = el.matches?.('form') ? el.querySelector('button.main') : el, was = b.textContent; b.disabled = true; try { await f(e) } catch (x) { toast(x.message) } finally { b.disabled = false; b.textContent = was } };

function phase(s) {
  const n = s.now;
  if (s.state === 'interrupted') return 'LaneWatch was closed while this was running. What was done is kept.';
  if (!live_(s)) return s.note || '';
  if (s.state === 'stopping') return 'Stopping. The last part is being finished.';
  if (n.busy) return n.busy; if (n.note) return n.note;
  if (n.phase === 'loading' || !n.phase) return 'Loading the detector. This takes about half a minute.';
  if (n.phase === 'judging') return 'Judging what was found';
  if (s.kind === 'file') return n.total ? `${DUR(n.pos || 0)} of ${DUR(n.total)} done` : 'Reading the file';
  return 'Watching' + (n.picture ? `, last picture at ${new Date(n.picture * 1000).toLocaleTimeString('en-US')} your time, ${Math.max(0, Math.round(Date.now() / 1000 - n.picture))} s ago` : '') + (n.lag > 30 && !n.missed && s.kind !== 'file' ? '. This computer is busy and works through the pictures late. None of them is lost' : '') + (s.kind === 'stills' && n.step ? `. A new picture comes about every ${Math.round(n.step)} s` : '');
}

async function analyze(cam, my) {
  if (cam) return study(cam, my); document.title = 'Analyze · LaneWatch';
  let D = await api('studies'), timer; if (my !== turn) return; stop = () => clearTimeout(timer); const zones = Intl.supportedValuesOf('timeZone'), here = Intl.DateTimeFormat().resolvedOptions().timeZone;
  main.innerHTML = `<h1>Analyze a street</h1><p class="soft lead">Pick a video, see what blocks the lanes, and export the result. The video you analyze stays where it is.</p>
  <div class="an"><form class="edit" id="new">
    <fieldset class="pick"><legend>What to watch</legend>${[['file', 'Video file'], ['live', 'City camera'], ['stream', 'My own stream'], ['stills', 'My own camera with single pictures']].map(([k, n], i) => `<label><input type="radio" name="k" value="${k}" ${i ? '' : 'checked'}><span>${n}</span></label>`).join('')}</fieldset>
    <div data-for="file"><label>File<span class="row nowrap"><input type="text" id="path" placeholder="C:\\videos\\monday.mp4"><button type="button" id="browse">Choose</button></span></label><label>When the file starts<input type="datetime-local" id="start" step="1"></label><p class="soft small">Local time of the street. Leave it empty if you don't know. Time of day and before and after need it.</p></div>
    <div data-for="live"><label>Camera<select id="live">${[...new Set(D.live.map(x => x.place))].map(p => `<optgroup label="${esc(p)}">${D.live.filter(x => x.place === p).map(x => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join('')}</optgroup>`).join('')}</select></label><p class="soft small">New York sends single pictures, Seattle sends video.</p></div>
    <div data-for="stream"><label>Address<input type="text" id="url" placeholder="rtsp://192.168.1.20/stream"></label></div>
    <div data-for="stills"><label>Address of the picture<input type="text" id="pic" placeholder="https://camera.example/street.jpg"></label><label>Seconds between pictures<input type="number" id="every" min="2" max="60" step="1" value="2"></label><p class="soft small">Repeated pictures are skipped. With a picture every 2 seconds, short stops are easy to miss.</p></div>
    <p class="soft small" data-for="stream stills">Use only cameras you are allowed to record.</p>
    <label>Street<select id="street"><option value="">A new street</option>${D.streets.map(x => `<option value="${esc(x.id)}">${esc(x.name)}</option>`).join('')}</select></label>
    <div id="fresh"><label>Name<input type="text" id="name" maxlength="80" placeholder="Main St at 5th Ave"></label><div class="two"><label>People drive on the<select id="drive"><option value="right">right</option><option value="left">left</option></select></label><label data-for="file stream stills">Time zone<select id="tz">${zones.map(z => `<option ${z === here ? 'selected' : ''}>${z}</option>`).join('')}</select></label></div></div>
    <fieldset class="pick"><legend>What to keep</legend><label><input type="radio" name="s" value="results" checked><span>Results only</span></label><label><input type="radio" name="s" value="video"><span>Results and video</span></label></fieldset>
    <div id="cut" hidden><div class="two"><label>Stop saving video after, minutes<input type="number" id="cm" min="1" placeholder="No limit"></label><label>or after, MB<input type="number" id="cs" min="10" placeholder="No limit"></label></div><p class="soft small">The analysis goes on after that. You can also stop saving at any moment. People are blurred in saved video.</p></div>
    <label data-for="live stream stills">Stop the analysis after, minutes<input type="number" id="end" min="1" placeholder="Until I stop it"></label>
    <div class="row" style="margin-top:20px"><button class="main">Start</button></div></form>
  <section><h2>Your streets</h2><div id="mine"></div><div id="space" class="soft"></div></section></div>`;
  const kind = () => $('[name=k]:checked').value, sync = () => { const k = kind(); for (const e of document.querySelectorAll('[data-for]')) e.hidden = !e.dataset.for.split(' ').includes(k); $('#fresh').hidden = !!$('#street').value; $('#cut').hidden = $('[name=s]:checked').value !== 'video'; $('#name').placeholder = k === 'live' ? 'Same as the camera' : 'Main St at 5th Ave' };
  $('#new').onchange = sync; sync();
  $('#browse').onclick = ask($('#browse'), async () => { $('#browse').textContent = 'Opening'; const r = await api('pick', {}); if (r.path) $('#path').value = r.path });
  $('#new').onsubmit = ask($('#new'), async () => {
    const k = kind(), v = i => $(i).value.trim() || null, c = v('#street'), b = {saving:$('[name=s]:checked').value, camera:c};
    if (k === 'live') b.stream = $('#live').value; else Object.assign(b, {kind:k, source:v(k === 'file' ? '#path' : k === 'stream' ? '#url' : '#pic'), tz:$('#tz').value});
    if (k === 'file') b.start = v('#start'); else b.end_min = v('#end'); if (k === 'stills') b.every = v('#every'); if (!c) Object.assign(b, {name:v('#name'), drive:$('#drive').value});
    if (b.saving === 'video') Object.assign(b, {cut_min:v('#cm'), cut_mb:v('#cs')});
    const s = await api('study', b); location.hash = '#/analyze/' + s.camera;
  });
  function draw() {
    $('#mine').innerHTML = D.streets.length ? D.streets.slice().reverse().map(x => { const S = D.list.filter(s => s.camera === x.id), r = S.find(live_); return `<a class="mine" href="#/analyze/${encodeURIComponent(x.id)}">${x.picture ? `<img alt="" src="/media/empty/${encodeURIComponent(x.id)}">` : '<span class="ph"></span>'}<span><b>${esc(x.name)}</b><span class="soft small">${r ? esc(phase(r)) : `${DUR(x.watched) || '0 s'} analyzed`}${x.redesign ? '. Has a redesign date' : ''}</span></span>${r ? '<span class="dot">Running</span>' : ''}</a>` }).join('') : '<p class="soft" style="margin-top:8px">Nothing here yet. Start with a video file on the left, or try a city camera.</p>';
    const s = D.space; $('#space').innerHTML = `<h3>Saved video</h3><p>${SIZE(s.used)} used. Saving ends by itself at <input type="number" id="gb" min="0.1" step="0.5" value="${+(s.limit / 2 ** 30).toFixed(1)}" aria-label="Limit for saved video in GB"> GB${s.left < 2 ** 30 ? `, ${SIZE(s.left)} left` : ''}.</p>`;
    $('#gb').onchange = async e => { try { D.space = await api('space', {gb:e.target.value}); draw(); toast('Limit saved.') } catch (x) { toast(x.message) } };
  }
  draw(); (function poll() { timer = setTimeout(async () => { try { if (!document.hidden) { D = await api('studies'); if (my === turn && document.activeElement?.id !== 'gb') draw() } } catch {} if (my === turn) poll() }, 3000) })();
}

// one street: what runs, what was found, what is saved, the redesign
async function study(cam, my) {
  let D = await api('studies'), st = D.streets.find(x => x.id === cam), R = await api('results/' + cam), timer, side = null, showAll = false, cmp = null; if (!st) throw Error('There is no such street.'); if (my !== turn) return;
  stop = () => clearTimeout(timer); document.title = st.name + ' · Analyze · LaneWatch'; const enc = encodeURIComponent(cam);
  main.innerHTML = `<div class="top" style="margin:0"><div><h1>${esc(st.name)}</h1><p class="soft" id="sub"></p></div><div class="row"><a class="btn" id="open" href="#/c/${enc}">Video and timeline</a><select id="out" aria-label="Export"><option value="">Export</option><option value="report">Report (web page to read or print)</option><option value="lanes">Lanes (CSV)</option><option value="blockages">Every blockage (CSV)</option><option value="hours">By hour (CSV)</option></select></div></div>
  <div id="run"></div><div id="tabs" class="chips"></div><div id="res"></div><section id="red"></section><section id="runs"></section>`;
  $('#out').onchange = e => { const v = e.target.value; e.target.value = ''; if (v === 'report') window.open(`/api/report/${enc}`, '_blank'); else if (v) location.href = `/api/table/${enc}/${v}` };
  const mine = () => D.list.filter(s => s.camera === cam);

  function running() {
    const s = mine()[0], el = $('#run'); if (!s || !(live_(s) || s.state === 'interrupted' || s.state === 'failed')) return el.innerHTML = '';
    const n = s.now, v = s.saving === 'video', p = s.kind === 'file' && n.total ? Math.min(1, n.pos / n.total) : null;
    if (el.contains(document.activeElement) && document.activeElement.matches('input')) return;
    el.innerHTML = `<div class="edit run"><div class="row"><b>${DONE[s.state]}</b><span>${esc(phase(s))}</span></div>${p != null && live_(s) ? `<div class="prog" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(p * 100)}"><i style="width:${p * 100}%"></i></div>` : ''}
      <p class="soft small">${live_(s) ? (v ? `Saving video: ${SIZE(n.bytes || 0)} so far${s.cut_min ? `, until ${s.cut_min} minutes` : ''}${s.cut_mb ? `, until ${s.cut_mb} MB` : ''}.` : `Only the results are kept.${s.video_bytes ? ` ${SIZE(s.video_bytes)} of video from before is saved.` : ''}`) : ''} ${live_(s) && s.note ? esc(s.note) : ''}${s.end_min && live_(s) ? ` Ends after ${s.end_min} minutes.` : ''}${n.missed ? ` ${n.missed} pictures were skipped because this computer couldn't keep up.` : ''}</p>
      <div class="row">${live_(s) ? `<button id="halt" ${s.state === 'stopping' ? 'disabled' : ''}>Stop the analysis</button><button id="vid">${v ? 'Stop saving video' : 'Save video from now on'}</button>` : `<button class="main" id="again">Go on</button>${s.state === 'interrupted' ? '<button id="halt">End it here</button>' : ''}`}</div></div>`;
    const go = (b, path, body) => { if ($(b)) $(b).onclick = ask($(b), async () => { await api(`study/${s.id}/${path}`, body || {}); await look(true) }) };
    go('#halt', 'stop'); go('#again', 'resume'); go('#vid', 'saving', {to:v ? 'results' : 'video'});
  }

  function results() {
    const el = $('#res'), S = R.sides; side = side && S.some(x => x.side === side) ? side : S.at(-1).pieces ? S.at(-1).side : S[0].side; const x = S.find(q => q.side === side) || S[0];
    $('#tabs').innerHTML = S.length > 1 ? S.map(q => `<button data-s="${q.side}" class="${q.side === x.side ? 'on' : ''}">${q.side === 'before' ? 'Before the redesign' : 'After the redesign'}</button>`).join('') : ''; for (const b of $('#tabs').querySelectorAll('button')) b.onclick = () => { side = b.dataset.s; results() };
    $('#open').href = '#/c/' + enc + (x.side ? '.' + x.side : ''); $('#open').hidden = !x.pieces;
    $('#sub').textContent = x.pieces ? (x.clock ? `${stamp(x.first, x.tz)} to ${stamp(x.last, x.tz)}, local time. ` : 'Footage without dates. ') + `${DUR(x.watched)} watched${x.dark > 5 ? `, ${DUR(x.dark)} without pictures` : ''}${x.turned ? `, ${DUR(x.turned)} not judged because the camera shows another view` : ''}.` : '';
    if (!x.pieces) return el.innerHTML = `<p class="soft pad">${mine().some(live_) ? 'The first results show up after about a minute of video.' : x.side ? 'No footage from this side of the redesign yet.' : 'No results yet.'}</p>`;
    const drives = x.lanes.filter(l => l.drives), few = drives.filter(l => l.watched), L = x.lanes, B = x.list.filter(e => e.result === 'blocking'), U = x.list.filter(e => e.result === 'unsure'), Q = showAll ? [...B, ...U].sort((a, b) => a.first - b.first) : B;
    const top = Math.max(1, ...x.hours.map(h => h.watched ? 100 * h.blocked / h.watched : 0)), kinds = Object.entries(x.types).map(([k, n]) => `${n} ${(THINGS[k] || k) + (n === 1 ? '' : k === 'bus' || k === 'box' ? 'es' : k === 'bin' ? '' : 's')}`).join(', ');
    el.innerHTML = `<div class="two sum"><div><div class="stage" style="aspect-ratio:${x.size[0]}/${x.size[1]}"><img alt="The street with its lanes" src="/media/empty/${enc}${x.side ? '.' + x.side : ''}?${x.pieces}"><svg viewBox="0 0 ${x.size.join(' ')}" preserveAspectRatio="none">${L.map(l => `<polygon class="lane" points="${[...l.left, ...l.right.slice().reverse()].map(p => p.join()).join(' ')}" fill="${COLOR[l.type]}" stroke="${COLOR[l.type]}"><title>${esc(l.name)}</title></polygon>`).join('')}</svg></div>
      <div class="row lanesrc">${L.length ? '' : R.updating && x.watched + x.turned < 90 ? '<b>Looking for the lanes.</b> This takes a minute or two. ' : '<b>No lanes found.</b> '}<span class="soft small">${!L.length ? '' : {auto:'The system found these lanes. Check them before you use the numbers.', hand:'An AI agent drew these lanes. Check them before you use the numbers.', copied:'These lanes are a copy of the ones from before. Check them against the new picture.', found:'The system found these lanes. Check them before you use the numbers.', none:'Draw the lanes, or let the system look for them.'}[x.source] || 'Lanes checked.'}</span><a class="btn" href="#/c/${enc}${x.side ? '.' + x.side : ''}/lanes">${L.length ? 'Check lanes' : 'Draw lanes'}</a>${x.side === 'after' && ['copied', 'none', 'found'].includes(x.source) ? '<button id="find">Find them again</button>' : ''}${x.side === 'after' && x.turned ? '<button id="newview">Use the new camera view</button>' : ''}</div></div>
      <div><p class="say">${x.blockages} blockage${x.blockages === 1 ? '' : 's'}${x.watched >= 3600 ? `, ${(x.blockages / x.watched * 3600).toFixed(1)} per hour` : ''}</p><p class="soft">${kinds ? esc(kinds) + '. ' : ''}${x.unsure ? `In ${x.unsure} more case${x.unsure === 1 ? '' : 's'} the pictures don't show whether a lane was blocked. ${x.unsure === 1 ? "It isn't" : "They aren't"} counted.` : ''}${R.updating ? ' New footage is being judged.' : x.pending ? ` ${x.pending} part${x.pending === 1 ? ' is' : 's are'} not judged yet.` : ''}</p>${R.failed ? '<p class="warn">The last search for lanes failed, so the lanes may be old or missing. Check them, or draw them yourself.</p>' : ''}
      <div class="scroll"><table class="oth num"><tr><th>Lane</th><th>Blockages</th><th>Time blocked</th><th>Typical</th><th>Longest</th><th>Can't tell</th></tr>${few.map(l => `<tr><td>${esc(l.name)}</td><td>${l.blocked.n}</td><td>${PC(l.blocked.share)}${l.range && x.watched >= 1800 ? `<br><span class="soft small">${PC(l.range[0])} to ${PC(l.range[1])}</span>` : ''}</td><td>${DUR(l.blocked.median)}</td><td>${DUR(l.blocked.longest)}</td><td>${PC(l.unsure.share)}</td></tr>`).join('')}</table></div>${few.length ? '' : '<p class="soft">No travel, bus or bike lane was visible long enough.</p>'}
      ${x.watched < 1800 ? '<p class="soft small">Short footage. Shares of time say little yet.</p>' : ''}</div></div>
      ${x.hours.length > 1 ? `<h2 class="gapup">When</h2><p class="soft small">Share of the watched time in which some lane was blocked, by ${x.clock ? 'hour of the day' : 'hour of the recording'}</p><div class="hrs">${x.hours.map(h => `<div title="${h.hour}:00, ${DUR(h.watched)} watched, ${h.n} blockages"><span class="small">${h.watched ? Math.round(100 * h.blocked / h.watched) + '%' : ''}</span><i style="height:${h.watched ? Math.max(1, 90 * 100 * h.blocked / h.watched / top) : 0}px"></i><span class="soft small">${h.hour}</span></div>`).join('')}</div>` : ''}
      <div class="row gapup"><h2>Every blockage</h2>${U.length ? `<button id="more" aria-pressed="${showAll}">${showAll ? "Hide what can't be told" : `Show ${U.length} that can't be told`}</button>` : ''}</div>
      ${Q.length ? `<div class="scroll"><table class="oth evs"><tr><th></th><th>Began</th><th>Seen for</th><th>What</th><th>Where</th><th>Why</th></tr>${Q.slice(0, 200).map(e => { const [a, b, c, d] = e.box, w = 84, h = 60, k = Math.min(w / ((c - a) * 1.5), h / ((d - b) * 1.4), 2), W = x.size[0], H = x.size[1]; return `<tr><td><span class="crop" style="width:${w}px;height:${h}px;display:block;background-image:url(/media/still/${enc}/${e.key}.jpg);background-size:${W * k}px ${H * k}px;background-position:${w / 2 - (a + c) / 2 * k}px ${h / 2 - (b + d) / 2 * k}px"></span></td><td>${x.clock ? stamp(e.first, x.tz, {month:'short', day:'numeric', hour:'numeric', minute:'2-digit', second:'2-digit'}) : e.at}</td><td>${DUR(e.seen)}${e.going ? ' or longer' : ''}</td><td>${esc(cap(THINGS[e.type] || e.type))}</td><td>${esc(e.lanes.join(', '))}</td><td class="soft">${e.result === 'unsure' ? "Can't tell: " : ''}${esc(e.why)}</td></tr>` }).join('')}</table></div>${Q.length > 200 ? `<p class="soft">The first 200 of ${Q.length}. The export has all.</p>` : ''}` : '<p class="soft">No blockage seen.</p>'}
      <p class="foot">A blockage is a judgment, and the system makes mistakes. Look at the entries under Video and timeline, where you can correct them. The range covers chance in what was filmed, not mistakes. ${esc(x.credit)}</p>`;
    if ($('#more')) $('#more').onclick = () => { showAll = !showAll; results() };
    if ($('#find')) $('#find').onclick = ask($('#find'), async () => { $('#find').textContent = 'Looking, up to a minute'; await api(`redesign/${enc}/find`, {}); toast('Done. Check the lanes.'); await look(true) });
    if ($('#newview')) $('#newview').onclick = ask($('#newview'), async () => { $('#newview').textContent = 'Looking, up to a minute'; await api(`redesign/${enc}/view`, {}); toast('The new view is used from now on. Check its lanes.'); await look(true) });
  }

  function redesign(open) {
    const r = R.redesign, el = $('#red'), tz = st.tz; if (!R.sides.some(x => x.pieces)) return el.innerHTML = '';
    if (!st.clock) return el.innerHTML = `<h2>Redesign</h2><p class="soft">This footage has no dates, so it can't be split into before and after. Analyze the files again as a new street, and say when each one starts.</p>`;
    const form = `<form class="edit" id="rf"><div class="two"><label>The street was rebuilt on<input type="datetime-local" id="ra" required value="${r ? iso_(r.at, tz) : ''}"></label><label>Note<input type="text" id="rn" maxlength="300" placeholder="Protected bike lane, one travel lane less" value="${esc(r?.note || '')}"></label></div><p class="soft small">Local time of the street, ${esc(tz)}. Each side then has lanes of its own. You can change the date at any time.</p><div class="row" style="margin-top:12px"><button class="main">${r ? 'Save' : 'Split here'}</button><button type="button" id="rx">Cancel</button>${r ? '<button type="button" id="rd">Remove the date</button>' : ''}</div></form>`;
    if (open) el.innerHTML = `<h2>Redesign</h2>${form}`;
    else if (!r) el.innerHTML = `<h2>Redesign</h2><p class="soft">Was this street rebuilt while you filmed it? Set the day, and compare before and after.</p><button id="ro" style="margin-top:10px">Set the redesign date</button>`;
    else { const c = cmp; el.innerHTML = `<div class="row"><h2>Before and after the redesign</h2><button id="ro" class="push">Change the date</button></div><p class="soft">${stamp(r.at, tz, {weekday:'long', year:'numeric', month:'long', day:'numeric', hour:'numeric', minute:'2-digit'})}${r.note ? '. ' + esc(r.note) : ''}</p>${R.updating ? '<p class="soft pad">Both sides are being judged again. The comparison appears here in a moment.</p>' : c ? table(c) : '<p class="soft">Comparing</p>'}` }
    if ($('#ro')) $('#ro').onclick = () => { redesign(true); $('#ra').focus() }; if ($('#rx')) $('#rx').onclick = () => redesign();
    if ($('#rf')) $('#rf').onsubmit = ask($('#rf'), async () => { await api('redesign/' + enc, {at:$('#ra').value, note:$('#rn').value}); toast('Saved. Both sides are judged again.'); side = null; cmp = null; await look(true); redesign() });
    if ($('#rd')) $('#rd').onclick = ask($('#rd'), async () => { await api('redesign/' + enc, {at:null}); toast('The date is removed.'); side = null; cmp = null; await look(true); redesign() });
    if ($('#rr')) $('#rr').onclick = ask($('#rr'), async () => { await api(`redesign/${enc}/again`, {}); toast('Both sides are being run again.'); await look(true) });
  }
  const pts_ = v => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v * 100).toFixed(1), num = v => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(1);
  function table(c) {
    const cell = (q, f) => q ? f(q) : '<span class="soft">not compared</span>', top = Math.max(.02, ...c.rows.flatMap(q => [q.before?.share || 0, q.after?.share || 0])), bar = (q, k) => q[k] ? `<div class="cmpb"><span>${k === 'before' ? 'Before' : 'After'}</span><i class="${k}" style="width:${Math.max(.4, 60 * q[k].share / top)}%"></i><b>${PC(q[k].share)}</b></div>` : `<div class="cmpb"><span>${k === 'before' ? 'Before' : 'After'}</span><span class="soft">${q.lanes[k === 'before' ? 0 : 1] ? 'nothing filmed at the same times' : 'no such lane'}</span></div>`;
    const redo = st.redo ? `<p class="warn">Running both sides again: ${st.redo.done} of ${st.redo.of} parts done.</p>` : c.redo ? '<button id="rr">Run both sides again with one detector</button>' : '';
    return `<p class="say" style="margin-top:14px">${esc(c.say)}</p>${c.warn.map(w => `<p class="warn">${esc(w)}</p>`).join('')}${redo}${c.rows.length ? `<div class="cmps">${c.rows.map(q => `<div><h3>${q.name}, time blocked</h3>${bar(q, 'before')}${bar(q, 'after')}</div>`).join('')}</div><div class="scroll"><table class="oth num"><tr><th></th><th>Before</th><th>After</th><th>Change</th><th>Likely between</th></tr>${c.rows.map(q => { const both = q.change != null; return `<tr class="hd"><td colspan="5">${q.name}</td></tr>
      <tr><td>Time blocked</td><td>${cell(q.before, x => PC(x.share))}</td><td>${cell(q.after, x => PC(x.share))}</td><td>${both ? pts_(q.change) + ' points' : ''}</td><td>${both ? `${pts_(q.lo)} and ${pts_(q.hi)}` : ''}</td></tr>
      <tr><td>Blockages per hour</td><td>${cell(q.before, x => x.rate)}</td><td>${cell(q.after, x => x.rate)}</td><td>${both ? num(q.rate) : ''}</td><td>${both ? `${num(q.rate_lo)} and ${num(q.rate_hi)}` : ''}</td></tr>
      <tr><td>Typical length</td><td>${cell(q.before, x => DUR(x.median) || 'none')}</td><td>${cell(q.after, x => DUR(x.median) || 'none')}</td><td></td><td></td></tr>
      <tr><td>Can't tell</td><td>${cell(q.before, x => PC(x.unsure))}</td><td>${cell(q.after, x => PC(x.unsure))}</td><td></td><td></td></tr>
      <tr><td>Hours compared</td><td>${cell(q.before, x => x.hours.toFixed(1))}</td><td>${cell(q.after, x => x.hours.toFixed(1))}</td><td></td><td></td></tr>` }).join('')}</table></div><p class="soft small" style="margin-top:8px">In all there are ${DUR(c.before.watched)} before and ${DUR(c.after.watched)} after. Only half hours of the day that were filmed on both sides are compared, weekdays and weekends apart. This shows what changed, not why: weather, season or roadworks are in these numbers, too.</p>` : ''}`;
  }

  function runs() {
    const S = mine(); $('#runs').innerHTML = `<h2>Analyses of this street</h2><div class="scroll"><table class="oth"><tr><th>Started</th><th>From</th><th>Watched</th><th>State</th><th>Saved video</th></tr>${S.map(s => `<tr><td>${stamp(s.made, Intl.DateTimeFormat().resolvedOptions().timeZone)}</td><td>${esc(s.kind === 'file' ? s.source.split(/[\\/]/).pop() : s.kind === 'stills' ? 'Camera with single pictures' : 'Live camera')}</td><td>${DUR(s.watched)}</td><td>${DONE[s.state]}${s.note && !live_(s) ? `<br><span class="soft small">${esc(s.note)}</span>` : ''}</td><td>${s.video_bytes ? `${DUR(s.video_seconds)}, ${SIZE(s.video_bytes)} ${live_(s) ? '' : `<button data-d="${s.id}">Delete video</button>`}` : 'None'}</td></tr>`).join('')}</table></div><div class="row" style="margin-top:14px"><a class="btn" href="#/analyze">Analyze more footage</a></div>`;
    for (const b of $('#runs').querySelectorAll('[data-d]')) b.onclick = async () => { const s = S.find(s => s.id == b.dataset.d); if (!b.dataset.sure) { b.dataset.sure = 1; b.textContent = `Delete ${SIZE(s.video_bytes)} for good?`; setTimeout(() => { if (b.isConnected) { delete b.dataset.sure; b.textContent = 'Delete video' } }, 5000); return } await ask(b, async () => { await api(`study/${s.id}/drop`, {}); toast('The video is deleted. The results are kept.'); await look(true) })() };
  }

  let sig = ''; const state = () => JSON.stringify([mine().map(s => [s.id, s.state, s.pieces, s.video_bytes, s.note]), R.updating, st.redo, R.redesign]);
  async function look(force) {
    clearTimeout(timer); try {
      D = await api('studies'); st = D.streets.find(x => x.id === cam); if (my !== turn) return; running(); const was = R.updating, q = JSON.stringify([mine().map(s => [s.id, s.state, s.pieces, s.video_bytes]), st.redesign, st.redo]);
      if (force || was || q !== sig) { const n = await api('results/' + enc); if (my !== turn) return; const same = JSON.stringify(n) === JSON.stringify(R); R = n; sig = q; if (!same || force) results(); runs(); if (R.redesign && !R.updating && (!cmp || !same)) cmp = await api('redesign/' + enc); if (my !== turn) return; if (!$('#rf')) redesign() }
    } catch (e) { if (force) toast(e.message) }
    clearTimeout(timer); if (my === turn) timer = setTimeout(() => document.hidden ? (timer = setTimeout(look, 3000)) : look(), mine().some(live_) || R.updating || st.redo ? 2500 : 15000);
  }
  running(); results(); runs(); redesign(); look();
}
