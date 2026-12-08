"""PROJ-151 AK-15: accent/umlaut search works in both directions (pure functions, no DB)."""
from app.weaviate import like_words, query_variants


def test_plain_query_finds_umlaut_text():
    assert "zählerausbau" in query_variants("Zaehlerausbau")


def test_accent_query_finds_plain_text():
    assert "zahlerausbau" in query_variants("Zählerausbau") or "zaehlerausbau" in query_variants("Zählerausbau")


def test_plain_query_finds_accented_text():
    assert "café treffen" in query_variants("Cafe Treffen")


def test_sharp_s_back_translation():
    assert "straße" in query_variants("Strasse")


def _likes(node):
    if node[0] in ("and", "or"):
        return [x for n in node[1] for x in _likes(n)]
    return [node[2]]


def test_like_words_both_directions():
    assert "*zählerausbau*" in _likes(like_words("title", "Zaehlerausbau"))
    assert "*café*" in _likes(like_words("sender", "Cafe"))
    assert "*cafe*" in _likes(like_words("sender", "Café"))
