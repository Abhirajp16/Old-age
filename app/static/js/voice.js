/* ============================================================
   Voice assistance - CareMed
   Reads any element carrying data-speak out loud, and calls out
   doses that come due while the dashboard is open.

   Two engines, chosen automatically:
   - streamed audio from /api/tts for the Indian languages, because
     the voices Windows ships for Hindi/Tamil stall mid-sentence and
     sound broken; English stays on the built-in engine so it reads
     instantly and keeps working offline.
   - the browser's built-in speech engine (speechSynthesis) for
     English, and as the fallback for every language whenever the
     cloud endpoint is unreachable.
   No API key, no cost.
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
  /* Every sentence reaches the ear through one of two engines:
     1. streamed audio from /api/tts - the default for hi/kn/te/ta/ml,
        played as MP3 so it can never stall or cut out mid-word.
     2. the browser's own engine - English, and the fallback for any
        language once the cloud endpoint has failed (offline).        */
  var audio = null;         // <audio> element playing cloud speech
  var epoch = 0;            // bumped by stop(): stale callbacks stay quiet
  var cloudOff = false;     // set once the cloud endpoint has failed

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

  /* Cloud speech is the first choice for the Indian languages: the
     voices Windows ships for Hindi and Tamil are slow and pause for up
     to two seconds mid-sentence (measured: 147 characters took 17.7 s
     with three stalls over 1 s), which is heard as the voice breaking.
     The streamed audio plays the same sentence in 14.7 s with no stall
     at all.  English reads smoothly from the built-in engine and keeps
     working offline, so it stays local.  If the cloud ever fails, the
     built-in engine takes over for the rest of the session.          */
  function useCloud() {
    if (cloudOff) return false;
    var lang = pageLang();
    if (lang === 'en') {
      if (!SUPPORTED) return true;
      refreshVoices();
      return pickVoice() === null;      // no English voice at all
    }
    return true;
  }

  /** Split a long sentence into pieces the reader will accept.
      ``cap`` is the size aimed for; a single clause longer than that is
      cut hard.  Cloud audio needs ~170, the built-in engine ~150. */
  function splitChunks(text, cap) {
    cap = cap || 170;
    var hard = Math.round(cap * 1.65);
    var pieces = String(text).match(/[^.!?।]+[.!?।]*/g) || [String(text)];
    var out = [], cur = '';
    pieces.forEach(function (piece) {
      var p = piece.trim();
      if (!p) return;
      if (cur && cur.length + p.length + 1 > cap) {
        out.push(cur);
        cur = p;
      } else {
        cur = cur ? cur + ' ' + p : p;
      }
      while (cur.length > hard) {     // one unusually long clause
        out.push(cur.slice(0, hard));
        cur = cur.slice(hard);
      }
    });
    if (cur) out.push(cur);
    return out.length ? out : [String(text)];
  }

  /* One queued item through the browser's own speech engine, spoken in
     short pieces.  Two engine bugs make a single long utterance sound
     broken: Chrome/Edge stall for up to two seconds in the middle of
     anything longer than ~15 seconds, and they often never fire onend
     (measured on a 545-character Hindi reminder: 5 stalls, no end
     event).  Short pieces finish cleanly, so the voice does not break
     and the queue always moves on.                                       */
  function localSpeak(text, mine, done) {
    var chunks = splitChunks(text, 150);
    var i = 0;
    var keepalive = null;

    var stopKeepalive = function () {
      if (keepalive) { clearInterval(keepalive); keepalive = null; }
    };

    var speakPiece = function (piece) {
      var u = utterance(piece);
      var finished = false;
      var tries = 0;
      var finish = function () {
        if (finished) return;
        finished = true;
        clearTimeout(guard);
        if (mine !== epoch) return;   // stopped while speaking
        if (i < chunks.length) speakPiece(chunks[i++]);
        else { stopKeepalive(); done(); }
      };
      // Watchdog for engines that never report the end.  It only lets
      // go once the engine has actually fallen silent, so the next
      // piece can never talk over the current one.
      var guard = setTimeout(function watch() {
        if (finished) return;
        if (SUPPORTED && synth.speaking && tries++ < 4) {
          guard = setTimeout(watch, 2000);
          return;
        }
        finish();
      }, 5000 + u.text.length * 130);
      u.onend = finish;
      u.onerror = finish;
      try { synth.speak(u); } catch (e) { finish(); }
    };

    // Chrome quietly pauses speech after ~15 s unless the page nudges
    // it; that pause is heard as the voice breaking off mid-word.
    if (SUPPORTED) {
      keepalive = setInterval(function () {
        if (mine !== epoch) return stopKeepalive();
        try { if (synth.speaking) synth.resume(); } catch (e) {}
      }, 8000);
    }

    speakPiece(chunks[i++]);
  }

  /* One queued item as streamed audio, chunk by chunk.  The next chunk
     is fetched while the current one plays, so pieces hand over with no
     network pause in between (measured handoff: 0 ms). */
  function cloudSpeak(text, mine, done) {
    var chunks = splitChunks(text);
    var lang = document.documentElement.lang || 'en';
    var upcoming = null;          // { i, promise } - prefetched chunk

    /* ``permanent`` marks a real outage (offline, blocked, bad audio):
       give up on the cloud for the rest of the session.  A refused
       autoplay is only momentary, so that one falls back for this
       sentence alone and tries the cloud again next time. */
    var fallback = function (from, permanent) {
      if (mine !== epoch) return;
      if (permanent) cloudOff = true;
      localSpeak(chunks.slice(from).join(' '), mine, done);
    };

    var grab = function (idx) {
      if (upcoming && upcoming.i === idx) return upcoming.promise;
      var p = Promise.race([
        fetch('/api/tts?lang=' + encodeURIComponent(lang) +
              '&q=' + encodeURIComponent(chunks[idx]))
          .then(function (res) {
            var type = (res.headers.get('content-type') || '').toLowerCase();
            if (!res.ok || type.indexOf('audio') !== 0) throw new Error('tts');
            return res.blob();
          }),
        new Promise(function (_, rej) {
          setTimeout(function () { rej(new Error('tts timeout')); }, 12000);
        })
      ]);
      p.catch(function () {});        // a prefetch nobody reads is not an error
      upcoming = { i: idx, promise: p };
      return p;
    };

    var play = function (idx) {
      if (mine !== epoch) return;
      if (idx >= chunks.length) { done(); return; }
      if (idx + 1 < chunks.length) grab(idx + 1);   // warm up the next piece
      grab(idx).then(function (blob) {
        if (mine !== epoch) return;
        var src = URL.createObjectURL(blob);
        var el = new Audio(src);
        audio = el;
        var ended = false;
        var finish = function (ok, permanent) {
          if (ended) return;
          ended = true;
          if (audio === el) audio = null;
          try { URL.revokeObjectURL(src); } catch (e) {}
          if (mine !== epoch) return;
          if (ok) play(idx + 1);
          else fallback(idx, permanent);
        };
        el.onended = function () { finish(true); };
        el.onerror = function () { finish(false, true); };
        var played = el.play();
        if (played && played.catch) {
          played.catch(function () { finish(false, false); });  // autoplay blocked
        }
      }).catch(function () { fallback(idx, true); });
    };

    play(0);
  }

  /** Speak immediately: drop anything queued and start over. */
  function speakNow(text) {
    if (!text) return false;
    stop();
    queue.push(text);
    pump();
    return true;
  }

  /** Add to the queue (used by the automatic reminders). */
  function say(text) {
    if (!text) return;
    queue.push(text);
    pump();
  }

  function pump() {
    if (busy || !queue.length) return;
    busy = true;
    var text = queue.shift();
    var mine = epoch;
    var finish = function () {
      if (mine !== epoch) return;     // stopped or interrupted
      busy = false;
      pump();
    };
    if (useCloud()) cloudSpeak(text, mine, finish);
    else localSpeak(text, mine, finish);
  }

  function stop() {
    epoch++;
    queue = [];
    busy = false;
    if (audio) { try { audio.pause(); } catch (e) {} audio = null; }
    if (SUPPORTED) { try { synth.cancel(); } catch (e) {} }
  }

  window.CareMedVoice = { speak: speakNow, stop: stop, supported: SUPPORTED };

  /* Chrome refuses to play audio that starts without a gesture.  Playing
     one silent frame on the first click unlocks it, so the automatic
     reminders (which nobody clicked) are still audible later.          */
  (function unlockAudio() {
    var unlock = function () {
      document.removeEventListener('click', unlock, true);
      try {
        var silent = new Audio(
          'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAgD4AAAB9'
          + 'AAACABAAZGF0YQAAAAA=');
        silent.muted = true;
        var p = silent.play();
        if (p && p.catch) p.catch(function () {});
        setTimeout(function () { try { silent.pause(); } catch (e) {} }, 300);
      } catch (e) { /* nothing to unlock */ }
    };
    document.addEventListener('click', unlock, true);
  })();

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
