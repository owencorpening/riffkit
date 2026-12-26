# Third-party code and model weights

Riffkit is MIT-licensed (see `LICENSE`), except its name, logo and brand
images (see `BRAND.md`). It also uses the code and
pretrained model weights listed here. **No model weights are committed to
this repository or bundled with Riffkit**: they are downloaded on first use
into a local cache. SCNet's go in torch's hub checkpoints folder, normally
`~/.cache/torch/hub/checkpoints/scnet/`; Basic Pitch's and Beat
This!'s go in `~/.cache/riffkit/`.

## Models at a glance

Every pretrained model Riffkit can download, checked at the sources linked
here on 2026-12-24 (Basic Pitch and Beat This! on 2026-12-26). This is a summary of what the licenses say, not legal
advice.

| Model | Used for | Weights license | In a paid product? |
| :--- | :--- | :--- | :--- |
| SCNet-large (default), SCNet | Stems | [MIT](https://github.com/starrytong/SCNet/issues/35) | **Open question.** The MIT license allows it, but the weights were trained on MUSDB18-HQ, a research dataset. Whether that limits paid use has been asked upstream and not answered. |
| Demucs: `htdemucs`, `htdemucs_ft`, `htdemucs_6s` | Stems, only if you choose one | [Not clear](https://github.com/adefossez/demucs#license) | **No.** Nobody has granted a license for it. |
| Whisper `small` and `medium` (other sizes if you ask for them) | Hearing lyrics | [MIT](https://github.com/openai/whisper#license) | **Yes**, with the license notice. |
| Beat This! (`small0`) | Beats and bars | [MIT](https://github.com/CPJKU/beat_this#license) | **Open question**, like SCNet's. The license allows it, but its authors say some training files are fully copyrighted or under limited licenses. |
| Basic Pitch | Notes for MIDI tracks, only with `--midi` | [Apache-2.0](https://huggingface.co/spotify/basic-pitch) | **Open question**, like SCNet's. The license allows it, with its LICENSE and NOTICE. Some of the recordings it was trained on are for non-commercial use only. |

Considered for chords, and not used: **madmom** and **lv-chordia**. See
[below](#madmom-not-used).

## SCNet (stem separation, the default)

Riffkit's default stem model is **SCNet-large**; **SCNet** (the base model)
is the fast mode. Both separate a song into vocals, drums, bass and other.

**Paper:** Weinan Tong, Jiaxu Zhu, Jun Chen, Shiyin Kang, Tao Jiang, Yang Li,
Zhiyong Wu and Helen Meng, *SCNet: Sparse Compression Network for Music
Source Separation*, 2024, <https://arxiv.org/abs/2401.13276>.

### Code

- **Source:** <https://github.com/starrytong/SCNet>, commit
  `5d95bf96b19c3eede63248d171efeca8e3abb948`
- **License:** MIT, Copyright (c) 2024 starrytong. The full license text is in
  `third_party/scnet/LICENSE` and at the top of each vendored file.
- **Vendored into `third_party/scnet/`:**
  - `SCNet.py` and `separation.py`, unmodified
  - `apply.py`, modified: the `accelerate` dependency is removed, the tqdm
    progress bar becomes plain lines, two helpers are copied in from
    `scnet/utils.py`, and (2026-12-25) a piece shorter than 4,096 samples is
    padded: the model crashed on one, which could happen at the end of a song

### Weights

- **License:** MIT, the same as the code. The author confirmed this in
  <https://github.com/starrytong/SCNet/issues/35> (starrytong, 2026-07-17):

  > "I confirm that the released SCNet and SCNet-large pretrained weights
  > are distributed under the MIT License, consistent with the source code."

  The same reply also permits redistributing them, with attribution.
- **Attribution:** SCNet and SCNet-large pretrained weights by starrytong
  (<https://github.com/starrytong/SCNet>), MIT License.
- **Training data:** SCNet was trained on **MUSDB18-HQ**, a dataset released
  for research and educational use. In the same issue, a follow-up asking
  whether that restricts commercial use of the weights was still unanswered
  on 2026-12-24.
- **Where Riffkit gets them** (`scnet_separate.py`): each file is checked
  against a pinned SHA-256 and refused if it doesn't match.
  1. **First choice:** the links in the SCNet README, on the author's Google
     Drive. For the base model's config, that is `conf/config.yaml` in the
     repository at the commit above.
  2. **Fallback**, if Google Drive fails: the copies in
     [ZFTurbo/Music-Source-Separation-Training](https://github.com/ZFTurbo/Music-Source-Separation-Training)'s
     GitHub releases:
     - `v1.0.9/SCNet-large_starrytong_fixed.ckpt` and
       `config_musdb18_scnet_large_starrytong.yaml`
     - `v.1.0.6/scnet_checkpoint_musdb18.ckpt` and `config_musdb18_scnet.yaml`

     These were re-saved, so their bytes, and therefore their hashes, differ
     from the author's files. On 2026-11-30 they were checked to hold the same
     372 tensors, bit for bit, and the same model settings as the author's
     files, so they are the author's checkpoints.

| File | Source | SHA-256 |
| :--- | :--- | :--- |
| scnet-large checkpoint | author (Google Drive) | `719e5abb8ed920305dad546ac3cd6fb0b1e9c3092d14ce21827bfc0423af3070` |
| scnet-large checkpoint | ZFTurbo v1.0.9 | `65900dfa07d6b6e5d784c0f143920200a4bd281d6e78a806c549d0b912d5885e` |
| scnet-large config | author (Google Drive) | `629a4901184bf1d3a75b0b13904f35974785aa042cad3c010fd576248cdce3f0` |
| scnet-large config | ZFTurbo v1.0.9 | `3efa43af7c50d4a6e1105d2599d2d6a31c8012ee99eaad9a7e80e057945d44ee` |
| scnet checkpoint | author (Google Drive) | `f8aff3bc8dd816aad392800d9d69519add719a2fbd22550af6f8cb2138d25ff5` |
| scnet checkpoint | ZFTurbo v.1.0.6 | `1bc0d1abb20bfdf966dcd07637bafd03e4bc13653d09ef18bc9b3e342eafe2aa` |
| scnet config | author (repository) | `bc16895f69551cd8becbba384ae33e6e615a4792649b866036884f4a9a4bb4b0` |
| scnet config | ZFTurbo v.1.0.6 | `19103def86d549701f824804fc5f3d244e8e8ccd4032da6ee9d5b4f2a5f2da16` |

## Demucs (optional stem models)

- **Models:** `htdemucs`, `htdemucs_ft` and `htdemucs_6s`, still available
  with `--stem-model`. Riffkit never uses them by default.
- **Code:** <https://github.com/facebookresearch/demucs> (also
  [adefossez/demucs](https://github.com/adefossez/demucs)), MIT. It is
  installed from PyPI (`demucs` in `requirements.txt`), not vendored.
  facebookresearch/demucs has been archived (read-only) since January 1,
  2025. Its [LICENSE](https://github.com/facebookresearch/demucs/blob/main/LICENSE)
  is MIT, "Copyright (c) Meta Platforms, Inc. and affiliates", and says
  nothing about the weights.
- **Weights: no clear license, so research and personal use only.** The
  short form is Riffkit's, not the author's; this is where it comes from.
- **What the author says** (Alexandre Défossez, adefossez; each source read
  2026-12-24):
  - [2022-05-23](https://github.com/facebookresearch/demucs/issues/327),
    asked about commercial use: "The model weights are not covered by the MIT
    license, and are provided only for scientific purposes."
  - [2026-10-26](https://github.com/adefossez/demucs/commit/829d218900), in
    [his README's license section](https://github.com/adefossez/demucs#license):
    "The license of the weights is not clear: MusDB contains some data that
    were only usable for research purpose. I sadly cannot help granting a
    license, both coming from Meta custom data, or from the original MusDB
    data."
  - The same section, on `htdemucs_6s`: "The 6 source variant of htdemucs was
    trained only on Meta internal dataset, which likely means CC-NC-BY license
    is applicable, as it was the case for all models released by FAIR."
  - He asks not to be written to about it: "I won't be able to clarify the
    situation further".
  - The Hugging Face model cards for
    [HTDemucs](https://huggingface.co/adefossez/HTDemucs/commits/main) and
    [HTDemucs-6s](https://huggingface.co/adefossez/HTDemucs-6s/commits/main)
    were tagged MIT from 2026-07-11 until 2026-08-31, when he removed the tag
    ("Remove license from model card"). They state no license now. Copies by
    other people that are still tagged MIT don't change that.
- **What we infer** (our reading, not his words, and not legal advice):
  - "Cannot help granting a license" means he can't grant one himself. We know
    of nobody else who has.
  - `htdemucs_6s` was trained on different data from the other two: Meta's
    alone, without MUSDB. Its likely license, by his guess, is a Creative
    Commons one that requires credit and doesn't allow commercial use. He says
    "likely", so it isn't a license you can rely on.
  - For `htdemucs` and `htdemucs_ft` he names no likely license at all.
  - "Research" follows from "scientific purposes" and the MUSDB terms.
    "Personal" is our word for splitting songs to practice at home. He
    doesn't mention it, so it isn't a permission either.
- **What this means for you:** don't use stems split with a Demucs model for
  anything commercial. The default SCNet weights are MIT-licensed, with an
  open question of their own (see the training-data note above).
- **Download:** Demucs downloads its own weights on first use. Demucs 4.1
  keeps them in the Hugging Face cache (`~/.cache/huggingface/hub/`), not
  in SCNet's folder.
- **Warning:** whenever a Demucs model is chosen, Riffkit prints "Demucs
  weights are for research and personal use only."

## Whisper (lyrics transcription)

- **Used for:** hearing the lyrics from the vocals stem when no timed
  lyrics are found. Riffkit uses
  [faster-whisper](https://github.com/SYSTRAN/faster-whisper), installed
  from PyPI (`faster-whisper` in `requirements.txt`).
- **License:** "Whisper's code and model weights are released under the MIT
  License" ([openai/whisper README](https://github.com/openai/whisper)).
  The converted copies faster-whisper downloads are MIT too
  ([small](https://huggingface.co/Systran/faster-whisper-small),
  [medium](https://huggingface.co/Systran/faster-whisper-medium)).
- **Which ones:** `small` for the first pass and `medium` for lines that look
  wrong. `lyrics-sync/transcribe_adaptive.py` and
  `scripts/transcribe_concert.py` can be told to use another size; check that
  model's license first if you do.
- **Download:** the model downloads on first use into a local cache. It is
  not in this repository.

## Basic Pitch (notes for MIDI tracks)

- **Used for:** `--midi`, off by default: finding the notes in the vocals, bass
  and guitar stems (`midi_tracks.py`).
- **Source:** <https://github.com/spotify/basic-pitch>, Copyright 2022 Spotify
  AB. **Paper:** Rachel Bittner, Juan José Bosch, David Rubinstein, Gabriel
  Meseguer-Brocal and Sebastian Ewert, *A Lightweight Instrument-Agnostic Model
  for Polyphonic Note Transcription and Multipitch Estimation*, 2022,
  <https://arxiv.org/abs/2203.09893>.
- **Code:** [Apache-2.0](https://github.com/spotify/basic-pitch/blob/main/LICENSE).
  The part that turns the model's output into notes is vendored into
  `third_party/basic_pitch/` from commit
  `fa5997af0a8210982619003269994a1be25eddf3`, with Spotify's `LICENSE` and
  `NOTICE`. What was changed is listed in `third_party/basic_pitch/README.md`.
- **Weights:** Apache-2.0. Spotify's own
  [model card](https://huggingface.co/spotify/basic-pitch) says so, and the file
  is part of the Apache-2.0 repository and package.
- **Training data:** the model card names GuitarSet, iKala, MAESTRO, MedleyDB
  Pitch and Slakh. MAESTRO is
  [CC BY-NC-SA 4.0](https://magenta.tensorflow.org/datasets/maestro), which rules
  out commercial use of the recordings; the terms of the others weren't all
  checked. Whether that limits a model trained on them is the same open question
  as for SCNet.
- **Download:** `nmp.onnx` (230,444 bytes), on first use, from the v0.4.0 commit
  `9991303bba609a3b93089d13ec80d1d495083596` on GitHub. It is refused unless its
  SHA-256 is `2c3c1d144bfa61ad236e92e169c13535c880469a12a047d4e73451f2c059a0ec`.
  The same file is in the 0.4.0 package on PyPI.
- **What runs it:** [onnxruntime](https://github.com/microsoft/onnxruntime/blob/main/LICENSE)
  (MIT), which faster-whisper already brought.
- **The `basic-pitch` package isn't installed.** On Linux and Windows it asks for a
  TensorFlow that has no build for Python 3.12 and up, and it asks for librosa, which asks
  for soxr, listed on PyPI as LGPL-2.1-or-later.

## Beat This! (beats and bars)

- **Used for:** `beats.json`, in every run unless `--no-beats` is given (`beats.py`).
- **Source:** <https://github.com/CPJKU/beat_this>, Copyright (c) 2024 Institute of
  Computational Perception, JKU Linz, Austria. **Paper:** Francesco Foscarin, Jan
  Schlüter and Gerhard Widmer, *Beat This! Accurate Beat Tracking Without DBN
  Postprocessing*, 2024, <https://arxiv.org/abs/2407.21658>. Read 2026-12-26.
- **Code:** [MIT](https://github.com/CPJKU/beat_this/blob/main/LICENSE). The part that
  runs the model is vendored into `third_party/beat_this/` from commit
  `b95c8ab0c58c2d9fcfd40508ae8dffbc05ac4f5c`. What was changed is listed in
  `third_party/beat_this/README.md`. Its transformer layers were adapted there from
  [BS-RoFormer](https://github.com/lucidrains/BS-RoFormer/blob/main/LICENSE), MIT,
  Copyright (c) 2023 Phil Wang; that license is there too.
- **Weights:** MIT. Its [README](https://github.com/CPJKU/beat_this#license): "The code
  and the published model weights are released under the MIT license".
- **Training data: an open question for a paid product**, like SCNet's. The same
  paragraph goes on: "Note that some of the training files are fully copyrighted or
  under limited Creative Commons licenses, and it is up to the user to assess whether
  this may impact their use case."
- **Download:** `small0.ckpt` (8,451,101 bytes), on first use, from
  [the authors' cloud space](https://cloud.cp.jku.at/index.php/s/7ik4RrBKTS273gp), into
  `~/.cache/riffkit/beat-this/`. It is refused unless its SHA-256 is
  `6074be2c4d490c5f6101fcc374a1ec72ae93456e23bb6019783b849f5dc7d47b`.
- **What runs it:** PyTorch and [einops](https://github.com/arogozhnikov/einops/blob/main/LICENSE)
  (MIT), which demucs already brought.
- **The `beat-this` package isn't installed.** It asks for soxr, listed on PyPI as
  LGPL-2.1-or-later. ffmpeg resamples instead. Its optional DBN step needs madmom, and
  isn't used: see below.

## madmom (not used)

[madmom](https://github.com/CPJKU/madmom) was considered for recognizing
chords. Riffkit doesn't include, install or download it. Its code is BSD, but
its [LICENSE](https://github.com/CPJKU/madmom/blob/main/LICENSE) puts all its
model and data files under **CC BY-NC-SA 4.0**, which rules out commercial use;
its README asks anyone wanting them in a commercial product to contact the
authors. That is the reason not to ship madmom's pretrained models with
Riffkit.

## lv-chordia (not used)

[lv-chordia](https://pypi.org/project/lv-chordia/) was considered too, on
2026-12-26. Its code is MIT, but version 1.1.0 needs librosa, and librosa 1.1.0
needs soxr, which PyPI lists as LGPL-2.1-or-later. Its
[README](https://github.com/music-x-lab/ISMIR2019-Large-Vocabulary-Chord-Recognition)
names a chord dataset it was trained with and says nothing about rights to
the recordings. Riffkit finds chords with its own code (`chords.py`) and
numpy: no model, and nothing was added for it.

## LRCLIB (lyrics lookup)

- **Used for:** looking up timed lyrics for a song (`lyrics_source.py`).
- **Terms:** LRCLIB is an open API with no rate limit; it asks clients to
  send a User-Agent, which Riffkit does (`riffkit (lyrics lookup)`). See
  [this issue](https://github.com/osdlyrics/osdlyrics/issues/146), which
  quotes LRCLIB's API notes.
- **The lyrics themselves** belong to their songwriters. No LRCLIB page
  grants rights to them. Riffkit fetches them at run time, for your own
  song, and this repository contains no lyrics.

## MusicBrainz (song order of a show)

Checked at the sources linked here on 2026-12-26. No code or package was added.

- **Used for:** `riffkit setlist` (`musicbrainz_setlist.py`), and only when you
  run it. Nothing else in Riffkit contacts MusicBrainz.
- **Core data is [CC0](https://musicbrainz.org/doc/About/Data_License)**, which
  their [database page](https://musicbrainz.org/doc/MusicBrainz_Database) says
  anyone can use in any way. It lists as core an artist's name and aliases, an
  event's name, dates and setlist, a release's title, date, artists and track
  list, disambiguation comments, and the relationships between them. That is all
  Riffkit asks for, keeps or writes, so this is fine in a paid product too.
- **Supplementary data is CC BY-NC-SA 3.0**, so not for commercial use:
  annotations, tags, ratings, statistics, edit history and "search indexes".
  Riffkit never asks for those, except that finding an artist by name uses the
  search. It takes only IDs from the answer, saves none of it, and then fetches
  each artist by ID. Whether even that counts as using the search indexes isn't
  spelled out there; we read it as using the service, not the data. A link or ID
  in place of the name avoids the search.
- **[Rate limit](https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting):** one
  request a second for each user. Riffkit waits 1.1 seconds after its last
  request, also from one run to the next. It sends the User-Agent
  `riffkit/<version> (https://github.com/owencorpening/riffkit)`, with nobody's
  name or email.
- **Saved answers** are in `~/.cache/riffkit/musicbrainz/`. The ones in
  `tests/fixtures/musicbrainz/` are core data only.

## Your audio

Riffkit works on your own files, on your own machine; nothing is uploaded.
The stems it makes from a copyrighted song are a copy of that song.
**Use it only on audio you have the right to use.**

## ffmpeg

Riffkit needs ffmpeg and ffprobe (`riffkit doctor` checks for them). They
are not bundled: you install them, or the installer gets them, after asking,
from your system's package manager (winget on Windows). ffmpeg's license is LGPL
or GPL, depending on how your copy was built.

## REAPER

Riffkit makes REAPER projects. REAPER is commercial software from Cockos
that you buy yourself after a 60-day free trial
(<https://www.reaper.fm/purchase.php>). It is not bundled with Riffkit.

