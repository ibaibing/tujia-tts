# tujia-tts v0.5.0

Released 2026-11-29. Fifth public release, **stable**.

Replaces the `0.5.0a1` preview. The 400-epoch from-scratch run finished; the package ships
**epoch 387**, the best validation checkpoint of the run (mel loss 0.4413). No further
training is planned on this corpus — the next quality step is a new data build and a higher
sample rate, not more epochs.

## Model

| Item | Value |
|---|---|
| Weights | `vits_tujia-v0.5.onnx` (ONNX opset 15, IR 8) + `vits_tujia-v0.5.onnx.json` |
| Size | 63,354,317 bytes |
| SHA256 | `cfd6b4ede4af9bd9a9281aa173949068c983de672702cd264516aad51d9d6bf9` |
| Sample rate | 16,000 Hz, mono |
| Symbols | 40 (34 phones + `T0`–`T4` + 4 control tokens) |
| Speakers | 1 — **badou** only |
| Checkpoint | epoch 387 / 400, validation mel loss **0.4413** |
| Determinism | random layers seeded (`seed=42`), same text → same wav hash |

Training: 9,757 clips, 4.655 h, 400 epochs, batch 16, MPS. Best five checkpoints of the run
were 0.4413 (ep387), 0.4415 (ep362), 0.4424 (ep372), 0.4425 (ep396), 0.4437 (ep385); the
last 13 epochs did not improve on ep387.

## Provenance

v0.5 is **trained from scratch**, not a fine-tune. Unlike v0.2–v0.4, which used a single
speaker's recordings, this run starts from the rebuilt multi-source corpus:

| Step | Effect |
|---|---|
| Sources | 17 speakers from the v18 rebuild |
| Voice conversion | every clip converted to the **consented `badou` timbre** |
| EQ matching | source-to-target spectral matching after VC |
| Re-segmentation | shorter utterances, 9,757 clips / 4.655 h |
| Unmarked tone | labelled `T3` (21) |

The model therefore never sees the original timbres and cannot reproduce them. Training
audio is not distributed.

## What changed from v0.5.0a1

| Item | v0.5.0a1 | v0.5.0 |
|---|---|---|
| Checkpoint | epoch 162 | **epoch 387** |
| Validation mel loss | 0.4700 | **0.4413** |
| Long-text input | one call, drifted past ~8 s | **auto-split at punctuation / word boundaries** |
| Python API | — | new `split_text()`, `synthesize(..., max_words=)` |

`0.5.0a1` is superseded — use the stable `0.5.0`. The alpha stays on PyPI for reproduction.

## What changed from v0.4

| Item | v0.4 | v0.5.0 |
|---|---|---|
| Clips / hours | 3,881 / 6.47 h | 9,757 / 4.66 h |
| Source speakers | 1 | 17, all VC'd to `badou` |
| Initialisation | fine-tune of v0.3 | from scratch |
| Symbols | 41 | **40** (retroflex stop `ʈ` dropped) |
| Validation mel loss | 0.4195 | 0.4413 (not comparable, different split) |
| ONNX size | 63,350,962 B | 63,354,317 B |

**The two validation losses are not comparable**: different split, different symbol table,
different corpus construction. Lower is not claimed here.

## Long input

A single call is stable up to about 8 s (~30 syllables). For longer text, `synthesize()`
now splits at punctuation first, then at whitespace word boundaries — never inside a word —
synthesises each chunk separately and stitches with a 180 ms gap:

```python
from tujia_tts import synthesize, write_wav

audio, sr, n_unknown, n_ids = synthesize(long_text)   # any length
write_wav("out.wav", audio, sr)
```

Chunks are capped at 16 words (~7 s); change with `max_words=8`, or pass `max_words=0` to
disable splitting. Input must be space-separated, as in the corpus: a run-together string
counts as one word and will not be cut.

## Verification

```
$ tujia-tts --text "af gov diex caf" -o a.wav
text   : af gov diex caf
ids    : 37
unknown: 0 (>0 means some syllables/symbols are not in the phoneme table)
audio  : 1.35s @ 16000 Hz, peak -1.0 dBFS -> a.wav

$ shasum -a 256 a.wav
f05a493171c1b42b8093ecd7384fe1445a98646acffa88051d21b6a7473a9d2c  a.wav
```

Three separate processes produced the same hash. The graph still has exactly three inputs:

```
$ python3 -c "import onnx; m=onnx.load('vits_tujia-v0.5.onnx'); print([i.name for i in m.graph.input])"
['input', 'input_lengths', 'scales']
```

## Known issues

- **Sentence-level duration drift.** On the fixed 53-line lyric test this checkpoint takes
  124.7 s, against 111.7 s for epoch 362 of the same run (+11.6 %), although its validation
  loss is lower (0.4413 vs 0.4415). The duration predictor is better on the short validation
  utterances than on longer lyric lines. Listen for dragging before deploying; prefer
  `length_scale` slightly below 1.0 if a line feels long.
- **Converted timbre.** All training audio is VC output; very breathy or very young source
  voices may carry artefacts through conversion.
- **Phoneme table shrank.** `vits_tujia-v0.4.onnx.json` cannot be used with this model.
  Unknown symbols (including `ʈ`) are dropped and counted instead of raising.
- Tone is approximate; sandhi and emphatic lengthening are not modelled.
- Single-syllable words remain the weakest.
- Round-trip ASR and native-listener tone checks have **not** been re-run for v0.5.

## Upgrade notes

- `pip install tujia-tts==0.5.0` (stable, no pre-release pin needed).
- The Python API is additive: `synthesize(text, notation=..., length_scale=...)` is
  unchanged, `max_words` defaults to 16 and only affects long inputs.
- If you need the 41-symbol behaviour, stay on `0.4.0`.
