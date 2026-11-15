"""Greek written in Latin letters ("greeklish"), brought to forms a search can match.

People write the same word many ways: τηλέφωνα, thlefwna, tilefona. Two tools:

- `phonetic_key` maps Greek and greeklish to one rough spelling by sound, so the
  three forms above become the same string. It is lossy on purpose.
- `to_greek` turns greeklish into Greek letters, well enough for an embedding
  model trained on Greek to recognise the words. It is not a correct speller.
"""

import re
import unicodedata

_GREEK_TO_KEY_PAIRS = [
    ("ου", "u"), ("ει", "i"), ("οι", "i"), ("αι", "e"), ("μπ", "b"), ("ντ", "d"),
    ("γκ", "g"), ("γγ", "g"), ("τσ", "ts"), ("τζ", "tz"), ("θ", "ti"), ("ψ", "ps"),
    ("ξ", "ks"), ("χ", "x"),
]  # fmt: skip
_GREEK_TO_KEY = dict(zip("αβγδεζηικλμνοπρσςτυφω", "avgdeziiklmnoprsstifo", strict=True))
_LATIN_TO_KEY_PAIRS = [
    ("ou", "u"), ("ei", "i"), ("oi", "i"), ("ai", "e"), ("mp", "b"), ("nt", "d"),
    ("gk", "g"), ("gg", "g"), ("ch", "x"), ("h", "i"), ("w", "o"), ("y", "i"),
    ("8", "ti"), ("3", "ks"), ("c", "k"),
]  # fmt: skip

_LATIN_TO_GREEK_PAIRS = [
    ("th", "θ"), ("ps", "ψ"), ("ks", "ξ"), ("ou", "ου"), ("mp", "μπ"), ("nt", "ντ"),
    ("ch", "χ"),
]  # fmt: skip
_LATIN_TO_GREEK = dict(
    zip("abgdezhiklmnoprstyfxwvucj83", "αβγδεζηικλμνοπρστυφχωβυκξθξ", strict=True)
)

_NOT_KEY = re.compile(r"[^a-z0-9]+")
_FINAL_SIGMA = re.compile(r"σ\b")
_GREEK_BLOCK_START = chr(0x0370)


def _without_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(char for char in decomposed if unicodedata.category(char) != "Mn")


def phonetic_key(text: str) -> str:
    """One rough spelling by sound for Greek and greeklish alike. Words stay apart."""
    text = _without_accents(text)
    for old, new in _GREEK_TO_KEY_PAIRS:
        text = text.replace(old, new)
    text = "".join(_GREEK_TO_KEY.get(char, char) for char in text)
    for old, new in _LATIN_TO_KEY_PAIRS:
        text = text.replace(old, new)
    return _NOT_KEY.sub(" ", text).strip()


def is_latin_script(text: str) -> bool:
    """Is the text written mostly in Latin letters?"""
    letters = [char for char in text if char.isalpha()]
    if not letters:
        return False
    return sum(char < _GREEK_BLOCK_START for char in letters) / len(letters) > 0.8


def to_greek(text: str) -> str:
    """Greeklish in Greek letters, approximately."""
    text = text.lower()
    for old, new in _LATIN_TO_GREEK_PAIRS:
        text = text.replace(old, new)
    text = "".join(_LATIN_TO_GREEK.get(char, char) for char in text)
    return _FINAL_SIGMA.sub("ς", text)
