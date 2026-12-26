# Vendored Basic Pitch code

From <https://github.com/spotify/basic-pitch>, commit
`fa5997af0a8210982619003269994a1be25eddf3` (after v0.4.0). Copyright 2022 Spotify AB, Apache
License 2.0 (see `LICENSE` and `NOTICE`, both unmodified).

The package itself isn't installed: it asks for TensorFlow below 2.15.1, which
has no build for Python 3.12 and up, and for librosa, which brings an LGPL
library. Only the part that turns the model's output into notes is here.

- `constants.py`: unmodified.
- `note_creation.py`, modified for riffkit (2026-12-26):
  - kept: `output_to_notes_polyphonic`, `get_infered_onsets`,
    `constrain_frequency` and `model_frames_to_time`. Left out: pitch bends,
    writing MIDI files, and playing notes or pitch curves as sound
  - `librosa` and `scipy` calls replaced by a few lines of numpy
  - `get_infered_onsets` returns early for silence, where it divided by zero
- `inference.py`, modified for riffkit (2026-12-26):
  - kept: `window_audio_file` and `unwrap_output`. The overlap that
    `run_inference` sets is now a constant. Left out: the rest, with
    TensorFlow, CoreML and TFLite

No model is here. `midi_tracks.py` at the repository root downloads and
verifies it, and runs it with onnxruntime; see `THIRD_PARTY.md`.
