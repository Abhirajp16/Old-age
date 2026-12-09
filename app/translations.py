"""Tiny translation system for the whole application.

How it works (kept deliberately simple so it is easy to explain):

* The **English text itself is the key**.  For example every place that
  shows the word ``Dashboard`` calls ``t('Dashboard')``.
* ``STRINGS[language]`` maps that English key to the translated word.
* If a translation is missing the original English text is returned, so
  the UI can never break or show blank words.
* The current language is stored in the user's session under ``lang``.
"""

from flask import session

# code -> language name shown in the selector (always in its own script)
LANGUAGES = {
    "en": "English",
    "hi": "\u0939\u093f\u0928\u094d\u0926\u0940",
    "kn": "\u0c95\u0ca8\u0ccd\u0ca8\u0ca1",
    "te": "\u0c24\u0c46\u0c32\u0c41\u0c17\u0c41",
    "ta": "\u0ba4\u0bae\u0bbf\u0bb4\u0bcd",
    "ml": "\u0d2e\u0d32\u0d2f\u0d3e\u0d33\u0d02",
}

# English needs no entries: the key *is* the English text.
# The other five live in one file each (generated dictionaries).
def _load(module_name):
    """Import one generated dictionary (they live next to this file)."""
    package = __name__.rsplit(".", 1)[0]      # "app.translations" -> "app"
    try:
        mod = __import__(f"{package}.{module_name}", fromlist=["STRINGS"])
        return getattr(mod, "STRINGS", {})
    except ImportError:          # file not written yet -> English fallback
        return {}


STRINGS = {
    "en": {},
    "hi": _load("_lang_hi"),
    "kn": _load("_lang_kn"),
    "te": _load("_lang_te"),
    "ta": _load("_lang_ta"),
    "ml": _load("_lang_ml"),
}


def current_lang():
    """Code of the language the visitor picked (default: English)."""
    try:
        return session.get("lang", "en")
    except RuntimeError:  # outside of a request (e.g. CLI scripts)
        return "en"


def tr(key, lang=None):
    """Translate ``key`` into the current (or given) language.

    Always returns something readable: the translation if we have one,
    otherwise the original English key.
    """
    if not key:
        return key
    lang = lang or current_lang()
    table = STRINGS.get(lang) or {}
    value = table.get(key)
    if value:
        return value
    # fall back to English, then to the key itself
    return (STRINGS.get("en") or {}).get(key) or key


def lang_table(lang=None):
    """The whole dictionary for one language (used for the JS side)."""
    return STRINGS.get(lang or current_lang()) or {}


# Which part of the day a clock hour falls in.  The four words are the
# same ones the schedule slots use, so "Morning 8:00" on screen matches
# the "Morning" slot label next to it.
def _part_of_day(hour):
    if 5 <= hour < 12:
        return "Morning"
    if 12 <= hour < 16:
        return "Afternoon"
    if 16 <= hour < 19:
        return "Evening"
    return "Night"


def fmt_time(value, lang=None, part=True):
    """Turn a stored 24-hour time into a 12-hour one for reading.

        08:00 -> "8:00 AM"      (English: clock time + AM/PM)
        08:00 -> "सुबह 8:00"     (other languages: part of day + clock)

    ``part=False`` gives the bare clock ("8:00") for places that already
    print the slot word ("Morning", "सुबह") right next to it.

    ``data-remind-time`` and the schedule form keep the raw value on
    purpose: JavaScript and the database still need 24-hour times.
    Anything unparseable is returned untouched.
    """
    if not value:
        return value
    text = str(value).strip()
    prefix = ""
    if " " in text:                       # full stamp: "2026-12-09 20:28:11"
        prefix, text = text.split(" ", 1)
    bits = text.split(":")
    try:
        hour = int(bits[0])
        minute = int(bits[1]) if len(bits) > 1 else 0
    except (TypeError, ValueError):
        return value
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return value

    lang = lang or current_lang()
    clock = f"{hour % 12 or 12}:{minute:02d}"
    if not part:
        shown = clock
    elif lang == "en":
        shown = f"{clock} {'AM' if hour < 12 else 'PM'}"
    else:
        shown = f"{tr(_part_of_day(hour), lang)} {clock}"
    return f"{prefix}, {shown}" if prefix else shown
