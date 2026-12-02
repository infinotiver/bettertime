import { $, $$, call, guard, initMenu, closeOverlays } from './common.js';
import { initTimer } from './timer.js';
import { initProfileScreen } from './profile.js';
import { initLabels } from './labels.js';
import { initBackup } from './backup.js';

const context = { palette: [], default: null };
function go(hash) {
  if (location.hash.slice(1) === hash) route();
  else location.hash = hash;
}

const timer = initTimer(context, go);
const profiles = initProfileScreen();
const labels = initLabels(context, go);
const backup = initBackup();
const screens = { '': '#main', labels: '#labels', backup: '#backup', 'timer-profile': '#profile', 'label-edit': '#label-edit', archived: '#archived' };

function route() {
  const hash = location.hash.slice(1);
  if (hash === 'label-edit' && !labels.hasEdit()) { location.hash = 'labels'; return; }
  const id = screens[hash] || '#main';
  $$('.screen').forEach(screen => screen.hidden = '#' + screen.id !== id);
  closeOverlays();
  if (hash === 'labels') labels.loadLabels();
  if (hash === 'backup') backup.loadSync();
  if (hash === 'timer-profile') profiles.loadProfile();
  if (hash === 'label-edit') labels.drawLabelEdit();
  if (hash === 'archived') labels.loadArchived();
}

initMenu(go);
addEventListener('hashchange', route);
$$('.back').forEach(button => button.onclick = () => { location.hash = button.dataset.to || ''; });

guard(async () => {
  const data = await call('labels'); context.palette = data.palette; context.default = data.default;
  route(); timer.poll(); setInterval(timer.poll, 200);
})();
