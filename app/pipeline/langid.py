"""Token-level language and script identification for Darija-centric input.

Why rule-based and not an off-the-shelf model? General-purpose language-ID
models (e.g. fastText lid.176) have no label for Moroccan Darija and no notion
of Arabizi (Darija written in Latin letters with digits such as 3, 7, 9), so
they label Arabizi as French/English/unknown and Darija as MSA. A transparent
lexicon + heuristics approach is fast, testable and good enough to decide the
*reply language*; the LLM analysis step then refines the interpretation.

Labels per token:
  darija_ar   Darija in Arabic script (marker word found)
  arabic      Arabic script, not identifiable as Darija (MSA or Darija)
  arabizi     Darija in Latin script
  fr, en      French / English
  other       numbers, unknown Latin tokens, punctuation
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass, field

from .normalize import ARABIC_CHAR, normalize_arabic

_TOKEN = re.compile(r"[\w']+", flags=re.UNICODE)
_ARABIZI_DIGIT = re.compile(r"(?<=[a-z])[2356789]|[2356789](?=[a-z])")

DARIJA_AR_MARKERS = {
    "ديال", "ديالي", "ديالك", "ديالو", "ديالها", "ديالنا", "واش", "شنو", "اشنو", "شنوا",
    "كيفاش", "فين", "علاش", "بغيت", "بغينا", "كنبغي", "خاصني", "خصني", "خاص", "خاصك",
    "راه", "راني", "راك", "هاد", "هادي", "هادا", "دابا", "بزاف", "شحال", "شحآل", "كاين",
    "كاينة", "ماكاينش", "مكاينش", "عافاك", "بلا", "غادي", "غانمشي", "نمشي", "كنمشي",
    "نديرو", "ندير", "كيدير", "كيخص", "واخا", "مزيان", "حيت", "ولا", "شي", "باش",
    "ماعرفتش", "معرفتش", "عندي", "عندك", "فاش", "إمتى", "امتى", "منين", "كيفاش",
    "تاع", "لي", "ليا", "ليك", "سير", "جيب", "خليني", "كيتسناو", "كتاخد",
    "بشحال", "كتخرج", "كيخرج", "كيسوا", "كتسوا", "كيسوى", "نخرج", "نجيب", "ناخد", "نصلح",
    "نجدد", "نجددها", "نسجل", "ضاع", "ضاعت", "تسرق", "تسرقت", "باغي", "باغية", "دابا",
}

# Frequent Arabizi tokens that contain no digit (digit-bearing tokens are caught
# by the _ARABIZI_DIGIT heuristic).
ARABIZI_WORDS = {
    "wach", "wash", "chno", "chnou", "achno", "ashno", "kifach", "kifash", "fin", "fen",
    "3lach", "bghit", "bghina", "khassni", "khasni", "khass", "khas", "dyal", "dial",
    "diali", "dyali", "dyalek", "ana", "nta", "nti", "howa", "hiya", "hna", "rah", "rani",
    "had", "hadi", "hada", "daba", "bzaf", "bezzaf", "chhal", "shhal", "chal", "kayn",
    "kayen", "kayna", "makaynch", "wakha", "mzyan", "mezyan", "safi", "salam", "bslama",
    "baraka", "lah", "llah", "nmchi", "nmshi", "ndir", "ndiro", "kidir", "kandir", "ghadi",
    "lbitaka", "lbitaqa", "lcarte", "lpasspor", "lpaspor", "lpassport", "l9raya",
    "mn", "men", "f", "fl", "fel", "l", "w", "ila", "walakin", "walou", "walo", "bach",
    "imta", "fach", "mnin", "3afak", "afak", "smhli", "chokran", "choukran", "labas",
    "ach", "ash", "kifash", "wesh", "ghir", "gha", "taa", "ta3", "li", "lia", "lik",
}

FR_WORDS = {
    "le", "la", "les", "de", "des", "du", "un", "une", "et", "ou", "pour", "est", "sont",
    "je", "tu", "il", "elle", "nous", "vous", "que", "qui", "quoi", "comment", "dans",
    "sur", "avec", "au", "aux", "en", "ce", "cette", "mon", "ma", "mes", "votre", "faut",
    "faire", "demande", "dossier", "carte", "nationale", "passeport", "acte", "naissance",
    "documents", "papiers", "combien", "coûte", "coute", "délai", "delai", "renouveler",
    "renouvellement", "obtenir", "extrait", "casier", "judiciaire", "permis", "conduire",
    "certificat", "résidence", "residence", "bonjour", "merci", "svp", "est-ce", "quels",
    "quelle", "quel", "où", "ou", "besoin", "perdu", "perte", "inscription", "mariage",
}

EN_WORDS = {
    "the", "an", "of", "to", "for", "is", "are", "i", "you", "how", "what", "do", "does",
    "my", "and", "can", "need", "get", "id", "card", "national", "passport", "birth",
    "certificate", "much", "cost", "long", "take", "renew", "lost", "where", "which",
    "documents", "required", "hello", "hi", "thanks", "please", "apply", "driving",
    "license", "licence", "criminal", "record", "marriage", "residence", "when",
}


@dataclass
class LangProfile:
    tokens: int
    counts: dict[str, int] = field(default_factory=dict)
    dominant: str = "unknown"          # label with the most tokens
    script: str = "unknown"            # arabic | latin | mixed
    is_code_switched: bool = False     # >= 2 languages with real weight
    reply_language: str = "darija_ar"  # policy decision (see reply_language_for)

    def as_dict(self) -> dict:
        return asdict(self)


def classify_token(tok: str) -> str:
    if ARABIC_CHAR.search(tok):
        return "darija_ar" if normalize_arabic(tok) in _DARIJA_NORM else "arabic"
    low = tok.lower()
    if low.isdigit():
        return "other"
    if _ARABIZI_DIGIT.search(low) or low in ARABIZI_WORDS:
        # "a" / "ou" / "en" are ambiguous; prefer FR/EN when also in those lists
        # and the token has no digit.
        if not any(c.isdigit() for c in low) and (low in FR_WORDS or low in EN_WORDS):
            return "fr" if low in FR_WORDS else "en"
        return "arabizi"
    if low in FR_WORDS or re.search(r"[éèêàçùôîâ]", low):
        return "fr"
    if low in EN_WORDS:
        return "en"
    return "other"


_DARIJA_NORM = {normalize_arabic(w) for w in DARIJA_AR_MARKERS}

REPLY_LANGUAGES = ("darija_ar", "darija_latin", "msa", "fr", "en")


def reply_language_for(counts: Counter) -> str:
    """Choose the reply language by mirroring the user.

    Code-switched Darija typically follows a *matrix language* pattern: Darija
    supplies the grammatical frame (function words, verbs, question words) and
    French/English supply content words ("شحال كتاخد la carte nationale?").
    Darija markers therefore identify the matrix language, even when they are
    outnumbered by French nouns. Without Darija markers we mirror the majority.
    """
    if counts["darija_ar"]:
        # Arabic-script Darija markers present -> Darija in Arabic script, unless
        # the Darija part is written in Latin letters more than in Arabic ones.
        return "darija_latin" if counts["arabizi"] > counts["darija_ar"] + counts["arabic"] else "darija_ar"
    if counts["arabizi"]:
        return "darija_latin"
    scored = {"msa": counts["arabic"], "fr": counts["fr"], "en": counts["en"]}
    best = max(scored, key=scored.get)
    if scored[best] == 0:
        return "darija_ar"
    # Short Arabic-script messages without markers ("السلام") are ambiguous:
    # answer in Darija, the assistant's default register.
    if best == "msa" and counts["arabic"] < 4:
        return "darija_ar"
    return best


def identify(text: str) -> LangProfile:
    toks = _TOKEN.findall(text)
    counts = Counter(classify_token(t) for t in toks)
    meaningful = {k: v for k, v in counts.items() if k != "other"}
    n = sum(meaningful.values())
    arabic_n = counts["darija_ar"] + counts["arabic"]
    latin_n = counts["arabizi"] + counts["fr"] + counts["en"]
    if arabic_n and latin_n:
        script = "mixed"
    elif arabic_n:
        script = "arabic"
    elif latin_n:
        script = "latin"
    else:
        script = "unknown"
    # Group Arabic-script labels into one "language" when deciding code-switching.
    langs = Counter({
        "darija": counts["darija_ar"] + counts["arabic"] + counts["arabizi"],
        "fr": counts["fr"],
        "en": counts["en"],
    })
    significant = [l for l, c in langs.items() if n and c / n >= 0.2 and c >= 1]
    dominant = max(meaningful, key=meaningful.get) if meaningful else "unknown"
    return LangProfile(
        tokens=len(toks),
        counts=dict(counts),
        dominant=dominant,
        script=script,
        is_code_switched=len(significant) >= 2,
        reply_language=reply_language_for(counts),
    )
