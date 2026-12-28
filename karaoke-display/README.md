# karaoke-display: REAPER-synced lyric display

Session 2 of the lyric-sync pipeline (see
[docs/session2-karaoke-display-spec.md](../docs/session2-karaoke-display-spec.md)).
Shows the **current line** large with word-level highlighting and the
**next line** dimmed below it, synced to REAPER's playback position —
designed to be readable on a TV across a rehearsal room.

## How it works (and why this approach)

`karaoke.html` is a single self-contained page with no dependencies and
no server of its own. It uses **REAPER's built-in web browser
interface**: REAPER serves the page and exposes transport state at
`/_/TRANSPORT`, which the page polls 10×/second and extrapolates with
the wall clock between polls, so word highlighting is smooth. Every
frame maps position → line from scratch (binary search), so
seeking/scrubbing anywhere in the song snaps the display to the right
line on the next frame — it cannot get stuck.

This was chosen over an OSC bridge or a Node/websocket server because
it needs zero extra infrastructure: REAPER *is* the web server. The
prior-art x-raym karaoke script used the same interface, but only
showed the current line; this adds next-line queueing, word
highlighting, seek recovery, and gap handling.

Input is the `riffkit-transcript-v1` JSON from
[lyrics-sync/transcribe_adaptive.py](../lyrics-sync/transcribe_adaptive.py)
(format documented in
[docs/session1-transcription-notes.md](../docs/session1-transcription-notes.md)).
Plain Whisper JSON with `segments` also works — only `segments[].start/end/text`
and optionally `words[]` are read.

## One-time REAPER setup

1. REAPER → **Options → Preferences → Control/OSC/web → Add** →
   **Web browser interface**. Keep the default port (8080).
2. Note the *Web root* folder it shows (usually
   `~/.config/REAPER/reaper_www_root/`). Create it if needed.
3. Link this page into it (symlink keeps it updated with the repo):

   ```bash
   mkdir -p ~/.config/REAPER/reaper_www_root/songs
   ln -s ~/dev/riffkit/karaoke-display/karaoke.html ~/.config/REAPER/reaper_www_root/
   # the page icons, so the browser tab and a phone's home screen show riffkit's icon
   ln -s ~/dev/riffkit/karaoke-display/{favicon.svg,favicon.ico,apple-touch-icon-180.png} ~/.config/REAPER/reaper_www_root/
   ```

`riffkit setup-reaper` does steps 2 and 3 (with copies, not links). Run it
again after updating Riffkit, to get the new pages.

## Use

1. Open `http://<reaper-box>:8080/karaoke.html` on the TV, once, and
   fullscreen the browser (F11).
2. Open a project Riffkit made in REAPER and press play.

The page shows the lyrics of the project that is open, and changes with
REAPER's project tabs. A project Riffkit didn't make shows "No lyrics for
this project", with a button to load a file.

**How it knows:** making a song puts its lyrics in REAPER's `songs/` folder
(once `riffkit setup-reaper` has been run) and stores the file's name in the
project, as `riffkit` / `lyrics` in the project's `EXTSTATE`. The page reads
it with `GET/PROJEXTSTATE/riffkit/lyrics`. The name ends in a code from the
project's path, so two songs with one title don't share a file. The pages
accept only a plain file name there, never a path or an address.

**A project with several songs:** adding a song to a project (*Riffkit - add
stems to this project*, or `--add-to`) also stores, as `riffkit` / `added`, that
song's lyrics file, where it starts, how long it is, and up to three of its tracks
(a stem, Lyrics and Chords). The pages show the song at the play position, with
its times moved to match, and nothing between songs. Where two overlap, the one
that started last shows.

- A song shows only while the project has one of those tracks. So it goes when
  you delete them or undo, and also if you rename all of them.
- The place is the one it was added at. REAPER doesn't tell the pages about
  items, so a song you move later isn't followed: take its tracks out and add it
  again at the new place, which doesn't split it again.
- The project's own song, the one it was made for, counts until 2 seconds after
  its last line or chord.
- Its words and chords are the ones in the song's own folder. A correction there
  shows here too, but after `riffkit shift-pitch` on the song's own project, add
  it again: the tracks added before keep their pitch.

**Projects made before this** don't say which lyrics are theirs. Run Riffkit
on the song again, or put the file in `songs/` and open
`karaoke.html?src=songs/my-song.json`, which shows that song whatever project
is open. Demo mode and files chosen on the page don't follow either.

A wrong word or a line at the wrong time? `riffkit edit-lyrics "<song
folder>"` writes the lyrics to a text file to correct; the same command
with `--apply` updates the copy in `songs/`. Reload the page to see it.
Running Riffkit on the song again keeps your corrections.
See [Fixing wrong lyrics](../README.md#fixing-wrong-lyrics).

## Display behavior

- **Current line**: large, bold; words turn amber as they are sung
  (word timestamps from the transcript).
- **Next line**: dimmed and smaller below — clearly secondary.
- **Instrumental gaps**: after a line has been finished for 1.5 s with
  nothing imminent, the current slot shows `♪ ♪ ♪` and the upcoming
  line stays queued. Short inter-line gaps do not flicker.
- **Seek/scrub/loop**: display re-resolves from transport position every
  frame; jumps recover immediately.
- **Status chip** (bottom-left): green dot = connected to REAPER,
  red = transport unreachable (display freezes rather than drifting),
  blue = demo mode; plus song name and position.

## Phone remote (remote.html)

`remote.html` is a phone remote for one Riffkit project, served by REAPER
the same way. It uses only the commands REAPER's own web pages use.

- **Previous song / Next song** switch between REAPER's open project tabs.
  They stop the current song first (REAPER would go on playing it). Loop and
  speed start fresh with each song: no loop, 100%.
- Transport: Start, back 5 s, forward 5 s, End and Play/Pause (no Stop:
  loops and the jump buttons cover going back).
- Speed: Slower / Faster in 5% steps (25% to 150%) and 100%. Pitch stays
  the same. REAPER can't tell a web page the current speed, so the page
  sets 100% when it opens and always shows the speed it last set.
  REAPER goes no slower than 25%. How 25% to 45% sounds hasn't been checked
  by ear yet; stretching a recording that far can smear drums and voices.
- Mutes for Vocals, Drums, Bass, Guitar, Keys, Other and the Original
  mix, found by track name, each only when the project has that track
  (the Lyrics track isn't shown). A second track of a kind, like
  "Guitar 2", gets its own button. No record buttons.
- A/B loop: tap **A** at the start, **B** at the end; looping starts there.
- **Loop this line** loops the lyric line playing now;
  **+ line** / **− line** grow or shrink it. Each change pauses, sets the
  loop, then plays from its start.
- **Regions**: a button for each region in the project, in time order, with its
  name (or "Region 3" if it has none) and start time. Tap one to loop it from its
  start. No regions, no section. In REAPER, select the time and press Shift+R to
  make one.
  - The region playing now has a lighter button and a ▶. Where regions overlap,
    every one that contains the play position does. The one being looped has an
    outline and says "looping".
  - Regions added, renamed, moved or deleted in REAPER show up within a second,
    without a reload. A loop already set stays where it was: tap the region again
    to use its new place.
- **Stop loop** clears any kind (time selection, loop points, repeat).
- **Speed up each pass**: with a loop set, tap **Start**. It plays the loop
  from its start at 60% and goes up 5% each time it comes round, to 100%, then
  stays there. Set the start, target and step yourself; the phone remembers
  them. The page says where it is: "65%, next pass 70%".
  - Pausing, jumping about or losing the connection never adds a step. If the
    phone misses a pass, that speed is played once more.
  - Stopping the loop, changing song or changing the speed on the page ends
    it, and the page says so. The speed stays where it was, or goes to 100%
    with a new song.
  - The page does this, not REAPER, so keep it open with the screen on. The
    new speed starts a moment (up to about a quarter second) into the pass.
  - A speed changed in REAPER itself, or on another phone, isn't seen.
  - The loop has to be at least 1 second long.

Setup, once (next to karaoke.html):

```bash
ln -s ~/dev/riffkit/karaoke-display/remote.html ~/.config/REAPER/reaper_www_root/
```

On the phone (same Wi-Fi as the computer running REAPER), open:

```
http://<computer-ip>:8080/remote.html
```

It follows the open project, like the TV page. With
`?src=songs/<song>.json` it stays with that song's lyrics and has no song
buttons. Find the computer's IP with
`hostname -I` (Linux) or `ipconfig` (Windows).

## Testing without REAPER

Open the page with `?demo=1` (any static server, e.g.
`python3 -m http.server` in this folder): an internal clock plays the
song — **space** pauses, **←/→** seek ±5 s. Useful for checking a
transcript's line breaks before rehearsal.
