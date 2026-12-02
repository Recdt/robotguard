// RobotGuard — панель оператора (без зовнішніх бібліотек)
const $ = s => document.querySelector(s);
const api = (u, o) => fetch(u, o).then(r => r.json());
const fmt = (v, d = 2) => Number(v).toFixed(d).replace('.', ',');
const CH = [['y_net', '#257de0'], ['y_tel', '#00b894'], ['y_log', '#f47230']];
const STAGE_COL = ['#9aa5b1', '#9ecae1', '#4292c6', '#f4a582', '#d6604d', '#67001f'];
let robot = 1, view = 'monitor';

// ---------------------------------------------------------------- навігація
document.querySelectorAll('#nav a').forEach(a => a.onclick = () => show(a.dataset.view));
function show(v) {
  view = v;
  document.querySelectorAll('#nav a').forEach(a => a.classList.toggle('active', a.dataset.view === v));
  document.querySelectorAll('.view').forEach(s => s.classList.toggle('hidden', s.id !== 'view-' + v));
  refresh();
}
window.show = show;

// ---------------------------------------------------------------- графіки
function lineChart(svg, series, opt) {
  const W = +svg.viewBox.baseVal.width, H = +svg.viewBox.baseVal.height;
  const m = {l: 42, r: 10, t: 10, b: 24};
  const n = Math.max(...series.map(s => s.v.length), 2);
  const all = series.flatMap(s => s.v);
  let lo = opt.lo ?? Math.min(...all, 0), hi = opt.hi ?? Math.max(...all, 0.1);
  if (hi - lo < 1e-9) hi = lo + 1;
  const x = i => m.l + (W - m.l - m.r) * i / (n - 1);
  const y = v => H - m.b - (H - m.t - m.b) * (v - lo) / (hi - lo);
  let g = '';
  for (let k = 0; k <= 4; k++) {
    const v = lo + (hi - lo) * k / 4, yy = y(v);
    g += `<line x1="${m.l}" x2="${W - m.r}" y1="${yy}" y2="${yy}" stroke="#eef1f5"/>` +
         `<text x="${m.l - 6}" y="${yy + 4}" text-anchor="end">${fmt(v, opt.dec ?? 2)}</text>`;
  }
  const s0 = opt.step0 ?? 0;
  for (let k = 0; k <= 5; k++) {
    const i = Math.round((n - 1) * k / 5);
    g += `<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${s0 + i}</text>`;
  }
  for (const s of series) {
    const d = s.v.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join('');
    g += `<path d="${d}" fill="none" stroke="${s.c}" stroke-width="${s.w ?? 1.4}" stroke-linejoin="round"/>`;
  }
  (opt.marks || []).forEach(i => g += `<path d="M${x(i) - 4},${m.t} L${x(i) + 4},${m.t} L${x(i)},${m.t + 7}Z" fill="#c0392b"/>`);
  svg.innerHTML = g;
}

// ---------------------------------------------------------------- дані
async function loadRobots() {
  const rs = await api('/api/robots');
  $('#robotSel').innerHTML = rs.map(r => `<option value="${r.id}">${r.model} · ${r.serial_no}</option>`).join('');
  $('#robotSel').value = robot;
  $('#robotSel').onchange = e => { robot = +e.target.value; refresh(); };
}

async function monitor() {
  const s = await api(`/api/robots/${robot}/status?window=600`);
  $('#robotMeta').textContent = `${s.robot.location} · контролер ${s.robot.controller_ip}`;
  const pA = 1 - s.stage_probs[0];
  const st = s.stage_probs.indexOf(Math.max(...s.stage_probs));
  $('#kU').textContent = fmt(s.u);
  $('#kUhint').textContent = s.u >= 0.3 ? 'зміни програм заблоковано' : s.u >= 0.15 ? 'захист підвищено' : 'щити опущено';
  $('#kP').textContent = fmt(pA * 100, 1) + ' %';
  $('#kS').textContent = 'S' + st;
  $('#kSname').textContent = s.stages[st].replace(/^S\d /, '');
  $('#kI').textContent = s.open_incidents;
  $('#kStep').textContent = 'крок ' + s.step;
  const th = $('#threat');
  const lvl = s.u >= 0.3 || s.open_incidents ? 'bad' : (s.u >= 0.1 || pA > 0.5) ? 'warn' : 'ok';
  th.className = 'threat ' + lvl;
  $('#threatText').textContent = {ok: 'Норма', warn: 'Підозріла активність', bad: 'Загроза: захист посилено'}[lvl];
  const ev = s.events, step0 = ev.length ? ev[0].step : 0;
  const marks = ev.map((e, i) => e.alarm ? i : -1).filter(i => i >= 0);
  lineChart($('#chY'), CH.map(([k, c]) => ({v: ev.map(e => e[k]), c, w: 1})), {marks, step0});
  const smax = Math.max(...ev.map(e => e.score), 1);
  lineChart($('#chU'), [{v: ev.map(e => e.score / smax), c: '#7a7a7a', w: 1},
                        {v: ev.map(e => e.u_level), c: '#6a4ce2', w: 2}], {lo: 0, hi: 1, step0});
  $('#stageBars').innerHTML = s.stage_probs.map((p, i) =>
    `<div class="bar"><span>${s.stages[i]}</span><div class="track"><div class="fill" style="width:${(p * 100).toFixed(1)}%;background:${STAGE_COL[i]}"></div></div><b>${fmt(p * 100, 1)}%</b></div>`).join('');
  $('#riskTbl').innerHTML = '<tr><th>Ресурс</th><th>Рівень цілісності</th><th>Цінність, тис. грн</th><th>Ризик R<sub>j</sub>, тис. грн</th><th>Рівень ризику</th><th>Зміни</th></tr>' +
    s.resources.map(r => `<tr><td>${r.name}</td><td>${r.integrity}</td><td>${fmt(r.value, 0)}</td><td>${fmt(r.risk, 2)}</td><td><span class="lvl ${r.level}">${r.level}</span></td><td><span class="lock ${r.locked ? 'on' : 'off'}">${r.locked ? 'заблоковано' : 'дозволено'}</span></td></tr>`).join('');
}

const ST = {open: 'відкритий', confirmed: 'підтверджено', dismissed: 'хибна тривога'};
async function incidents() {
  const xs = await api('/api/incidents?limit=30');
  $('#incTbl').innerHTML = '<tr><th>№</th><th>Робот</th><th>Час (UTC)</th><th>Крок</th><th>Оцінена стадія</th><th>P(атака)</th><th>Захисних дій</th><th>Статус</th></tr>' +
    xs.map(i => `<tr class="click" onclick="openInc(${i.id})"><td>${i.id}</td><td>${i.model}</td><td>${i.opened_at.slice(0, 19).replace('T', ' ')}</td><td>${i.step}</td><td>S${i.stage_est}</td><td>${fmt(i.p_attack * 100, 1)} %</td><td>${i.n_actions}</td><td class="st-${i.status}">${ST[i.status]}</td></tr>`).join('');
}
window.openInc = async id => {
  const i = await api('/api/incidents/' + id);
  const d = $('#incDetail'); d.classList.remove('hidden');
  d.innerHTML = `<h3>Інцидент №${i.id} <span class="st-${i.status}">${ST[i.status]}</span></h3>
  <p>${i.description}</p>
  <table class="tbl"><tr><th>Захисна дія</th><th>u(t)</th><th>Час</th><th>Результат</th></tr>
  ${i.actions.map(a => `<tr><td>${a.action}</td><td>${fmt(a.u_level)}</td><td>${a.ts.slice(11, 23)}</td><td>${a.result}</td></tr>`).join('')}</table>
  ${i.status === 'open' ? `<p style="margin-top:12px"><button onclick="decide(${i.id},'confirm')">Підтвердити атаку</button> <button class="btn-ghost" onclick="decide(${i.id},'dismiss')">Позначити як хибну тривогу</button></p>` : ''}`;
};
window.decide = async (id, d) => {
  await fetch(`/api/incidents/${id}/decision`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({decision: d, comment: ''})});
  openInc(id); incidents();
};

async function operations() {
  const [subs, res, ops, st] = await Promise.all([api('/api/subjects'), api('/api/resources?robot_id=' + robot), api('/api/operations?limit=20'), api(`/api/robots/${robot}/status?window=1`)]);
  if (!$('#opSubj').options.length) {
    $('#opSubj').innerHTML = subs.map(s => `<option value="${s.id}">${s.full_name} — ${s.role} (рівень ${s.integrity})</option>`).join('');
  }
  const keep = $('#opRes').value;
  $('#opRes').innerHTML = res.map(r => `<option value="${r.id}">${r.name} (рівень ${r.integrity}, u* = ${fmt(r.u_star)})</option>`).join('');
  if (keep) $('#opRes').value = keep;
  $('#lockTbl').innerHTML = `<tr><th>Ресурс</th><th>u*</th><th>u(t) = ${fmt(st.u)}</th></tr>` +
    st.resources.map(r => `<tr><td>${r.name}</td><td>${fmt(r.u_star)}</td><td><span class="lock ${r.locked ? 'on' : 'off'}">${r.locked ? 'заблоковано' : 'дозволено'}</span></td></tr>`).join('');
  $('#opTbl').innerHTML = '<tr><th>№</th><th>Суб\'єкт</th><th>Ресурс</th><th>Дія</th><th>u(t)</th><th>Рішення</th><th>Обґрунтування</th></tr>' +
    ops.map(o => `<tr><td>${o.id}</td><td>${o.full_name}<br><span class="muted small">${o.role}, рівень ${o.s_level}</span></td><td>${o.resource}</td><td>${o.op_type}</td><td>${fmt(o.u_level)}</td><td><span class="lock ${o.allowed ? 'off' : 'on'}">${o.allowed ? 'дозволено' : 'відмовлено'}</span></td><td class="small">${o.reason}</td></tr>`).join('');
}
$('#opForm').onsubmit = async e => {
  e.preventDefault();
  const r = await api('/api/operations', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({subject_id: +$('#opSubj').value, resource_id: +$('#opRes').value, op_type: $('#opType').value})});
  $('#opResult').innerHTML = `<div class="result ${r.allowed ? 'ok' : 'bad'}">${r.reason}</div>`;
  operations();
};

async function resources() {
  const [res, subs] = await Promise.all([api('/api/resources?robot_id=' + robot), api('/api/subjects')]);
  $('#resTbl').innerHTML = '<tr><th>№</th><th>Ресурс</th><th>Рівень цілісності i(o)</th><th>Граничний рівень u*</th><th>Цінність, тис. грн</th><th>Контрольна сума</th></tr>' +
    res.map(r => `<tr><td>${r.id}</td><td>${r.name}</td><td>${r.integrity}</td><td>${fmt(r.u_star)}</td><td>${fmt(r.value_kuah, 0)}</td><td><code>${r.checksum}</code></td></tr>`).join('');
  $('#subjTbl').innerHTML = '<tr><th>№</th><th>Суб\'єкт</th><th>Роль</th><th>Рівень цілісності i(s)</th></tr>' +
    subs.map(s => `<tr><td>${s.id}</td><td>${s.full_name}</td><td>${s.role}</td><td>${s.integrity}</td></tr>`).join('');
}

async function settings() {
  const p = await api('/api/params');
  $('#pK').value = p.kappa; $('#pH').value = p.h; $('#pA').value = p.alpha; $('#pE').value = p.eta;
}
$('#parForm').onsubmit = async e => {
  e.preventDefault();
  await fetch('/api/params', {method: 'PUT', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({kappa: +$('#pK').value, h: +$('#pH').value, alpha: +$('#pA').value, eta: +$('#pE').value})});
  $('#parMsg').textContent = 'Збережено, параметри застосовано до всіх роботів';
};

async function audit() {
  const s = await api('/api/reports/summary');
  const T = [['Подій у журналі', s.events], ['Кроків із тривогою', s.alarms], ['Інцидентів', s.incidents],
             ['Відкритих', s.incidents_open], ['Підтверджених атак', s.incidents_confirmed],
             ['Хибних тривог', s.incidents_dismissed], ['Запитів на зміну', s.operations],
             ['Відмовлено', s.operations_denied]];
  $('#summary').innerHTML = T.map(([l, v]) => `<div class="tile"><label>${l}</label><b>${v}</b></div>`).join('');
}
$('#btnVerify').onclick = async () => {
  const r = await api('/api/audit/verify?robot_id=' + robot);
  $('#auditRes').innerHTML = r.ok
    ? `<div class="result ok">Ланцюжок цілісний: перевірено ${r.checked} записів, порушень не виявлено.</div>`
    : `<div class="result bad">Порушення цілісності журналу на кроці ${r.broken_at_step} (перевірено ${r.checked} записів).</div>`;
};

async function refresh() {
  const rs = await api('/api/robots');
  const n = rs.reduce((a, r) => a + r.open_incidents, 0);
  $('#badgeInc').textContent = n; $('#badgeInc').classList.toggle('hidden', !n);
  ({monitor, incidents, operations, resources, settings, audit})[view]();
}

// ---------------------------------------------------------------- демонстраційна атака
let demoRunning = false;
function renderDemo(d) {
  demoRunning = d.running;
  const b = $('#btnDemo');
  b.textContent = d.running ? '■ Зупинити демо' : '▶ Запустити демо-атаку';
  b.classList.toggle('running', d.running);
  if (!d.events.length && !d.running) return;
  $('#demoBar').classList.remove('hidden');
  $('#demoPhase').textContent = d.phase;
  const chip = $('#demoStage');
  chip.textContent = d.true_stage_name;
  chip.style.background = STAGE_COL[d.true_stage];
  $('#demoLog').innerHTML = d.events.map(e => {
    const cls = /ВИЯВИЛА|ЗАБЛОКОВАНО|ізольовано/.test(e.text) ? 'hit' : /не виявлено|дозволено/.test(e.text) ? 'bad' : '';
    return `<li class="${cls}">крок ${e.step}: ${e.text}</li>`;
  }).join('');
  $('#demoLog').scrollTop = 1e6;
}
async function pollDemo() {
  const d = await api('/api/demo/status');
  renderDemo(d);
  if (d.running) setTimeout(pollDemo, 700);
}
$('#btnDemo').onclick = async () => {
  if (demoRunning) { await fetch('/api/demo/stop', {method: 'POST'}); return; }
  const r = await fetch(`/api/demo/attack?robot_id=${robot}`, {method: 'POST'});
  if (!r.ok) { $('#demoBar').classList.remove('hidden'); $('#demoPhase').textContent = (await r.json()).detail; return; }
  show('monitor');
  pollDemo();
};
$('#demoClose').onclick = () => $('#demoBar').classList.add('hidden');

loadRobots().then(refresh);
api('/api/demo/status').then(d => { if (d.running) pollDemo(); });
setInterval(() => { if (view === 'monitor' && !demoRunning) refresh(); }, 2000);
setInterval(() => { if (view === 'monitor' && demoRunning) refresh(); }, 1000);
