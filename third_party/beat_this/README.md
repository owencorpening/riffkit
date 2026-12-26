# Vendored Beat This! code

From <https://github.com/CPJKU/beat_this>, commit
`b95c8ab0c58c2d9fcfd40508ae8dffbc05ac4f5c`. Copyright (c) 2024 Institute of Computational
Perception, JKU Linz, Austria, MIT License (see `LICENSE`).

The package itself isn't installed: it asks for soxr, an LGPL library. Only the part
that runs a trained model is here, modified for riffkit (2026-12-26):

- `beat_tracker.py`: the model. Left out: `PartialRoformer`, which nothing used, and the
  loading of compiled models.
- `roformer.py`: its transformer layers, adapted by the authors from
  [BS-RoFormer](https://github.com/lucidrains/BS-RoFormer), MIT (see
  `LICENSE-BS-RoFormer`). `RotaryEmbedding` is written here, in place of the
  rotary-embedding-torch package.
- `inference.py`: from their `inference.py`, `preprocessing.py` and
  `model/postprocessor.py`. The spectrogram uses PyTorch alone, without torchaudio;
  the sound has to come in at 22,050 Hz, so soxr isn't needed. Left out: the DBN step,
  which needs madmom, and batches.

On 2026-12-26 this was compared with the original on the test clip, with `small0` and
`final0`: the same beats and downbeats, and the model's outputs within 0.0001.

No model is here. `beats.py` at the repository root downloads and verifies it; see
`THIRD_PARTY.md`.
