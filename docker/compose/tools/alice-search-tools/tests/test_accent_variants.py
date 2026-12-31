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


def test_umlaut_spelled_out_form():
    """PROJ-151 live 2026-12-22: mail addresses spell umlauts out (koehler-reifen.example)."""
    assert "*koehler*" in _likes(like_words("from_address", "Köhler"))
    assert "*köhler*" in _likes(like_words("from_address", "Koehler"))


def test_sender_filter_is_small_and_text_only_by_prefix():
    """PROJ-151 live 2026-12-22: the duplicated infix filter on the mail text ran into the Weaviate timeout."""
    from app.search import _sender_filter
    like = lambda *a, **k: like_words(*a, legacy=False, **k)
    text_likes = [n[2] for n in _flat(_sender_filter(like, "Koehler")) if n[0] == "text_fold"]
    assert text_likes and all(not v.startswith("*") and v.endswith("*") for v in text_likes)
    names = [n[2] for n in _flat(_sender_filter(like, "Koehler")) if n[0] == "from_name_fold"]
    assert len(names) == len(set(names))        # no duplicated spellings


def _flat(node):
    if node[0] in ("and", "or"):
        return [x for n in node[1] for x in _flat(n)]
    return [node]
