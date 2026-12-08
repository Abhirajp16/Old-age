/* ============================================================
   Shared UI behaviour: sidebar, search, validation, modals,
   toasts, notifications bell and dose marking.
   ============================================================ */

/* ------------------------------------------------- tiny translator
   window.I18N is injected by base.html / login.html and holds the
   current language's dictionary (English text -> translated text). */
function tt(key, vars) {
  let out = (window.I18N && window.I18N[key]) || key;
  if (vars) {
    Object.keys(vars).forEach(k => {
      out = out.split('{' + k + '}').join(vars[k]);
    });
  }
  return out;
}

/* --------------------------------------------------- sidebar toggle */
function toggleSidebar() {
  document.getElementById('sidebar').classList.toggle('open');
  document.getElementById('overlay').classList.toggle('show');
}
function closeSidebar() {
  document.getElementById('sidebar').classList.remove('open');
  document.getElementById('overlay').classList.remove('show');
}

/* --------------------------------------------------- colour theme
   The <head> script in base.html has already set data-theme; here we
   only keep the button icon/label in sync and handle the switch. */
function currentTheme() {
  return document.documentElement.getAttribute('data-theme') === 'light'
    ? 'light' : 'dark';
}

function applyTheme(theme, persist) {
  document.documentElement.setAttribute('data-theme', theme);
  if (persist) {
    try { localStorage.setItem('caremed-theme', theme); } catch (e) {}
  }
  const icon = document.getElementById('themeIcon');
  if (icon) icon.className = 'ph-duotone ph-' +
    (theme === 'dark' ? 'sun' : 'moon');

  const btn = document.getElementById('themeToggle');
  if (btn) {
    const label = theme === 'dark'
      ? tt('Switch to light mode') : tt('Switch to dark mode');
    btn.setAttribute('title', label);
    btn.setAttribute('aria-label', label);
  }
  // charts.js listens for this to repaint itself with theme colours
  document.dispatchEvent(
    new CustomEvent('themechange', { detail: { theme: theme } }));
}

function toggleTheme() {
  applyTheme(currentTheme() === 'dark' ? 'light' : 'dark', true);
}

/* ------------------------------------------------------------ toast */
let toastTimer = null;
function showToast(message, ok = true) {
  let el = document.getElementById('toast');
  if (!el) {
    el = document.createElement('div');
    el.id = 'toast';
    document.body.appendChild(el);
  }
  el.textContent = message;
  el.className = 'show ' + (ok ? 'ok' : 'bad');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = ''; }, 3200);
}

/* --------------------------------------------- confirm before delete */
function confirmDelete(message, action) {
  const backdrop = document.getElementById('confirmModal');
  if (!backdrop) { if (confirm(message)) { const f = document.getElementById('confirmForm'); if (f) f.submit(); } return; }
  document.getElementById('confirmMessage').textContent = message;
  backdrop.classList.add('open');
  const form = document.getElementById('confirmForm');
  form.action = action;
  return false;
}
function closeModal() {
  const backdrop = document.getElementById('confirmModal');
  if (backdrop) backdrop.classList.remove('open');
}

/* ---------------------------------------- inline form validation UI */
function validateForm(form) {
  let ok = true;
  form.querySelectorAll('[data-required]').forEach(field => {
    field.classList.remove('invalid');
    const err = field.parentElement.querySelector('.err-text');
    if (err) err.remove();

    const value = (field.value || '').trim();
    if (!value) {
      ok = false;
      field.classList.add('invalid');
      addError(field, tt('{label} is required.',
        { label: field.dataset.label || tt('This field') }));
      return;
    }
    if (field.dataset.type === 'number') {
      const n = Number(value);
      if (Number.isNaN(n)) {
        ok = false;
        field.classList.add('invalid');
        addError(field, tt('Please enter a valid number.'));
      } else if (field.dataset.min !== undefined && n < Number(field.dataset.min)) {
        ok = false;
        field.classList.add('invalid');
        addError(field, tt('Must be {n} or more.', { n: field.dataset.min }));
      }
    }
    if (field.dataset.type === 'date' && field.dataset.after) {
      const other = form.querySelector('[name="' + field.dataset.after + '"]');
      if (other && other.value && value < other.value) {
        ok = false;
        field.classList.add('invalid');
        addError(field, tt('Must be on or after {date}.', { date: other.value }));
      }
    }
    if (field.dataset.match) {
      const other = form.querySelector('[name="' + field.dataset.match + '"]');
      if (other && other.value !== value) {
        ok = false;
        field.classList.add('invalid');
        addError(field, tt('Values do not match.'));
      }
    }
  });

  if (!ok) {
    showToast(tt('Please fix the highlighted fields.'), false);
    const first = form.querySelector('.invalid');
    if (first) first.focus();
  }
  return ok;
}

function addError(field, message) {
  const err = document.createElement('span');
  err.className = 'err-text';
  err.textContent = message;
  field.parentElement.appendChild(err);
}

/* Attach validation to every form marked data-validate */
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('form[data-validate]').forEach(form => {
    form.addEventListener('submit', e => {
      if (!validateForm(form)) e.preventDefault();
    });
  });

  // Live search: submit the filter form as the user types (with debounce)
  document.querySelectorAll('[data-live-search]').forEach(input => {
    let t = null;
    input.addEventListener('input', () => {
      clearTimeout(t);
      t = setTimeout(() => {
        const form = input.closest('form');
        if (form) form.submit();
      }, 450);
    });
  });

  // Close dropdowns when clicking elsewhere
  document.addEventListener('click', e => {
    const panel = document.getElementById('notifPanel');
    const btn = document.getElementById('bellBtn');
    if (panel && panel.classList.contains('open') &&
        !panel.contains(e.target) && !btn.contains(e.target)) {
      panel.classList.remove('open');
    }
  });

  initBell();
  initDoseButtons();
  applyTheme(currentTheme(), false);
});

/* ------------------------------------------------ notification bell */
function initBell() {
  const btn = document.getElementById('bellBtn');
  const panel = document.getElementById('notifPanel');
  if (!btn || !panel) return;

  btn.addEventListener('click', async e => {
    e.preventDefault();
    if (panel.classList.contains('open')) {
      panel.classList.remove('open');
      return;
    }
    panel.classList.add('open');
    try {
      const res = await fetch('/notifications/api/summary');
      const data = await res.json();
      renderNotifItems(data);
    } catch (err) {
      showToast(tt('Could not load notifications.'), false);
    }
  });

  // Refresh the badge every 60 seconds
  refreshBadge();
  setInterval(refreshBadge, 60000);
}

async function refreshBadge() {
  const badge = document.getElementById('bellCount');
  if (!badge) return;
  try {
    const res = await fetch('/notifications/api/summary');
    const data = await res.json();
    badge.textContent = data.counts.total;
    badge.style.display = data.counts.total > 0 ? 'grid' : 'none';
  } catch (err) { /* offline - keep old value */ }
}

function renderNotifItems(data) {
  const box = document.getElementById('notifItems');
  if (!box) return;
  if (!data.items.length) {
    box.innerHTML = '<div class="notif-item"><span>' +
      tt('You are all caught up ✓') + '</span></div>';
    return;
  }
  box.innerHTML = data.items.map(item => {
    const dot = item.type === 'missed' ? 'dot-red'
      : item.type === 'expired' ? 'dot-red' : 'dot-amber';
    return '<a class="notif-item" href="/notifications/">' +
      '<span class="dot ' + dot + '"></span><span>' +
      escapeHtml(item.text) + '</span></a>';
  }).join('');
}

function escapeHtml(str) {
  return String(str).replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));
}

/* ---------------------------------------- mark dose given / missed */
function initDoseButtons() {
  document.querySelectorAll('[data-mark]').forEach(btn => {
    btn.addEventListener('click', async () => {
      const logId = btn.dataset.mark;
      const status = btn.dataset.status;
      const row = btn.closest('tr') || btn.closest('[data-dose-row]');

      if (status === 'missed') {
        openMissedModal(logId);
        return;
      }
      await sendMark(logId, status, '', row, btn);
    });
  });

  const missedForm = document.getElementById('missedForm');
  if (missedForm) {
    missedForm.addEventListener('submit', async e => {
      e.preventDefault();
      const logId = document.getElementById('missedLogId').value;
      const reason = document.getElementById('missedReason').value.trim();
      if (!reason) {
        showToast(tt('Please enter a reason for the missed dose.'), false);
        return;
      }
      await sendMark(logId, 'missed', reason,
        document.getElementById('missedRow'), null);
      closeModal();
    });
  }
}

function openMissedModal(logId) {
  document.getElementById('missedLogId').value = logId;
  document.getElementById('missedReason').value = '';
  document.getElementById('missedModal').classList.add('open');
}

async function sendMark(logId, status, reason, row, btn) {
  if (btn) { btn.disabled = true; btn.textContent = '...'; }
  try {
    const res = await fetch('/schedules/api/mark', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        log_id: Number(logId), status: status, reason: reason
      })
    });
    const data = await res.json();
    if (data.ok) {
      showToast(data.message, true);
      // Re-render the row state without a full page reload
      if (row) updateRow(row, status);
      setTimeout(() => window.location.reload(), 900);
    } else {
      showToast(data.message || tt('Could not update the dose.'), false);
      if (btn) { btn.disabled = false; btn.textContent = tt('Retry'); }
    }
  } catch (err) {
    showToast(tt('Network error - please try again.'), false);
    if (btn) { btn.disabled = false; btn.textContent = tt('Retry'); }
  }
}

const STATUS_KEYS = {
  given: 'Given', missed: 'Missed', pending: 'Not yet given'
};

function updateRow(row, status) {
  const badge = row.querySelector('[data-status-badge]');
  if (badge) {
    badge.className = 'badge-pill b-' + status;
    badge.textContent = tt(STATUS_KEYS[status] || status);
  }
  row.querySelectorAll('[data-mark]').forEach(b => b.remove());
}

/* ------------------------------------------- stock adjust quick form */
function fillAdjust(medicineId, name) {
  const sel = document.querySelector('[name="medicine_id"]');
  if (sel) {
    sel.value = medicineId;
    sel.dispatchEvent(new Event('change'));
  }
  const box = document.getElementById('adjustCard');
  if (box) {
    box.scrollIntoView({ behavior: 'smooth', block: 'center' });
    const qty = document.querySelector('[name="change"]');
    if (qty) qty.focus();
  }
  showToast(tt('Adjusting stock for {name}', { name: name }));
}
