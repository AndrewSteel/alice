"""Tests for the YAML config loaders — device mapping + interrupt phrases."""
from app import config


def test_load_device_mapping_valid(tmp_path):
    f = tmp_path / "devices.yaml"
    f.write_text(
        "devices:\n"
        '  "192.168.1.10":\n'
        '    name: "Wohnzimmer"\n'
        '    room: "Wohnzimmer"\n'
        '  "192.168.1.11":\n'
        '    name: "Büro"\n'
        '    room: "Büro"\n'
    )
    mapping = config.load_device_mapping(str(f))
    assert mapping == {
        "192.168.1.10": config.Device(name="Wohnzimmer", room="Wohnzimmer", id="192.168.1.10"),
        "192.168.1.11": config.Device(name="Büro", room="Büro", id="192.168.1.11"),
    }


def test_load_device_mapping_defaults_name_and_room(tmp_path):
    """name and id default to the IP and room to empty when omitted."""
    f = tmp_path / "devices.yaml"
    f.write_text(
        "devices:\n"
        '  "192.168.1.10": {}\n'
    )
    mapping = config.load_device_mapping(str(f))
    assert mapping == {
        "192.168.1.10": config.Device(name="192.168.1.10", room="", id="192.168.1.10"),
    }


def test_load_device_mapping_missing_file_returns_empty():
    assert config.load_device_mapping("/nonexistent/path.yaml") == {}


def test_load_device_mapping_ignores_legacy_user_id(tmp_path):
    """user_id was removed in PROJ-43 (identity comes from Speaker-ID): an old key is ignored, not required."""
    f = tmp_path / "devices.yaml"
    f.write_text(
        "devices:\n"
        '  "192.168.1.10":\n'
        '    user_id: "uuid-legacy"\n'
        '    name: "Legacy"\n'
        '  "192.168.1.11":\n'
        '    name: "Current"\n'
    )
    mapping = config.load_device_mapping(str(f))
    assert mapping == {
        "192.168.1.10": config.Device(name="Legacy", room="", id="192.168.1.10"),
        "192.168.1.11": config.Device(name="Current", room="", id="192.168.1.11"),
    }


def test_load_device_mapping_skips_non_mapping_entry(tmp_path):
    """An old flat-format entry (IP -> string) is rejected, not crashed on."""
    f = tmp_path / "devices.yaml"
    f.write_text(
        "devices:\n"
        '  "192.168.1.10": "just-a-uuid-string"\n'
    )
    mapping = config.load_device_mapping(str(f))
    assert mapping == {}


def test_load_interrupt_phrases_valid(tmp_path):
    f = tmp_path / "phrases.yaml"
    f.write_text("phrases:\n  - Stop\n  - Warte Mal\n")
    phrases = config.load_interrupt_phrases(str(f))
    # phrases are normalised to lowercase
    assert phrases == ["stop", "warte mal"]


def test_load_interrupt_phrases_missing_file_uses_fallback():
    phrases = config.load_interrupt_phrases("/nonexistent/phrases.yaml")
    assert "stop" in phrases
    assert len(phrases) > 0


def test_load_interrupt_phrases_empty_uses_fallback(tmp_path):
    f = tmp_path / "phrases.yaml"
    f.write_text("phrases: []\n")
    phrases = config.load_interrupt_phrases(str(f))
    assert len(phrases) > 0
