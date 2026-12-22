# Changelog

## 0.1.0-beta.1 (unreleased)

First beta.

### What's in it
- **Song to REAPER project:** splits a song into vocals, drums, bass and other stems, times the lyrics to the music, and builds one REAPER project per song with your part muted.
- **Stems:** SCNet-large is the default stem model (MIT-licensed weights). `--stem-model scnet` is faster. The Demucs models stay available but are for non-commercial use. Model weights download on first use and are checked against a pinned SHA-256.
- **Stems you already have:** `--stems DIR` skips separation. Guitar and Keys get their own tracks when the stems include them.
- **Concerts:** splits a concert into songs by its pauses (gapless sets included: drums decide where a song starts after a solo), or by its setlist.
- **Install and setup:** install with pipx, CPU-only PyTorch by default with a GPU option, `riffkit doctor` to check the computer, `riffkit setup-reaper` for the karaoke screen and phone remote.
- **Usage notice:** the README and the first run say to use Riffkit only on audio you have the right to use.

### Platforms
Tested on Linux. Windows support is in progress. macOS is untested.
