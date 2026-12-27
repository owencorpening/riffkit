# Riffkit and its alternatives

## Summary

The closest rival is StemDeck. It is free, runs on your own computer, splits songs into six stems and exports a REAPER project. It installs as an app on Windows, macOS and Linux, and it finds the key, the tempo and the song's sections, which the current Riffkit release doesn't. Moises is the closest paid one, with the most stem types and apps for phones, computers and Apple TV. If you want stems without leaving a REAPER project you already have, STEMwerk does that. Riffkit wins on what is in the project and how a band uses it: timed lyrics and the original mix sit in the REAPER project with the stems, a phone controls that same playback while the words are on a TV, and a concert recording can be split into songs (beta). It loses on speed, install effort, platforms and musical information. If you don't use REAPER, StemDeck or Moises is the better choice.

## Feature comparison

"Not listed" means the pages we read don't mention it, not that it is missing. Riffkit's column is the current release, 0.1.0-beta.1.

| Feature | Riffkit [1] | StemDeck | StemTube | STEMwerk | Moises | LALAL.AI | RipX DAW | Capo (Mac) | Anytune Pro+ | Ultimate Guitar |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Price | Free (MIT); its stem models are for non-commercial use. REAPER is separate | Free (AGPL-3.0) [2] | Free (MIT) [5] | Free (MIT) [7]. REAPER is separate | Free tier. US App Store: Premium $5.99/mo or $39.99/yr, Pro $29.99/mo [8]. Its site shows the full price table only after login [9] | Free Starter plan; Lite $7.50/mo ($90/yr); Pro $15/mo ($180/yr) [13] | One-time: £99, or £198 for PRO; on sale at £69 and £138 until 2027-01-01 [16] | Free; Pro $39.99/yr; Platinum $49.99/yr [18] | $14.99, add-ons $4.99 each [20] | Free; $9.99/mo or $59.99/yr in the description. The purchase list also has yearly prices from $22.99 to $39.99 [21] |
| Processing | Your computer | Your computer [2] | Your own computer or server [5] | Your computer [7] | You upload the song [9] | Cloud; on your computer with Pro [14] | Desktop app [16] | Your Mac [19] | On the device; unconfirmed for every feature | Doesn't process your recordings |
| Platforms | Linux; Windows in progress; macOS untested | Windows, macOS, Linux, Docker [2] | Windows, macOS, Linux [5]; also a one-click desktop edition [6] | Windows, macOS, Linux [7] | iPhone, iPad, Android, web, desktop [9]; Apple TV [8] | Web, Windows, macOS, Linux [14]; iPhone, Android [13] | Windows, macOS [16] | Mac [18]; a separate iPhone and iPad app [19] | iPhone, iPad [20] | iPhone, iPad [21] |
| Stems | 4; 6 with `htdemucs_6s`, which is for research and personal use | 6, plus lead and backing vocals [2] | 4 or 6; 17 with an NVIDIA GPU [5] | 4 or 6, plus a drum-kit split [7] | 27 types, across plans [9] | 10 in the cloud, 7 on your computer [14] | Yes; number not listed [17] | Isolates instruments and vocals [18] | Solos or mutes vocals or instruments [20] | No |
| REAPER | A project per song: stems, the original mix (muted) and timed lyrics | Exports a project: stems, an optional click and one tempo value, no lyrics [3][4]. The desktop app can open it in REAPER [4] | Not listed | Runs inside REAPER and adds the stems to your open project, as tracks or takes [7] | Not listed by name. Pro has a VST plug-in for "major DAWs" [11]; Moises Studio exports DAWproject and Ableton files [12] | Pro has a VST3 plug-in, "Tested in Ableton Live, Reaper" and others [15] | PRO has a plug-in for REAPER 5.97 or later [16] | Not listed | Not listed | No |
| Slows down, same pitch | Yes, from 50% | Yes, from 50% [2] | Yes [5] | REAPER's own | Yes [10] | Not listed | Changes tempo [17] | Yes [18] | Yes, from 5% [20] | Not listed |
| Loops | Yes: two marks, a lyric line, or a region in REAPER; sections are suggested as regions | Yes, by dragging [2] | Yes, two marks [5] | REAPER's own | Yes, also by section [10] | Not listed | Yes [17] | Yes [18] | Yes, with steps up in speed [20] | Not listed |
| Chords | Yes, a draft: in the REAPER project, on the TV page and on the phone; not measured on real songs | Its README says "no chord detection" [2] | Yes [5] | Not listed | Yes [10] | Not listed | Shows chords and notes [17] | Yes [18] | Not listed | From its catalogue, not from your recording [21] |
| Key and tempo found | No | Yes, with a click and count-in [2] | Yes, with a click [5] | Not listed | Yes, with a click and count-in [8] | Not listed | Key [17] | Yes [18] | Not listed | No |
| Song sections | No | Yes, experimental [2] | Yes, lettered rather than named [5] | Not listed | Yes [10] | Not listed | Not listed | You mark them [18] | You mark them [20] | Not listed |
| Timed lyrics | Yes | Yes, word by word [2] | Yes, word by word [5] | Not listed | Yes, on paid plans [11] | Not listed | Not listed | Not listed | Lyrics that scroll [20] | On some tabs, with Pro [21] |
| Lyrics on a TV | Yes, a page for a TV or second screen | Karaoke mode fills the window [2] | A second window that follows playback [5] | Not listed | Has an Apple TV app [8]; lyrics on it unconfirmed | Not listed | Not listed | Not listed | Not listed | Not listed |
| On a phone | A remote for what REAPER is playing: mute parts, loop a lyric line, change speed | Opens your library and a mixer, and plays on the phone [2][3] | A full mobile version, and shared "jam sessions" (early) [5] | Not listed | Full app [8] | App [13] | Not listed | iPhone app [19] | Full app; remote control is an add-on, its details unconfirmed [20] | Full app [21] |
| Splits a concert into songs | Yes (beta) | Not listed | Not listed | Not listed | Not listed | Not listed | Not listed | Not listed | Not listed | No |

What Riffkit does that none of these do, as far as their pages say:

- **Timed lyrics in the REAPER project.** Others get stems into REAPER. Riffkit's project also has the words, timed to the song, and the original mix on a muted track.
- **A phone that runs the rehearsal.** While the words are on the TV, the phone mutes a part or loops one line of the lyrics in the same playback everyone hears. Others have full-screen lyrics or a phone app; we found none that says it does this together.
- **Splits a live concert into songs,** by its pauses or by your setlist (beta: gapless shows can miss song starts and ends).

Not unique to Riffkit: a REAPER project from a song, and running on your own computer with no upload, no minutes to count and no subscription. StemDeck does both.

Where Riffkit loses today:

- **Speed:** about 11 minutes for a song on a processor, lyrics included. StemTube's README gives 3 to 8 minutes on a processor for the stems of a 4-minute song [5]. We haven't run it.
- **Install effort:** a command line, Python, ffmpeg and REAPER. StemDeck and StemTube's desktop edition are downloads you open, and STEMwerk has installers.
- **Platforms:** tested on Linux only. StemDeck, StemTube and STEMwerk list Windows, macOS and Linux.
- **Musical information:** sections are suggested as regions named A, B and so on; not measured on real songs, and weaker on slow songs with long chord loops. Since 2026-12-26 REAPER's grid, a click track and a one-bar count-in follow the song's beats, also when they drift; StemDeck's project has one tempo for the song. Riffkit's isn't measured on real songs yet. Chords are a draft, shown in REAPER, on the TV page and on the phone, and not measured on real songs yet.
- **Stems:** 4 by default. StemDeck has 6 and splits lead from backing vocals.
- **Without REAPER** there is no player. Every other product here except STEMwerk works on its own.

## Sources

Checked dates are `YYYY-MM-DD`. Refresh at each minor release or every six months, whichever comes first.

1. Riffkit 0.1.0-beta.1: [README](https://github.com/owencorpening/riffkit/blob/v0.1.0-beta.1/README.md), [karaoke-display](https://github.com/owencorpening/riffkit/tree/v0.1.0-beta.1/karaoke-display) and `reaper_project.py` at that tag, checked 2026-12-25
2. StemDeck features, platforms and license: <https://github.com/stemdeckapp/stemdeck>, version 0.23.1, checked 2026-12-25
3. StemDeck's code at v0.23.1, for what its REAPER project holds and where the phone plays: <https://github.com/stemdeckapp/stemdeck/blob/v0.23.1/app/pipeline/reaper_project.py> and <https://github.com/stemdeckapp/stemdeck/blob/v0.23.1/static/mobile/app.js>, checked 2026-12-25
4. StemDeck's REAPER export and "Open in REAPER": <https://github.com/stemdeckapp/stemdeck/issues/1071>, checked 2026-12-25; the code is in v0.22.0 and later
5. StemTube, server edition: <https://github.com/benasterisk/StemTube_R2> (README and CHANGELOG), checked 2026-12-25
6. StemTube Desktop: <https://benasterisk.github.io/StemTube_R2/> and <https://github.com/benasterisk/stemtube-desktop-app>, checked 2026-12-25; on macOS, Intel only for now
7. STEMwerk: <https://github.com/flarkflarkflark/STEMwerk-reaper>, version 2.3.1.3, checked 2026-12-25
8. Moises on the US App Store (prices, devices, features): <https://apps.apple.com/us/app/moises-the-musicians-app/id1515796612>, checked 2026-12-25
9. Moises home page (its old pricing address now leads here): <https://moises.ai/>, checked 2026-12-25
10. Moises Play: <https://moises.ai/products/moises-play/>, checked 2026-12-25
11. Moises features by plan, lyrics and the plug-in: <https://moises.ai/blog/latest/moises-features/>, checked 2026-12-25
12. Moises Studio exports: <https://moises.ai/products/moises-studio/>, checked 2026-12-25
13. LALAL.AI plans: <https://www.lalal.ai/pricing/>, checked 2026-12-25
14. LALAL.AI desktop app, stems and local processing: <https://www.lalal.ai/desktop-app/>, checked 2026-12-25
15. LALAL.AI plug-ins: <https://www.lalal.ai/plugin/>, checked 2026-12-25
16. RipX prices, requirements and plug-in: <https://buy.hitnmix.com/>, checked 2026-12-25
17. RipX DAW features: <https://hitnmix.com/ripx-daw/>, checked 2026-12-25
18. Capo on the Mac App Store: <https://apps.apple.com/us/app/capo/id696977615?mt=12&ls=1>, checked 2026-12-25
19. Capo's own page: <https://supermegaultragroovy.com/products/capo/>, checked 2026-12-25
20. Anytune Pro+ on the App Store: <https://apps.apple.com/us/app/-/id478293637>, checked 2026-12-25
21. Ultimate Guitar on the App Store: <https://apps.apple.com/app/id357828853>, checked 2026-12-25

Not read: the Amazon listing for a "Moises TV" app, which refuses automated reading.
