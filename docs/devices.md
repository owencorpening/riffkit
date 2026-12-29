# Splitting stems and hearing lyrics on the CPU or a GPU

Splitting a song into stems is the slow part of making a project. `--device`
says what does it:

```bash
riffkit "My Song.mp3" --device cuda
```

| `--device` | What splits the stems |
| :--- | :--- |
| `auto` (the default) | An NVIDIA GPU if PyTorch finds one, else Apple Silicon's GPU, else the CPU |
| `cpu` | The CPU, even if there is a GPU |
| `cuda` | An NVIDIA GPU. It needs [PyTorch's CUDA build](../README.md#quick-start) |
| `mps` | Apple Silicon's GPU |

It works for the SCNet and the Demucs models, for one song or several. Each run
prints the device it uses. `riffkit doctor` says which GPU PyTorch finds, if any.

## Lyrics and concert transcripts

Whisper, which hears the lyrics, follows the same option, and so does
`riffkit transcribe`, which has a `--device` of its own. It runs on an NVIDIA GPU
or on the CPU: it can't use Apple Silicon's, so with `mps` only the stems are
split there. With `--stems` the option is for the lyrics alone.

On an NVIDIA GPU, Whisper needs one more library than the stems do: cuBLAS for
CUDA 12. PyTorch's CUDA build that Riffkit's install command gets brings the one
for CUDA 13. Without it, Riffkit says so and hears the lyrics on the CPU.
[faster-whisper's page](https://github.com/SYSTRAN/faster-whisper#gpu) says where
to get it. This hasn't been tried on a computer with a GPU.

If the GPU fails partway through a concert, only the piece it was on is heard
again. If its driver stops `riffkit transcribe` altogether, run the same command
again with `--device cpu`: it goes on after the last finished piece.

## If the GPU can't do it

Riffkit says why in one line and does the work on the CPU instead, which is
slower but gives you your project. That happens when:

- the device you asked for isn't there
- the GPU runs out of memory
- the GPU or its driver fails partway, or returns something that isn't sound

Stems are written only when all of them are finished, so a failure leaves no
half-written ones. Ctrl+C, a full disk, a song file that can't be read, or the
computer running out of its own memory stop the song as usual: the CPU wouldn't
help.

## How fast is it?

The same 4-minute test sound, split with the default model (`scnet-large`):

| Device | Time | Against the CPU | Memory | Measured |
| :--- | :--- | :--- | :--- | :--- |
| CPU: AMD Ryzen 7 5700U, a low-power laptop processor | 10 min 51 s | 1x | 2.8 GB | 2026-12-27 |
| NVIDIA GPU (CUDA) | not measured | not measured | not measured | |
| Apple Silicon (MPS) | not measured | not measured | not measured | |

During the CPU run, other programs used about 1.3 of the processor's 16 threads on
average, so on an idle computer it may be a little faster.

**No GPU has been tried with Riffkit yet**, neither NVIDIA nor Apple Silicon.
The fallback has been tested with stand-ins for a GPU that fails. If you have
one, your numbers are welcome in
[issue #93](https://github.com/owencorpening/riffkit/issues/93).

## Time your own computer

From a clone of the repository, with Riffkit's requirements installed
([issue #93](https://github.com/owencorpening/riffkit/issues/93) has every
command):

```bash
.venv/bin/python scripts/benchmark_devices.py                 # a 4-minute test sound
.venv/bin/python scripts/benchmark_devices.py "My Song.mp3"   # your own song
```

It splits the song on each device the computer has, and prints and logs (in
`data/device_benchmarks.csv`) the time, the speed against the CPU, the most
memory used, and the names of the CPU and GPU. Downloading the model and
setting up the GPU for the first time aren't counted. If a device fell back to
the CPU, its row says so and no GPU speed is given. Close other programs first.
