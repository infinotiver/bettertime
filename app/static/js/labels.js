import { $, $$, call, post, toast, guard, esc, clone, P_DEFAULT, GRIP, MORE, NAV, tagSvg, popMenu, openDialog, confirmDialog } from './common.js';
import { profileForm } from './profile.js';

export function initLabels(context, go) {
  let edit = null;
  const color = i => context.palette[i] || '#808080';
  const loadLabels = guard(async () => {
    const [data, archived] = await Promise.all([call('labels'), call('labels/archived')]);
    context.palette = data.palette;
    const list = $('#label-list');
    $('#label-empty').hidden = data.labels.length > 0 || archived.labels.length > 0;
    $('#btn-archived').hidden = !archived.labels.length;
    $('#archived-count').textContent = archived.labels.length;
    list.innerHTML = data.labels.map(label => `<li class="list-row" data-n="${esc(label.name)}"><span class="grip">${GRIP}</span>${tagSvg(color(label.colorIndex))}
      <span class="list-name">${esc(label.name)}</span><button class="icon more" aria-label="More about ${esc(label.name)}">${MORE}</button></li>`).join('');
    let dragEl = null;
    $$('.list-row', list).forEach(row => {
      const grip = $('.grip', row);
      grip.onmousedown = () => row.draggable = true;
      row.ondragstart = event => { dragEl = row; row.classList.add('drag'); event.dataTransfer.effectAllowed = 'move'; };
      row.ondragend = () => { row.draggable = false; row.classList.remove('drag'); $$('.over', list).forEach(item => item.classList.remove('over')); };
      row.ondragover = event => { event.preventDefault(); $$('.over', list).forEach(item => item.classList.remove('over')); if (row !== dragEl) row.classList.add('over'); };
      row.ondrop = guard(async event => {
        event.preventDefault(); if (!dragEl || dragEl === row) return;
        list.insertBefore(dragEl, row);
        await post('labels/reorder', { names: $$('.list-row', list).map(item => item.dataset.n) });
      });
      row.onclick = event => { if (!event.target.closest('.grip,.more')) openLabelEdit(row.dataset.n); };
      $('.more', row).onclick = event => { event.stopPropagation(); labelMenu(event.currentTarget, row.dataset.n); };
    });
  });

  $('#btn-add-label').onclick = () => openLabelEdit(null);
  $('#btn-archived').onclick = () => go('archived');

  function labelMenu(button, name) {
    popMenu(button, [['edit', 'Edit'], ['dup', 'Duplicate'], ['archive', 'Archive'], ['delete', 'Delete']]).onclick = guard(async event => {
      const action = event.target.dataset.a;
      if (action === 'edit') openLabelEdit(name);
      if (action === 'dup') { await post('labels/duplicate', { name }); loadLabels(); }
      if (action === 'archive') { await post('labels/archive', { name }); toast('Archived'); loadLabels(); }
      if (action === 'delete') deleteLabel(name, loadLabels);
    });
  }
  const deleteLabel = (name, after) => confirmDialog(`Delete ${name}?`, 'Deleting this label will remove it from associated completed sessions.', 'Delete',
    async () => { await post('labels/delete', { name }); after(); });

  const loadArchived = guard(async () => {
    const data = await call('labels/archived'); context.palette = (await call('labels')).palette;
    if (!data.labels.length) return go('labels');
    const list = $('#archived-list');
    list.innerHTML = data.labels.map(label => `<li class="list-row" data-n="${esc(label.name)}">${tagSvg(color(label.colorIndex))}<span class="list-name">${esc(label.name)}</span>
      <button class="icon more" aria-label="More">${MORE}</button></li>`).join('');
    $$('.more', list).forEach(button => button.onclick = () => {
      const name = button.closest('.list-row').dataset.n;
      popMenu(button, [['un', 'Unarchive'], ['delete', 'Delete']]).onclick = guard(async event => {
        if (event.target.dataset.a === 'un') { await post('labels/unarchive', { name }); loadArchived(); }
        if (event.target.dataset.a === 'delete') deleteLabel(name, loadArchived);
      });
    });
  });

  const openLabelEdit = guard(async name => {
    const [profiles, active, archived] = await Promise.all([call('profiles'), call('labels'), call('labels/archived')]);
    context.palette = active.palette;
    const tmp = name ? await post('labels/get', { name }).then(data => ({ name: data.name, color: data.colorIndex, useDefault: data.useDefault, profile: data.profile }))
      : { name: '', color: Math.floor(Math.random() * 24), useDefault: true, profile: clone(P_DEFAULT) };
    edit = {
      orig: name || null, tmp, saved: JSON.stringify(tmp), presets: profiles.profiles,
      names: [...active.labels, ...archived.labels].map(label => label.name)
    };
    go('label-edit');
  });

  function drawLabelEdit() {
    if (!edit) return;
    const tmp = edit.tmp, input = $('#edit-name'), body = $('#edit-body');
    input.value = tmp.name;
        input.value = tmp.name;
    const header = $('#label-edit header');
  if (input.parentElement !== header) $('h2', header).replaceWith(input);
    body.innerHTML = `<div class="swatch-grid">${context.palette.slice(0, 24).map((value, i) => `<button class="swatch${i === tmp.color ? ' sel' : ''}" data-i="${i}" style="background:${value}" aria-label="Color ${i + 1}"></button>`).join('')}</div>
      <div class="field-row" id="follow"><button class="icon-tile" id="to-default" aria-label="default" title="Go to the default timer profile">${NAV}</button><span class="divider-vertical"></span>
        <span class="grow">Follow default time profile</span><button class="switch${tmp.useDefault ? ' on' : ''}" role="switch" aria-checked="${tmp.useDefault}"></button></div>
      <div id="lpf" ${tmp.useDefault ? 'hidden' : ''}></div><div class="button-row" id="edit-button-row"></div>`;
    profileForm($('#lpf'), tmp.profile, { presets: edit.presets, onChange: refreshEdit });
    $$('.swatch', body).forEach(button => button.onclick = () => {
      tmp.color = +button.dataset.i; $$('.swatch', body).forEach(item => item.classList.toggle('sel', item === button)); refreshEdit();
    });
    $('#follow').onclick = event => {
      if (event.target.closest('#to-default')) return go('timer-profile');
      tmp.useDefault = !tmp.useDefault;
      $('.switch', body).classList.toggle('on', tmp.useDefault); $('#lpf').hidden = tmp.useDefault; refreshEdit();
    };
    input.oninput = () => { tmp.name = input.value; refreshEdit(); };
    input.onkeydown = event => { if (event.key === 'Enter') saveEdit(); };
    refreshEdit(); if (!edit.orig) input.focus();
  }
  function editNameError() {
    const name = edit.tmp.name.trim();
    return name && name !== edit.orig && edit.names.includes(name) ? 'Label name already exists' : '';
  }
  function refreshEdit() {
    const tmp = edit.tmp, error = editNameError(), valid = tmp.name.trim() && !error;
    $('#edit-error').textContent = error;
    const buttons = $('#edit-button-row'); if (!buttons) return;
    if (JSON.stringify(tmp) === edit.saved) { buttons.innerHTML = ''; return; }
    buttons.innerHTML = '<button class="btn fill" id="edit-save">Save</button>';
    const save = $('#edit-save'); save.disabled = !valid; save.onclick = saveEdit;
  }
  const saveEdit = guard(async () => {
    const tmp = edit.tmp; if (!tmp.name.trim() || editNameError()) return;
    const body = { color: tmp.color, useDefault: tmp.useDefault, profile: tmp.profile };
    if (edit.orig) await post('labels/update', { name: edit.orig, new_name: tmp.name.trim(), ...body });
    else await post('labels/add', { name: tmp.name.trim(), ...body });
    edit = null; go('labels');
  });

  return { loadLabels, loadArchived, drawLabelEdit, hasEdit: () => edit !== null };
}
