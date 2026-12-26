# Splitting lead and backing vocals

Checked 2026-12-26. Riffkit gives one vocals stem; StemDeck splits it into lead
and backing. **This is the first half of the evaluation: licences, fit and a
test plan. No model has been run, so nothing here says how fast or how good
any of them is.** Nothing was built.

## Models

| Model | Code | Weights | Training data | In? |
|---|---|---|---|---|
| [Musetric's Duality and KARA 2 student](https://huggingface.co/musetric/mel-band-roformer-duality-kara2-student), Nov 2026, 464 MB | [MIT](https://github.com/musetric/lab) | Apache-2.0 | Published: 6,564 tracks, all CC BY, CC0 or public domain. But see below | **Yes**, with a caveat |
| [anvuew's BS-RoFormer karaoke](https://huggingface.co/anvuew/karaoke_bs_roformer), Oct 2025, 204 MB | [MIT](https://github.com/ZFTurbo/Music-Source-Separation-Training) to run it | GPL-3.0 | "dataset by becruily", nothing more | Possible, second choice |
| UVR-MDX-NET Karaoke 2, 53 MB, [the one StemDeck uses](https://github.com/stemdeckapp/stemdeck/blob/main/docs/models.md) | [MIT](https://github.com/Anjok07/ultimatevocalremovergui) | **Not clear** | [Not documented](https://huggingface.co/musetric/uvr-mdxnet-kara2-onnx) | **Out** |
| becruily's [Mel-Band](https://huggingface.co/becruily/mel-band-roformer-karaoke) and [BS-RoFormer](https://huggingface.co/becruily/bs-roformer-karaoke) karaoke models, 1.7 GB and 204 MB | As for anvuew's | **None stated** | Not stated | **Out** |

**Why Karaoke 2 is out.** StemDeck lists it as MIT. Its maker is less clear:

- UVR's [README](https://github.com/Anjok07/ultimatevocalremovergui#license)
  says its MIT licence "covers the UVR code only" and not the models, and to
  "check each model's license".
- UVR's own
  [model catalogue](https://github.com/TRvlvr/application_data/blob/main/filelists/uvr6_model_catalog.json)
  names a licence for 29 of its 155 models. Karaoke 2 has none.
- The same README asks anyone using "UVR's code or models" to "honor the MIT
  license". That is where the MIT reading comes from.

**The caveat on Musetric's.** Its own weights are clearly licensed, and its
[training list](https://huggingface.co/musetric/mel-band-roformer-duality-kara2-student/blob/main/training-data.csv)
names every track. But it learned from two other models:

- It starts from
  [Duality](https://huggingface.co/Aname-Tommy/Mel-Band-Roformer_Duality)
  (Apache-2.0), itself built on
  [Kim's model](https://huggingface.co/KimberleyJSN/melbandroformer) (MIT).
  Their pages don't say what those were trained on.
- It learned the lead and backing split by copying Karaoke 2.

So it is about where SCNet is: a clear licence on the weights, and an open
question behind it. Fine for a free tool; not settled for a paid one. This is
not legal advice.

## What its maker measured

From the [model page](https://huggingface.co/musetric/mel-band-roformer-duality-kara2-student#evaluation),
not checked here. SDR is how far the wanted sound stands above everything wrong
in the result, so higher is better.

| Test | Lead | Backing |
|---|---|---|
| 18 full mixes | 6.2 dB | **1.9 dB** |
| 41 songs with voices only | 3.7 dB | **0.5 dB** |

The page says it "separates the backing weakly". At 0 dB, what is wrong is as
loud as the backing itself. That is a poor start for learning a harmony by ear.

## How it would fit

- **A step after separation**, run only when asked, say `--split-vocals`. It
  reads `vocals.wav` and writes a lead and a backing file beside it.
  `vocals.wav` stays.
- **The names need care.** `reaper_project.py` already puts "lead vocals" on the
  Vocals track and leaves "backing vocals" off the project on purpose, because
  "backing" usually means a mix without vocals. It would need a Backing Vocals
  track of its own.
- **`--my-part`** takes one word per part today. "backing vocals" has to become
  a part, and `vocals` should then mute both, as `guitar` does for two guitars.
- **Lyrics** should keep using the whole `vocals.wav`. A line that the split
  puts on the wrong side would otherwise go missing from the lyrics.
- **No new package is certain, but likely.** The model's code uses librosa and
  rotary-embedding-torch, which riffkit doesn't have. An ONNX copy exists, and
  onnxruntime already comes with faster-whisper.

## What still has to be measured

1. **Cost** without a graphics card: seconds for each minute of music, peak
   memory, disk.
2. **Leakage in dB**, on voices mixed at known levels: a
   [CC0 solo singer](https://commons.wikimedia.org/wiki/File:Twinkle_Twinkle_Little_Star_-_sung_with_full_lyrics.ogg)
   as the lead, and harmonies made from the same voice by shifting its pitch, at
   6 and 12 dB under it. Once with everything in the middle, once with the
   harmonies to the sides.
3. **The awkward cases:** a duet with a
   [second CC0 singer](https://commons.wikimedia.org/wiki/File:Kom_till_mig_p%C3%A5_l%C3%B6rdag_kv%C3%A4ll_-_Shanty_med_engelskt_omkv%C3%A4de_-_SMV_-_SVA_BB_5364_20.wav),
   a [public domain choir](https://commons.wikimedia.org/wiki/File:%22Eternal_Father_Strong_To_Save%22,_sung_by_the_USNA%27s_Midshipmen_Glee_Club.mp3),
   a doubled lead, and one voice alone, where the backing should come out silent.

Even done, this can't say much about real songs: made-up harmonies have no
breath, timing or reverb of their own, and a real vocals stem already has bleed.

## Recommendation

**Later: measure first, then decide.** There is one model whose licence allows
it, which wasn't so before November. But its maker's own figures for backing
vocals are weak, and backing vocals are the whole point. If the backing isn't
clearly above the lead that leaks into it, on the made-up mixes that should be
easiest, the answer is no.

**What I read:** every page linked here, on 2026-12-26. **What I ran:** nothing.
