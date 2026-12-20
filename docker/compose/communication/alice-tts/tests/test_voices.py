import logging

import pytest

from app.voices import StartupError, VoiceRegistry
from tests.conftest import FakeFactory


def test_loads_configured_languages_with_their_voice():
    factory = FakeFactory()
    reg = VoiceRegistry.load({"de": "Lena", "en": "Zoey"}, factory)
    assert reg.languages == ["de", "en"]
    assert reg.select("en").voice == "Zoey"
    assert reg.select("en").engine is factory.engines["en"]
    assert reg.select("de").voice == "Lena"
    # warm-up with the configured voice (downloads catalog voices at startup)
    assert factory.engines["en"].synth_calls == [("Hello.", "Zoey")]


def test_empty_german_voice_uses_model_default():
    reg = VoiceRegistry.load({"de": ""}, FakeFactory())
    assert reg.select("de").voice is None
    assert reg.describe() == {"de": "default"}


def test_voice_is_configuration_only():
    """AK-7: another voice name in the configuration → another voice."""
    a = VoiceRegistry.load({"de": "", "en": "Zoey"}, FakeFactory())
    b = VoiceRegistry.load({"de": "", "en": "Emma"}, FakeFactory())
    assert a.select("en").voice == "Zoey"
    assert b.select("en").voice == "Emma"


@pytest.mark.parametrize("language", ["fr", "it", "", None, "xx"])
def test_unconfigured_language_falls_back_to_german_and_logs(language, caplog):
    """AK-5: no voice configured / not supported → German voice, fallback logged."""
    reg = VoiceRegistry.load({"de": "Lena", "en": "Zoey"}, FakeFactory())
    with caplog.at_level(logging.WARNING, logger="alice-tts.voices"):
        voice = reg.select(language)
    assert voice.language == "de" and voice.voice == "Lena"
    if language:
        assert "falling back to the German voice" in caplog.text


def test_language_matching_is_case_insensitive():
    reg = VoiceRegistry.load({"de": "", "en": "Zoey"}, FakeFactory())
    assert reg.select("EN").language == "en"


def test_language_not_spoken_by_model_is_not_loaded(caplog):
    factory = FakeFactory(languages=("en", "de"))
    with caplog.at_level(logging.ERROR, logger="alice-tts.voices"):
        reg = VoiceRegistry.load({"de": "", "en": "Zoey", "ja": "Emma"}, factory)
    assert reg.languages == ["de", "en"]
    assert "ja" not in factory.engines
    assert "not spoken by the model" in caplog.text
    assert reg.select("ja").language == "de"


def test_unknown_voice_for_other_language_falls_back(caplog):
    with caplog.at_level(logging.ERROR, logger="alice-tts.voices"):
        reg = VoiceRegistry.load({"de": "Lena", "en": "NoSuchVoice"}, FakeFactory())
    assert reg.languages == ["de"]
    assert "NoSuchVoice" in caplog.text
    assert reg.select("en").voice == "Lena"


def test_unknown_german_voice_stops_startup():
    with pytest.raises(StartupError, match="German voice"):
        VoiceRegistry.load({"de": "NoSuchVoice"}, FakeFactory())


def test_model_not_loadable_stops_startup():
    """EC-1: token missing / Hugging Face unreachable and nothing cached."""
    factory = FakeFactory()
    factory.fail_for = {"de"}
    with pytest.raises(StartupError, match="Authentication required"):
        VoiceRegistry.load({"de": ""}, factory)
