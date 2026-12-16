export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];

const ICONS = JSON.parse($('#icon-data').textContent);
export const icon = (name, cls = '') => cls
  ? ICONS[name].replace('<svg ', `<svg class="${cls}" `)
  : ICONS[name];
$$('[data-icon]').forEach(node => { node.innerHTML = icon(node.dataset.icon); });

const TOKEN = $('meta[name=token]').content;
export const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

export async function call(path, body, raw) {
  const opt = { headers: { 'X-Token': TOKEN } };
  if (body !== undefined) { opt.method = 'POST'; opt.body = raw ? body : JSON.stringify(body); }
  const r = await fetch('/api/' + path, opt);
  const j = (r.headers.get('content-type') || '').includes('json') ? await r.json() : null;
  if (!r.ok) throw new Error((j && j.error) || r.statusText);
  return j;
}
export const post = (path, body = {}) => call(path, body);

let toastT;
export function toast(msg) {
  const t = $('#toast'); t.textContent = msg; t.hidden = false;
  clearTimeout(toastT); toastT = setTimeout(() => t.hidden = true, 3200);
}
export const guard = fn => async (...args) => { try { return await fn(...args); } catch (e) { toast(e.message); } };

export const tagSvg = (c, cls = 'tag') => icon('tag', cls).replace('<svg ', `<svg style="--label-color:${c}" `);
export const HOURGLASS = icon('hourglass');
export const INFINITY = icon('infinity');
export const GRIP = icon('grip');
export const MORE = icon('ellipsis-vertical');
export const CHEV = icon('chevron-down');
export const INFO = icon('info');
export const PEN = icon('pencil');
export const TRASH = icon('trash');
export const NAV = icon('navigation');
export const clone = o => JSON.parse(JSON.stringify(o));
export const P_DEFAULT = { name: null, isCountdown: true, workDuration: 25, isBreakEnabled: true, breakDuration: 5, isLongBreakEnabled: false, longBreakDuration: 15, sessionsBeforeLongBreak: 4, workBreakRatio: 3 };
export const LIM = { workDuration: [1, 900], breakDuration: [1, 900], longBreakDuration: [1, 900], sessionsBeforeLongBreak: [2, 8], workBreakRatio: [2, 6] };
export function anchorOverlay(overlay, button) {
  overlay.classList.remove('anchored');
  if (!button || !matchMedia('(min-width: 700px)').matches) return;
  const rect = button.getBoundingClientRect();
  if (rect.top < innerHeight / 2) return; // only for buttons in the bottom half
  overlay.classList.add('anchored');
  overlay.style.setProperty('--anchor-x', `${rect.left + rect.width / 2}px`);
  overlay.style.setProperty('--anchor-y', `${rect.top}px`);
}
export const closeDialog = () => { $('#dialog').hidden = true; };
export function openDialog(html, button) {
  const d = $('#dialog'); $('.card', d).innerHTML = html; d.hidden = false;
  anchorOverlay(d, button);
  d.onclick = e => { if (e.target === d) d.hidden = true; };
  return $('.card', d);
}
export function confirmDialog(title, text, okLabel, onOk) {
  const c = openDialog(`<h3>${esc(title)}</h3><p class="muted" style="padding:0;text-align:left">${esc(text)}</p>
    <div class="actions"><button class="btn" id="no">Cancel</button><button class="btn fill" id="yes">${esc(okLabel)}</button></div>`);
  $('#no', c).onclick = closeDialog;
  $('#yes', c).onclick = guard(async () => { await onOk(); closeDialog(); });
}
export function closeOverlays() {
  $('#sheet').hidden = true; $('#dialog').hidden = true; $$('.popover').forEach(p => p.remove());
}
export function initMenu(go) {
  $('#btn-menu').onclick = () => {
    const s = $('#sheet'); s.className = 'overlay sheet';
    $('.card', s).innerHTML = '<button class="menuitem" data-go="labels">Labels</button><button class="menuitem" data-go="timer-profile">Timer profile</button><button class="menuitem" data-go="backup">Backup &amp; export</button>';
        s.hidden = false;
    anchorOverlay(s, $('#btn-menu'));
    s.onclick = e => { if (e.target === s) s.hidden = true; const target = e.target.dataset.go; if (target) go(target); };
  };
}
export function popMenu(btn, items) {
  $$('.popover').forEach(p => p.remove());
  const r = btn.getBoundingClientRect(), p = document.createElement('div'); p.className = 'popover';
  p.style.top = Math.min(r.bottom, innerHeight - 20 - items.length * 46) + 'px'; p.style.right = (innerWidth - r.right) + 'px';
  p.innerHTML = items.map(([k, text]) => `<button class="menuitem" data-a="${k}">${text}</button>`).join('');
  document.body.appendChild(p);
  setTimeout(() => addEventListener('click', () => p.remove(), { once: true }), 0);
  return p;
}
