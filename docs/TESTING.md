# riffkit Testing Plan

## Goal

`riffkit` should be tested as a music workflow, not just as a set of files.

That means the test suite should cover:

* Python CLI behavior
* REAPER Lua script invariants
* sample input data
* expected lyric or item-note output
* end-to-end workflow smoke tests where possible

## Fixture Philosophy

Use small, owned, or generated assets whenever possible.

Prefer:

* short MP3 or WAV clips
* short lyric samples
* small JSON transcription fixtures
* tiny REAPER template files

Avoid:

* long copyrighted songs
* large binary fixtures that make the repo heavy
* tests that depend on REAPER being installed in CI unless they are explicitly marked as manual

## Suggested Layout

```text
tests/
  fixtures/
  audio/
    church-band-short.mp3
    practice-drums-short.wav
    stockholm_excerpt.mp3
  lyrics/
    church-band-lyrics.txt
    church-band-whisper.json
    stockholm_excerpt.txt
  stockholm_split/
    segments.json
    01 - Introduction.mp3
    02 - Fire Part 1.mp3
    03 - Drum Solo.mp3
  reaper/
    stem_template.RPP
    lyrics_template_note.txt
```

## Test Layers

### 1. Unit Tests

These should stay fast and deterministic.

Examples:

* `separate_stems()` runs SCNet-large by default, SCNet or Demucs when asked, and prints the Demucs research-only line only for Demucs (`tests/test_scnet.py`)
* SCNet weights are refused unless their SHA-256 matches a pinned hash (`tests/test_scnet.py`)
* the separation itself on PyTorch with a tiny random network: shapes, joining the 20-second pieces, names, length and level of the stems, and failures such as a full disk or Ctrl+C (`tests/test_separation.py`; CI runs it on Linux and Windows, with ffmpeg in `pipeline.yml`)
* `copy_template()` copies the template to the expected location
* helper functions for lyric parsing and marker parsing return the expected values

* tuning measured on made-up chords and notes at known offsets, "can't tell" for silence and drums, and the pitch shift in the `.RPP` (`tests/test_song_tuning.py`)
* the key guessed for made-up songs in all 24 keys, and the shift to another key (`tests/test_song_key.py`; `scripts/measure_key.py` measures many more)
* the sums behind the backing vocals measurement, with a stand-in for the model (`tests/test_measure_backing_vocals.py`; `scripts/measure_backing_vocals.py` runs the real one, by hand)
* the made-up drum mixes and the sums behind the drum split measurement, without a model (`tests/test_measure_drum_split.py`; `scripts/measure_drum_split.py` runs the real ones, by hand)
* the tempo report on made-up songs at known speeds, in a folder nobody can write in, which has to stay exactly as it was (`tests/test_tempo_report.py`; the last test uses the real model, run by `pipeline.yml`)
* splitting one song into a lead and a backing file, with a stand-in for the model: the names, the lengths, nothing else changed, neither file in the project, and a missing vocals stem (`tests/test_split_backing_vocals.py`)

* the lyric timing score on made-up songs: a constant delay, a slow drift, one badly placed line, missing and repeated lines (`tests/test_score_timing.py`)

* lyric lines that start on the wrong word, from the captured levels and word times of the test clip, no model needed (`tests/test_clean_transcript.py`)

* the Linux applications menu: the entry is started as a desktop would, in a temporary home with awkward characters in its name (`tests/test_menu.py`)

* `bin/release`, for real in a temporary clone with a folder as origin and a stand-in for `gh`: a dry run, a release, every refusal and Ctrl+C (`tests/test_release.py`; Linux only; `pip install hatchling` for the ones that build the package)

* `--device`: the choice, a GPU that isn't there, one that fails partway, and what is not tried again, with stand-ins for the GPU (`tests/test_stem_device.py`); the rows of `scripts/benchmark_devices.py` (`tests/test_benchmark_devices.py`). The same for Whisper, in `riffkit transcribe` and the lyrics (`tests/test_whisper_device.py`). No real GPU is tested

* `--midi`: names, places and notes of the MIDI tracks in the `.RPP`, after a separation and with `--stems`, with a stand-in for the model (`tests/test_midi_tracks.py`); the real model on made-up notes, with the tolerance in the file (`tests/test_midi_real_model.py`, run by `pipeline.yml`)

* `riffkit batch`: links and lines, artist, date and songs from a video's text, each step failing, stopping and running again, with stand-ins for yt-dlp, MusicBrainz, Whisper and the splitting (`tests/test_concert_batch.py`)

* Songs as FLAC and `riffkit compress`, with the real ffmpeg: rate, bits and samples, and every case where a WAV must stay (`tests/test_flac_songs.py`)

* `riffkit setlist`: real MusicBrainz answers saved in `tests/fixtures/musicbrainz/`, a stand-in for the site and a fake clock for the pauses; awkward titles through both setlist readers; `tests/conftest.py` fails any test that contacts MusicBrainz (`tests/test_musicbrainz_setlist.py`)

* playing that setlist mode leaves in no song: quiet notes and a loud band named, applause, talk, tuning and silence not, on made-up audio (`tests/test_unassigned_music.py`)
* chords on songs made in code, in all 12 keys and off A=440, "N" for what it can't tell, the file, a run, and the scoring script (`tests/test_chords.py`)
* chords on the project's track, on both pages (their logic, run with Node) and after a pitch shift; a song without chords is as before (`tests/test_chord_pages.py`)
* `riffkit edit-chords`: the text file, typing mistakes, Windows line ends, the user's other work in the project, a second run and a pitch shift (`tests/test_chords_edit.py`)
* sections: the parts of made songs with a known form, one part for an 8-bar or 12-bar cycle that repeats, none for sounds without parts, the regions in the `.RPP` against lines REAPER saved, a re-run after changes, and the scoring script (`tests/test_sections.py`)
* the tempo map: bar lines read back from the `.RPP` for steady, drifting and awkward songs, no other line changed, and what a run says without beats (`tests/test_tempo_map.py`)
* the click and the count-in: times and loudness of the clicks read back from the file, the project text, the phone's buttons, and a song without beats (`tests/test_click_track.py`)

* a song's tracks added to another project: names, times, files, what stays behind, every line that was there, and the REAPER action with a stand-in for REAPER (`tests/test_add_tracks.py`)

* the page of `riffkit app`: runs with a stand-in for the separation, stopping, awkward names, and requests from other sites (`tests/test_riffkit_app.py`)

### 2. Fixture Tests

These use small real files from `tests/fixtures/`.

Examples:

* a sample MP3 produces the expected output path layout
* a sample lyric file produces the expected item-note formatting
* a sample timestamped transcription JSON file matches the expected lyric import structure

### 3. Golden-Output Tests

These compare actual output to expected output.

Examples:

* generated lyric notes match a known HTML format
* imported stems land on the expected REAPER track names
* one song produces one project folder / one REAPER project

### 4. Smoke Tests

These are small end-to-end checks.

Examples:

* one sample audio file goes through the Python CLI and produces the expected folder structure
* one sample transcription JSON can be fed through the lyric import path

## First Targets

The first useful test fixtures should probably be:

1. One short MP3 or WAV clip for stem-separation tests
2. One matching lyrics text file
3. One Whisper-style JSON transcription sample
4. One REAPER template file stub for copy/placement tests
5. One concert-style clip with a silence gap for split testing

## Notes on REAPER

REAPER-specific runtime tests will probably remain partly indirect in CI.

That is fine. The current approach is:

* verify Lua scripts exist
* verify critical strings and conventions are present
* test pure helper logic in Python
* reserve full REAPER execution for manual or local smoke testing

## Marking a song's lyric times

`scripts/score_timing.py` says how early or late each lyric line is. It needs a
text file with the time each line is sung, which only a person listening can make.

1. **Make the project** with riffkit as usual, and open its `.RPP` in REAPER.
2. **Show minutes and seconds:** right-click the ruler above the tracks and
   choose Minutes:Seconds.
3. **Play the song from the start. Press M each time a line starts**, on its
   first word. Each press leaves a numbered marker. Go by ear, not by the
   Lyrics track: those are the times being checked.
4. **Open the list of markers:** View > Region/Marker Manager.
5. **Write a text file**, such as `marks.txt`: one row per sung line, with the
   time, a space and the words. Keep the tenths. Rough words are fine.

   ```text
   # lines starting with # are ignored
   0:12.4 the blue kettle sings at noon
   0:17.9 we walk the long road home
   ```

   Write a chorus out every time it is sung. If the end of a line shows up
   late, give that part a row of its own.
6. **Close REAPER without saving**, so the markers don't stay in the project.
7. **Run it** on the folder riffkit made for the song:

   ```bash
   .venv/bin/python scripts/score_timing.py marks.txt ~/riffkit-projects/scnet-large/"My Song"
   ```

It prints each line's error, the lines it couldn't find, whether they are all
late by the same amount, drifting or off one by one, and PASS or FAIL. It also
says if the REAPER project, `lyrics.json` and the TV page's copy disagree.
Pressing M takes most people a fraction of a second, so errors of 0.2 or 0.3 s
mean little.

**Line ends (optional):** a row can also say when its last word stops, as in
`0:12.4-0:16.1 the blue kettle sings at noon`. The script then says how early or
late each line ends too. Ends don't count towards PASS or FAIL.

**Don't commit a marks file with real lyrics**, unless they are in the public
domain like `tests/fixtures/lyrics/star_spangled_marks.txt`.

## Marking a song's bars

`scripts/score_beats.py` says how close `beats.json` is to the real downbeats: the
first beat of each bar. Tapping along isn't exact enough for 50 ms, so put each
mark on the drum hit itself.

1. **Make the project** with riffkit, and open its `.RPP` in REAPER. Show
   Minutes:Seconds on the ruler, as above.
2. **Pick a stretch of about 30 bars** with drums. On a live song, take one where
   the tempo moves.
3. **Click the Drums item** to select it, and put the cursor just before the first
   bar of the stretch.
4. **Press Tab** to jump to the next drum hit, until you are on beat 1. Play from
   there to check by ear, then press **M** for a marker. If no drum plays on beat 1,
   zoom in and click where the bass or chord starts.
5. **Do the same for every bar** in the stretch. Don't skip any.
6. **Open View > Region/Marker Manager** and write the times in a text file, such
   as `bars.txt`, one per row, with at least two decimals:

   ```text
   # lines starting with # are ignored
   0:12.43
   0:14.41
   ```

7. **Close REAPER without saving**, and run it on the song's folder:

   ```bash
   .venv/bin/python scripts/score_beats.py bars.txt ~/riffkit-projects/scnet-large/"My Song"
   ```

PASS means 9 of 10 of your marks have one of Riffkit's within 50 ms, and 9 of 10
of Riffkit's in that stretch have one of yours.

## Typing a song's chords

`scripts/score_chords.py` says for how much of the time `chords.json` is right.

1. **Pick a song whose chords you know.** A verse and a chorus are enough, about a
   minute. Take the chords as they sound on the recording, not capo shapes.
2. **Make the project** with riffkit, open its `.RPP` in REAPER, and show
   Minutes:Seconds on the ruler, as above.
3. **Play it, and write a row for each change** in a text file, such as `chart.txt`:
   the time the chord starts and its name. A tenth of a second is close enough.
   End with a row that says where you stopped:

   ```text
   0:12.4 G
   0:16.3 D/F#
   0:18.2 Em7
   0:20.2 N
   0:24.0 end
   ```

   `N` is no chord. Don't look at `chords.json` first: it is easy to agree with it.
4. **Run it** on the song's folder:

   ```bash
   .venv/bin/python scripts/score_chords.py chart.txt ~/riffkit-projects/scnet-large/"My Song"
   ```

## Marking a song's parts

`scripts/score_sections.py` says how many of the places where a part changes Riffkit
finds within 3 seconds. The regions have to be yours, made without seeing Riffkit's.

1. **Make the project without suggestions:** `riffkit "My Song.wav" --no-sections`.
   If the song has a project with Riffkit's regions already, delete those in REAPER
   (View > Region/Marker Manager) and save.
2. **Open the `.RPP` in REAPER and play the song.** For each part, drag over its time in
   the ruler, from the first beat to where the next part starts, and press **Shift+R**.
   Any name will do. Mark the whole song, by this rule:

   **Start a new part where somebody's role changes, and only there.** That is where a verse
   turns into a solo, a new verse starts with new words, a chorus turns into a bridge, or a
   break begins or ends. As long as nobody's role changes, it is one part, however often the
   chords go round.

   * One solo over four rounds of a 12-bar blues: one part.
   * The same blues with a sung verse, a solo and another verse: three parts.
   * Two verses in a row with different words: two parts.
   * The last chorus sung twice with the same words: one part.
3. **Save the project** (Ctrl+S).
4. **Run it** on the song's folder:

   ```bash
   .venv/bin/python scripts/score_sections.py ~/riffkit-projects/scnet-large/"My Song"
   ```

It finds Riffkit's own sections again, compares them with your regions and changes nothing.

## Regions in REAPER

On 2026-12-26 a project with regions was opened in REAPER 7.45 itself, on a screen of its own
and with settings of its own. All five regions had the right times and names, also with
a tempo map. One was renamed and moved, REAPER saved the project, and running Riffkit again
kept it. `sections.py` writes the lines REAPER writes for regions made with its own API.

## Adding a song to an open project in REAPER

On 2026-12-27 the installed action was run in REAPER 7.45 itself, on a virtual screen and
with settings of its own, with a finished song made in code. Only the mouse, the file
picker and the message boxes were stand-ins. A run that splits a new song was not tried there.

- **Nine tracks added** at the edit cursor, with the right names, times, pitch and mutes,
  after a track called "vocals". That track's text was the same before and after.
- **One Undo** took out the nine tracks and nothing else.
- **A tempo change** afterwards moved the user's own item, and none of the added ones.
- **`--add-to`:** REAPER opened the file it wrote, with the same tracks. A song's project that
  REAPER had saved again could be added too.

## The pages in a project with several songs

On 2026-12-27 in REAPER 7.45 itself, on a virtual screen and with settings of its own: two
songs made in code were added with the action's own code to a third song's project, and the
TV and phone pages, served by REAPER, were open in Chromium.

- **Ten play positions,** in each song, between them and after the last: both pages had the
  right title, line, chord and line times, and nothing between songs.
- **Undo** took the last song off both pages, and Redo brought it back. REAPER doesn't undo the
  stored value itself, which is why the pages also look for the song's tracks.
- **Saved and reopened,** and with a song put in the saved project by `--add-to`: the same.
- **A project Riffkit didn't make,** with one song added: only that song shows.
- **The limit:** a stored value of 4,060 characters was there after saving and opening the
  project, one of 4,090 was gone. Riffkit stops at 4,000.

Not tried: a run that splits a new song first, and a real TV or phone.

## The tempo map in REAPER

`tests/test_tempo_map.py` works out the bar lines from the project's text. On
2026-12-26 that text was also checked in REAPER 7.45 itself, in a container with
its own screen:

- **The format:** tempo markers were made through REAPER's API and the project saved.
  `tempo_map.py` writes the same lines.
- **A 2-minute song made in code,** drifting from 100 to 110 BPM, with a pickup: all 51
  downbeats had a bar line within 25 ms, with 7 tempo points after bar 1 starts.
- **Nothing moved:** every item's position, length, rate and pitch, and the times of all
  206 MIDI notes, were the same with the map and without it. The notes were within
  1 ms of the hits in the stem.

**Why 25 ms:** the goal is 50 ms, and heard beats come in steps of 20 ms, so each can be
10 ms off by itself. A smaller limit adds points that follow those steps and not the band.

## The click and the count-in in REAPER

Measured on 2026-12-26 in REAPER 7.45, in a container with its own screen and sound
device, on a 62-second song made in code that drifts from 100 to 110 BPM.

- **The click at slower speeds:** the Click track was rendered alone at three speeds, and
  the start of each of its 105 clicks compared with `beats.json`. At 100% they were within
  0.1 ms, at 50% within 0.25 ms, at 25% within 3.3 ms.
- **Not smeared:** at 50% a click still jumps from silence to full loudness in 0.2 ms or
  less. It lasts 26 ms instead of 12 and keeps its pitch. (Turning "preserve pitch" off on
  the item changes nothing: the project's own setting wins.)
- **The count-in:** played with the phone page's commands while the sound was recorded, from
  a bar line, from inside a bar, at 50% speed and in a loop. Each time there was one bar of
  clicks at the song's tempo there, then the song. During the count-in REAPER reports the
  time before the start (8.14 s to 10.52 s for a start at 10.52), so the lyrics page waits.
- **A loop** is counted in before its first pass only.
- **At the very start** of a song with a pickup, only the beats of that short bar are counted.

## Line ends: what was measured

On 2026-12-26, on `star-spangled-banner-clip.mp3` against
`tests/fixtures/lyrics/star_spangled_marks_ends.txt` (`_split_ends.txt` for heard
lyrics). A line's error is its start's plus its end's. The marks are good to
about 0.2 s, so a smaller difference is a tie.

| Lyrics | Times | Starts: median, worst | Ends: median, worst | Line: median, worst |
|---|---|---|---|---|
| `.lrc` | Line lasts until the next (before) | 0.00, 0.00 | 0.35, 0.60 | 0.35, 0.60 |
| `.lrc` | Start and end from Whisper's words | 0.11, 0.32 | 0.17, 0.34 | 0.28, 0.66 |
| `.lrc` | **End only (used)** | 0.00, 0.00 | 0.17, 0.40 | 0.17, 0.40 |
| Heard | Unchanged: a line already ends with its last word | 0.17, 0.32 | 0.17, 0.34 | 0.32, 0.66 |

- **One 23-second clip**, with pauses of 0.6 s at most, and marks read from a
  spectrogram, not by ear. The gain only just reaches 0.2 s.
- **The `.lrc` was made from the marks**, so its starts are right by
  construction. This can't show whether heard starts would help a badly timed file.
- **Whisper's word ends run late**, up to the next word, by up to 0.3 s here.
  Ending lines where the vocals go quiet might be closer, but these marks were
  read from those same levels, so they can't judge it. That needs marks by ear.
- **stable-ts wasn't tried**: faster-whisper's own word times were enough.

## Practical Rule

If a test fixture would be painful to explain to a collaborator, it is probably too big.
