# Changelog

## Unreleased

- **Lyrics on an NVIDIA GPU:** Whisper now follows `--device` like the stems do, and `riffkit transcribe` has the option too. `auto`, the default, uses an NVIDIA GPU if there is one. If it fails, Riffkit says so and goes on with the CPU. Whisper needs cuBLAS for CUDA 12, which PyTorch's CUDA build doesn't bring ([devices.md](https://github.com/owencorpening/riffkit/blob/main/docs/devices.md)). Not yet tried on a real GPU. Without one, nothing changes.

## 0.1.0 (2026-12-28)

First release on PyPI. Splitting concerts is still beta.

- **`riffkit --version`** says which version you have.
- **Solos your setlist doesn't list:** when a solo runs straight into a song, setlist mode (beta) used to start that song at the solo. Now it starts where the drums come in, and is marked CHECK with the time it had before. On the one concert with marked times, a setlist of titles only now gets 26 of 26 starts and ends within 5 seconds, against 24 before; with `(solo)` lines nothing changes. After a clear pause, Riffkit only says that the opening may be a solo. It needs a transcript, and it was fitted to that one concert, so listen to what it marks.
- **Lyrics of songs you add:** in a project with several songs, the TV page and the phone now show the lyrics and chords of the song at the play position, and nothing between songs. Songs added before this have to be added again. Run `riffkit setup-reaper` again to get the new pages and action. A song you move in REAPER afterwards isn't followed.
- **`riffkit transcribe concert.mp3`** makes the transcript that setlist mode (beta) reads, so you no longer need a copy of the source for it. It says about how long it will take, and after a stop the same command goes on after the last finished piece. The transcript is written once, at the end. `scripts/transcribe_concert.py` runs the same code, and now asks for `--force` to replace a transcript that is there already.
- **Music that setlist mode (beta) leaves out is named:** under the boundaries list, Riffkit now gives the times of any playing of a minute or more before, between or after the songs, and says how to keep it. Before, only a gap in the times showed that it was in no file. Applause, talk and tuning aren't named. It can miss a whole band playing much quieter than the songs. No boundary moves.
- **Lead and backing vocals, measured only:** nothing changes in Riffkit. `scripts/measure_backing_vocals.py` tests the one model whose licence allows splitting them, on made-up mixes. It passed the easiest ones and can't split a duet; real songs come next ([results](https://github.com/owencorpening/riffkit/blob/main/docs/evaluations/backing-vocals.md)).
- **Stems in a project you already have open:** the new REAPER action "Riffkit - add stems to this project" puts a song's stems, lyrics, chords, click and original mix in it as new tracks, at the edit cursor or at the start. Your own tracks, tempo and markers stay as they are, and one Undo takes the new tracks out. `riffkit song.mp3 --add-to Gig.RPP` does it for a saved project. A song you've done before isn't split again. Run `riffkit setup-reaper` again to get the action and the new phone page. Tried in REAPER 7.45 on Linux.
- **Songs that end in feedback, now by default:** `--setlist-mode` (beta) ends a song where guitar feedback seems to take over, and marks it CHECK with the time it had before. On the one concert it was fitted to, 26 of 26 starts and ends are within 5 seconds, against 24 before. On another it could cut a song short: `--no-trust-feedback` goes back to only marking the song. `--trust-feedback` still works and changes nothing.
- **Correct a wrong chord:** `riffkit edit-chords "My Song"` writes the chords to a text file, and `--apply` puts your changes in the project, on the TV page and on the phone, and leaves the rest of your project alone. Running Riffkit on the song again keeps them. `--redo-chords` starts over.
- **Sections, a suggestion:** new projects open with regions for the parts of the song, and the phone remote has a button to loop each. A new part starts where a role changes, such as a solo, a new verse or a break, not each time the chords go round. Parts that sound alike get the same letter, A, B and so on; Riffkit doesn't guess which is the chorus. Expect to correct some, most of all in slow songs with long chord loops. A cycle that goes round, such as three rounds of a 12-bar blues, is mostly one part. Not yet measured on real songs, which `scripts/score_sections.py` does against parts you mark. Running Riffkit on a song again now keeps the regions and markers in its project. `--no-sections` skips the suggestions.
- **Chords, a draft:** each run finds the song's major, minor and seventh chords in the stems without vocals and drums, and saves them as `chords.json`. They are on a Chords track in REAPER, on the TV page (the current and the next one) and on the phone (the current one), and they move along when you shift the pitch. Run `riffkit setup-reaper` again to get the new pages. `N` is a stretch it can't tell. `--no-chords` skips it. Right for 92% of the time on songs made in code; not yet measured on real ones, which `scripts/score_chords.py` does against a chart you type. Nothing to download.
- **A show's song order from MusicBrainz:** `riffkit setlist "Grateful Dead" 1969-09-29`, or a link to an event or a live album there, writes the text file that `--song-list` reads. Few shows have a setlist there, so you'll often still type it by hand.
- **A click track and a one-bar count-in:** both follow the song's beats, also when it drifts or is slowed down, and both are off when the project opens. The phone remote has a button for each. Lyrics and loops stay in time with the count-in. With no steady beat there is neither, and Riffkit says why. Run Riffkit on a song again to get them, and `riffkit setup-reaper` for the new phone page.
- **REAPER's grid follows the song:** bar 1 is on the first downbeat, and bar lines and the metronome stay with a song that drifts, instead of 120 BPM for every song. Stems, lyrics and MIDI notes don't move. With no steady beat it is 120 BPM as before, and Riffkit says so. Run Riffkit on a song again to get it. Not yet checked on real songs.
- **Beats and bars:** each run finds the song's beats and the first beat of each bar and saves them as `beats.json`, beside the lyrics. If there is no steady beat, or something goes wrong, Riffkit says so and the project is finished anyway. A `beats.json` that is there already is kept. `--no-beats` skips it. Not yet checked on real songs; `scripts/score_beats.py` compares it with bars you mark by ear. The model (8 MB) downloads the first time.
- **Choose what splits the stems:** `--device auto`, `cpu`, `cuda` (NVIDIA) or `mps` (Apple Silicon). `auto` is the default and picks as before. If the GPU isn't there, runs out of memory or fails, Riffkit says so and does the song on the CPU. No GPU has been tried yet: `scripts/benchmark_devices.py` times each device a computer has.
- **License:** the Riffkit name, logo and brand images are not covered by the MIT license; the code still is. The source package no longer has the brand folder.
- **Install with uv:** `uv tool install --python 3.13 git+https://github.com/owencorpening/riffkit`. It gets that Python if you don't have it, and PyTorch's CPU-only build, on upgrades too. You still need ffmpeg. The installer and pipx work as before.
- **`riffkit doctor`** gives uv commands if you installed with uv, and pipx commands if you used pipx.
- **Python 3.15** is refused with a clear message. A library Riffkit needs doesn't support it yet.
- **Usage notice:** clearer wording, and it now also says that splitting songs into stems with the free version is for non-commercial use only, as the README already did. You'll be asked to confirm it once more. `riffkit --help` says it too.
- **The notes as MIDI tracks:** `--midi` writes the notes heard in the vocals, bass and guitar stems, each on a MIDI track right under its stem. It's a draft to correct by ear, silent until you add an instrument. It works with `--stems` too. The default model makes no guitar stem, so there you get vocals and bass. Off by default.
- **Loop a region from the phone:** the phone remote shows a button for each region in the REAPER project. Tap one to loop it from its start. Regions you add, rename or move show up without a reload. Run `riffkit setup-reaper` again to get the new page.
- **Several songs in one run:** `riffkit song1.mp3 song2.mp3` or `riffkit <folder>` makes a project for each. If one fails the rest still run, and a summary lists what worked.
- **The key, and "play it in G":** each run guesses the song's key and says how sure it is, or that it can't tell. `riffkit shift-pitch "My Song" to G` works out the shortest shift. It's a guess: check it by ear.
- **A page instead of typing:** `riffkit app` opens a page in your browser. Drop songs on it, choose the folder, your part and lyrics, and open the finished projects in REAPER. It runs on your computer only. Tried on Linux, not yet on Windows or macOS.
- **Riffkit in the applications menu (Linux):** `riffkit setup-menu` adds it, so the page opens with a click, and `riffkit remove-menu` takes it out. If it can't start, a notification says why. The page's Quit button now also works while a song is being made, after asking.
- **Other users of the same Linux computer** can no longer use your page, even if they saw its address.
- **Your own part muted:** `--my-part bass` opens the project with that stem muted and the rest playing. Set it once with `my_part: bass` in Riffkit's `config.yaml`. Earlier notes said your part was muted already; only the original mix was, and without the option that is still so.
- **From inside REAPER:** the new action "Riffkit: make practice projects" does the same in the background and opens each project in a new tab. `riffkit setup-reaper` installs it. Tried on Linux, not yet on Windows.
- **Tuning:** each run says how far the song is from A=440, to the nearest semitone. `riffkit shift-pitch <song folder> a440` corrects it, or give a number of semitones; `--shift-pitch` does it when the project is made. Drums and the stem files don't change. Not yet checked on real recordings.
- **TV and phone pages follow the open project:** open `karaoke.html` and `remote.html` once, with no `?src=`. They change with REAPER's project tabs, and the phone has Previous song and Next song buttons. Run `riffkit setup-reaper` again to get the new pages. Projects made before this need `?src=` or a second run.
- **A loop that speeds up:** on the phone remote, "Speed up each pass" plays a loop from 60% to 100%, 5% faster each time it comes round. You can change all three.
- **Slower:** the phone remote goes down to 25% (it was 50%). How 25% to 45% sounds hasn't been checked by ear yet. Run `riffkit setup-reaper` again to get the new page.
- **Corrected lyrics are kept:** running Riffkit on a song again no longer discards what you fixed with `edit-lyrics`. Delete the song's `lyrics.json` to start again.
- **One-step install:** one command checks for Python, pipx and ffmpeg, gets what is missing after asking, and installs Riffkit. Works on Linux; Windows is in progress.
- **Correct lyrics before they reach the TV:** `riffkit edit-lyrics` writes a song's lyrics to a text file, and `--apply` puts your changes back with the timing kept.
- **Lyric timing can be measured:** `scripts/score_timing.py` compares a song's lyric times with ones you mark by ear and says how early or late each line is. It doesn't change where lines land.
- **Looping a line stops with the line:** for lyrics from a `.lrc` file or LRCLIB, a line now ends with its last sung word instead of where the next line starts, on the Lyrics track, the TV page and the phone. Run Riffkit on a song again to get it. Measured on one 23 s clip only.
- **Line ends can be measured too:** `scripts/score_timing.py` also says how early or late each line ends, if your file has the ends.
- **Concerts:** splitting is marked beta, and splits it isn't sure of are marked CHECK.
- **Fixed:** a song with a double quote in its file name opened in REAPER with its Original track missing.
- **Stem levels:** if a stem was too loud for its file, only that one was turned down, which changed the balance. Now all four are turned down together. Stems of a mono song are no longer 3 dB too quiet.
- **Late lyric lines:** a heard line that starts with a long sung word could show up to about 1.7 s late, on its second word. Found and fixed on one 23 s clip; not yet checked on other songs.
- **A rare crash:** separating could fail at random when a song was a few milliseconds longer than a multiple of 10 seconds.
- **Failed separations:** a full disk, Ctrl+C or a crash no longer leaves some of the stems behind, and the message says what went wrong in one line, such as not enough memory.

## 0.1.0-beta.1 (2026-12-21)

First beta.

### What's in it
- **Song to REAPER project:** splits a song into vocals, drums, bass and other stems, times the lyrics to the music, and builds one REAPER project per song, with the original mix muted.
- **Stems:** SCNet-large is the default stem model (MIT-licensed weights). `--stem-model scnet` is faster. The Demucs models stay available but are for non-commercial use. Model weights download on first use and are checked against a pinned SHA-256.
- **Stems you already have:** `--stems DIR` skips separation. Guitar and Keys get their own tracks when the stems include them.
- **Concerts:** splits a concert into songs by its pauses (gapless sets included: drums decide where a song starts after a solo), or by its setlist.
- **Install and setup:** install with pipx, CPU-only PyTorch by default with a GPU option, `riffkit doctor` to check the computer, `riffkit setup-reaper` for the karaoke screen and phone remote.
- **Usage notice:** the README and the first run say to use Riffkit only on audio you have the right to use.

### Platforms
Tested on Linux. Windows support is in progress. macOS is untested.
