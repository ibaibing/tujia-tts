# -*- coding: utf-8 -*-
"""Text front-end: Ye pinyin / IPA -> model phoneme tokens.

Syllable splitting, initial/final parsing and tone-notation normalisation are
delegated to **tujia-nlp** (``tujia_nlp.corpus`` / ``tujia_nlp.tones``); this
module does not carry a second parser. It only keeps what is bound to the
checkpoint: the 40-symbol inventory of v0.5 and the rule that appends one
``T0``-``T4`` tone token per syllable (unmarked syllables are read as 21 = ``T3``).

Accepted input:

* Ye pinyin ``hufnix davhar niev caif kax`` (tone letters x/f/r/v, or digits 1-4)
* IPA ``xu²¹ ni²¹`` / ``xu21 ni21`` / ``xu˨˩ ni˨˩`` (tone optional, defaults to 21 = T3)

``tokenize()`` detects the notation automatically; pass ``notation="ye"`` or
``notation="ipa"`` to force one parser.
"""
from __future__ import annotations

import re
import unicodedata

from tujia_nlp.corpus import (
    FINAL_TO_IPA,
    INITIAL_TO_IPA,
    to_ipa as _ye_to_ipa_records,
)
from tujia_nlp import syllable

PAD, BOS, EOS, SPACE = "_", "^", "$", " "

# Initial/final tables come straight from tujia-nlp, the same tables used for
# training: an/ang -> ã, en/eng -> ẽ, in/ing -> ĩ, on/ong -> ũ. The absence of
# õ and of aŋ in the v0.5 inventory follows directly from those tables; v0.5
# also drops the retroflex stop ʈ that v0.4 carried (unknown symbols are skipped
# and counted, so old spellings do not raise).
# Tone: Ye tone letter / Chao digits -> tone token. Unmarked syllables default to
# T3 (21): Tujia has no independent neutral tone, and the v0.4 model was trained
# with 21 as the unmarked reading.
TONE_TO_TOKEN = {
    "x": "T1", "1": "T1", "55": "T1",
    "f": "T2", "2": "T2", "35": "T2",
    "r": "T3", "3": "T3", "21": "T3",
    "v": "T4", "4": "T4", "53": "T4",
    "": "T3",
}

IPA_ONLY = set("ɕɣɿʈʂʰɛɤɲŋãẽĩũõəɨʧʤʦʣɔɪʊʏɯ")


# 单次合成的安全长度。训练样本 0.65–7.96 s（中位 1.35 s、p90 2.93 s），
# 超过约 8 s 后时长预测开始漂移：句尾拖长、音节重复、甚至跳字。
# Ye 拼音一个词通常 1–3 个音节，故 16 词 ≈ 32 音节 ≈ 7 秒，取作保守上限。
MAX_WORDS_PER_CHUNK = 16

_SENTENCE_SPLIT = re.compile(r'(?<=[。！？；：，、.!?;:,])|(?<=\n)')


def split_text(text: str, max_words: int = MAX_WORDS_PER_CHUNK) -> list[str]:
    """把长文本切成适合单次合成的片段，每段不超过 ``max_words`` 个词。

    模型只在 8 秒以内的片段上训练过，一次性喂入上百个音节会导致时长预测失准。
    切分优先落在标点或换行处；某一句本身超长时再按词均匀切开。

    用法：逐段调用 :func:`synthesize`，段间插 150–250 ms 静音后拼接。
    """
    s = str(text or "").strip()
    if not s:
        return []
    out: list[str] = []
    for sent in (p.strip() for p in _SENTENCE_SPLIT.split(s)):
        # 标点只用来定位切分点；模型不消费标点，留着会被记成未识别符号
        sent = sent.strip(" \t\n。！？；：，、.!?;:,")
        if not sent:
            continue
        words = sent.split()
        if len(words) <= max_words:
            out.append(sent)
            continue
        for i in range(0, len(words), max_words):
            out.append(" ".join(words[i:i + max_words]))
    return out


def detect_notation(text: str) -> str:
    """Guess whether the input is IPA or Ye pinyin."""
    t = str(text)
    if any(ch in IPA_ONLY for ch in t):
        return "ipa"
    # Isolated 1–4 are Ye class numbers. Two-digit contours are IPA.
    if re.search(r"[05-9]|[0-9]{2}|[⁰¹²³⁴⁵⁶⁷⁸⁹˥˦˧˨˩]", t):
        return "ipa"
    return "ye"


def _looks_ipa(text: str) -> bool:
    """Whether the input carries an IPA-specific hint (symbol, tone digit, Chao mark).

    Guards against forcing misspelled Ye input (``zzz qqq``) through the IPA parser.
    """
    t = str(text)
    return any(ch in IPA_ONLY for ch in t) or bool(
        re.search(r"[0-9⁰¹²³⁴⁵⁶⁷⁸⁹˥˦˧˨˩]", t))


def _normalize_corpus_text(text: str) -> str:
    """Minimal inference-side normalisation: only forms the parser rejects.

    Digit tones (``bi2zi1ka3``) are handled natively by
    ``tujia_nlp.corpus.parse_syllable`` and are not rewritten here. Only the
    syllable-final ``y`` (corpora mix ``y`` and ``v``; ``y`` means tone 53) is
    folded to ``v`` and punctuation is stripped.

    Training-side corpus cleanup (parenthetical variants, ``~`` repetition,
    ``hx`` -> ``hh``, tolerant splitting) describes corpus noise and stays in
    the training repository; it is not part of the release package.
    """
    t = str(text).lower()
    t = re.sub(r"(?<=[aeiou])y(?![aeiou])", "v", t)
    t = re.sub(r"(?<=[nmg])y(?![aeiou])", "v", t)
    t = re.sub(r"[^a-z0-9ü\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def tokenize_ye(text: str):
    """Ye pinyin -> (token list, number of unrecognised syllables).

    Splitting and the initial/final tables come from tujia-nlp; this function
    only applies ``z/c/s/r + i -> ɿ`` and appends one tone token per syllable
    (unmarked -> T3).
    """
    toks, n_bad = [], 0
    for word in _normalize_corpus_text(text).split():
        for rec in _ye_to_ipa_records(word):
            if not rec["ok"]:
                n_bad += 1
                continue
            ini, fin, tone = rec["initial"], rec["final"], rec["tone"]
            if fin == "i" and ini in {"z", "c", "s", "r"}:
                fin_ipa = "ɿ"           # 1984 scheme: z/c/s/r + i is read [ɿ]
            else:
                fin_ipa = FINAL_TO_IPA.get(fin)
            if fin_ipa is None:
                n_bad += 1
                continue
            toks += list(INITIAL_TO_IPA.get(ini, "") + fin_ipa)
            toks.append(TONE_TO_TOKEN[tone])
        toks.append(SPACE)
    if toks and toks[-1] == SPACE:
        toks.pop()
    return toks, n_bad


def _strip_ipa_noise(word: str) -> str:
    """Drop punctuation and stray symbols from one IPA word.

    ``tujia_nlp.syllable.clean_ipa`` also removes combining marks, which is what
    broke nasalised vowels; tone contours must survive, so this keeps marks
    (category ``M``), letters and Chao/superscript tone digits.
    """
    out = []
    for ch in word:
        if ch.isalpha() or unicodedata.category(ch).startswith("M"):
            out.append(ch)
        elif ch.isdigit() or ch in "⁰¹²³⁴⁵⁶⁷⁸⁹˥˦˧˨˩":
            out.append(ch)
    return "".join(out)


def tokenize_ipa(text: str, id_map=None):
    """Toned IPA -> (tokens, unknown segment count).

    Parse each tone in a word. Only a missing tone defaults to T3. An
    unsupported contour raises ValueError. Skip a syllable with unsupported
    segments as a unit, counting the missing symbols without leaving an
    orphan tone or dropping only its vowel.
    """
    toks, n_bad = [], 0
    if not hasattr(syllable, "parse_ipa_word"):
        raise RuntimeError(
            "IPA synthesis requires a tujia-nlp build with syllable.parse_ipa_word"
        )
    for raw in str(text).split():
        word = _strip_ipa_noise(raw)
        if not word:
            continue
        current = []
        for body, tone in syllable.parse_ipa_word(word, allow_unmarked=True):
            if id_map is not None:
                missing = sum(ch not in id_map for ch in body)
                if missing:
                    n_bad += missing
                    continue
            current.extend(body)
            current.append(TONE_TO_TOKEN[tone if tone is not None else ""])
        if current:
            if toks:
                toks.append(SPACE)
            toks.extend(current)
    return toks, n_bad


def tokenize(text: str, notation: str = "auto", id_map=None):
    """Single entry point: (token list, number of unrecognised items).

    ``auto`` decides by character first; if no syllable parses as Ye pinyin it
    falls back to the IPA parser, which covers inputs such as ``la35`` that
    carry a tone digit but no IPA-only symbol.
    """
    mode = detect_notation(text) if notation == "auto" else notation
    if mode == "ipa":
        return tokenize_ipa(text, id_map=id_map)
    toks, n_bad = tokenize_ye(text)
    if n_bad and not [t for t in toks if t != SPACE] and _looks_ipa(text):
        alt, nb2 = tokenize_ipa(text, id_map=id_map)
        if [t for t in alt if t != SPACE]:
            return alt, nb2
    return toks, n_bad


def to_ids(tokens, id_map):
    """Token list -> model id sequence (BOS + interleaved PAD ... + EOS)."""
    ids = list(id_map[BOS]) + list(id_map[PAD])
    for t in tokens:
        ids += list(id_map[t]) + list(id_map[PAD])
    ids += list(id_map[EOS])
    return ids
