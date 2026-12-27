# -*- coding: utf-8 -*-
"""
database/name_search_utils.py
=============================
Fast, zero-dependency bilingual Arabic <-> French/Latin fuzzy name matching
tailored for Algerian names (e.g. 'محمد بوزيت' <-> 'mohamed bouzit' / 'mohammed bouzid',
'محل جيجل كنيوة' <-> 'jijel kenioua', 'مخزن بوشرقة' <-> 'boucherga').

Works in BOTH directions purely by normalizing text into a shared phonetic skeleton.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, Iterable, List

# Arabic diacritics & tatweel
_AR_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")

# Arabic letter -> Latin phonetic approximation
_AR_TO_LATIN: Dict[str, str] = {
    "أ": "a", "إ": "i", "آ": "a", "ا": "a", "ء": "", "ؤ": "o", "ئ": "i",
    "ب": "b", "پ": "p",
    "ت": "t", "ة": "a", "ث": "t",
    "ج": "dj", "چ": "ch",
    "ح": "h", "خ": "kh",
    "د": "d", "ذ": "d",
    "ر": "r", "ز": "z",
    "س": "s", "ش": "ch",
    "ص": "s", "ض": "d",
    "ط": "t", "ظ": "z",
    "ع": "a", "غ": "gh",
    "ف": "f", "ڤ": "v",
    "ق": "k", "ك": "k", "گ": "g",
    "ل": "l", "م": "m", "ن": "n",
    "ه": "h", "و": "ou", "ي": "i", "ى": "a",
}

_PUNCT_RE = re.compile(r"[^a-z0-9\s]+")
_MULTI_SPACE_RE = re.compile(r"\s+")
_PHONE_DIGITS_RE = re.compile(r"\D+")


def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def normalize_to_phonetic(text: Any) -> str:
    """
    Convert any Arabic or French/Latin text into a simplified shared phonetic key
    so Algerian Arabic names match their common French spellings automatically.
    """
    raw = str(text or "").strip()
    if not raw:
        return ""
    raw = _AR_DIACRITICS_RE.sub("", raw)
    # Transliterate Arabic characters directly to Latin equivalents
    buf: List[str] = []
    for ch in raw:
        if ch in _AR_TO_LATIN:
            buf.append(_AR_TO_LATIN[ch])
        else:
            buf.append(ch)
    s = _strip_accents("".join(buf)).lower()
    s = _PUNCT_RE.sub(" ", s)

    # Collapse common Algerian French <-> Arabic spelling variations
    # Digraphs first
    s = s.replace("tch", "ch").replace("sh", "ch")
    s = s.replace("dj", "j").replace("dz", "z")
    s = s.replace("ou", "u").replace("oo", "u").replace("ee", "i")
    s = s.replace("ph", "f").replace("th", "t").replace("dh", "d")
    s = s.replace("gh", "g").replace("q", "k")
    s = re.sub(r"c(?=[eiy])", "s", s).replace("c", "k")
    s = s.replace("kh", "x").replace("v", "f")
    # Match English/brand '-ng' loans written with Arabic 'ج' (e.g. سامسونج <-> Samsung)
    s = s.replace("ng", "nj")
    # Voicing / vowel simplifications for reliable cross-script matching
    s = s.replace("o", "u").replace("e", "a").replace("y", "i")
    # Remove silent/weak doubled letters (e.g. mohammed -> mohamed -> mhmd)
    s = re.sub(r"(.)\1+", r"\1", s)
    s = _MULTI_SPACE_RE.sub(" ", s).strip()
    return s


def _consonant_skeleton(phonetic: str) -> str:
    """Drop short vowels inside tokens to catch e.g. mohamed/mhmd, abdellah/abdlh, bouzit/bzt."""
    out_tokens: List[str] = []
    for tok in phonetic.split():
        if len(tok) <= 2:
            out_tokens.append(tok)
        else:
            # Keep first letter + consonants, drop interior a/i/u/h vowels
            skel = tok[0] + re.sub(r"[aiuh]", "", tok[1:])
            out_tokens.append(skel if len(skel) >= 2 else tok)
    return " ".join(out_tokens)


def normalize_phone(text: Any) -> str:
    return _PHONE_DIGITS_RE.sub("", str(text or ""))


def matches_bilingual_query(query: str, *fields: Any) -> bool:
    """
    Return True if `query` matches ANY combination of `fields` using:
      1) Exact case-insensitive substring match
      2) Digit-only phone match (when query has >= 3 digits)
      3) Shared Arabic <-> French phonetic match (all query words must match)
      4) Consonant-skeleton fallback for spelling variants (bouzit/bouzid, mohamed/mohammed)
    """
    q_raw = str(query or "").strip()
    if not q_raw:
        return True

    q_low = q_raw.lower()
    joined_raw = " ".join(str(f or "") for f in fields)
    if q_low in joined_raw.lower():
        return True

    # Phone number matching
    q_digits = normalize_phone(q_raw)
    if len(q_digits) >= 3:
        if q_digits in normalize_phone(joined_raw):
            return True

    # Bilingual phonetic matching
    q_ph = normalize_to_phonetic(q_raw)
    if not q_ph:
        return False
    f_ph = normalize_to_phonetic(joined_raw)
    q_tokens = q_ph.split()
    if q_tokens and all(tok in f_ph for tok in q_tokens):
        return True

    # Consonant skeleton fallback (handles e.g. mohammed vs mohamed, boucherga vs boucherka, bouzit vs bouzid)
    q_sk = _consonant_skeleton(q_ph).split()
    f_sk = _consonant_skeleton(f_ph)
    if q_sk and all(tok in f_sk for tok in q_sk):
        return True

    # Common Algerian d/t ending tolerance (e.g. bouzid <-> bouzit)
    q_dt = [t.replace("d", "t") for t in q_sk]
    f_dt = f_sk.replace("d", "t")
    if q_dt and all(tok in f_dt for tok in q_dt):
        return True

    # Space-insensitive joined match (e.g. 'benali' <-> 'بن علي', 'boucherga' <-> 'بوشرقة')
    q_joined = re.sub(r"[aiuh\s]", "", q_ph.replace("d", "t").replace("g", "k"))
    f_joined = re.sub(r"[aiuh\s]", "", f_ph.replace("d", "t").replace("g", "k"))
    if len(q_joined) >= 2 and q_joined in f_joined:
        return True

    return False


def filter_clients_bilingual(clients: Iterable[Dict[str, Any]], query: str) -> List[Dict[str, Any]]:
    """Filter a list of client dicts using Arabic <-> French bilingual + phone matching."""
    q = str(query or "").strip()
    if not q:
        return list(clients)
    return [
        c for c in clients
        if matches_bilingual_query(
            q,
            c.get("Client_Name"),
            c.get("Client_Code"),
            c.get("Phone"),
            c.get("Contact_Person"),
            c.get("City"),
            c.get("Address"),
        )
    ]
