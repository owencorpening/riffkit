# Splitting the drum stem into kick, snare and the rest

Licences read and models measured 2027-01-01. Riffkit gives one drum stem;
STEMwerk splits it further. **Recommendation: wait.** No model is both clearly
licensed and good enough: on made-up mixes that should be easy, none reached the
mark set beforehand. The best ones do split kick and snare well on a rock kit, so
the idea isn't dead. Nothing was built.

## Models

"Not stated" means the pages read don't say. NC means non-commercial only.

| Model | Code | Weights | Training data | Tried? |
|---|---|---|---|---|
| [DrumSep v1](https://github.com/inagoy/drumsep) (inagoy): kick, snare, toms, cymbals | MIT | **No licence stated, commercial use refused.** Copies elsewhere are tagged MIT | 7 hours its author made with "sample-based drum software like Adictive Drums" ([issue 1](https://github.com/inagoy/drumsep/issues/1)). Rights [not reviewed](https://github.com/inagoy/drumsep/issues/12) | Yes |
| [DrumSep v2](https://huggingface.co/gridshiftstudio/drumsep-onnx) (Gridshift), v1 trained further on electronic drums | Not in that repo | MIT, "inherited" from v1, whose author gives no such licence for the weights | As v1, plus the owner's own hits played to Groove MIDI (CC BY 4.0) | Yes, in a [smaller copy](https://huggingface.co/Acapellas/drumsep-v2-onnx) |
| DrumSep v3, in the same place | As v2 | As v2 | **Not stated**: the page doesn't mention v3 | No |
| [LarsNet](https://github.com/polimi-ispl/larsnet): kick, snare, toms, hi-hat, cymbals | **Not stated** | CC BY-NC 4.0 | [StemGMD](https://zenodo.org/records/7860223), CC BY 4.0 | Yes |
| [Timbrica](https://huggingface.co/Faridzar/timbrica-drum-separator): kick, snare, toms | None published | CC BY-NC-SA 4.0; paid use by asking | Groove MIDI (CC BY 4.0) through FluidR3 (MIT) and Naked Drums (CC BY 4.0) | Yes |
| MDX23C by aufr33 and jarredou, 6 parts, **the one STEMwerk uses** | [MIT](https://github.com/ZFTurbo/Music-Source-Separation-Training) to run it | **Not stated** by its makers. Their repo is gone; copies disagree (MIT, CC BY-NC-SA) | Not stated at a source I could read | No |
| MDX23C by jarredou, 5 parts | As above | Original gone; a copy by Intel is tagged CC BY-NC-SA 4.0 | Not stated | No |
| [Sucial's HTRoFormer](https://huggingface.co/Sucial/drumsep-ht-roformer) | Not stated | Its page: "legal issues", "strictly prohibited for commercial use" | Not checked further | No |
| [cukas/drumsep](https://github.com/cukas/drumsep), no AI: fixed frequency bands | MIT | None | None | Yes |

- **LarsNet and Timbrica have the clearest origins,** and both are NC. That could
  suit the free Riffkit, not a paid one. LarsNet's own code has no licence, so it
  couldn't be copied in either: the network would have to be written again.
- **DrumSep's author** told a free app on 2026-12-30 they were "happy for you to
  use DrumSep", with no guarantee about the training sounds. That was for that app.
- **`pip install drumsep` isn't cukas's tool.** That name on PyPI is an empty
  placeholder by someone else.
- **[DrumSep 2](https://github.com/inagoy/drumsep#readme) is being made**, from
  scratch, only on sounds "with documented provenance and licenses that permit
  commercial use", to be licensed commercially. Not released; no date or price.
  It isn't Gridshift's v2 above.

This is not legal advice.

## What was measured

`scripts/measure_drum_split.py` plays the mixes, runs one model and prints the
numbers. Everything goes to `~/.cache/riffkit-measure/drum-split`, at pinned
versions, and has to match a pinned SHA-256.

**The mixes.** Three beats of 24 seconds at 100 BPM, each on two real kits, built
from single recorded hits. So each drum alone is known exactly.

- **Jazz kit:** [Virtuosity Drums](https://github.com/sfzinstruments/virtuosity_drums), CC0. Its kick rings, at about 84 Hz.
- **Rock kit:** [MuldjordKit](https://github.com/freepats/muldjordkit), CC BY 4.0. Drum samples provided by DrumGizmo.org.
- **Easy beat:** kick and snare never together, closed hi-hat. **Busy beat:** kick
  under the snare, soft snare notes, open hi-hat, crash. **Tom fills:** ride, toms
  and crash.

**The measure** is SDR: how far the wanted drum stands above everything wrong in
the result, such as bleed and missing sound. Higher is better; at 0 dB the error
is as loud as the drum. The rest is the mix with the kick and snare stems taken
out.

**The mark**, set before the first run: in the easy beat, on both kits, kick,
snare and the rest each reach 10 dB.

Kick / snare / rest, in dB:

| Mix | Unsplit drums | DrumSep v1 | DrumSep v2 | LarsNet | Timbrica | cukas, no AI |
|---|---|---|---|---|---|---|
| Jazz kit, easy beat | 1.4 / -1.6 / -19.4 | 1.2 / 23.0 / -15.9 | 18.4 / 19.8 / -0.2 | 0.0 / 10.4 / -17.3 | 0.4 / 6.8 / -17.3 | 0.7 / 0.2 / -21.2 |
| Jazz kit, busy beat | 4.6 / -6.7 / -10.5 | 3.1 / 11.0 / -6.5 | 16.9 / 10.1 / 9.3 | 0.0 / 8.3 / -9.5 | 0.4 / 6.4 / -9.3 | 0.6 / 0.2 / -12.6 |
| Jazz kit, tom fills | -6.3 / -9.5 / 3.9 | 7.0 / 15.9 / 12.4 | 7.8 / 13.9 / 13.0 | 0.0 / 7.0 / 5.3 | 0.7 / 5.6 / 5.8 | 0.5 / -8.0 / -0.2 |
| Rock kit, easy beat | 2.1 / -3.0 / -12.9 | 20.5 / 16.7 / 5.9 | 19.5 / 13.8 / 4.0 | 15.9 / 14.7 / 2.6 | 17.8 / 10.0 / 0.9 | 0.1 / 0.9 / -12.6 |
| Rock kit, busy beat | 4.4 / -7.3 / -9.1 | 16.2 / 11.4 / 8.8 | 14.4 / 7.8 / 8.1 | 14.5 / 6.9 / 4.2 | 13.9 / 7.6 / 4.2 | 0.1 / 1.1 / -10.1 |
| Rock kit, tom fills | -5.0 / -9.7 / 3.0 | 9.7 / 11.8 / 13.2 | 2.0 / 9.7 / 6.1 | 11.0 / 7.6 / 12.7 | 9.8 / 1.9 / 8.8 | 0.2 / -2.6 / 1.5 |
| **Mark met?** | | **No** | **No** | **No** | **No** | **No** |
| Seconds for each minute of music | | 77 | 69 to 89 | 24 | 16 to 19 | 24 |
| Most memory | | 3.0 GB | 3.0 GB | 1.2 GB | 1.5 GB | 1.4 GB |

- **The rest fails for all of them in the easy beat.** The hi-hat there is 11 to
  17 dB quieter than the kick, so a little lost kick or snare drowns it. The mark
  is hard here, but that's how a plain rock beat is.
- **On the jazz kit, all but DrumSep v2 lose the kick.** LarsNet sends it to its
  toms stem, checked with the kick playing alone. A song like that would come out
  with a silent kick track.
- **DrumSep v2 is the best on the easy beats:** kick and snare pass on both kits.
  With toms its kick drops to 2.0 dB on the rock kit. Its licence is also the
  hardest to trust.
- **DrumSep v1** is the best on the rock kit.
- **Without AI it doesn't work:** about as bad as not splitting.

**Cost:** one thread at low priority on a busy laptop (16 threads, no graphics
card used). A 4-minute song takes about 5 to 6 minutes with DrumSep and 1.5 with
LarsNet's or Timbrica's kick and snare. Loading isn't counted.

**What to know about the runs:**

- DrumSep v2 ran in 10-second windows, not its own 40-second ones, which need 4
  to 6 GB by its copy's page. That may cost some quality.
- DrumSep v1 isn't in the script. I put its weights (`drumsep.onnx`, SHA-256
  `ecb85093…`) in v2's 10-second copy, after matching all 354 tensors.
- Using DrumSep's own cymbals and toms as the rest, added after the first run,
  changes the rest by less than 1 dB.
- LarsNet and Timbrica ran without the optional filter that makes their stems
  compete.
- cukas's tool was given mono, because its stereo step halves the level.

**What this can't say.** Two kits and a machine-like player. No room sound shared
between hits, no compression, and no bleed from guitars as a real Riffkit drum
stem has. Timbrica's page also uses MuldjordKit as a test, so that kit may have
steered their choices.

## Recommendation

**Wait.** Look again when DrumSep 2 is out with a price and licence, or when a
model with a clear licence passes the mark: the script gives an answer in
a few minutes. Don't build on DrumSep v1 or v2 as they are: the author refuses
commercial use of the weights both come from.

**What Owen would have to listen to, and only then:** three drum stems from
familiar songs, as Riffkit wrote them: a plain rock beat, one with many tom fills, and
one with a jazzy or ringing kick. For each, two questions:

1. With the snare muted, can you play the snare part yourself without hearing the
   old one?
2. Is every kick in the kick stem, and no toms?

Yes to both on at least two of the three: worth building. Until there is a model
to trust, there's nothing to listen to.

**What I read:** every page linked here, on 2027-01-01. **What I ran:** the script
above and the DrumSep v1 variant, the same day.
