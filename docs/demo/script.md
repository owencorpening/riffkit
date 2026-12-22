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

It has to be yours, words and music, not a cover. A cover needs a licence
for the video even when you play every note. (A public-domain hymn in your
own arrangement also works; check that the tune *and* the words are old
enough.) Anyone else who plays or sings must agree to it being in the
video. Drum loops need a licence that allows use in a published video.

| | Record this |
| :--- | :--- |
| Length | **2:00** (at least 1:45) |
| File | **WAV, stereo, 48 kHz, 24-bit** |
| Level | loudest peak around -1 dB, no clipping |
| Parts | lead vocal, drums, bass, **one guitar** |
| Leave out | keys, strings, a second guitar |
| Tags | no artist or title tags, so Riffkit hears the words instead of looking them up |

Why one guitar and nothing else like it: the default model gives vocals,
drums, bass and *other*. With no keys in the song, *Other* is the guitar,
and muting it takes out exactly your part.

A shape that fits the shots (times can move; then change `song_at`):

| Song time | What | Used in |
| :--- | :--- | :--- |
| 0:00-0:08 | intro, whole band | shots 1-3 |
| 0:08-0:33 | verse 1, guitar clearly heard under the voice | shots 2, 4 |
| 0:33-1:10 | chorus 1 and verse 2, sung throughout | shots 5, 6 |
| 1:10-1:45 | your best 30 seconds of guitar, with some singing | shot 7 |
| 1:45-2:00 | ending | |

Sing clearly. Save it as `~/Music/<your title>.wav`. The commands below say
`My Song`; use your title there, and in the `song:` and `stems:` lines of
`shots.yaml`.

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
riffkit "My Song.wav" --output ~/riffkit-projects
```

Stop recording a few seconds after `Separating stems: My Song.wav` appears.
**Leave Riffkit running.** By the README's timing (11 minutes for a song of
3:42), 2 minutes of song takes about 6.

### 2. Stems out (0:17-0:30), `2-stems-out.webm`, 13 s

**On screen:** the same Konsole window.

**Do:** when `Transcribing lyrics` appears, start recording. Let it reach
`Done!`, then type:

```bash
ls ~/riffkit-projects/scnet-large/"My Song"
```

Hold for 5 seconds on the list: `vocals.wav`, `drums.wav`, `bass.wav`,
`other.wav`, the `.RPP` and `lyrics.json`. Set `start` so that `Done!`
appears about 3 seconds into the shot.

### Between shots, off camera: fix the lyrics

```bash
riffkit edit-lyrics ~/riffkit-projects/scnet-large/"My Song"
kate ~/riffkit-projects/scnet-large/"My Song"/lyrics_edit.txt
riffkit edit-lyrics ~/riffkit-projects/scnet-large/"My Song" --apply
```

Correct any wrong words, save, then run the last line **even if nothing was
wrong**: it also puts the song on the TV page. It prints the TV address.

### 3. The project (0:30-0:40), `3-project.webm`, 10 s

**Before:** open it, cursor at **0:00**, stopped. Make the tracks tall
enough to read their names.

```bash
reaper ~/riffkit-projects/scnet-large/"My Song"/"My Song.RPP"
```

**On screen:** REAPER, full screen: Vocals, Lyrics, Drums, Bass, Other,
Original (muted).

**Do:** press Space. Let it play 10 seconds.

### 4. Mute the guitar (0:40-0:54), `4-mute-guitar.webm`, 14 s

**Before:** cursor at **0:20**, stopped, nothing muted but Original. Rest
the mouse near **M** on the Other track.

**Do:** press Space. After 5 seconds of music, click **M** on **Other**.
Move the mouse away and let it play 10 more seconds.

### 5. Lyrics on the TV (0:54-1:08), `5-tv-lyrics.webm`, 14 s

**Before:** Other still muted, cursor at **0:40**, stopped. Open the
address `--apply` printed in the browser, and press **F11**:

```
http://localhost:8080/karaoke.html?src=songs/My%20Song.json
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

**Do, on the phone:** tap **Play**. After 5 seconds tap **Vocals** (mute).
After 5 more tap **Vocals** again. Let it play 5 more.

Copy the phone's file to `~/Videos/riffkit-demo/clips/6-phone.mp4`.

### 7. Play along (1:24-1:54), `7-play-along.mp4`, 30 s, one take

**Film this with the phone**, sideways, on a stand, 1080p at 30 fps, HDR
off. In the picture: you, the guitar, and the screen with the lyrics
behind you.

**Sound is the phone's microphone**, so play REAPER through **speakers, not
headphones**. Film 10 seconds first and listen: your guitar should be a
little louder than the band.

**Before:** only Other and Original muted, cursor at **0:50** (20 seconds
early, to get your hands on the guitar). The karaoke page open in the
browser with F11.

**Do:** start the phone filming. The phone can't also be the remote, so
Alt+Tab to REAPER, press Space, and Alt+Tab back to the lyrics. Play from
1:10 to the end. One take, no cuts; the caption says so. Pick the best 30
seconds with `start`.

### 8. End card (1:54-2:00)

Made by the script. Its text is in `shots.yaml`; keep the last line true
to who wrote and played the song.

## 5. Line the clips up

Open each clip in a player that shows the time, and set in `shots.yaml`:

| Shot | Set `start` to |
| :--- | :--- |
| 1, 2, 7 | where the shot should begin |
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
- Everyone on the recording agreed.
- Close #39 once the video is up.
