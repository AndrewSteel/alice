from app.config import voices_from_env


def test_german_always_present_even_without_variable():
    assert voices_from_env({}) == {"de": ""}


def test_voices_read_per_language():
    env = {"TTS_VOICE_DE": " Lena ", "TTS_VOICE_EN": "Zoey", "TTS_VOICE_FR": "", "OTHER": "x"}
    assert voices_from_env(env) == {"de": "Lena", "en": "Zoey"}


def test_unrelated_variables_ignored():
    assert voices_from_env({"TTS_VOICE_": "x", "TTS_VOICES": "y", "TTS_VOICE_DE_X": "z"}) == {"de": ""}
