"""PROJ-103 — decision rule (AK-12..AK-16), sample bookkeeping (AK-1..3, 22, 24), config (AK-14, 18)."""
from __future__ import annotations

import logging

import numpy as np
import pytest

from app import config, samples as smp
from app.speaker_id import decide, user_score

DEV = smp.device_source("office")


def _v(*xs):
    return list(map(float, xs))


def _s(emb, source=smp.WEBAPP):
    return {"embedding": emb, "source": source}


def _p(uid, *samples):
    return {"user_id": uid, "display_name": uid, "samples": list(samples)}


Q = np.array([1.0, 0.0])


def test_top3_mean_ignores_one_bad_sample():  # AK-13
    good = [_s(_v(1, 0)), _s(_v(1, 0.1)), _s(_v(1, 0.2)), _s(_v(-1, 0))]
    score, scope = user_score(Q, good, None)
    assert scope == "all"
    assert score > 0.97  # the -1.0 outlier is not averaged in


def test_fewer_than_three_samples_uses_all():
    score, _ = user_score(Q, [_s(_v(1, 0)), _s(_v(0, 1))], None)
    assert score == pytest.approx(0.5)


def test_device_samples_used_alone_when_present():  # AK-12
    samples = [_s(_v(1, 0)), _s(_v(0, 1), DEV)]
    score, scope = user_score(Q, samples, DEV)
    assert scope == "device" and score == pytest.approx(0.0)


def test_all_samples_when_no_device_samples():  # AK-12
    samples = [_s(_v(1, 0)), _s(_v(0, 1), smp.device_source("other"))]
    score, scope = user_score(Q, samples, DEV)
    assert scope == "all" and score == pytest.approx(0.5)


def test_recognised_above_threshold_single_user_no_margin_check():  # AK-15
    d = decide(Q, [_p("a", _s(_v(1, 0.1)))], DEV, 0.75, 0.5)
    assert d.recognized and d.user_id == "a" and d.margin is None and d.second_user is None


def test_below_threshold_is_guest():
    d = decide(Q, [_p("a", _s(_v(0.5, 1)))], DEV, 0.75, 0.05)
    assert not d.recognized and d.user_id is None and d.best_user == "a"


def test_margin_too_small_is_guest():  # AK-15, EC-7
    profiles = [_p("a", _s(_v(1, 0.10))), _p("b", _s(_v(1, 0.12)))]
    d = decide(Q, profiles, DEV, 0.75, 0.05)
    assert not d.recognized and d.user_id is None
    assert d.second_user is not None and d.margin < 0.05


def test_margin_sufficient_recognised():  # AK-16
    profiles = [_p("a", _s(_v(1, 0.0))), _p("b", _s(_v(1, 1.0)))]
    d = decide(Q, profiles, DEV, 0.75, 0.05)
    assert d.recognized and d.user_id == "a" and d.display_name == "a"


def test_foreign_voice_stays_guest_with_lower_threshold():
    d = decide(np.array([0.0, 1.0]), [_p("a", _s(_v(1, 0.2)))], DEV, 0.3, 0.05)
    assert not d.recognized


def test_no_profiles():
    d = decide(Q, [], DEV, 0.75, 0.05)
    assert not d.recognized and d.best_user is None


# --- samples ----------------------------------------------------------------

def test_legacy_vectors_count_as_webapp():  # AK-1
    parsed = smp.parse([[1.0, 0.0], [0.0, 1.0]])
    assert [s["source"] for s in parsed] == [smp.WEBAPP, smp.WEBAPP]


def test_replace_only_own_source():  # AK-2, AK-3
    cur = smp.parse([[1.0, 0.0]])  # legacy webapp sample
    cur = smp.replace_source(cur, DEV, [[0.0, 1.0]])
    cur = smp.replace_source(cur, smp.device_source("kitchen"), [[0.5, 0.5]])
    cur = smp.replace_source(cur, DEV, [[0.1, 0.9], [0.2, 0.8]])  # re-learn at the office
    by = {}
    for s in cur:
        by.setdefault(s["source"], []).append(s["embedding"])
    assert by[smp.WEBAPP] == [[1.0, 0.0]]
    assert by[smp.device_source("kitchen")] == [[0.5, 0.5]]
    assert len(by[DEV]) == 2
    cur = smp.replace_source(cur, smp.WEBAPP, [[0.3, 0.3]])  # webapp renewal keeps device samples
    assert len([s for s in cur if s["source"] == DEV]) == 2


def test_serialize_roundtrip():
    cur = smp.replace_source([], DEV, [[1.0, 2.0]])
    assert smp.parse(smp.serialize(cur)) == cur


def test_remove_source_and_empty():  # AK-22
    cur = smp.replace_source(smp.replace_source([], smp.WEBAPP, [[1.0]]), DEV, [[2.0]])
    cur = smp.remove_source(cur, DEV)
    assert [s["source"] for s in cur] == [smp.WEBAPP]
    assert smp.remove_source(cur, smp.WEBAPP) == []


def test_summarize_with_unknown_device():  # AK-21, AK-24
    cur = smp.replace_source([], smp.WEBAPP, [[1.0]] * 5)
    cur = smp.replace_source(cur, DEV, [[1.0]] * 5)
    cur = smp.replace_source(cur, smp.device_source("gone"), [[1.0]] * 5)
    rows = {r["source"]: r for r in smp.summarize(cur, {"office": "Office"})}
    assert rows[smp.WEBAPP]["kind"] == "webapp" and rows[smp.WEBAPP]["count"] == 5
    assert rows[DEV]["kind"] == "device" and rows[DEV]["name"] == "Office"
    assert rows[smp.device_source("gone")]["kind"] == "unknown_device"
    assert rows[DEV]["recorded_at"]


# --- config -----------------------------------------------------------------

def test_device_overrides_loaded(tmp_path):  # AK-14
    f = tmp_path / "d.yaml"
    f.write_text(
        'devices:\n  "192.0.2.1":\n    name: A\n    id: office\n    speaker_threshold: 0.4\n    speaker_min_margin: 0.1\n'
        '  "192.0.2.2":\n    name: B\n'
    )
    m = config.load_device_mapping(str(f))
    assert m["192.0.2.1"].id == "office" and m["192.0.2.1"].speaker_threshold == 0.4
    assert m["192.0.2.1"].speaker_min_margin == 0.1
    assert m["192.0.2.2"].speaker_threshold is None and m["192.0.2.2"].id == "192.0.2.2"  # AK-18


@pytest.mark.parametrize("bad", ['"abc"', "1.5", "-0.1", "true", "[0.5]"])
def test_invalid_device_values_ignored_with_warning(tmp_path, caplog, bad):  # AK-18
    f = tmp_path / "d.yaml"
    f.write_text(f'devices:\n  "192.0.2.1":\n    name: A\n    speaker_threshold: {bad}\n    speaker_min_margin: {bad}\n')
    with caplog.at_level(logging.WARNING):
        m = config.load_device_mapping(str(f))
    assert m["192.0.2.1"].speaker_threshold is None and m["192.0.2.1"].speaker_min_margin is None
    assert "invalid speaker_threshold" in caplog.text


def test_enroll_texts_language_fallback():  # AK-25
    assert config.enroll_texts("en")["done"].startswith("Done")
    assert config.enroll_texts(None)["done"].startswith("Fertig")
    assert config.enroll_texts("fr")["done"].startswith("Fertig")
    assert len(config.enroll_texts("en")["sentences"]) == config.ENROLL_SAMPLE_COUNT
