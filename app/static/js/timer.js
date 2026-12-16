import { $, call, post, toast, guard, esc, icon, tagSvg, HOURGLASS, INFINITY, openDialog, closeDialog } from './common.js';

export function initTimer(context, go) {
  let state = null, lastSeq = null, audio, busy = false;
  const pad = n => String(n).padStart(2, '0');
  function fmt(ms, up) {
    const s = up ? Math.floor(ms / 1000) : Math.ceil(ms / 1000);
    const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), sec = s % 60;
    return (h ? `${h}<i>:</i>${pad(m)}` : pad(m)) + `<i>:</i>${pad(sec)}`;
  }
  function beep() {
    try {
      audio = audio || new AudioContext();
      [0, .28, .56].forEach(t => {
        const o = audio.createOscillator(), g = audio.createGain();
        o.frequency.value = 880; g.gain.value = .12; o.connect(g); g.connect(audio.destination);
        o.start(audio.currentTime + t); o.stop(audio.currentTime + t + .18);
      });
    } catch (e) { }
  }
  const color = i => context.palette[i] || '#808080';
  function render(s) {
    state = s;
    document.body.dataset.state = s.state; document.body.dataset.type = s.type;
    $('#timer').innerHTML = fmt(s.ms, s.countUp);
    document.title = (s.state === 'reset' ? '' : $('#timer').textContent + ' · ') + 'Bettertime';
    const active = s.state !== 'reset';
    $('#chip-mode').innerHTML = s.countdown ? HOURGLASS : INFINITY;
    $('#chip-mode').classList.toggle('on', active);
    const cs = $('#chip-streak');
    cs.hidden = !s.streakOf; cs.textContent = s.streakOf ? `${Math.min(s.streak + 1, s.streakOf)}/${s.streakOf}` : '';
    cs.classList.toggle('on', active);
    $('#hint').textContent = s.state === 'paused' ? 'paused'
      : s.type === 'break' ? 'break' : s.type === 'long_break' ? 'long break'
        : (!s.countdown && s.budgetMs >= 60000 ? `break budget ${Math.floor(s.budgetMs / 60000)} min` : '');
    $('#count').textContent = s.today;
    const isDefault = s.label.name === context.default, button = $('#btn-label');
    button.innerHTML = isDefault ? icon('tag')
      : `${tagSvg(color(s.label.color), 'tag dot')}<span>${esc(s.label.name)}</span>`;
    if (lastSeq !== null && s.finishedSeq !== lastSeq) { beep(); toast(s.finishedType === 'focus' ? 'Focus session finished' : 'Break finished'); }
    lastSeq = s.finishedSeq;
  }
  async function poll() {
    if (busy) return;
    try { render(await call('state')); } catch (e) { }
  }
  const act = guard(async name => {
    busy = true;
    try { render(await post(name)); } finally { busy = false; }
  });

  const R_IN = 40, R_OUT = 100;
  const REGIONS = { top: [-135, -45], right: [-45, 45], bottom: [45, 135], left: [135, 225] };
  const pt = (r, a) => [r * Math.cos(a * Math.PI / 180), r * Math.sin(a * Math.PI / 180)];
  function sector([a0, a1]) {
    const [x0, y0] = pt(R_OUT, a0), [x1, y1] = pt(R_OUT, a1), [x2, y2] = pt(R_IN, a1), [x3, y3] = pt(R_IN, a0);
    return `M${x0} ${y0}A${R_OUT} ${R_OUT} 0 0 1 ${x1} ${y1}L${x2} ${y2}A${R_IN} ${R_IN} 0 0 0 ${x3} ${y3}Z`;
  }
  const ICONS = { top: 'plus', right: 'chevron-right', bottom: 'x', left: 'chevron-left' };
  const TIPS = { top: 'Add 1 min', right: 'Skip', left: 'Skip', bottom: 'Stop' };
  const ACTION = { top: 'add', right: 'skip', left: 'skip', bottom: 'stop' };
  function enabled(region) {
    if (!state || state.state === 'reset') return false;
    return region === 'top' ? state.canAddMinute : region === 'bottom' ? true : state.canSkip;
  }
  Object.entries(REGIONS).forEach(([region, angles]) => {
    $(`.dial-segment[data-r=${region}]`).setAttribute('d', sector(angles));
    const [x, y] = pt(70, (angles[0] + angles[1]) / 2);
    $('#dial-icon-' + region).setAttribute('transform', `translate(${x} ${y})`);
    $('#dial-icon-' + region).innerHTML = icon(ICONS[region]).replace('<svg ', '<svg x="-12" y="-12" ');
  });
  function regionOf(dx, dy) { return Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 'right' : 'left') : (dy > 0 ? 'bottom' : 'top'); }
  function paintDial(selected) {
    Object.keys(REGIONS).forEach(region => {
      const on = enabled(region);
      $(`.dial-segment[data-r=${region}]`).setAttribute('class', 'dial-segment' + (region === selected && on ? ' sel' : '') + (on ? '' : ' off'));
      $('#dial-icon-' + region).setAttribute('class', 'dial-icon' + (region === selected && on ? ' sel' : '') + (on ? '' : ' off'));
    });
    const tip = $('#dial-tip');
    if (selected && enabled(selected)) {
      const [x, y] = pt(R_OUT * .62 + 44, ({ top: -90, right: 0, bottom: 90, left: 180 })[selected]);
      tip.textContent = TIPS[selected]; tip.style.marginLeft = x + 'px'; tip.style.marginTop = y + 'px'; tip.classList.add('show');
    } else tip.classList.remove('show');
  }
  let gesture = null;
  const stage = $('#stage');
  stage.addEventListener('pointerdown', e => {
    if (e.button !== 0) return;
    stage.setPointerCapture(e.pointerId);
    gesture = { x: e.clientX, y: e.clientY, open: false, selected: null };
  });
  stage.addEventListener('pointermove', e => {
    if (!gesture) return;
    const dx = e.clientX - gesture.x, dy = e.clientY - gesture.y, distance = Math.hypot(dx, dy);
    if (!gesture.open && distance > 16) {
      gesture.open = true; const dial = $('#dial');
      dial.style.left = Math.min(Math.max(gesture.x, 110), innerWidth - 110) + 'px';
      dial.style.top = Math.min(Math.max(gesture.y, 110), innerHeight - 110) + 'px'; dial.hidden = false;
    }
    if (gesture.open) { gesture.selected = distance < R_IN * .7 ? null : regionOf(dx, dy); paintDial(gesture.selected); }
  });
  const endGesture = commit => {
    if (!gesture) return;
    const ended = gesture; gesture = null; $('#dial').hidden = true; $('#dial-tip').classList.remove('show');
    if (!commit) return;
    if (!ended.open) act('tap'); else if (ended.selected && enabled(ended.selected)) act(ACTION[ended.selected]);
  };
  stage.addEventListener('pointerup', () => endGesture(true));
  stage.addEventListener('pointercancel', () => endGesture(false));
  addEventListener('keydown', e => {
    if (!$('#main').offsetParent || !$('#dialog').hidden || !$('#sheet').hidden || /INPUT|TEXTAREA/.test(e.target.tagName)) return;
    const action = { ' ': 'tap', Enter: 'tap', ArrowUp: 'add', ArrowLeft: 'skip', ArrowRight: 'skip', ArrowDown: 'stop' }[e.key];
    if (!action) return;
    e.preventDefault();
    if (action === 'tap' || enabled(action === 'add' ? 'top' : action === 'skip' ? 'right' : 'bottom')) act(action);
  });

  $('#btn-label').onclick = guard(async () => {
    const data = await call('labels'); context.palette = data.palette;
    const rows = [{ name: context.default, colorIndex: 24, title: 'default' }, ...data.labels.map(label => ({ ...label, title: label.name }))];
    const card = openDialog(`<h3>Select active label</h3>${rows.map(row => `<div class="opt${row.name === data.active ? ' sel' : ''}" data-n="${esc(row.name)}">${tagSvg(color(row.colorIndex))}<span>${esc(row.title)}</span></div>`).join('')}
            <div class="actions"><button class="btn" id="manage">Edit labels</button></div>`, $('#btn-label'));
    card.onclick = guard(async e => {
      if (e.target.id === 'manage') return go('labels');
      const option = e.target.closest('.opt'); if (!option) return;
      render(await post('labels/select', { name: option.dataset.n })); closeDialog();
    });
  });

  return { render, poll };
}
