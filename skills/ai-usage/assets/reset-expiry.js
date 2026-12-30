function remainingTime(left) {
  const minutes = Math.floor(left);
  const days = Math.floor(minutes / 1440), hours = Math.floor(minutes % 1440 / 60);
  const units = days ? [[days, 'day'], [hours, 'hour']] : [[hours, 'hour'], [minutes % 60, 'minute']];
  const duration = units.filter(([count]) => count).map(([count, unit]) => reportT(unit, {count})).join(' ');
  return reportT('remaining', {duration: duration || reportT('less_than_minute')});
}

function updateResetExpiry() {
  const now = Date.now();
  document.querySelectorAll('[data-promotion-expires]').forEach(note => {
    note.hidden = now >= Number(note.dataset.promotionExpires);
  });
  document.querySelectorAll('[data-window-reset]').forEach(row => {
    const left = Math.max(0, (Number(row.dataset.windowReset) - now) / 60000);
    const total = Number(row.dataset.windowMinutes);
    if (!Number.isFinite(left) || !(total > 0)) return;
    const elapsed = Math.max(0, total - left);
    const progress = elapsed * 100 / total;
    row.style.setProperty('--elapsed', progress + '%');
    const d = Number(row.dataset.windowPct) - progress;
    const ramp = x => Math.min(Math.max(x, 0), 1);
    row.style.setProperty('--h', Math.round(142 - 88 * ramp((d + 4) / 4) - 54 * ramp((d - 8) / 4)));
    row.querySelector('[data-window-caption]').textContent = left <= 0 ? reportT('window_reset_due') : remainingTime(left);
  });
  document.querySelectorAll('[data-chip-reset]').forEach(chip => {
    const left = Math.max(0, (Number(chip.dataset.chipReset) - now) / 60000);
    if (!Number.isFinite(left)) return;
    const minutes = Math.floor(left);
    const days = Math.floor(minutes / 1440), hours = Math.floor(minutes % 1440 / 60);
    const mins = String(minutes % 60).padStart(days || hours ? 2 : 1, '0');
    const duration = (days ? days + 'd' : '') + (days || hours ? hours + 'h' : '') + mins + 'm';
    const el = chip.querySelector('[data-chip-remaining]');
    if (el) el.textContent = left <= 0 ? reportT('expired') : reportT('remaining', {duration});
  });
  document.querySelectorAll('[data-reset-expires]').forEach(note => {
    const left = (Number(note.dataset.resetExpires) - now) / 60000;
    if (!Number.isFinite(left)) return;
    note.toggleAttribute('data-expiring', left <= 300);
    note.toggleAttribute('data-urgent', left <= 30);
    note.style.setProperty('--reset-hue', Math.max(0, Math.min(40, (left - 60) / 6)));
    note.querySelector('[data-reset-remaining]').textContent = left <= 0 ? reportT('expired') : remainingTime(left);
  });
}
const COLLAPSED_KEY = 'aiu-collapsed';
function readCollapsed() {
  try { return JSON.parse(localStorage.getItem(COLLAPSED_KEY) || '{}') || {}; } catch (e) { return {}; }
}
function syncCardAccordions() {
  const map = readCollapsed();
  document.querySelectorAll('.card[data-id]').forEach(card => {
    const collapsed = Boolean(map[card.dataset.id]);
    card.toggleAttribute('data-collapsed', collapsed);
    const btn = card.querySelector('[data-card-toggle]');
    if (btn) btn.setAttribute('aria-expanded', String(!collapsed));
  });
}
window.syncCardAccordions = syncCardAccordions;
document.addEventListener('click', e => {
  const header = e.target.closest('.card[data-id] > header');
  if (!header || e.target.closest('a, button:not([data-card-toggle])')) return;
  const card = header.closest('.card[data-id]');
  const collapsed = !card.hasAttribute('data-collapsed');
  const map = readCollapsed();
  if (collapsed) map[card.dataset.id] = 1; else delete map[card.dataset.id];
  try { localStorage.setItem(COLLAPSED_KEY, JSON.stringify(map)); } catch (err) {}
  syncCardAccordions();
});
syncCardAccordions();
updateResetExpiry();
window.addEventListener('reportlanguagechange', updateResetExpiry);
setInterval(updateResetExpiry, 60000);
