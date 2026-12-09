/* ============================================================
   Voice assistance - CareMed
   Reads any element carrying data-speak out loud, and calls out
   doses that come due while the dashboard is open.

   Uses the browser's built-in speech engine (speechSynthesis):
   no API key, no cost, no network needed.
   ============================================================ */

(function () {
  'use strict';

  var synth = window.speechSynthesis;
  var SUPPORTED = !!synth;
  if (!SUPPORTED) document.documentElement.classList.add('no-voice');

  var VOICE_KEY = 'caremed-voice';          // 'on' | 'off' (auto reminders)
  var SEEN_KEY = 'caremed-voice-seen';       // doses already called out today

  /* ---------------------------------------------------- state */
  var voices = [];
  var enabled = true;
  var queue = [];
  var busy = false;

  try {
    enabled = localStorage.getItem(VOICE_KEY) !== 'off';
  } catch (e) { /* private mode: run with defaults */ }

  /* Keyed by row id, and cleared automatically each new day. */
  function todayKey() {
    var n = new Date();
    return n.getFullYear() + '-' + (n.getMonth() + 1) + '-' + n.getDate();
  }

  var seen = { day: '', rows: {} };

  try {
    seen = JSON.parse(localStorage.getItem(SEEN_KEY) || 'null') || seen;
  } catch (e) { /* private mode: run with defaults */ }

  if (seen.day !== todayKey()) seen = { day: todayKey(), rows: {} };

  function saveSeen() {
    try {
      seen.day = todayKey();
      localStorage.setItem(SEEN_KEY, JSON.stringify(seen));
    } catch (e) {}
  }

  /* ---------------------------------------------------- voices */
  function refreshVoices() {
    try { voices = synth.getVoices() || []; } catch (e) { voices = []; }
  }
  if (SUPPORTED) {
    refreshVoices();
    if (typeof synth.addEventListener === 'function') {
      synth.addEventListener('voiceschanged', refreshVoices);
    }
    // Chrome loads voices lazily; poke it once.
    setTimeout(refreshVoices, 300);
  }

  function pageLang() {
    return (document.documentElement.lang || 'en').split('-')[0].toLowerCase();
  }

  /* Returns a voice matching the page language, or null.
     When nothing matches we deliberately return null instead of falling
     back to English: u.lang then carries the page language and the
     operating system picks its own voice for it, so a Hindi/Kannada/etc
     page is never read out in English by a stray en-* voice.          */
  function pickVoice() {
    if (!voices.length) return null;
    var lang = pageLang();
    var exact = voices.filter(function (v) {
      return (v.lang || '').replace('_', '-').toLowerCase().indexOf(lang) === 0;
    });
    if (!exact.length) return null;
    // prefer a local (non-network) voice when there is a choice
    var local = exact.filter(function (v) { return v.localService; });
    return local[0] || exact[0];
  }

  /* ---------------------------------------------------- speaking */
  function utterance(text) {
    var u = new SpeechSynthesisUtterance(text);
    refreshVoices();               // voices can arrive late in some browsers
    var v = pickVoice();
    if (v) u.voice = v;
    u.lang = v ? v.lang : (document.documentElement.lang || 'en');
    u.rate = 0.95;
    u.pitch = 1;
    return u;
  }

  /** Speak immediately: drop anything queued and start over. */
  function speakNow(text) {
    if (!SUPPORTED || !text) return false;
    queue = [];
    busy = false;
    try { synth.cancel(); } catch (e) {}
    var u = utterance(text);
    synth.speak(u);
    return true;
  }

  /** Add to the queue (used by the automatic reminders). */
  function say(text) {
    if (!SUPPORTED || !text) return;
    queue.push(text);
    pump();
  }

  function pump() {
    if (busy || !queue.length || !SUPPORTED) return;
    busy = true;
    var u = utterance(queue.shift());
    var finished = false;
    var finish = function () {
      if (finished) return;
      finished = true;
      clearTimeout(guard);
      busy = false;
      pump();
    };
    // Some browsers never fire onend when no voice is installed, so the
    // queue must be able to move on by itself.
    var guard = setTimeout(finish, 4000 + u.text.length * 70);
    u.onend = finish;
    u.onerror = finish;
    try { synth.speak(u); } catch (e) { finish(); }
  }

  function stop() {
    queue = [];
    busy = false;
    if (SUPPORTED) { try { synth.cancel(); } catch (e) {} }
  }

  window.CareMedVoice = { speak: speakNow, stop: stop, supported: SUPPORTED };

  /* --------------------------------------------- read-aloud buttons */
  document.addEventListener('click', function (ev) {
    if (!ev.target || !ev.target.closest) return;
    var el = ev.target.closest('[data-speak], [data-speak-queue]');
    if (!el) return;
    ev.preventDefault();
    if (!SUPPORTED) return;

    if (el.hasAttribute('data-speak-queue')) {
      // a long read: split into sentences so the browser never
      // truncates a single very long utterance
      var text = el.getAttribute('data-speak-queue') || '';
      (text.match(/[^.!?]+[.!?]*/g) || []).forEach(function (chunk) {
        if (chunk.trim()) say(chunk.trim());
      });
    } else {
      speakNow(el.getAttribute('data-speak'));
    }

    el.classList.add('is-speaking');
    setTimeout(function () { el.classList.remove('is-speaking'); }, 6000);
  });

  /* --------------------------------------------- the on/off switch */
  var toggle = document.getElementById('voiceToggle');

  function paintToggle() {
    if (!toggle) return;
    toggle.setAttribute('aria-pressed', enabled ? 'true' : 'false');
    toggle.classList.toggle('is-on', enabled);
    var icon = toggle.querySelector('i');
    if (icon) {
      icon.className = 'ph-duotone ' + (enabled ? 'ph-speaker-high' : 'ph-speaker-slash');
    }
    var text = enabled
      ? (toggle.getAttribute('data-on') || 'Voice on')
      : (toggle.getAttribute('data-off') || 'Voice off');
    var label = toggle.querySelector('.voice-label');
    if (label) label.textContent = text;
    toggle.title = text;
    toggle.setAttribute('aria-label', text);
  }

  if (toggle) {
    toggle.addEventListener('click', function () {
      enabled = !enabled;
      try { localStorage.setItem(VOICE_KEY, enabled ? 'on' : 'off'); } catch (e) {}
      if (!enabled) stop();
      paintToggle();
      if (enabled) {
        speakNow(toggle.getAttribute('data-on') || 'Voice on');
      }
    });
    paintToggle();
  }

  /* ------------------------------------- automatic dose reminders */
  /* A row is "due" once its scheduled time has passed and it still
     has Given/Missed buttons (i.e. nothing has been recorded yet).
     Only doses in the last 45 minutes are called out, so opening the
     page later in the day never triggers a pile-up of old alerts.     */
  var GRACE_MINUTES = 45;

  function poll() {
    if (!SUPPORTED || !enabled) return;
    if (document.hidden) return;                 // stay quiet in a background tab

    var now = new Date();
    var nowMin = now.getHours() * 60 + now.getMinutes();
    var due = [];

    document.querySelectorAll('[data-remind]').forEach(function (row) {
      if (row.querySelector('[data-mark]') === null) return;   // already recorded
      var parts = (row.getAttribute('data-remind-time') || '').split(':');
      if (parts.length < 2) return;
      var scheduled = parseInt(parts[0], 10) * 60 + parseInt(parts[1], 10);
      var late = nowMin - scheduled;
      if (late < 0 || late > GRACE_MINUTES) return;

      var id = row.getAttribute('data-remind-id');
      var key = id + '@' + row.getAttribute('data-remind-time');
      if (seen.rows[key]) return;
      seen.rows[key] = 1;
      saveSeen();
      due.push(row.getAttribute('data-remind-text'));
    });

    if (due.length) {
      say(due.join(' '));
      document.body.classList.add('voice-alert');
      setTimeout(function () { document.body.classList.remove('voice-alert'); },
                 due.length * 4000);
    }
  }

  if (SUPPORTED) {
    poll();
    setInterval(poll, 15000);
    // A tab waking up after sleep should re-check immediately.
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden) poll();
    });
  }
})();
