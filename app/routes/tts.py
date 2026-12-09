"""Cloud text-to-speech fallback for languages the OS cannot speak.

A browser can only read text aloud in a language it has a voice for, and
Windows ships voices for Hindi and Tamil only.  Edge carries extra online
voices, but Chrome and Brave do not - so on those browsers the dashboard
asks this endpoint for spoken audio instead of using the built-in
speech engine.

The sentence is fetched once and cached on disk, then streamed back as
MP3.  Anything that fails (offline, rate-limited, blocked) answers 502
and the browser falls back to its own speech engine, so the voice never
goes completely silent.
"""

import hashlib
import os
import tempfile
import urllib.parse
import urllib.request

from flask import Blueprint, abort, request, send_file

from ..auth import login_required
from ..translations import LANGUAGES

tts_bp = Blueprint("tts", __name__, url_prefix="/api")

# Cache lives outside the repo so it never shows up in git.
CACHE_DIR = os.path.join(tempfile.gettempdir(), "caremed-tts")

# The upstream reader caps a single request, so the browser splits long
# sentences into chunks of about this size before calling us.
MAX_CHARS = 300

_UPSTREAM = (
    "https://translate.google.com/translate_tts"
    "?ie=UTF-8&client=tw-ob&tl={lang}&q={q}"
)
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"


def _cache_path(text, lang):
    digest = hashlib.sha1(f"{lang}|{text}".encode("utf-8")).hexdigest()
    return os.path.join(CACHE_DIR, digest + ".mp3")


def _synthesise(text, lang):
    """Return the path of an MP3 saying ``text`` in ``lang`` (cached)."""
    path = _cache_path(text, lang)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path

    url = _UPSTREAM.format(lang=urllib.parse.quote(lang),
                           q=urllib.parse.quote(text))
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = resp.read()

    # guard against an error page dressed up as audio
    if len(data) < 128 or not (data.startswith(b"\xff") or
                               data.startswith(b"ID3")):
        raise ValueError("upstream did not return an mp3")

    os.makedirs(CACHE_DIR, exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)
    return path


@tts_bp.route("/tts")
@login_required
def tts():
    """Speak one chunk of text: /api/tts?lang=hi&q=नमस्ते"""
    text = (request.args.get("q") or "").strip()[:MAX_CHARS]
    lang = request.args.get("lang") or "en"
    if not text:
        abort(400)
    if lang not in LANGUAGES:
        lang = "en"

    try:
        path = _synthesise(text, lang)
    except Exception:                      # noqa: BLE001 - offline / 429 / TLS
        # The browser treats any non-audio answer as "cloud unavailable"
        # and switches back to the built-in speech engine.
        return "tts unavailable", 502

    return send_file(path, mimetype="audio/mpeg", conditional=True,
                     max_age=86400)
