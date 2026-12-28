# Splitting lead and backing vocals

Licences checked 2026-12-26; the one model whose licence allows it measured
2026-12-27. Riffkit gives one vocals stem; StemDeck splits it into lead and
backing. **On the made-up mixes that should be easiest, the backing comes out
11 to 16 dB above the lead that leaks into it, so the answer isn't no.** It
isn't yes either: no real song has been tried, and a duet isn't split at all.
Nothing was built.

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

## What was measured

`scripts/measure_backing_vocals.py` makes the mixes, runs Musetric's model in
PyTorch as its maker does (11-second windows, one every 8 seconds) and prints
the numbers below. It needs packages Riffkit doesn't have; its first lines say
what to install, apart from Riffkit. The model (464 MB) and the recordings go to
`~/.cache/riffkit-measure`, and each file has to match a pinned SHA-256.

**The licence**, read on 2026-12-27 on the
[model page](https://huggingface.co/musetric/mel-band-roformer-duality-kara2-student#license--citation):
"Apache-2.0, as Duality's weights it starts from. The split is distilled from
KARA 2, MIT, with credit to Ultimate Vocal Remover and its developers." The
code that runs it is [MIT](https://github.com/musetric/lab/blob/6daf2f3/license.md).
The caveat above stands: KARA 2's own maker is less clear about its licence.

**The mixes.** 27 seconds each, voices only, as `vocals.wav` would be.

- The lead is a [CC0 solo singer](https://commons.wikimedia.org/wiki/File:Twinkle_Twinkle_Little_Star_-_sung_with_full_lyrics.ogg).
- The harmonies are the same voice, a major third up and a fourth down, together
  6 or 12 dB under the lead. In the middle, or one fully left and one fully right.
- The duet's other voice is a
  [second CC0 singer](https://commons.wikimedia.org/wiki/File:Kom_till_mig_p%C3%A5_l%C3%B6rdag_kv%C3%A4ll_-_Shanty_med_engelskt_omkv%C3%A4de_-_SMV_-_SVA_BB_5364_20.wav)
  in another song; the choir is in the [public domain](https://commons.wikimedia.org/wiki/File:%22Eternal_Father_Strong_To_Save%22,_sung_by_the_USNA%27s_Midshipmen_Glee_Club.mp3).

**The method.** The model turns each frequency up or down from moment to moment.
The script applies the turns it chose for the mix to the lead alone and to the
harmonies alone. That gives exactly what each left in each stem.

**The mark**, set before the first run: on the two mixes at 6 dB, the backing has
to be at least 10 dB above the leaked lead, about twice as loud to the ear.

| Mix | Backing above leaked lead, in the mix | In the backing stem | Harmonies kept there | Harmonies left in the lead stem |
|---|---|---|---|---|
| 6 dB under, middle | -6 dB | **+11.2 dB** | -6.0 dB | -3.4 dB |
| 6 dB under, sides | -6 dB | **+16.0 dB** | -1.5 dB | -9.1 dB |
| 12 dB under, middle | -12 dB | +13.8 dB | -4.5 dB | -4.6 dB |
| 12 dB under, sides | -12 dB | +13.3 dB | -2.0 dB | -7.8 dB |
| 6 dB under, sides, over made-up instruments | -6 dB | +15.6 dB | -1.5 dB | -9.6 dB |

The last two columns are against the harmonies as they went in: 0 dB is all of
it, -6 dB is half.

- **The mark is met,** in the middle only just.
- **In the middle, about half of the harmony is lost.** It is still in the lead
  stem, so muting the backing doesn't remove it.
- **A duet isn't split.** Of two equally loud singers, both stay in the lead
  stem; the backing stem is 15 dB under the vocals and holds some of each.
- **A choir** goes mostly to the lead stem, with the backing 7 dB under it all.
- **A doubled lead and one voice alone** stay in the lead stem, as they should:
  the backing is 38 and 39 dB under the vocals.

**Cost**, on a Ryzen 7 5700U with no graphics card, busy with other work: 103 to
196 seconds for each minute of music with loading left out, so 7 to 13 minutes
for a 4-minute song, and 2.0 to 2.2 GB of memory. An idle computer should be
faster; that wasn't timed.

**What this can't say.** It is one singer, and 27 seconds of them. Made-up
harmonies start and end exactly with the lead and have no breath or reverb of
their own, and the pitch shifting may leave marks that give them away. A real
vocals stem already has bleed. Its maker's own test, on real recordings, found
far less: 0.5 to 1.9 dB (a different measure, which also counts what is missing).

## Recommendation

**Not a no. Listen to real songs before building anything.** The easiest mixes
passed, which was the test. The next step is by ear: three or four songs with
harmonies you know, from Riffkit's own `vocals.wav`, asking whether you could
learn the harmony from the backing stem. If not on most of them, the answer is
no. [Listening on real songs](#listening-on-real-songs) says how.

If it is ever built, say plainly that it doesn't split duets, and leave it off
unless asked: it takes minutes for each song.

## Listening on real songs

`scripts/split_backing_vocals.py` splits one song with the model measured above
and saves the two halves to listen to. It's a trial: Riffkit doesn't use it.

**1. Install what it needs,** once, apart from Riffkit (ffmpeg too, if you don't
have it):

```bash
python3 -m venv ~/.cache/riffkit-measure/venv
~/.cache/riffkit-measure/venv/bin/pip install torch numpy librosa einops \
    rotary-embedding-torch safetensors PyYAML
```

**2. Run it** in the riffkit folder, on the folder Riffkit made for the song, the
one with `vocals.wav` in it:

```bash
~/.cache/riffkit-measure/venv/bin/python scripts/split_backing_vocals.py ~/riffkit-projects/scnet-large/"My Song"
```

For a song Riffkit hasn't done, give the song file instead:

```bash
~/.cache/riffkit-measure/venv/bin/python scripts/split_backing_vocals.py ~/Music/"My Song.mp3"
```

Use the folder if there is one: Riffkit would split its `vocals.wav`, so that is
the fairer test. With a song file the model gets the whole mix, instruments too.

It first says how long it will take, 7 to 14 minutes for a 4-minute song, and
then how much is left. The first run also downloads the model (464 MB). It needs
about 3 GB of free memory, so close other programs.

**3. Listen to the two files:**

| You gave it | Where they are | Lead | Backing |
|---|---|---|---|
| A song folder | In that folder | `lead vocals (without backing vocals).wav` | `backing vocals.wav` |
| A song file | Beside the song | `My Song - lead vocals (without backing vocals).wav` | `My Song - backing vocals.wav` |

Nothing else in the folder changes. Riffkit leaves both files out of the REAPER
project, also when you run it on the song again. If a file with one of those
names is there already, the script stops: move or delete it first. Beside a song
file, move them away before you run Riffkit on that whole folder, or it takes
them for songs.

- **Harmony kept:** in the backing file, can you follow each harmony line from
  start to end? Then listen for it in the lead file. In the test above, half of a
  harmony in the middle of the stereo picture stayed there.
- **Lead leaking in:** how loud is the lead singer in the backing file? Faint is
  fine. If you follow the lead instead of the harmony, it isn't.
- **A duet:** two singers taking turns or equally loud will probably both be in
  the lead file, with little in the backing file. That is the known limit, so
  choose mostly songs with one lead and harmonies behind it.

**4. Fill this in** for three or four songs with harmonies you know:

| Song | Harmony kept (all, some, little) | Lead in the backing (none, faint, loud) | Duet? | Could you learn the harmony from it? |
|---|---|---|---|---|
| | | | | |
| | | | | |
| | | | | |
| | | | | |

Yes on most of them: worth building. No on most: the answer is no.

**What I read:** every page linked here, on 2026-12-26, and the model page and its
code again on 2026-12-27. **What I ran:** the script above, on 2026-12-27, the
cases a few at a time to save memory.
