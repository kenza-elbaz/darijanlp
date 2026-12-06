import pytest

from app.pipeline.arabizi import glossary_expand, load_glossary, transliterate_token
from app.pipeline.langid import classify_token, identify
from app.pipeline.normalize import normalize_arabic, tokenize

GLOSSARY = load_glossary("data/glossary.json")


@pytest.mark.parametrize("text,expected", [
    ("السلام، بغيت نجدد البطاقة الوطنية، شنو خاصني؟", "darija_ar"),
    ("salam, bghit nchd lbitaka dyal lwlid, chno khassni?", "darija_latin"),
    ("Bonjour, quels documents pour le passeport ?", "fr"),
    ("How much does a passport cost?", "en"),
    ("ما هي الوثائق المطلوبة للحصول على جواز السفر؟", "msa"),
    # code-switching: Darija grammar + French nouns -> Darija (matrix language)
    ("شحال كتاخد la carte nationale ?", "darija_ar"),
    ("wach khassni 3a9d lizdiyad bach ndir la carte nationale?", "darija_latin"),
    ("السلام", "darija_ar"),
])
def test_reply_language(text, expected):
    assert identify(text).reply_language == expected


def test_code_switching_flag():
    assert identify("wach khassni 3a9d lizdiyad bach ndir la carte nationale?").is_code_switched
    assert not identify("Quels documents pour le passeport ?").is_code_switched


def test_scripts():
    assert identify("شحال كتاخد la carte").script == "mixed"
    assert identify("chhal katswa").script == "latin"


@pytest.mark.parametrize("tok,label", [
    ("ch7al", "arabizi"), ("3a9d", "arabizi"), ("bghit", "arabizi"),
    ("passeport", "fr"), ("passport", "en"), ("ديال", "darija_ar"), ("الوثائق", "arabic"),
])
def test_token_labels(tok, label):
    assert classify_token(tok) == label


def test_normalization():
    assert normalize_arabic("إِسْتِمَارَة") == "استماره"
    assert normalize_arabic("ڭاع") == "كاع"
    # article/proclitic stripping makes these forms match
    assert tokenize("بالبطاقة")[0] == tokenize("البطاقة")[0]


def test_transliteration_digits():
    assert transliterate_token("ch7al") == "شحال"
    assert transliterate_token("bghit") == "بغيت"


def test_glossary_expansion_multiform():
    for q in ["lbitaka", "la carte nationale", "البطاقة الوطنية", "national id"]:
        assert "البطاقة الوطنية للتعريف الإلكترونية" in glossary_expand(q, GLOSSARY)
    assert "شهادة السوابق العدلية بطاقة السجل العدلي" in glossary_expand("casier judiciaire", GLOSSARY)


def test_stopwords_are_normalised_like_tokens():
    # regression: raw-spelling stop-words used to miss normalised tokens
    toks = tokenize("الوثائق المطلوبة للحصول على البطاقة الوطنية")
    assert "وثايق" not in toks and "علي" not in toks and "حصول" not in toks
    assert "بطاقه" in toks
