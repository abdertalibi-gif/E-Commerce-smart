from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional


DARIJA_LATIN_MARKERS = {
    "bzaf", "bezzaf", "mzyan", "mezyan", "zwine", "zwin", "khayeb", "khayba",
    "wa3er", "walo", "walou", "ghali", "rkhis", "chouf", "chrit", "dyal",
    "machi", "makaynch", "kayn", "safi", "bghit", "khadam", "mkhassr",
}

FRENCH_MARKERS = {
    "le", "la", "les", "un", "une", "des", "et", "est", "avec", "pour",
    "produit", "prix", "qualité", "très", "bon", "super", "mauvais", "livraison",
    "rapide", "conforme", "recommande", "déçu", "aucun", "bien", "pas",
}

ENGLISH_MARKERS = {
    "the", "and", "is", "are", "this", "that", "for", "with", "good", "great",
    "bad", "poor", "price", "product", "quality", "fast", "delivery", "not",
}


def clean_text(text: Optional[str]) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"https?://\S+|www\.\S+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def detect_language_simple(text: Optional[str]) -> str:
    """
    Détecte heuristiquement la langue dominante parmi :
    - 'ar' (script arabe)
    - 'darija' (Darija en alphabet latin / arabizi détectée par marqueurs lexicaux)
    - 'fr' (français)
    - 'en' (anglais)
    - 'unknown'
    """
    cleaned = clean_text(text)
    if not cleaned:
        return "unknown"

    if re.search(r"[\u0600-\u06FF]", cleaned):
        return "ar"

    # Séparer les élisions (c'est, l'écran) pour matcher correctement les marqueurs FR/EN
    tokens = set(re.findall(r"[a-z0-9àâäéèêëîïôöùûüç]+", cleaned.lower()))
    if not tokens:
        return "unknown"

    darija_hits = len(tokens.intersection(DARIJA_LATIN_MARKERS))
    fr_hits = len(tokens.intersection(FRENCH_MARKERS))
    en_hits = len(tokens.intersection(ENGLISH_MARKERS))

    if darija_hits > 0 and darija_hits >= max(fr_hits, en_hits):
        return "darija"
    if fr_hits > en_hits and fr_hits > 0:
        return "fr"
    if en_hits > fr_hits and en_hits > 0:
        return "en"
    if re.search(r"[éèêëàâäîïôöùûüç]", cleaned.lower()):
        return "fr"
    if darija_hits > 0:
        return "darija"
    return "fr" if fr_hits > 0 else ("en" if en_hits > 0 else "unknown")


def summarize_languages(texts: List[str]) -> Dict[str, int]:
    dist: Dict[str, int] = {}
    for t in texts:
        lang = detect_language_simple(t)
        dist[lang] = dist.get(lang, 0) + 1
    return dist
