import { $, $$, call, post, toast, guard, esc, clone, LIM, icon, CHEV, INFO, PEN, TRASH, openDialog, closeDialog, confirmDialog } from './common.js';

export function profileForm(root, profile, { presets, onEdit, onChange }) {
  const changed = () => { if (onChange) onChange(); };
  const touch = () => { profile.name = null; const value = $('.dropdown-value', root); if (value) value.textContent = 'Custom'; changed(); };
  const pick = preset => { Object.assign(profile, clone(preset)); draw(); changed(); };
  function num(title, key, { checkbox, on, enabled = true } = {}) {
    return `<div class="number-row${enabled ? '' : ' off'}">${checkbox ? `<button class="checkbox${on ? ' on' : ''}" data-checkbox="${checkbox}" ${checkbox === 'long' && !profile.isBreakEnabled ? 'disabled' : ''}>${icon('check')}</button><span class="divider-vertical"></span>` : ''}
      <span class="row-title">${title}</span><input class="number-input" data-k="${key}" inputmode="numeric" value="${profile[key]}" ${enabled ? '' : 'disabled'}></div>`;
  }
  function draw() {
    root.innerHTML = `<div class="pf">
      ${presets.length ? `<div class="profile-header"><button class="dropdown" type="button"><span class="dropdown-value">${esc(profile.name ?? 'Custom')}</span>${CHEV}</button>
        ${onEdit ? `<button class="icon" id="pf-edit" aria-label="Edit profiles" style="color:var(--primary)">${PEN}</button>` : ''}</div>` : ''}
      <div class="segmented"><button data-cd="1" class="${profile.isCountdown ? 'on' : ''}">Countdown</button><button data-cd="0" class="${profile.isCountdown ? '' : 'on'}">Count-up</button></div>
      ${profile.isCountdown ? num('Focus time', 'workDuration') +
        num('Break time', 'breakDuration', { checkbox: 'break', on: profile.isBreakEnabled }) +
        num('Long break', 'longBreakDuration', { checkbox: 'long', on: profile.isLongBreakEnabled, enabled: profile.isBreakEnabled }) +
        num('Sessions before long break', 'sessionsBeforeLongBreak', { enabled: profile.isBreakEnabled && profile.isLongBreakEnabled })
        : `<div class="number-row"><div class="budget">Enable break budget<button class="icon" id="pf-info" aria-label="Break budget info" style="color:var(--primary);width:36px;height:36px">${INFO}</button></div>
          <button class="checkbox${profile.isBreakEnabled ? ' on' : ''}" data-checkbox="budget">${icon('check')}</button></div>
        <div class="slider${profile.isBreakEnabled ? '' : ' off'}"><span class="row-title">Focus/break ratio</span>
          <input type="range" min="2" max="6" step="1" value="${profile.workBreakRatio}" ${profile.isBreakEnabled ? '' : 'disabled'}><b>${profile.workBreakRatio}</b></div>`}
    </div>`;
    const dropdown = $('.dropdown', root);
    if (dropdown) dropdown.onclick = e => {
      e.stopPropagation(); $$('.popover').forEach(item => item.remove());
      const rect = dropdown.getBoundingClientRect(), popover = document.createElement('div'); popover.className = 'popover';
      popover.style.cssText = `top:${rect.bottom + 4}px;left:${rect.left}px;width:${rect.width}px;max-height:50vh;overflow:auto`;
      popover.innerHTML = presets.map((item, i) => `<button class="menuitem" data-i="${i}">${esc(item.name)}</button>`).join('');
      document.body.appendChild(popover); setTimeout(() => addEventListener('click', () => popover.remove(), { once: true }), 0);
      popover.onclick = event => { const i = event.target.dataset.i; if (i !== undefined) pick(presets[+i]); };
    };
    const edit = $('#pf-edit', root); if (edit) edit.onclick = onEdit;
    const info = $('#pf-info', root); if (info) info.onclick = budgetInfo;
    $$('[data-cd]', root).forEach(button => button.onclick = () => { profile.isCountdown = button.dataset.cd === '1'; profile.name = null; draw(); changed(); });
    $$('[data-checkbox]', root).forEach(button => button.onclick = () => {
      const key = button.dataset.checkbox;
      if (key === 'break' || key === 'budget') { profile.isBreakEnabled = !profile.isBreakEnabled; if (!profile.isBreakEnabled) profile.isLongBreakEnabled = false; }
      else profile.isLongBreakEnabled = !profile.isLongBreakEnabled;
      profile.name = null; draw(); changed();
    });
    $$('.number-input', root).forEach(input => {
      const key = input.dataset.k, [lo, hi] = LIM[key];
      input.onfocus = () => input.select();
      input.oninput = () => { input.value = input.value.replace(/\D/g, '').slice(0, String(hi).length); profile[key] = Math.min(Math.max(parseInt(input.value) || lo, lo), hi); touch(); };
      input.onblur = () => { input.value = profile[key]; };
      input.onkeydown = e => {
        if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
          e.preventDefault(); profile[key] = Math.min(Math.max(profile[key] + (e.key === 'ArrowUp' ? 1 : -1), lo), hi); input.value = profile[key]; touch();
        }
      };
    });
    const slider = $('input[type=range]', root);
    if (slider) slider.oninput = () => { profile.workBreakRatio = +slider.value; $('.slider b', root).textContent = slider.value; touch(); };
  }
  draw();
}

function budgetInfo() {
  const card = openDialog(`<h3>Earn break time as you focus</h3><p class="muted" style="padding:0;text-align:left">Your break budget increases according to your selected focus/break ratio and decreases when you're interrupted.<br>Take breaks whenever you like.</p><div class="actions"><button class="btn fill" id="ok">OK</button></div>`);
  $('#ok', card).onclick = closeDialog;
}

export function initProfileScreen() {
  let screen = null;
  const loadProfile = guard(async () => {
    const data = await call('profiles');
    screen = { presets: data.profiles, saved: data.default, tmp: clone(data.default) };
    drawProfile();
  });
  function drawProfile() {
    const body = $('#profile-body'); body.innerHTML = '<div id="pf"></div><div class="button-row" id="pf-button-row"></div>';
    profileForm($('#pf'), screen.tmp, { presets: screen.presets, onEdit: profilesSheet, onChange: drawProfileButtons }); drawProfileButtons();
  }
  function drawProfileButtons() {
    const diff = JSON.stringify(screen.tmp) !== JSON.stringify(screen.saved), buttons = $('#pf-button-row');
    buttons.innerHTML = (screen.tmp.name == null ? '<button class="btn tonal" id="pf-create">Create profile</button>' : '') + (diff ? '<button class="btn fill" id="pf-save">Save</button>' : '');
    const create = $('#pf-create'); if (create) create.onclick = createProfileDialog;
    const save = $('#pf-save');
    if (save) save.onclick = guard(async () => { await post('profiles/save-default', { profile: screen.tmp }); toast('Saved'); await loadProfile(); });
  }
  function createProfileDialog() {
    const card = openDialog(`<h3>Create profile</h3><input id="pname" placeholder="Profile name" maxlength="32" autocomplete="off" spellcheck="false">
      <div class="error" id="error"></div><div class="actions"><button class="btn" id="no">Cancel</button><button class="btn fill" id="ok" disabled>OK</button></div>`);
    const input = $('#pname', card), ok = $('#ok', card); input.focus();
    const check = () => {
      const name = input.value.trim(), bad = !name || screen.presets.some(item => item.name === name);
      ok.disabled = bad; $('#error', card).textContent = name && bad ? 'A profile with this name already exists' : '';
    };
    input.oninput = check;
    const save = guard(async () => {
      if (ok.disabled) return;
      await post('profiles/create', { name: input.value.trim(), profile: screen.tmp });
      closeDialog(); toast('Profile created'); await loadProfile();
    });
    ok.onclick = save; input.onkeydown = e => { if (e.key === 'Enter') save(); }; $('#no', card).onclick = closeDialog;
  }
  function profilesSheet() {
    const card = openDialog(`<h3>Profiles</h3>${screen.presets.map(profile => `<div class="text-row"><span>${esc(profile.name)}</span><button class="icon" data-del="${esc(profile.name)}" aria-label="Delete ${esc(profile.name)}">${TRASH}</button></div>`).join('') || '<p class="muted">No profiles</p>'}
      <div class="actions"><button class="btn" id="no">Close</button></div>`);
    $('#no', card).onclick = closeDialog;
    card.onclick = e => {
      const button = e.target.closest('[data-del]'); if (!button) return;
      confirmDialog('Delete profile', `Are you sure you want to delete ${button.dataset.del}?`, 'Delete', async () => {
        await post('profiles/delete', { name: button.dataset.del }); await loadProfile();
      });
    };
  }
  return { loadProfile };
}
