# Riffkit and its alternatives

## Summary

The field is crowded with good stem splitters: Moises and LALAL.AI split songs in the cloud, Capo and Anytune Pro+ add practice tools on a Mac or iPhone, and RipX DAW edits stems note by note on the desktop. The closest rival for learning a part is Moises, which splits up to 27 stem types and adds speed, chords, loops and lyric transcription on phone, web and desktop. Riffkit wins where none of them go: it turns a song into a ready REAPER project with timed lyrics, puts those lyrics on a room TV with a phone remote for rehearsal, splits a live concert into songs (beta), and runs on your own computer with no upload and no per-minute limits. It loses today on speed (about 11 minutes a song on a processor), on install effort, and on platforms (tested on Linux only; Windows in progress, macOS untested).

## Feature comparison

Prices are as listed on each product's official page, checked Nov 25 2026. Riffkit's row follows this repo's README.

| Product | Price | Stems | Practice tools | Runs where |
| --- | --- | --- | --- | --- |
| Riffkit | Free (MIT) | Yes: 4 (vocals, drums, bass, other); 6 with the research-only `htdemucs_6s` model | A REAPER project per song: mute any stem, slow down without changing pitch, loop; timed lyrics on a TV page; phone remote with per-part mutes and "loop this line" | Your own computer; tested on Linux, Windows in progress, macOS untested |
| [Moises](https://moises.ai/pricing/) | Premium and Pro; prices shown only after login | Yes, up to 27 stem types | Speed, chords, loops, lyric transcription | Phone, web, desktop; cloud processing |
| [LALAL.AI](https://www.lalal.ai/) | Free trial; Lite $7.50/mo ($90/yr); Pro $15/mo ($180/yr) | Yes, up to 8 types | None | Cloud |
| [RipX DAW](https://buy.hitnmix.com/) | One-time: £99 (DAW), £198 (PRO) | Yes, 6+ | Note-level editing, not a practice tool | Desktop |
| [Capo for Mac](https://apps.apple.com/us/app/capo/id696977615?mt=12&ls=1) | Pro $39.99/yr; Platinum $49.99/yr | Isolates instruments and vocals | Slowdown, loops, chord and beat detection | Mac |
| [Anytune Pro+](https://apps.apple.com/us/app/-/id478293637) | $14.99 one-time, add-ons $4.99 | "ReFrame" isolation | Speed, pitch, loops, scrolling lyrics, remote app | iPhone, iPad |
| [Ultimate Guitar](https://apps.apple.com/app/id357828853) | Pro about $9.99/mo; the App Store lists conflicting yearly prices ($29.99 to $59.99) | No | Tabs with backing tracks and synced lyrics, loop, transpose | Phone, web |

What Riffkit does that none of these do:

- Lands in REAPER: a real multitrack project per song, not a player. Players keep working in their own DAW.
- Lyrics on the room TV, synced to playback, with a phone remote that mutes parts and loops a lyric line. That's a rehearsal-room tool, not a personal one.
- Splits a live concert into songs by setlist (beta: gapless shows can miss song starts and ends).
- Runs on your own machine: no per-minute limits, no upload of the song, no subscription needed to keep using it.

Where Riffkit loses today: speed (about 11 minutes a song on a processor), install effort, and platforms (tested on Linux only).

## Sources

1. Moises plans: <https://moises.ai/pricing/>, checked Nov 25 2026
2. LALAL.AI: <https://www.lalal.ai/>, checked Nov 25 2026
3. RipX DAW: <https://buy.hitnmix.com/>, checked Nov 25 2026
4. Capo for Mac (App Store): <https://apps.apple.com/us/app/capo/id696977615?mt=12&ls=1>, checked Nov 25 2026
5. Anytune Pro+ (App Store): <https://apps.apple.com/us/app/-/id478293637>, checked Nov 25 2026
6. Ultimate Guitar (App Store): <https://apps.apple.com/app/id357828853>, checked Nov 25 2026
7. Riffkit's own features, speed and platforms: this repo's [README](../README.md) ("What to expect", "Tested on") and [karaoke-display/README.md](../karaoke-display/README.md)
