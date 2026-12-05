import { $, $$, call, post, toast, guard } from './common.js';

export function initBackup() {
  const loadSync = guard(async () => {
    $('#sync-folder').value = (await call('sync')).folder;
    const settings = await call('settings');
    $('#storage-folder').value = settings.storage;
    setNotifications(settings.nativeNotifications);
  });
  const setNotifications = enabled => {
    const button = $('#native-notifications');
    button.classList.toggle('on', enabled);
    button.setAttribute('aria-checked', enabled);
  };
  $$('[data-export]').forEach(button => button.onclick = guard(async () => {
    toast('Saved to ' + (await post('save/' + button.dataset.export)).path);
  }));
  $('#btn-import').onclick = () => $('#file').click();
  $('#file').onchange = guard(async event => {
    const file = event.target.files[0]; if (!file) return;
    const result = await call('import', await file.arrayBuffer(), true); event.target.value = '';
    toast(`Imported: +${result.added.localSession} sessions, +${result.added.localLabel} labels`);
  });
  $('#btn-save-folder').onclick = guard(async () => {
    await post('sync/folder', { folder: $('#sync-folder').value }); toast('Folder saved');
  });
  $('#btn-sync').onclick = guard(async () => {
    await post('sync/folder', { folder: $('#sync-folder').value });
    const result = await post('sync');
    const pulled = result.pulled || {}, pushed = result.pushed || {};
    toast(`Synced → ${result.written} (+${pulled.localSession || 0} sessions, +${pulled.localLabel || 0} labels here; +${pushed.localLabel || 0} labels shared)`);
  });
  $('#btn-save-storage').onclick = guard(async () => {
    const result = await post('settings/storage', { path: $('#storage-folder').value });
    $('#storage-folder').value = result.storage;
    toast('Data copied to ' + result.storage);
  });
  $('#native-notifications').onclick = guard(async () => {
    const enabled = !$('#native-notifications').classList.contains('on');
    setNotifications((await post('settings/notifications', { enabled })).nativeNotifications);
  });
  return { loadSync };
}
