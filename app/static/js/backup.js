import { $, $$, call, post, toast, guard } from './common.js';

export function initBackup() {
  const loadSync = guard(async () => {
    $('#sync-folder').value = (await call('sync')).folder;
    $('#storage-folder').value = (await call('settings')).storage;
  });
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
    toast(`Synced → ${result.written} (+${result.pulled.localSession || 0} here, +${(result.pushed || {}).localSession || 0} there)`);
  });
  $('#btn-save-storage').onclick = guard(async () => {
    const result = await post('settings/storage', { path: $('#storage-folder').value });
    $('#storage-folder').value = result.storage;
    toast('Data copied to ' + result.storage);
  });
  return { loadSync };
}
