"""Orthographic normalisation of Arabic-script text (MSA and Darija).

Used for lexical matching (BM25) only: the user never sees normalised text.
Each rule removes a source of spelling variation that carries little meaning
for retrieval:
  * diacritics (tashkeel) and tatweel are optional in writing;
  * hamza-carrying alef forms are used inconsistently online;
  * final yaa / alef maqsura and taa marbuta / haa are frequently swapped;
  * Darija-specific letters (ڭ, گ, ڤ) are mapped to their closest MSA letter;
  * Eastern-Arabic digits are mapped to Western digits.
"""
import re
import unicodedata

_DIACRITICS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭ]")
_TATWEEL = "ـ"
_CHAR_MAP = str.maketrans({
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
    "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي",
    "ڭ": "ك", "گ": "ك", "ڤ": "ف", "ݣ": "ك",
    "٠": "0", "١": "1", "٢": "2", "٣": "3", "٤": "4",
    "٥": "5", "٦": "6", "٧": "7", "٨": "8", "٩": "9",
    "،": " ", "؛": " ", "؟": " ",
})
_NON_WORD = re.compile(r"[^\w\s]", flags=re.UNICODE)
_SPACES = re.compile(r"\s+")
ARABIC_CHAR = re.compile(r"[؀-ۿ]")

# Very frequent MSA/Darija function words that hurt BM25 ranking.
ARABIC_STOPWORDS = {
    "في", "من", "الى", "على", "عن", "مع", "او", "و", "ثم", "ان", "هذا", "هذه",
    "ذلك", "التي", "الذي", "ما", "لا", "هل", "كل", "قد", "به", "بها", "له", "لها",
    "ديال", "ديالي", "ديالك", "واش", "شنو", "اشنو", "كيفاش", "فين", "علاش", "باش",
    "بغيت", "خاصني", "خصني", "راه", "هاد", "هادي", "هادا", "دابا", "شي", "غير",
    "انا", "نتا", "نتي", "حنا", "كاين", "كاينه", "بزاف", "عافاك", "الله", "يرحم",
    # administrative words present in almost every procedure sheet: they carry
    # no information about WHICH procedure is meant
    "الحصول", "بالنسبه", "الوثائق", "المطلوبه", "طلب", "الطلب", "اجل", "معالجه",
    "تسليم", "القرار", "الاداري", "المصلحه", "المكلفه", "نسخه", "وثائق", "مطلوبه",
}
LATIN_STOPWORDS = {
    # French
    "le", "la", "les", "de", "des", "du", "un", "une", "et", "ou", "pour", "est",
    "je", "tu", "il", "elle", "nous", "vous", "que", "qui", "quoi", "comment",
    "dans", "sur", "avec", "a", "au", "aux", "en", "ce", "cette", "mon", "ma", "mes",
    # English
    "the", "a", "an", "of", "to", "for", "is", "are", "i", "you", "how", "what",
    "do", "does", "my", "in", "on", "and", "or", "can", "need",
}


def strip_diacritics(text: str) -> str:
    return _DIACRITICS.sub("", text).replace(_TATWEEL, "")


def normalize_arabic(text: str) -> str:
    """Normalise Arabic-script text for matching (not for display)."""
    text = unicodedata.normalize("NFKC", text)
    text = strip_diacritics(text)
    text = text.translate(_CHAR_MAP)
    return text


def normalize_for_index(text: str) -> str:
    """Full normalisation for BM25: Arabic rules + lowercase + punctuation removal."""
    text = normalize_arabic(text).lower()
    text = _NON_WORD.sub(" ", text)
    return _SPACES.sub(" ", text).strip()


def _strip_article(token: str) -> str:
    # Light stemming: remove the definite article and the common proclitics
    # (و, ب, ل, ف + ال) so that "بالبطاقة" and "البطاقة" both match "بطاقه".
    for prefix in ("وال", "بال", "لل", "فال", "كال", "ال"):
        if token.startswith(prefix) and len(token) - len(prefix) >= 2:
            return token[len(prefix):]
    return token


def _norm_set(words: set[str]) -> set[str]:
    # Stop-words must go through the SAME normalisation as the tokens they are
    # compared with (e.g. "الوثائق" -> "الوثايق", "على" -> "علي"), both with and
    # without the article.
    out = set()
    for w in words:
        n = normalize_for_index(w)
        out.add(n)
        out.add(_strip_article(n))
    return out


_STOP = None


def tokenize(text: str) -> list[str]:
    """Tokens used by BM25: normalised, article stripped, stop-words removed."""
    global _STOP
    if _STOP is None:
        _STOP = _norm_set(ARABIC_STOPWORDS) | LATIN_STOPWORDS
    tokens = []
    for tok in normalize_for_index(text).split():
        if tok in _STOP:
            continue
        if ARABIC_CHAR.search(tok):
            tok = _strip_article(tok)
            if tok in _STOP:
                continue
        if len(tok) >= 2:
            tokens.append(tok)
    return tokens
