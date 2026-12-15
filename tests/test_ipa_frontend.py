"""Front-end regression tests with the released JSON inventory. No ONNX run."""

import json
from pathlib import Path

import pytest

from tujia_tts import DEFAULT_VOICE, to_ids, tokenize, tokenize_ipa, tokenize_ye


MAP = json.loads(Path(DEFAULT_VOICE).read_text(encoding="utf-8"))["phoneme_id_map"]


@pytest.mark.parametrize("label", ["kã³⁵pi²¹", "ka\u030335pi21", "kã˧˥pi˨˩"])
def test_nasal_vowel_and_medial_tone(label):
    tokens, bad = tokenize(label, notation="ipa", id_map=MAP)
    assert (tokens, bad) == (["k", "ã", "T2", "p", "i", "T3"], 0)
    assert to_ids(tokens, MAP) == [1, 0, 8, 0, 21, 0, 37, 0, 13, 0, 6, 0, 38, 0, 2]


def test_recognizer_folds_are_not_applied_to_tts():
    assert tokenize_ipa("tsɿ55 ɣɤ35 xə21", MAP) == (
        ["t", "s", "ɿ", "T1", " ", "ɣ", "ɤ", "T2", " ", "x", "ə", "T3"],
        0,
    )


def test_missing_tone_and_unknown_phone():
    assert tokenize_ipa("a ɣɨ55 na²¹", MAP) == (["a", "T3", " ", "n", "a", "T3"], 1)
    assert tokenize_ipa("ɣɨ55", MAP) == ([], 1)
    assert tokenize_ipa("ɣɨ55") == (["ɣ", "ɨ", "T1"], 0)
    assert tokenize_ipa("ŋa35 ŋa", MAP) == tokenize_ye("ngaf ngar")


@pytest.mark.parametrize("text", ["a33", "ka²⁴pi²¹", "a˥˩", "35a", "a0"])
def test_explicit_unknown_tones_are_not_missing(text):
    with pytest.raises(ValueError):
        tokenize_ipa(text, MAP)


@pytest.mark.parametrize("word", ["bi2zi1ka3", "nga2", "si1", "xi2"])
def test_auto_detect_ye_class_digits(word):
    tokens, n_bad = tokenize(word, id_map=MAP)
    assert tokens and not n_bad
    assert (tokens, n_bad) == tokenize_ye(word)


def test_auto_detect_chao_contour():
    assert tokenize("a21", id_map=MAP) == (["a", "T3"], 0)
    with pytest.raises(ValueError):
        tokenize("a33", id_map=MAP)


def test_missing_parser_is_reported(monkeypatch):
    from tujia_nlp import syllable

    monkeypatch.delattr(syllable, "parse_ipa_word")
    with pytest.raises(RuntimeError, match="parse_ipa_word"):
        tokenize_ipa("a55", MAP)


@pytest.mark.parametrize("digits,letters", [("nga2", "ngaf"), ("si1", "six")])
def test_numeric_and_letter_spellings_reach_the_same_ids(digits, letters):
    numeric, bad = tokenize(digits, id_map=MAP)
    spelled, skipped = tokenize(letters, id_map=MAP)
    assert numeric and not bad and not skipped
    assert to_ids(numeric, MAP) == to_ids(spelled, MAP)


def test_word_internal_high_tone_with_no_unknown_symbols():
    tokens, count = tokenize("a⁵⁵pi²¹", id_map=MAP)
    assert count == 0
    assert tokens == ["a", "T1", "p", "i", "T3"]


def test_punctuation_is_stripped_before_parsing():
    assert tokenize_ipa("xu²¹，", MAP) == (["x", "u", "T3"], 0)
    assert tokenize("kã³⁵pi²¹。", id_map=MAP) == (
        ["k", "ã", "T2", "p", "i", "T3"],
        0,
    )


def test_synthesize_reports_unknown_tone_instead_of_crashing(monkeypatch):
    import tujia_tts.synth as synth

    def boom(*args, **kwargs):
        raise ValueError("cannot read tone '33'")

    class DummySession:
        def __init__(self, *args, **kwargs):
            pass

        def run(self, *args, **kwargs):
            raise AssertionError("inference should not run for an unknown tone")

    monkeypatch.setattr(synth, "tokenize", boom)
    monkeypatch.setattr(synth.ort, "InferenceSession", DummySession)
    with pytest.raises(ValueError, match="cannot read tone"):
        synth.synthesize("a33")
