<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/owencorpening/riffkit/main/brand/banner/riffkit-readme-1280x320-dark.png">
  <img src="https://raw.githubusercontent.com/owencorpening/riffkit/main/brand/banner/riffkit-readme-1280x320.png" alt="Riffkit: Turn any song into a practice project: stems you can mute, lyrics timed to the music." width="100%">
</picture>

# Riffkit

[![tests](https://img.shields.io/github/actions/workflow/status/owencorpening/riffkit/tests.yml?label=tests)](https://github.com/owencorpening/riffkit/actions/workflows/tests.yml) [![license](https://img.shields.io/github/license/owencorpening/riffkit)](https://github.com/owencorpening/riffkit/blob/main/LICENSE) [![status](https://img.shields.io/badge/status-early_release-orange)](https://github.com/owencorpening/riffkit)

Riffkit turns any song into a practice project for a guitarist or a band: the song split into stems you can mute, with the lyrics timed to the music, ready to open in REAPER.

Use it to learn songs by playing along: mute your own part, slow the song
down without changing its pitch, loop the hard bit, and read the words as
they are sung. One project per song. Have a whole concert instead? Riffkit
can split it into songs first (beta).

**Early release.** Expect rough edges.

* **Platforms:** tested on Linux. Windows support is in progress. On Windows and
  macOS, automatic checks cover installing with uv, `riffkit --help`,
  `riffkit doctor`, `riffkit setup-reaper`, upgrading and uninstalling. Nobody
  has used Riffkit on a Mac.
* **Stem splitting is for non-commercial use.** Riffkit downloads the
  model weights to your computer the first time you split a song; they
  aren't part of this repository. The optional Demucs weights are for
  research and personal use only, and the default SCNet weights, though
  MIT-licensed, were trained on a dataset released for research use. See
  [THIRD_PARTY.md](https://github.com/owencorpening/riffkit/blob/main/THIRD_PARTY.md).

> **Use it only on audio you have the right to use.** Riffkit works on
> your own files. This repository contains code only: no recordings,
> stems, transcripts or projects made from anyone else's music.

***

### Quick start

**1. Install Riffkit** with [uv](https://docs.astral.sh/uv/), which gives it its
own environment and gets Python 3.13 for it if you don't have that. If you don't
have uv:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

On Windows, in PowerShell:
`powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`.
Open a new terminal, then:

```bash
uv tool install --python 3.13 git+https://github.com/owencorpening/riffkit
```

Then check the computer:

```bash
riffkit doctor
```

- **You also need ffmpeg**, which isn't part of this install. `riffkit doctor`
  says if it is missing and how to get it. On Debian and Ubuntu:
  `sudo apt install ffmpeg`.
- **You need git** for this command. Without it, use the installer below.
- **It downloads about 420 MB** on Linux, with PyTorch's CPU-only build. The models
  come later, the first time you separate or transcribe a song.
- **Update:** `uv tool upgrade riffkit`, then `riffkit setup-reaper` for the new pages.
- **Uninstall:** `riffkit remove-menu` if you added it to the menu, then
  `uv tool uninstall riffkit`. Your projects stay, and so do the downloaded
  models (in `~/.cache`) and the files in REAPER's folder.

**2. Install REAPER**, to open the projects, from
[reaper.fm/download.php](https://www.reaper.fm/download.php) (Windows,
macOS or Linux). The full program is free to evaluate for 60 days; see
the REAPER site for licensing after that. Riffkit itself doesn't need
REAPER to run.

<details>
<summary><b>Other ways to install: the installer, pipx, or for an NVIDIA GPU</b></summary>

**The installer** also gets ffmpeg, and doesn't need git. On Linux, in a terminal:

```bash
wget -qO- https://raw.githubusercontent.com/owencorpening/riffkit/main/install.sh | sh
```

On Windows (in progress), in PowerShell:

```powershell
irm https://raw.githubusercontent.com/owencorpening/riffkit/main/install.ps1 | iex
```

The installer checks for Python (3.10 to 3.14), pipx, ffmpeg and REAPER,
and says what is missing and how to get it. It can get pipx and ffmpeg for
you: it shows the commands and asks first (on Linux they use `sudo`). Then
it installs Riffkit with PyTorch's CPU-only build and checks that it
starts. Run it again to update or repair Riffkit. The models aren't part of
the install; they download the first time you separate or transcribe a song.

**With pipx**, by hand, you need **Python 3.10 to 3.14**, **ffmpeg** (with ffprobe) and
**[pipx](https://pipx.pypa.io/)**, which gives Riffkit its own environment
and puts a `riffkit` command on your PATH. The usual install runs on the
processor. On Linux and Windows it gets PyTorch's CPU-only build, which
leaves out several GB of NVIDIA libraries:

```bash
pipx install https://github.com/owencorpening/riffkit/archive/main.zip --pip-args="--index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple"
```

On a Mac, leave out `--pip-args`. The normal build can use Apple Silicon's
GPU (MPS), but Riffkit hasn't been tried on it:

```bash
pipx install https://github.com/owencorpening/riffkit/archive/main.zip
```

**With an NVIDIA GPU** (Linux or Windows), install the CUDA build instead.
It is a much bigger download, and needs a recent NVIDIA driver (one that
supports CUDA 13.2). It should split songs faster than the processor, but nobody
has [measured that yet](https://github.com/owencorpening/riffkit/blob/main/docs/devices.md).

With uv 0.11.29 or newer. The install was tried on Linux, but not on a computer
with an NVIDIA GPU:

```bash
uv tool install --force --python 3.13 --no-sources --torch-backend cu132 git+https://github.com/owencorpening/riffkit
```

To update it, run that again with `--upgrade`, not `uv tool upgrade`: uv doesn't
remember `--torch-backend`. To go back to the CPU build, run the usual command
with `--force`.

With pipx:

```bash
pipx install https://github.com/owencorpening/riffkit/archive/main.zip --pip-args="--index-url https://download.pytorch.org/whl/cu132 --extra-index-url https://pypi.org/simple"
```

To switch builds later with pipx, run the other command with `--force` after
`pipx install`. pipx remembers the `--pip-args` for `pipx upgrade`.

**Which one do you have?** `riffkit doctor` (step 3) prints a PyTorch line:
- `2.15.0+cpu (CPU build)`: the processor-only build.
- `… (CUDA 13.2 build)`: the GPU build.
- On a Mac, `macOS build`.

If you have the CPU build on a computer with an NVIDIA GPU, it gives the
command to switch.

No pipx yet? Install it first: `sudo apt install pipx` (Debian, Ubuntu),
`brew install pipx` (macOS) or `py -m pip install --user pipx` (Windows),
then `pipx ensurepath` and open a new terminal.

</details>

**3. Check the computer again**, now with REAPER:

```bash
riffkit doctor
```

This checks:
- Python, ffmpeg, ffprobe and REAPER
- free memory (it warns under 4 GB)
- which PyTorch build you have, and the GPU
- on Windows, the Visual C++ Redistributable (PyTorch won't load without
  it) and a *shared* FFmpeg build (torchcodec needs FFmpeg's DLLs)

It prints a one-line fix for anything missing. A GPU is optional; without
one Riffkit uses the processor.

**4. Set up REAPER's karaoke screen and phone remote** (once):

```bash
riffkit setup-reaper
```

This also adds two actions to use Riffkit
[from inside REAPER](#from-inside-reaper). It copies `karaoke.html` and
`remote.html` into REAPER's web root, then prints the two addresses to open:
- the karaoke page, on a TV or second screen
- the remote, on a phone on the same Wi-Fi

Both follow the project that is open in REAPER, so you open them once. On the
phone, **Previous song** and **Next song** switch between open project tabs.
If the project has regions, the phone shows a button for each: tap **Chorus** to
loop it from its start. Riffkit suggests regions named A, B and so on
(see [Sections](#sections)); in REAPER you can rename them, or select a time and
press Shift+R to add one.
The phone can also loop a lyric line and slow it down to 25%, or start slow and
go up a step each time the loop comes round (**Speed up each pass**). How 25%
to 45% sounds hasn't been checked by ear yet.
Run `riffkit setup-reaper` again after updating Riffkit, to get the new pages.

If REAPER's web interface isn't turned on yet, it says how. Details are
in [karaoke-display/README.md](https://github.com/owencorpening/riffkit/blob/main/karaoke-display/README.md).

**A song to a REAPER project** (the usual case; no concert needed):

```bash
riffkit "My Song.wav" --output ~/riffkit-projects
```

Then open `~/riffkit-projects/scnet-large/My Song/My Song.RPP` in REAPER.
Input can be WAV, MP3, FLAC, M4A or Opus.

Every stem plays, and only the original mix is muted. To open the project
with the part you play muted too, name it: see
[Muting your own part](#muting-your-own-part).

**Several songs, or a folder of them:**

```bash
riffkit "Song 1.mp3" "Song 2.mp3" --output ~/riffkit-projects
riffkit ~/Music/setlist --output ~/riffkit-projects
```

Each song gets its own folder and its own project, one after the other. If
one fails, the rest still run; a summary at the end says what worked, and the
exit code is 1 if anything failed. A folder means the audio files directly in
it, in name order. Two songs with the same file name are kept apart: the
second goes in a folder called `Song (2)`. Options about one song (`--title`,
`--artist`, `--lyrics-offset`, `--stems` and the concert options) are refused
with several.

#### From a page in your browser

```bash
riffkit app
```

This opens a page where you drop one or more songs, or choose them. Pick the
folder for the projects, the part you play and whether you want lyrics, then
**Make projects**. The page shows what each song is at and any error, and
**Open in REAPER** opens a finished project. It runs the same code as the
command, so the results are the same.

* **From the applications menu, on Linux.** `riffkit setup-menu` adds Riffkit
  to your menu, so you never need the terminal again. `riffkit remove-menu`
  takes it out. If it can't start, a notification says why. If you move or
  reinstall Riffkit, run `riffkit setup-menu` again.
* **You can close the page and come back:** the run carries on. Choose Riffkit
  in the menu again, or type `riffkit app` again, to get the page back. If you
  started it in a terminal, keep that window open.
* **Stop** ends the run and keeps the songs that were finished. **Quit
  Riffkit** ends Riffkit itself, and asks first if a song is being made.
* **A copy of each song is kept** in `Original songs` in the projects folder,
  because a browser doesn't tell Riffkit where the file came from and the
  project plays the original. For the same reason a `.lrc` file beside the
  song isn't seen; use the command for that.
* **Only this computer can use it.** It listens on 127.0.0.1, and other
  websites can't start or read anything. On Linux, other users of the same
  computer are refused too.
* **What it leaves out:** the other options of the command (stem model, device, stems
  you already have, pitch shift, MIDI tracks, title and artist, splitting a
  concert).

Tried on Linux in Chromium, not yet on Windows or macOS. The menu entry is
for Linux only; [what Windows would take](https://github.com/owencorpening/riffkit/blob/main/docs/windows-start-menu.md).

#### From inside REAPER

`riffkit setup-reaper` puts two scripts in REAPER's Scripts folder: *Riffkit -
make practice projects* and *Riffkit - add stems to this project*. Load each
once: **Actions > Show action list > New action > Load ReaScript**. Then run
them from the action list.

**A new project for each song** (*make practice projects*):

1. Add songs, or drop songs or a folder on its window. With the free
   js_ReaScriptAPI extension (from ReaPack) you can pick several files at once.
2. Press **Make projects**. Riffkit runs in the background, the window shows
   which song it is on, and you can keep working.
3. Each finished project opens in a new tab. The one you're in isn't changed.
   If REAPER is playing or recording, they open when you stop.

To have your own part muted in these projects, set it once in Riffkit's
settings file (see [Muting your own part](#muting-your-own-part)).

**A song in the project you have open** (*add stems to this project*):

1. Choose a song, or drop it on the window. To add a song Riffkit has done
   already without splitting it again, choose its `.RPP` instead.
2. Press the button that says **At the edit cursor** to switch to **At the start**,
   and back.
3. Press **Add stems**. When Riffkit is done, the stems, lyrics, chords, click and
   original mix are added after your last track, and a message says what was added.
   If REAPER is playing or recording, that happens when you stop.

* **Your own tracks, tempo and markers stay as they are.** One Undo takes the new
  tracks out. For the same reason the song's sections, its tempo grid and the
  count-in aren't added.
* **Names:** if you have a Vocals track already, the new one is Vocals 2, and the
  phone remote has a mute button for each. The click is always Click 2 or higher.
* **Files:** they go in a `Riffkit` folder beside your project, or in your folder for
  projects if yours isn't saved yet; the message says where. Keep them there.
* **The TV page and the phone** show the lyrics and chords of the song at the play
  position, and nothing between songs. They show an added song where you added it: if
  you move its tracks later, take them out and add the song again there. If you delete
  its tracks, or undo, it goes from the pages too. For a project to have more than
  about 40 added songs on the pages, their titles have to be short.

From a terminal, for a project that is saved and not open:

```bash
riffkit song.mp3 --add-to ~/gigs/Gig.RPP --at 1:30
```

`--at` also takes `start`, or `cursor`: the edit cursor when the project was last
saved, which is the default. Instead of a song file you can give the folder of a song
Riffkit has done already. A copy of the project as it was is kept beside it.

Both tried in REAPER 7.45 on Linux. Not tried on Windows yet.

**A concert, split by pauses (beta):** see
[what works and what can go wrong](#concert-splitting-is-beta).

```bash
riffkit concert.mp3 --split-concert --output ~/riffkit-songs
```

**A concert, split by its setlist (beta)**, with a transcript of the concert to
keep each title on the right song:

```bash
riffkit transcribe concert.mp3 concert.json
riffkit concert.mp3 --split-concert --setlist-mode \
    --song-list setlist.txt --transcript concert.json --output ~/riffkit-songs
```

The transcript takes a bit over half as long as the concert, and Riffkit says about how
long before it starts. The first time, it also downloads a model of about 480 MB. If it
stops, or you stop it with Ctrl+C, run the same command again: it goes on after the last
10-minute piece it finished. `concert.json` is written once everything is done.

The printed boundaries list marks each song `ok` or `CHECK`. Listen to
the `CHECK` ones first, then the others. Correct any time in the written
`boundaries.txt`, and re-cut without detection:

```bash
riffkit concert.mp3 --split-concert \
    --boundaries ~/riffkit-songs/concert_songs/boundaries.txt --output ~/riffkit-songs
```

The songs are FLAC files: the same sound as WAV, sample for sample, in less space.
They have the sample rate of the recording, and 24 bits if it has more than 16,
otherwise 16. For WAV, add `--format wav`. That goes for MP3 concerts too: their
songs are FLAC now, which is bigger than MP3 but isn't compressed a second time.

Then run each song file through the song command above to get one
REAPER project per song.

**Songs you split before, from WAV to FLAC:**

```bash
riffkit compress ~/Music/riffkit            # only lists them
riffkit compress ~/Music/riffkit --apply
```

It takes only songs that splitting made (the ones in a folder's `segments.json`), and
deletes a WAV only after its FLAC was decoded and gave the same samples. It leaves
alone any file that is open, changed in the last 10 minutes, or played by a REAPER
project in that folder, so you can run it during `riffkit batch`. A project *outside*
the folder that plays one of these WAVs will ask for it: give it the FLAC.

**From source** (to change Riffkit):

```bash
git clone https://github.com/owencorpening/riffkit
cd riffkit
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python riffkit.py doctor
```

In a clone, `.venv/bin/python riffkit.py` works anywhere `riffkit` is shown.

### What it does

There are two ways in. Most of the time you start with a song file. If
you have a whole concert recording, Riffkit splits it into song files
first, and each song then goes through the same steps.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/owencorpening/riffkit/main/docs/images/riffkit-how-it-works-1600x820-dark.png">
  <img alt="How Riffkit works: start with a song file, or a concert split into songs; separate vocals, drums, bass and other stems; open one REAPER project per song with the lyrics timed, and your part muted if you name it with --my-part." src="https://raw.githubusercontent.com/owencorpening/riffkit/main/docs/images/riffkit-how-it-works-1600x820.png">
</picture>

```
song file ──────────────────────────┐
                                    ▼
concert ──► split into songs ──► each song ──► stems ──► REAPER project
         (optional, beta)                     (vocals,   (one per song:
                                               drums,     stems + original
                                               bass,      mix + Lyrics)
                                               other)
```

**Starting from a song:**

1. **Stem separation:** SCNet-large (the default) splits the song into
   four stems, as WAV files: vocals, drums, bass, and **other**. *Other* is
   everything that isn't vocals, drums or bass: in most rock songs that
   means the guitar, plus any keyboards, horn or string sections, and other
   instruments. `--stem-model scnet` is the faster, smaller SCNet. The
   model weights download once, on first use, and are checked against a
   pinned SHA-256 (see [THIRD_PARTY.md](https://github.com/owencorpening/riffkit/blob/main/THIRD_PARTY.md)). The Demucs models
   (`htdemucs`, `htdemucs_ft`, and `htdemucs_6s`, which also splits out
   guitar and piano onto their own Guitar and Keys tracks) are still
   available with `--stem-model`, but their weights are for research and
   personal use only (their license isn't clear, and their author says he
   can't grant one), so splitting with them is for non-commercial use. Riffkit says so when you pick one. Already have
   stems from another service? Skip this step with `--stems` (see
   [Stems you already have](#stems-you-already-have)).
2. **Lyrics:** looked up when possible, heard otherwise (see
   [Where lyrics come from](#where-lyrics-come-from)). Heard lyrics come
   from Whisper transcribing the vocals stem; the transcript is cleaned
   up (long lines split, invented text over silent stretches dropped,
   each line moved to where the voice comes in).
3. **Beats and bars:** saved as `beats.json`, and REAPER's grid follows them
   (see [Beats and bars](#beats-and-bars)).
4. **Chords:** saved as `chords.json`, a draft (see [Chords](#chords)).
5. **Sections:** the song's parts, suggested as regions (see [Sections](#sections)).
6. **REAPER project:** one `.RPP` **for each song**, with Vocals, Drums,
   Bass and Other on their own tracks (plus Guitar and Keys when there are
   such stems), the original mix on a muted track, and the lyrics and the
   [chords](#chords) on tracks of their own. With `--my-part`, the stem you play is muted too, and with
   `--midi` the notes come along as [MIDI tracks](#the-notes-as-midi). Open it
   and play.

**Starting from a concert (beta)** (only if you don't already have song files):
Riffkit cuts the recording into one file per song, then each song goes
through steps 1 to 5 and gets its own project. Three ways to find where
songs start and end:

* **Pause detection:** songs separated by silence.
* **Setlist mode:** give it the setlist and it finds one boundary per
  song, even where the band barely pauses. Uses a Whisper transcript of
  the concert to keep each title on the right song.
* **Your own marks:** a boundaries file with a start and end per song,
  for example from markers you placed in REAPER. No detection at all.

#### Concert splitting is beta

It stays beta until issues
[#5](https://github.com/owencorpening/riffkit/issues/5),
[#6](https://github.com/owencorpening/riffkit/issues/6) and
[#7](https://github.com/owencorpening/riffkit/issues/7) are closed. What finished means is in
[docs/DONE_CRITERIA.md](https://github.com/owencorpening/riffkit/blob/main/docs/DONE_CRITERIA.md).

**What works:**

* **Pause detection**, when there is near-silence between songs (by
  default, 8 seconds or more below -35 dB). Crowd noise can hide the pauses.
* **Setlist mode with a Whisper transcript**, tested on one concert (see
  [What to expect](#what-to-expect)).
* **A boundaries file**, which cuts exactly where you say.

**What can go wrong:** in a gapless show, where songs run into each other,
Riffkit can miss where a song starts or ends. Pause detection can't separate
songs with no pause between them. Setlist mode can, but may be seconds off.
Without a transcript it can put titles on the wrong songs, so it marks every
song `CHECK`. Listen to the start and end of every file, and fix any that are
wrong in a boundaries file.

### Many concerts overnight

`riffkit batch` (beta) takes a text file with one concert on YouTube per line and
makes a folder of song files for each. It needs
[yt-dlp](https://github.com/yt-dlp/yt-dlp/wiki/Installation), and it is only for
recordings [you have the right to use](#usage-and-rights).

```
https://www.youtube.com/watch?v=VIDEO-ID-1
https://www.youtube.com/watch?v=VIDEO-ID-2 | Grateful Dead | 1969-09-29
```

Put the list in `~/Music/riffkit`, and start it from that folder:

```bash
nohup riffkit batch list.txt > ~/Music/riffkit/batch.log 2>&1 &
```

In the morning, `~/Music/riffkit/shows.log` has a line for each show: `ok`,
`fell back` or `failed`, and why. The songs are in `~/Music/riffkit/<artist> <date>/`.

* **Artist and date** come from the line, or else from the video's title and
  description. Riffkit doesn't guess: if the video isn't clear, the log says
  `needs artist/date` and the show is split by its pauses only, in a folder with
  the video's title. Add them to the line and run it again to get a better split.
* **The setlist** comes from MusicBrainz (see [Setlist files](#setlist-files)), or
  else from the video's description if it lists the songs. The log says which. With
  neither, or if setlist mode fails, the show is split by its pauses.
* **Stopping:** `pkill -f "riffkit.* batch"` stops it. The same command goes on where it
  was, skips finished shows and tries failed ones again. To have a show done
  again, delete its folder.
* **Time and space:** about half the length of each concert on a CPU. The songs are
  FLAC files, at most about 10 MB a minute and usually much less; `--format wav`
  makes WAV files. The download, setlist and transcript of each
  show stay in `~/Music/riffkit/_work/`, so that you can cut it again after
  changing a time; delete them when you no longer need them.
* **Listen to the start and end of each file:** [splitting is beta](#concert-splitting-is-beta).
  Keep the computer from going to sleep, or it stops until you wake it.

### Muting your own part

```bash
riffkit "My Song.mp3" --my-part bass
```

The project opens with that stem muted and the others playing. Press **M** on
the track, or tap its button on the phone remote, to hear it again. Without
the option, every stem plays.

* **Parts:** `vocals`, `drums`, `bass` and `other`. Name more than one with a
  comma: `--my-part bass,vocals`.
* **Guitar and piano:** the default model doesn't separate them; they're in
  `other`, with everything else that isn't vocals, drums or bass. Riffkit says
  so and stops before the slow separation. `--stem-model htdemucs_6s` makes
  both (its weights are for research and personal use only, see
  [THIRD_PARTY.md](https://github.com/owencorpening/riffkit/blob/main/THIRD_PARTY.md)), and so may stems from another service.
* **Two guitars:** with [stems you already have](#stems-you-already-have),
  `guitar` mutes every guitar track and `guitar 2` only the second.

To set it once, for every song and for runs from inside REAPER, put this line
in a text file called `config.yaml` in Riffkit's settings folder:

```yaml
my_part: bass
```

| System | File |
| --- | --- |
| Linux | `~/.config/riffkit/config.yaml` |
| macOS | `~/Library/Application Support/riffkit/config.yaml` |
| Windows | `%APPDATA%\riffkit\config.yaml` |

`--my-part` on the command line wins over the file, and `--my-part none`
leaves it out for one run. It is the only setting in that file for now
([config.example.yaml](https://github.com/owencorpening/riffkit/blob/main/config.example.yaml)).

### The notes as MIDI

```bash
riffkit "My Song.mp3" --midi
riffkit "My Song.mp3" --stems ~/Downloads/my-song-stems --midi
```

Riffkit listens to the vocals, bass and guitar stems and puts the notes it
hears in the project, each on a track right under its stem: **Vocals MIDI**,
**Bass MIDI**, **Guitar MIDI** (and **Guitar 2 MIDI**). They start with the
stem and line up with it. Double-click the item to see and edit the notes.

**It is a draft, to correct by ear.** Expect wrong, missing and extra notes,
and more of them when the stem has other instruments bleeding in. Bends and
slides become plain notes, and notes shorter than about 0.13 s are left out. On test
tones the pitches were right and notes started within 0.05 s, but the lowest
notes of a bass guitar were up to 0.08 s off. How right it is on real songs
hasn't been measured.

* **No sound of its own:** the tracks are silent until you put an instrument on
  one (its **FX** button, for example ReaSynth). Your project sounds as before.
* **Guitar needs a guitar stem.** The default model makes none: the guitar is in
  `other`, with everything else there, so you get vocals and bass, and Riffkit
  says so. Use stems from another service, or `--stem-model htdemucs_6s` (its
  weights are for research and personal use only).
* **Pitch shift:** `--shift-pitch` and `riffkit shift-pitch` move the MIDI too,
  through the item's pitch setting, so it plays in the song's new key; the MIDI
  editor still shows the notes as recorded. MIDI moves by whole semitones, so
  after a shift of 1.3 it is 1 higher. With a shift of a half (0.5) the two
  can't agree.
* **Tempo:** the notes stay on the audio if you change the project's tempo.
* **Running Riffkit on the song again** writes the project again, without your
  corrections. Save it under another name first.
* **Time:** about 3 seconds for each minute of music, for vocals and bass
  together, on the computer under [Tested on](#tested-on). The model (0.2 MB) downloads
  the first time.

The notes are found by Spotify's [Basic Pitch](https://github.com/spotify/basic-pitch)
model.

### Beats and bars

Each run listens to the original mix, finds the beats and the first beat of
each bar, and saves them beside the lyrics as `beats.json`. **REAPER's grid
follows them:** bar 1 starts on the first downbeat, and the bar lines and
REAPER's metronome stay with the song when it drifts.

* **Click track:** a click on every beat, louder on the first beat of a bar. It is
  muted when the project opens. Unmute it in REAPER, or tap **Click** on the phone
  remote. It stays on the beat when you slow the song down.
* **Count-in:** one bar of clicks before playback starts, off when the project opens.
  Tap **Count-in** on the phone remote, or REAPER's metronome button: in these
  projects the metronome only counts in. The song, lyrics and loops keep their times.
  A loop is counted in once, before its first pass. If the song begins with part of
  a bar, playing from the very start counts only the beats of that part.

* **Nothing moves:** stems, lyrics and MIDI notes stay at the same times. Music
  before the first downbeat is kept, in bars numbered 0 and below.
* **Few tempo changes:** a new tempo is written only where a steady one would
  put a bar line more than 25 ms from its downbeat. A steady song has one tempo.
* **With no steady beat,** or no `beats.json`, the project opens at 120 BPM in 4/4,
  with no Click track or count-in, and Riffkit says so.
* **A beat is written as a quarter note,** so a song in 6/8 can show as 2/4 or 6/4.
* **To correct it:** change the times in `beats.json`, then run Riffkit on the song
  again. That writes the project again, so save your own changes to it under
  another name first.

```json
{"version": 1, "steady": true, "beats": [{"time": 0.52, "beat": 1}, {"time": 1.03, "beat": 2}]}
```

Times are seconds from the start of the song, and beat 1 is the first of a bar.
With no steady beat, `steady` is `false` and the list is empty.

* **How right it is:** on songs made in code, every bar was within 50 ms. On
  real songs it hasn't been measured. You can check one with
  `scripts/score_beats.py` ([how](https://github.com/owencorpening/riffkit/blob/main/docs/TESTING.md#marking-a-songs-bars)).
* **Running Riffkit on the song again** keeps the `beats.json` that is there, in
  case you corrected it. Delete it to find the beats again.
* **To skip it:** `--no-beats`. If it fails, the project is finished without it.
* **Time:** about 10 seconds for a 4-minute song on the computer under
  [Tested on](#tested-on). The model (8 MB) downloads the first time.

The beats are found by [Beat This!](https://github.com/CPJKU/beat_this), a model
from Johannes Kepler University Linz.

### Chords

Each run listens to the stems without the vocals and the drums, and saves the
chords beside the lyrics as `chords.json`. **They are a draft to correct by
ear.** You see them in three places:

* **In REAPER,** on a Chords track under the lyrics, one text item for each chord.
* **On the TV page,** the current chord and the next one, above the lyrics.
* **On the phone remote,** the current chord.

Run `riffkit setup-reaper` again to get the new pages, and run Riffkit on a song
again to add its chords.

```json
{"version": 1, "chords": [{"start": 0.0, "end": 2.1, "name": "F#m"}, {"start": 2.1, "end": 4.0, "name": "N"}]}
```

Times are seconds from the start of the song. `N` is no chord, or one Riffkit
can't tell.

* **How right they are:** on songs made in code, in all 12 keys, the right chord
  for 92% of the time
  ([how it was measured](https://github.com/owencorpening/riffkit/blob/main/docs/evaluations/chords.md)).
  Real songs are harder and haven't been measured. You can check one with
  `scripts/score_chords.py`
  ([how](https://github.com/owencorpening/riffkit/blob/main/docs/TESTING.md#typing-a-songs-chords)).
* **Major, minor and seventh chords only.** Cmaj7 shows as C and Am7 as Am. A
  power chord has no third to hear, so it is `N`.
* **Shifted songs:** `--shift-pitch` and `riffkit shift-pitch` move the names in
  the project and on the pages too, by whole semitones, so you see what you
  play. For less than half a semitone they stay. The names in `chords.json` are
  always as recorded. A song off A=440 is handled.
* **Changes land on the beat** when the song has a `beats.json`.
* **To correct a wrong one:** `riffkit edit-chords`
  ([below](#fixing-wrong-chords)).
* **Running Riffkit on the song again** keeps the chords that are there, corrected
  or not. To find them again and lose your corrections, add `--redo-chords`.
* **To skip it:** `--no-chords`. If it fails, the project is finished without it.

### Sections

New projects open with regions for the parts of the song, named A, B, C and so on.
**They are a suggestion:** expect some parts split in two, and some edges missing.
Parts with the same letter sound alike. Riffkit can't know which is the verse and
which the chorus, so it doesn't say; double-click a region's name in REAPER to give
it one. The phone shows a button for each.

* **Where a part starts:** where somebody's role changes: a verse turns into a solo, a new
  verse starts, or the drums stop. Chords that only go round again don't start one.
* **How it finds them:** from changes in the sound, music that comes back, the singing or
  the drums starting or stopping, and the lyric lines. An edge lands on the first beat of a bar when the song has
  a `beats.json`.
* **How right they are:** not measured on real songs yet. You can check one with
  `scripts/score_sections.py`
  ([how](https://github.com/owencorpening/riffkit/blob/main/docs/TESTING.md#marking-a-songs-parts)).
  Slow songs whose chords take long to come round, such as a slow 12-bar blues, can
  still get too many ([what is known](https://github.com/owencorpening/riffkit/blob/main/docs/evaluations/sections.md)).
* **When nothing is clear,** the project has no regions, and Riffkit says so.
* **Running Riffkit on the song again** keeps the regions and markers saved in the
  project, with your names and times. To have regions suggested again, delete them in
  REAPER and save the project first. The rest of the project is still written again.
* **To skip it:** `--no-sections`. Regions that are there already stay.

### Stems you already have

If you already split the song with Moises, LALAL.AI, Music.AI or an
earlier Riffkit run, point `--stems` at that folder and Riffkit skips
separation. The song file is still the original mix: it goes on the
Original track and is used for the lyrics lookup.

```bash
riffkit "My Song.mp3" --stems ~/Downloads/my-song-stems
```

Riffkit puts each file on a track by the stem word nearest the end of its
name, so `My Song - vocals.wav`, `my_song_vocals.mp3` and `vocals.wav` all
land on Vocals, and a word in the song's title doesn't count.

| Track | File names with |
| --- | --- |
| Vocals | vocals, vocal, vox, voice |
| Drums | drums, drum, percussion |
| Bass | bass, bass guitar |
| Guitar | guitar, gtr (electric, acoustic, rhythm, lead guitar) |
| Keys | keys, keyboard, piano, synth, synthesizer, organ |
| Other | other, melody |

Several files for one track each get their own, in name order: a rhythm
and a lead guitar become **Guitar** and **Guitar 2**. A track with no file
isn't added. Files that are a mix without the vocals (`no_vocals`,
`instrumental`, `accompaniment`, `backing`, `karaoke`) and the original
mix are skipped, never put on Vocals; Riffkit lists each skipped file and
why.

Riffkit writes into that folder only what it would write next to its own
stems: the `.RPP` project, the beats (`beats.json`), the
chords (`chords.json`), the lyrics files (`lyrics.json`, and
`lyrics_heard.json` for word timing) and, when the song isn't a format
REAPER reads directly, `original.wav`. `--output` isn't used, and
`--stems` can't be combined with concert splitting.

### Where lyrics come from

Riffkit takes the first of these that works:

1. **A `.lrc` file next to the song** with the same name, such as
   `My Song.lrc` beside `My Song.opus`. Use this for your own timed lyrics.
2. **[LRCLIB](https://lrclib.net)**, a free, community-built library of
   timed lyrics. Riffkit makes one lookup by artist, title and the song's
   length, and uses the result only if it has timed lyrics and its length
   is within 2 seconds of your file's. The result is saved as a `.lrc`
   next to the song, so it is never looked up twice.
3. **Hearing them:** Whisper transcribes the vocals stem. This works with
   any song but gets many words wrong, especially on live recordings.

Artist and title come from the file's tags, or give them yourself:

```bash
.venv/bin/python riffkit.py "Song.opus" --artist "Some Band" --title "Some Song"
```

Timed lyrics are made for one copy of a recording, and another upload of
the same song can start a little earlier or later. So for lyrics from a
`.lrc` file or LRCLIB, Riffkit measures where the voice comes in on the
vocals stem and shifts every line to match (it prints the amount, and
leaves the lyrics alone when they already line up or the lines disagree).

Those lyrics have a time for each line only, so Riffkit also hears the
vocals stem and gives each word the time it was heard. Words Whisper
missed are spaced out between the ones it caught. This lets the karaoke
display light up the words one by one, and takes about as long as hearing
the lyrics would. Riffkit prints how many words got a heard time.

It also ends each line with its last word, where Whisper heard that word.
Otherwise a line lasts until the next one starts, and looping it on the
phone plays the pause between them too.

Other options: `--lyrics-from auto|lrc|lrclib|hear` picks one source
(default `auto`, the order above), `--lyrics-offset 0.3` sets the shift
yourself instead (later by 0.3 seconds; negative is earlier; `0` turns the
automatic shift off), `--no-word-times` keeps line times only, each line
lasting until the next (no hearing, so it is faster), and `--no-lyrics` skips lyrics. Riffkit prints which
source it used.

**Lyrics are for your own use.** Riffkit fetches lyrics only for the
person running it, on their own machine, and never ships or publishes
them. Thanks to LRCLIB and its contributors for the timed lyrics.

### Matching your guitar's tuning

Some songs were recorded a little off A=440, or on guitars tuned down. Each
run measures the song (from the stems, without drums and vocals) and says how
far off it is and how sure it is:

```
Tuning: this recording is about 30 cents flat of A=440 (fairly sure).
```

It also guesses the key, or says that it can't tell:

```
Key: probably G major (fairly sure; E minor is close). Check it by ear.
Key: not sure, so no guess (A major and E major fit about equally well).
```

Nothing is shifted unless you ask. To make the project match your guitar,
give Riffkit the song's folder:

```bash
riffkit shift-pitch ~/riffkit-projects/scnet-large/"My Song" a440   # correct the measured offset
riffkit shift-pitch ~/riffkit-projects/scnet-large/"My Song" 1      # one semitone up
riffkit shift-pitch ~/riffkit-projects/scnet-large/"My Song" to G   # play it in G
riffkit shift-pitch ~/riffkit-projects/scnet-large/"My Song" 0      # back to as recorded
```

Fractions work too (`-0.5`), up to 12 semitones either way. If you already
know the shift you want, `--shift-pitch 1` or `--shift-pitch a440` sets it
when the project is made.

* **What it can't tell:** a song played a half step down sounds the same as
  that song in another key at A=440. Riffkit measures the distance to the
  *nearest* semitone, so it never says the guitar was tuned down. If you know
  it was, use `1`.
* **The key is a guess: check it by ear.** Play the home note or chord along
  with the end of a verse. On 240 chord loops made in all 24 keys it was right
  173 times, wrong 10 and declined 57; the 87 times it said "fairly sure" it was
  right. Real songs are harder, and only one short recording has been tried
  ([how it was measured](https://github.com/owencorpening/riffkit/blob/main/docs/evaluations/key.md)).
* **Playing it in another key:** `to G` finds the shortest way there, up or
  down, says how many semitones that is, and corrects the tuning too, so G is
  the G of a guitar at A=440. It always counts from the recording, not from the
  last shift. A minor song stays minor: `to G` takes E minor to G minor. If the
  guess is wrong or missing, say the key yourself: `to G --from Em`.
* **What is shifted:** the stems and the original mix, when REAPER plays them,
  and [MIDI tracks](#the-notes-as-midi), by whole semitones.
  Drums, lyrics, your own recordings and the stem files don't change, so
  nothing is separated again. Slowing the song down still works.
* **Close the project in REAPER first.** If it's open, saving it there undoes
  the shift.
* **How good it is:** within 1.5 cents on sounds made for the tests. It hasn't
  been checked on real recordings yet.

### Fixing wrong lyrics

Whisper gets words wrong, most of all on live recordings. To correct a
line before it shows on the TV, give Riffkit the song's folder (the one
with its `.RPP`):

```bash
riffkit edit-lyrics ~/riffkit-projects/scnet-large/"My Song"
```

This writes `lyrics_edit.txt` there, one line of lyrics per row with the
time it starts:

```
[00:05.10] The blue kettle sings at noon
[00:09.50] We walk the long road home
```

Fix the words or the time in any text editor (a later time shows the line
later), delete a row, or add one. Save, then run the same command with
`--apply`:

```bash
riffkit edit-lyrics ~/riffkit-projects/scnet-large/"My Song" --apply
```

This updates `lyrics.json` and the song's copy in REAPER's `songs` folder
(adding it if it isn't there yet), and prints the karaoke page's address.
Reload the page to see the fix. Rows you didn't touch keep their exact
timing. The Lyrics track in the `.RPP` isn't changed, so your own work in
the project is safe; it still shows the old words. Running Riffkit on the
song again keeps your corrections and updates that track too.

### Fixing wrong chords

The steps are the same as for lyrics. **Close the project in REAPER first**, then:

```bash
riffkit edit-chords ~/riffkit-projects/scnet-large/"My Song"
```

This writes `chords_edit.txt` in the song's folder, one chord per row with the
time it starts. Each lasts until the next one, and `N` is no chord:

```
[00:12.40] G
[00:16.30] D/F#
[00:18.20] Em7
[00:20.20] N
```

Fix a name or a time in any text editor, delete a row, or add one. Save, then run
the same command with `--apply`:

```bash
riffkit edit-chords ~/riffkit-projects/scnet-large/"My Song" --apply
```

* **What changes:** `chords.json`, the Chords track in the project, and the TV and
  phone pages. Everything else in the project stays as you left it.
* **Names** such as `F#m`, `Bb`, `C/E` and `Gsus4` work. Write them as recorded: if
  the project is shifted, it shows them shifted.
* **If a row can't be read,** Riffkit gives its number, and a guess at what you
  meant (`Fm#`: did you mean `F#m`?). Nothing changes until it is fixed.
* **If you renamed or added chords on the Chords track in REAPER,** `--apply` replaces
  them with the ones in the file. The project as it was is saved beside it first.

### Using Riffkit with an AI assistant

The easiest way to run Riffkit may be to let an AI do it for you, but it
has to be the kind that can work on your computer.

* **Coding agents** such as Claude Code, Codex, Gemini CLI or Cursor run
  on your own machine and can install Riffkit, run it and tell you where
  the project is. This repository includes `AGENTS.md`, instructions they
  read automatically. Open a terminal in the Riffkit folder, start your
  agent and say something like:

  > Read the README. Install Riffkit, then make a REAPER project from
  > `~/Music/My Song.wav`. Check my free memory first, and tell me
  > everything you run.

* **Chat assistants** in a browser (ChatGPT, Gemini or Claude on the web)
  can't run anything on your computer. They can still read this README
  with you and explain each command as you type it.

An AI makes the install and the commands easy. It can't make a slow
computer fast or rescue a poor recording: those still decide how good
the stems are.

### Setlist files

One song per line, in the order played. A line in parentheses is music
that isn't a song (a solo or a jam): Riffkit finds it but writes no file.
Words after a `|` are hints: words you know are sung in that song, which
help Riffkit recognise it in the transcript.

```
Setlist, in order:
(solo)
1. Spanish Castle Magic | waste your time
2. Killing Floor
3. Hear My Train A-Comin' | train
```

**From MusicBrainz:** `riffkit setlist` can write this file for you, if
[MusicBrainz](https://musicbrainz.org), a free music encyclopedia, has the
show's setlist. Give the artist and date, or a link to the event:

```bash
riffkit setlist "Grateful Dead" 1969-09-29
riffkit setlist https://musicbrainz.org/event/3c6aad36-c4e6-42be-bc17-84e92e43074c
```

* **Few shows have a setlist there.** On 2026-12-25, 7 of 15 Jimi Hendrix
  Experience events had one, and 3 of 32 Grateful Dead ones. For the rest,
  type the file by hand.
* **If several shows fit,** such as an early and a late show, it lists them
  with their links and you choose. When several artists are on the bill, add
  `--artist "NAME"`.
* **A live album:** give a link to a MusicBrainz release to get its tracks, from
  every disc. An album's order may not be the show's order, and it can leave
  songs out or mix shows, so check it against your recording.
* **Your edits are safe:** it won't write over a file unless you add `--force`.
  `--output` names the file.
* **MusicBrainz is often busy.** Riffkit waits and tries again a few times.
  It keeps each show and album it fetched, so a repeat doesn't ask again;
  `--refresh` does.
* **What is sent:** the artist's name or the ID from the link, and Riffkit's
  own name and version. It only happens when you run this command.

If a title has a `|` in it or is wholly in parentheses, the file gets a line
that starts with `Escapes:`, and a backslash in front of that character. Leave
both as they are.

### What to expect

* **Recording quality decides stem quality.** Clean recordings (studio
  albums, official live releases) separate well. Audience tapes and
  low-bitrate copies do not, and no model fixes that. For those, the
  original mix with timed lyrics is still a useful practice project.
* **It is slow on a CPU.** Expect about 11 minutes for a 4-minute
  song (stems and lyrics), and about 50 minutes to transcribe a 90-minute concert for
  setlist mode. The first run also downloads the lyrics model (about
  1.5 GB). It needs several GB of free memory (see Tested on).
* **Setlist mode (beta) is close, not perfect.** On the one concert it was
  tested on, with a transcript, it placed all 13 song starts and all 13
  song ends within 4 seconds. It was tuned on that same concert,
  so expect other shows to do worse. Your own marks always override it.

  Two of those songs end in guitar feedback. By default, a song ends where
  feedback seems to take over. With `--no-trust-feedback` the end stays where
  it was, and the song is only marked `CHECK` with the earlier end suggested:

  | On that one concert | Starts and ends within 5 s | Average error | Worst |
  |---|---|---|---|
  | Default | 26 of 26 | 1.2 s | 3.6 s |
  | `--no-trust-feedback` | 24 of 26 | 1.8 s | 12.0 s |

  **Don't expect 26 of 26 on your show.** Finding feedback was fitted to this
  one concert and hasn't been tried on another, where it could cut a song short.
  Every end it moves is marked `CHECK`, with the time it had before.

  **A solo you didn't list** used to count as part of the song it runs into. Now
  that song starts where the drums come in, if nobody sings in the solo and it
  lasts from 1 to 5 minutes, and it is marked `CHECK` with the time it had
  before. With only song titles in the setlist, the same concert scores 26 of 26
  too (24 before). This was fitted to that concert's two solos. After a clear
  pause, the song is only marked, because it may be the song's own long opening.
  A `(solo)` line in the setlist is still the sure way.
* **Playing that ends up in no file is named** under the boundaries list, with
  its times, if it lasts a minute or more. To keep it, add a line for it to
  `boundaries.txt` and re-cut. Don't add a `(solo)` line for quiet playing: on
  the show this was made for, that cut a song in half. On three shows it named
  the one stretch that was left out and no applause, talk or tuning. It can miss
  a stretch: a solo of 66 seconds when tried without its `(solo)` line, and a
  whole band playing much quieter than the songs.
* **Tested on Linux.** Windows support is in progress; macOS is untested.

### Tested on

| | Linux | Windows | macOS |
| :--- | :--- | :--- | :--- |
| Status | Tested | In progress | Untested |
| Operating system | Ubuntu 26.04.1 LTS | Windows 10 (virtual machine) | — |
| Machine | AMD Ryzen 7 5700U (a low-power laptop processor in a small desktop), 14 GB of memory | 6 GB of memory | — |
| Python | 3.14.4 | 3.14 | — |
| REAPER | 7.45 | — | — |
| Key libraries | demucs 4.1.0, torch 2.15.0, faster-whisper 1.2.1, av 18.1.0 | — | — |
| One song (3 min 42 s) to a finished project | about 11 minutes (stems 8½, lyrics 2½) | — | — |
| Last tested | 2026-11-17 | — | — |

* A 90-minute concert transcript for setlist mode took 51 minutes (Linux).
* All of this ran on the processor. Riffkit splits stems on an NVIDIA GPU or
  Apple Silicon's if PyTorch finds one, and on the processor if that fails, but
  no GPU has been tried yet. Lyrics and concert transcripts can use an NVIDIA GPU
  too. `--device` chooses:
  [the CPU or a GPU](https://github.com/owencorpening/riffkit/blob/main/docs/devices.md).
* Memory is the real limit: a run peaks at about 3.5 GB. With a browser
  open, runs have been killed for running out of memory. Close the
  browser first; allow 5 GB free to be safe.

### Regression testing

GitHub Actions runs two things on Linux and Windows, for every pull request
and every push to main:

* **The fast test suite** (`tests.yml`): no audio, no models.
* **One short real song through the whole pipeline** (`pipeline.yml`): stems
  with the fast SCNet model, lyrics with Whisper medium, and the REAPER
  project. `tests/test_pipeline.py` checks the files that come out. The song
  is a 23.5-second [public-domain clip](https://github.com/owencorpening/riffkit/blob/main/tests/fixtures/audio/README.md). It also
  runs `--midi` with the real model on tones whose notes are known, and finds
  the beats of songs made in code.

Both also run on macOS every Monday, or by hand (`gh workflow run
tests.yml -f macos=true`, or `pipeline.yml`). macOS isn't in every run because
GitHub is often short of macOS runners and gives up on the job after 15
minutes without running a test, which turned whole runs red.

Nothing in CI opens the project in REAPER, uses the default SCNet-large
model or runs a full-length song. Those are checked by hand, only on the
platforms marked Tested above.

### Modes it is built for

| Mode | Goal | Riffkit's role |
| :--- | :--- | :--- |
| **Learning** | Learn one part by isolating drums, guitar (in the Other stem, or on its own Guitar track with htdemucs_6s or your own stems), bass or vocals. | Stems you can mute or turn down, played in REAPER, which can slow down without changing pitch and loop a section. |
| **Rehearsal** | Practice as a band. | One project per song, so each player can mute their own part. |
| **Performance** | Lyrics on a big screen. | A Lyrics track timed to the song; a karaoke display in `karaoke-display/`. |

### Example: church band

A band receives four songs a few days before a service. Each song becomes
its own REAPER project with stems and lyrics, so each player can mute
their own part and learn it against the rest, and the words can go on a
TV for rehearsal.

### Repository layout

| Path | What it is |
| :--- | :--- |
| `riffkit.py` | The main command. |
| `install.sh`, `install.ps1` | One-step install: find Python, then run `riffkit_setup.py install`. |
| `setlist_split.py` | Setlist-mode song splitting (beta). |
| `musicbrainz_setlist.py` | `riffkit setlist`: a show's song order from MusicBrainz. |
| `concert_transcript.py` | `riffkit transcribe`: Whisper transcript of a whole concert, in 10-minute pieces, for setlist mode (beta). `scripts/transcribe_concert.py` runs the same. |
| `concert_batch.py` | `riffkit batch`: a list of concerts on YouTube, each split into songs, overnight (beta). |
| `flac_songs.py` | Songs as FLAC, and `riffkit compress`: earlier WAV songs to FLAC. |
| `my_part.py` | `--my-part` and the settings file: which stem opens muted. |
| `scnet_separate.py`, `demucs_separate.py`, `stem_device.py` | Splitting the stems, and `--device` with its fallback to the CPU, also for Whisper. |
| `midi_tracks.py` | `--midi`: the notes heard in a stem, for a MIDI track under it. |
| `beats.py` | Where the beats and bars are: `beats.json`. |
| `chords.py` | Which chords a song has, and when: `chords.json`. |
| `sections.py` | The parts of a song, as suggested regions. |
| `song_tuning.py`, `song_key.py` | How far a song is from A=440, its likely key, and `riffkit shift-pitch`. |
| `song_pages.py` | Which lyrics file belongs to which project, for the TV and phone pages. |
| `riffkit_batch.py` | Several songs in one run, and runs started from REAPER. |
| `riffkit_app.py`, `app/` | `riffkit app`: the page in your browser, and the small server behind it. |
| `riffkit_menu.py` | `riffkit setup-menu` and `riffkit remove-menu`: Riffkit in the Linux applications menu. |
| `click_track.py` | The Click track: a click on every beat in `beats.json`. |
| `tempo_map.py` | REAPER's grid from `beats.json`: tempo points and bar 1. |
| `scripts/reaper/` | REAPER scripts, including *Riffkit: make practice projects* and *Riffkit: add stems to this project*. |
| `reaper_project.py` | Writes the REAPER project. |
| `lyrics_edit.py` | `riffkit edit-lyrics`: fix wrong words or line times. |
| `chords_edit.py` | `riffkit edit-chords`: fix wrong chords or their times. |
| `scripts/score_timing.py` | How early or late each lyric line is, against [times you mark by ear](https://github.com/owencorpening/riffkit/blob/main/docs/TESTING.md#marking-a-songs-lyric-times). |
| `scripts/score_beats.py` | How close Riffkit's bars are to [bars you mark by ear](https://github.com/owencorpening/riffkit/blob/main/docs/TESTING.md#marking-a-songs-bars). |
| `scripts/score_chords.py` | How often Riffkit's chords are right, against [a chart you type](https://github.com/owencorpening/riffkit/blob/main/docs/TESTING.md#typing-a-songs-chords). |
| `scripts/score_sections.py` | How close Riffkit's section edges are to [parts you mark by hand](https://github.com/owencorpening/riffkit/blob/main/docs/TESTING.md#marking-a-songs-parts). |
| `scripts/tempo_report.py` | The tempo of every live version of a song, side by side, from a folder of split shows, which it only reads ([how](https://github.com/owencorpening/riffkit/blob/main/docs/evaluations/tempo-report.md)). |
| `scripts/benchmark.py` | Times one song through the whole chain, checks the result and logs it to `data/benchmarks.csv`. |
| `scripts/benchmark_devices.py` | Times stem splitting on the CPU and on each GPU the computer has ([devices.md](https://github.com/owencorpening/riffkit/blob/main/docs/devices.md)). |
| `lyrics-sync/` | Vocal transcription, transcript cleanup, REAPER lyrics scripts. |
| `stem-separation/` | Stem separation notes and the manual `import_stems.lua`. |
| `karaoke-display/` | A browser lyrics display synced to REAPER. |
| `docs/` | Use cases, roadmap, testing notes and step-by-step SOPs. |
| `AGENTS.md` | Instructions for AI coding agents running Riffkit. |

### Usage and rights

> Use Riffkit only on audio you have the right to use.
> It grants no rights to the recording, or to the stems, lyrics or chords that
> come from it. What it makes is for your own practice and study; sharing or
> performing it needs your own rights. Lyric text is copyrighted, so it must
> come from a source you're entitled to use. Splitting songs into stems with this
> free version is for non-commercial use only. This is not legal advice.

"What it makes" covers the separated stems, lyrics, lyric timing and REAPER
projects: they all still come from someone else's work. Riffkit shows this
notice before it processes your first song and remembers when you've confirmed
it. Run from a script, it never waits for an answer. To see it again:

```bash
riffkit rights
```

Why splitting is for non-commercial use: the default SCNet weights are
MIT-licensed, but were trained on a dataset released for research use, and
whether that limits paid use is an open question. The optional Demucs weights
have no clear license. This is about Riffkit's own splitting: with `--stems`,
neither is used.

Whisper's weights, for the lyrics, are MIT, and Basic Pitch's, for `--midi`,
are Apache-2.0. Beat This!, for the beats, is MIT. Which models a paid product may use is in
[THIRD_PARTY.md](https://github.com/owencorpening/riffkit/blob/main/THIRD_PARTY.md#models-at-a-glance).

This is not legal advice.

### Alternatives

* If you practice on a phone or tablet and don't use REAPER, Moises, Anytune Pro+ or Capo (Mac) give you stems or slowdown and loops in one app.
* If you want a free app you install and open, on Windows, macOS or Linux, StemDeck splits songs, has practice tools and can export a REAPER project.
* If you only need stems, STEMwerk makes them inside REAPER; LALAL.AI and RipX DAW do it without REAPER.
* If you learn from tabs, Ultimate Guitar pairs tabs with backing tracks.

See [docs/competitors.md](https://github.com/owencorpening/riffkit/blob/main/docs/competitors.md) for a sourced comparison.

### Philosophy

* **Built for me first.** Features arrive when I need them.
* **Shared without obligation.** Open source under the MIT license, with
  no support promises. The Riffkit name, logo and brand images aren't
  covered by it: see [BRAND.md](https://github.com/owencorpening/riffkit/blob/main/BRAND.md).
* **Modular.** Take the pieces you need.

*Historical note: this project was originally called Songster.*

### Releasing

For the maintainer. Entries for the next version go under "Unreleased" in
`CHANGELOG.md`. Then:

```bash
bin/release 0.2.0 --dry-run   # try it: nothing is committed, pushed or merged
bin/release 0.2.0
```

It refuses to start with uncommitted changes, off `main`, or if the version is
already tagged. Then it sets the version, dates the changelog entry, runs the
tests with `.venv`, builds the wheel and the source package into `dist/`, checks
them, and merges the bump through a pull request. It works in a temporary copy,
so if anything fails, your checkout is as it was. The pull request's Windows
checks can take 20 minutes; stop with Ctrl+C if you like, and run it again later
to carry on.

**Users get the new version when the bump is merged, not when it is tagged,**
because the installer and the uv and pipx commands take whatever is on `main`.

It never pushes a tag or makes a release. It ends with a numbered list of the
steps that are yours: the tag, which publishes to PyPI, then the GitHub release
with the wheel attached. Setting up PyPI, once, is in
[docs/releasing.md](https://github.com/owencorpening/riffkit/blob/main/docs/releasing.md).

---

<sub>**AN OAT TOOL** from [Owen's Applied Thinking](https://owensappliedthinking.com/): *Where reasoning meets the real world.*</sub>
