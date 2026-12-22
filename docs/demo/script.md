# The 2-minute demo: shot script

Issue [#39](https://github.com/owencorpening/riffkit/issues/39). Song in,
stems out, mute the guitar, lyrics on the TV, phone remote, one take of
playing along.

- **[shots.yaml](shots.yaml)** is the cut: order, lengths, captions, sound.
- **`scripts/render_demo.py`** turns your clips into the video.
- Clips, song and video stay **outside this repository** (`~/Videos/riffkit-demo`).

See the cut now, with stand-in clips (writes `riffkit-demo-dummy.mp4` in
`~/Videos/riffkit-demo`):

```bash
.venv/bin/python scripts/render_demo.py --dummy
```

## 1. The song

**Amazing Grace**, performed by you. A hymn whose words *and* tune are in the
public domain needs no licence, and your own recording of it is yours.
In the US, everything published before January 1, 1931 is in the public
domain ([Copyright Office, Circular 15A](https://www.copyright.gov/circs/circ15a.pdf)).

| Hymn | Words | Tune |
| :--- | :--- | :--- |
| **Amazing Grace** (default) | John Newton, *Olney Hymns*, 1779. [Hymnary: public domain](https://hymnary.org/text/amazing_grace_how_sweet_the_sound) | NEW BRITAIN, *Columbian Harmony*, 1829; with these words in *Southern Harmony*, 1835. [Hymnary: public domain](https://hymnary.org/tune/new_britain) |
| What a Friend We Have in Jesus | Joseph Scriven, written 1855, [published 1865](https://en.wikipedia.org/wiki/What_a_Friend_We_Have_in_Jesus). [Hymnary: public domain](https://hymnary.org/text/what_a_friend_we_have_in_jesus_all_our_s) | CONVERSE, Charles Converse, 1868, published 1870. [Hymnary: public domain](https://hymnary.org/tune/converse_converse) |
| Come, Thou Fount of Every Blessing | Robert Robinson, 1758. [Hymnary: public domain](https://hymnary.org/text/come_thou_fount_of_every_blessing) | NETTLETON, [Wyeth's *Repository of Sacred Music, Part Second*, 1813](https://en.wikipedia.org/wiki/Come_Thou_Fount_of_Every_Blessing) |

Use the old words and tune and your own arrangement. Modern versions add
parts that are still in copyright: no "My chains are gone" chorus, and don't
copy a hymnal's or a record's arrangement. All times below are for Amazing
Grace; another hymn needs new ones.

### The shape: 90 BPM, 3/4, 60 bars, exactly 2:00

One bar is 2 seconds, one line of the hymn is 4 bars, one verse is 32
seconds. Each line's first word falls on beat 3 of the bar before.

| Song time | Bars | What | Used in |
| :--- | :--- | :--- | :--- |
| 0:00-0:08 | 1-4 | intro, whole band | shots 1, 3 |
| 0:08-0:40 | 5-20 | verse 1, "Amazing grace! how sweet the sound" | shots 1, 2, 4 |
| 0:40-1:12 | 21-36 | verse 2, "'Twas grace that taught my heart to fear" | shots 5, 6 |
| 1:12-1:44 | 37-52 | verse 3, "Through many dangers, toils and snares" | shot 7 |
| 1:44-2:00 | 53-60 | ending: the last line's chords twice, no singing | |

Chords in G, one per bar (move the key to suit your voice, and the bass
notes with it):

```
Intro    Em D  G  G
Verse    G  G  C  G  | G  Em D  D  | G  G  C  G  | Em D  G  G
Ending   Em D  G  G  | Em D  G  G  (let the last one ring)
```

### What you record, and what REAPER plays

| Part | How | Riffkit's stem |
| :--- | :--- | :--- |
| Vocal | you, one voice, no harmonies | Vocals |
| Guitar | you, one guitar | Other |
| Drums | a loop you draw in REAPER | Drums |
| Bass | notes you draw in REAPER | Bass |

The default model gives vocals, drums, bass and *other*. With no keys,
strings or second guitar, *Other* is your guitar and nothing else, so muting
it takes out exactly your part.

The drum and bass sounds come from FluidSynth and the FluidR3 sound bank
(free, MIT licence). Both are already on this computer; elsewhere:
`sudo apt install fluidsynth fluid-soundfont-gm`.

**A. Set up the project**

1. New REAPER project. **File > Project settings**: sample rate 48000,
   tempo **90**, time signature **3/4**. Save it in `~/Music/amazing-grace`.
2. Make four tracks: `Drums MIDI`, `Bass MIDI`, `Guitar`, `Vocal`.

**B. Draw the drum loop**

1. On `Drums MIDI`, drag a time selection over bar 1 (0:00-0:02), then
   **Insert > New MIDI item**. Double-click it to open the MIDI editor.
2. Set the editor's channel box to **10**, the drum channel. Set the grid to
   1/8.
3. Draw these notes, each an eighth long:

   | Sound | Note | Where in the bar | Velocity |
   | :--- | :--- | :--- | :--- |
   | Kick | 36 (C2) | beat 1 | 100 |
   | Snare | 38 (D2) | beat 3 | 85 |
   | Closed hi-hat | 42 (F#2) | all six eighths | 65 |

4. Close the editor. Drag the item's right edge to the end of bar 59: it
   repeats. Bar 60 stays empty for the last chord.
5. Right-click the item, **Glue items**.

**C. Draw the bass**

1. On `Bass MIDI`, make one MIDI item from 0:00 to 2:00. Channel **1**.
2. Draw one note per bar, just short of the full bar so the notes don't
   touch, velocity 95, following the chords: **G = 31 (G1), C = 36 (C2),
   D = 38 (D2), Em = 40 (E2)**.
3. Draw verse 1, then copy and paste it for verses 2 and 3.

**D. Turn both into sound**

1. Select the `Drums MIDI` track, **File > Export project MIDI**: entire
   project, selected tracks only, embed the tempo map. Save as
   `~/Music/amazing-grace/drums.mid`. Do the same for `Bass MIDI`, as
   `bass.mid`.
2. In a terminal:

   ```bash
   cd ~/Music/amazing-grace
   SF=/usr/share/sounds/sf2/FluidR3_GM.sf2
   echo "prog 0 33" > bass.txt      # 33 = fingered bass; without it you get a piano
   fluidsynth -ni -r 48000 -g 1 -F drums.wav $SF drums.mid
   fluidsynth -ni -r 48000 -g 1 -f bass.txt -F bass.wav $SF bass.mid
   ```

3. Drag both WAVs into REAPER on new tracks, starting at **0:00**, and mute
   the two MIDI tracks. Check that a kick lands on every bar line to the end.

**E. Record yourself, one part at a time, on headphones**

Headphones matter: drums leaking into your microphone end up in the wrong
stem. The four-bar intro is your count-in.

1. **Guitar:** arm the `Guitar` track, go to 0:00, press Ctrl+R, play to the
   end. Clean sound, light strums or picking, no bass runs, no slapping the
   strings: low notes can land in Bass and hard strums in Drums. A capo with
   higher shapes helps.
2. **Vocal:** the same on `Vocal`, with the guitar playing in your
   headphones. Sing the three verses above and pronounce clearly. Don't hum
   or sing in the intro and ending.
3. Add **ReaEQ** (built in) to both: a high-pass band at about 120 Hz on the
   guitar and 90 Hz on the vocal. Little or no reverb or delay: their tails
   blur the split.
4. Balance: voice on top, guitar clearly heard under it, nothing buried.

**F. Render the song**

**File > Render**: source *Master mix*, bounds *Custom time range*
**0:00 to 2:00**, 48000 Hz, stereo, WAV 24-bit, tail off, normalize to peak
**-1 dB**. Leave *Embed metadata* off, so Riffkit hears the words instead of
looking them up. Save as **`~/Music/Amazing Grace.wav`**.

**G. Check the split before you film**

Run Riffkit on it once (section 2 has the command set up) and listen to each
stem alone:

- **Other** should be your guitar only.
- **Guitar in Bass:** raise the high-pass, or play higher up the neck.
- **Guitar in Drums:** strum more softly.
- Then mute Other and play the rest: no guitar you'd notice.

Fix it in the recording and render again; faint traces are normal.

## 2. Get ready (once)

1. **Free memory.** Riffkit needs about 3.5 GB and has been killed with a
   browser open. Close the browser and other large programs before shots 1
   and 2. Check with `free -h`: 5 GB available is safe.
2. **Make the screen readable.** System Settings > Display & Monitor:
   resolution **1920x1080**, scale **100%**. (A 4K screen shrinks to
   unreadable text in the video.) Put it back afterwards: 3840x2160, 145%.
3. **Quiet the desktop.** Turn on Do Not Disturb (the bell in the system
   tray). Close anything private: the whole screen is recorded.
4. **The `riffkit` command.** It isn't installed on this computer, so in
   the Konsole window you'll film, run this first, off camera:

   ```bash
   alias riffkit="$HOME/dev/riffkit/.venv/bin/python $HOME/dev/riffkit/riffkit.py"
   cd ~/Music
   clear
   ```

   Press Ctrl and + until the window is about 80 characters wide.
5. **The usage notice.** It appears the first time Riffkit runs and waits
   for Enter. Get it out of the way by running shot 1's command once
   before filming; stop it with Ctrl+C when `Separating stems` appears.
6. **Clips folder:** `mkdir -p ~/Videos/riffkit-demo/clips`

## 3. How to record the screen (KDE Wayland, Spectacle)

1. Press **Win+Alt+R**. Spectacle starts recording the full screen.
2. **Wait 2 seconds**, do the shot, **wait 2 seconds**.
3. Press **Win+Alt+R** again to stop.
4. The file is in `~/Videos/Screencasts`, named
   `Screencast_<date>_<time>.webm`. Rename the newest one for its shot:

   ```bash
   mv "$(ls -t ~/Videos/Screencasts/*.webm | head -1)" ~/Videos/riffkit-demo/clips/1-song-in.webm
   ```

If Win+Alt+R does nothing, look in System Settings > Keyboard >
Shortcuts > Spectacle > *Start/Stop Screen Recording*.

**Spectacle records no sound.** That's fine: the render script rebuilds the
sound from the stems, the same files REAPER plays. For that, each REAPER
shot starts **stopped, with the cursor at the time given below**. To put it
there, press Ctrl+J in REAPER, type the time, press Enter.

Record longer than the shot needs. The extra is trimmed.

## 4. The shots

### 0. Title card (0:00-0:05)

Made by the script. Nothing to record.

### 1. Song in (0:05-0:17), `1-song-in.webm`, 12 s

**On screen:** Konsole only, full screen, empty prompt in `~/Music`.

**Do:** type, not too fast, and press Enter:

```bash
ls *.wav
riffkit "Amazing Grace.wav" --output ~/riffkit-projects
```

Stop recording a few seconds after `Separating stems: Amazing Grace.wav` appears.
**Leave Riffkit running.** By the README's timing (11 minutes for a song of
3:42), 2 minutes of song takes about 6.

### 2. Stems out (0:17-0:30), `2-stems-out.webm`, 13 s

**On screen:** the same Konsole window.

**Do:** when `Transcribing lyrics` appears, start recording. Let it reach
`Done!`, then type:

```bash
ls ~/riffkit-projects/scnet-large/"Amazing Grace"
```

Hold for 5 seconds on the list: `vocals.wav`, `drums.wav`, `bass.wav`,
`other.wav`, the `.RPP` and `lyrics.json`. Set `start` so that `Done!`
appears about 3 seconds into the shot.

### Between shots, off camera: fix the lyrics

```bash
riffkit edit-lyrics ~/riffkit-projects/scnet-large/"Amazing Grace"
kate ~/riffkit-projects/scnet-large/"Amazing Grace"/lyrics_edit.txt
riffkit edit-lyrics ~/riffkit-projects/scnet-large/"Amazing Grace" --apply
```

Correct any wrong words, save, then run the last line **even if nothing was
wrong**: it also puts the song on the TV page. It prints the TV address.

### 3. The project (0:30-0:39), `3-project.webm`, 9 s

**Before:** open it, cursor at **0:00**, stopped. Make the tracks tall
enough to read their names.

```bash
reaper ~/riffkit-projects/scnet-large/"Amazing Grace"/"Amazing Grace.RPP"
```

**On screen:** REAPER, full screen: Vocals, Lyrics, Drums, Bass, Other,
Original (muted).

**Do:** press Space. Let it play 10 seconds. The video uses the intro, up to
just before you sing.

### 4. Mute the guitar (0:39-0:53), `4-mute-guitar.webm`, 14 s

**Before:** cursor at **0:19**, stopped, nothing muted but Original. Rest
the mouse near **M** on the Other track.

**Do:** press Space. After 5 seconds of music, as you sing "**once** was
lost" (0:24), click **M** on **Other**. Move the mouse away and let it play 10 more seconds.

### 5. Lyrics on the TV (0:53-1:08), `5-tv-lyrics.webm`, 15 s

**Before:** Other still muted, cursor at **0:39**, stopped (verse 2
starts right after). Open the
address `--apply` printed in the browser, and press **F11**:

```
http://localhost:8080/karaoke.html?src=songs/Amazing%20Grace.json
```

**On screen:** only the karaoke page, green dot at the bottom left.

**Do:** tap **Play** on the phone remote (next shot's address), so the
browser stays full screen. Let it play 15 seconds.

### 6. Phone remote (1:08-1:24), `6-phone-remote.webm` and `6-phone.mp4`, 16 s

**Before:** the phone on the same Wi-Fi. Get the address, with the real
file name in place of `<song>`:

```bash
riffkit setup-reaper
```

It prints `http://<computer>:8080/remote.html?src=songs/<song>.json`. Open
that on the phone. REAPER on the computer screen, Other muted, cursor at
**0:55**, stopped.

**Record both at once:** the phone's own screen recorder (Android: swipe
down twice, *Screen record*; iPhone: Control Center, *Screen Recording*),
then Win+Alt+R on the computer.

**Do, on the phone:** tap **Play**. After 3 seconds tap **Vocals** (mute),
after "How precious". After 5 more, just before "The hour I first believed"
(1:03), tap **Vocals** again. Let it play 8 more.

Copy the phone's file to `~/Videos/riffkit-demo/clips/6-phone.mp4`.

### 7. Play along (1:24-1:54), `7-play-along.mp4`, 30 s, one take

**Film this with the phone**, sideways, on a stand, 1080p at 30 fps, HDR
off. In the picture: you, the guitar, and the screen with the lyrics
behind you.

**Sound is the phone's microphone**, so play REAPER through **speakers, not
headphones**. Film 10 seconds first and listen: your guitar should be a
little louder than the band.

**Before:** only Other and Original muted, cursor at **0:51** (20 seconds
early, to get your hands on the guitar). The karaoke page open in the
browser with F11.

**Do:** start the phone filming. The phone can't also be the remote, so
Alt+Tab to REAPER, press Space, and Alt+Tab back to the lyrics. Play from
verse 3 (1:12) to the end. One take, no cuts; the caption says so. The video
uses 1:11 to 1:41, from "Through many dangers" to "lead me home".

### 8. End card (1:54-2:00)

Made by the script. Its text is in `shots.yaml`; the last line
names the hymn, says it is public domain, and that you performed it.

## 5. Line the clips up

Open each clip in a player that shows the time, and set in `shots.yaml`:

| Shot | Set `start` to |
| :--- | :--- |
| 1, 2 | where the shot should begin |
| 7 | the moment the song reaches 1:11, just before "Through many dangers" |
| 3 | the moment you pressed Space, minus 2 |
| 4 | the moment you pressed Space, minus 1 |
| 5 | the moment the lyrics start to move, minus 1 |
| 6 | the moment REAPER starts, minus 2 (and `phone_start`: the moment you tapped Play, minus 2) |

Then the mutes, in seconds into the shot (time in the clip minus `start`):

- shot 4: `from` is your click on M
- shot 6: Vocals `from` and `to` are the two taps

Move the captions' `at` times to match. `--stills` writes the first frame
of each shot as a PNG, to check a `start` quickly.

If text is too small, zoom in with `crop`, for example `[0, 0, 0.6, 0.6]`
for the top left of the screen.

## 6. Render

```bash
.venv/bin/python scripts/render_demo.py --check    # every clip there and long enough?
.venv/bin/python scripts/render_demo.py --draft    # quick look
.venv/bin/python scripts/render_demo.py            # ~/Videos/riffkit-demo/riffkit-demo.mp4
```

1920x1080, 30 fps, sound levelled for YouTube (-14 LUFS).

## Before you publish

- Watch it once for anything private on screen.
- Every caption is true of what's on screen, "one take" included.
- Nobody but you is on the recording, or they agreed.
- Close #39 once the video is up.
