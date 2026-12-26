# Showing how close your singing is to the recorded vocal

Checked 2026-12-25, for issue #2. Research only: nothing was built.

## Answer

**Feasible. Later, not now.** Pitch reading is good enough, on the microphone and on the Vocals stem. What limits it is practical:

- **It needs headphones.** From speakers, the app hears the recorded singer and scores that as you.
- **It only works on the computer running REAPER.** A phone or TV can't use its microphone on Riffkit's pages.

Before building anything, try it in REAPER: ReaTune, which comes with it, draws the pitch of a vocal as a line ([steps](#try-it-first-without-any-code)).

## What a singer needs to see

- **Two lines on one scale:** the tune ahead of you and your own voice drawn over it, so you can see the next note coming.
- **High, low or on it.** Within 50 cents (half the distance to the next key on a piano) counts as on it. Vibrato alone swings about that far, so anything stricter flags good singing.
- **Any octave counts,** so a low voice can practise a high part.
- **How fast:** under about 200 ms from voice to screen. In a [2014 study](https://speech.di.uoa.gr/ICMC-SMC-2014/images/VOL_2/1693.pdf), 20 people rated a pitch pointer with 93 to 743 ms of audio per reading. The best rated took 372 ms of audio and moved every 186 ms. All six were rated 4.6 to 5.2 out of 7, so steadiness mattered as much as speed.
- **A summary at the end** of which lines were off can take as long as it likes.

## Three ways to do it

| | Web page with the microphone | Python program | REAPER's ReaTune |
|---|---|---|---|
| Delay of the pitch reading, measured | 46 ms (pitchy) | 84 ms (SwiftF0, live) | Not measured |
| Shows your voice against the tune | Yes | Yes | No: one vocal per window |
| Follows the song | Yes, as `karaoke.html` does | Has to ask REAPER | Yes |
| Works on a phone or TV | No (below) | No | No |
| New to install | Nothing: 33 KB in the page | A window toolkit and a microphone library | Nothing |
| To build | One page, plus the tune's pitch from Python | The most | Nothing |

The delays leave out the sound card and the screen, which weren't measured.

## Can a page on the home network use the microphone?

**No, not over plain http, which is how REAPER serves the pages.**

- **The rule:** browsers give the microphone only to secure pages: https, or a page from the same computer (`localhost`). Otherwise [`navigator.mediaDevices` is undefined](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia).
- **Each browser:** [Chrome](https://www.chromium.org/Home/chromium-security/deprecating-powerful-features-on-insecure-origins/), [Firefox since 68](https://blog.mozilla.org/webrtc/camera-microphone-require-https-in-firefox-68/) and [Safari](https://webkit.org/blog/7763/a-closer-look-into-webrtc/) all say so.
- **Checked in Chrome here** with a test page: at `http://localhost` the microphone interface is there. At this computer's own network address, the same page has none.

**So `http://localhost:8080/...` on the REAPER computer works,** and nothing else does today. Ways round it, none good for a first version:

- Chrome has a [setting that trusts one http address](https://www.chromium.org/Home/chromium-security/deprecating-powerful-features-on-insecure-origins/). It's meant for testing and has to be set by hand on every device.
- An https server beside REAPER, with a certificate every phone has to accept. I found nothing that says REAPER's own web server can do https.

## Pitch finders

Riffkit is MIT, so GPL code can't be added. That rules out aubio and the npm package `pitchfinder`.

| Tool | Runs in | Licence | Size |
|---|---|---|---|
| [pitchy](https://github.com/ianprime0509/pitchy) 4.1.0 | Browser | MIT, and so is the `fft.js` it uses | 33 KB. Last release January 2024 |
| [SwiftF0](https://github.com/lars76/swift-f0) 0.3.0 | Python | MIT, with [a caveat about its training data](compare-playing.md#licence) | 0.1 MB. It needs ONNX Runtime, which Riffkit already installs with faster-whisper |
| [pYIN in librosa](https://github.com/librosa/librosa) 1.1.0 | Python | ISC | 0.4 MB, plus SciPy, Numba and scikit-learn |

### Accuracy

On voice-like sounds made in code, where the true pitch is known at every moment: three voices (low, middle, high), 16 notes or several slides each. **Error** is the middle one, in cents (100 = one semitone). **Off** is the share of readings more than 50 cents wrong, including the moments where notes change.

| | pitchy: error / off | SwiftF0: error / off | pYIN: error / off |
|---|---|---|---|
| Steady notes | 0.0 / 0.7% | 2.2 / 0.1% | 3.2 / 3.6% |
| Vibrato, ±60 cents | 4.2 / 0.5% | 3.0 / 0.1% | 15.0 / 2.8% |
| Slides | 0.8 / 0% | 2.2 / 0% | 2.8 / 0% |
| Octave jumps | 0.0 / 0.4% | 2.4 / 3.2% | 3.0 / 0.8% |
| Breathy | 2.6 / 0.7% | 1.9 / 0.1% | 4.0 / 3.5% |
| Very breathy | **finds only 5% of it** | 2.2 / 0% | 7.6 / 3.8% |
| Hardly any lowest harmonic | 0.0 / **29%** | 1.9 / 0.3% | 3.6 / **20%** |

- **SwiftF0 is the steadiest.** Nothing here broke it.
- **pitchy is as exact on a normal voice, and fails in two ways:** it goes quiet on a very breathy voice, and it reads an octave off when the lowest harmonic is nearly missing. Counting any octave as right hides the second.
- **pYIN is behind both.**

### Delay

How long after a note changes the reading is right and stays right, using only sound that has already arrived. 29 note changes.

| | Middle | Worst | Work per reading |
|---|---|---|---|
| pitchy, 23 ms of sound | 23 ms | 33 ms | 0.07 ms |
| **pitchy, 46 ms of sound** | **46 ms** | **46 ms** | 0.13 ms |
| SwiftF0, waiting 64 ms | 84 ms | 116 ms | 7 ms |
| SwiftF0, its own live mode's wait of 176 ms | 192 ms | 212 ms | 7 ms |
| pYIN | 92 ms | 376 ms | 66 ms |

All but pYIN are fast enough. pYIN takes four times longer per reading than the 16 ms between readings.

## Reading the Vocals stem

The public-domain test clip (guitar, bass and singing, 23.5 s), separated with the built-in SCNet-large.

**The real vocal:** SwiftF0's notes spell out the tune. The opening reads E C♯ A C♯ E A, and "by the dawn's early" C♯ B A C♯ D♯ E, which is right for A major. A few extra short notes appear where the singer slides. pitchy and SwiftF0 differ by 7.5 cents in the middle, and by more than 50 cents on 8% of the readings.

**A known voice:** agreement isn't proof, so I put a made-up voice into the clip's own backing, as loud as the backing, and separated that.

| SwiftF0 on | Error | More than 50 cents off | "Hears" a voice in the gaps |
|---|---|---|---|
| The voice alone | 3.2 cents | 0% | 0% |
| **Its separated stem** | **3.2 cents** | **0%** | **2.8%** |
| The full mix, not separated | 5.8 cents | 3.1% | 20% |

**Separation cost no accuracy.** pitchy did as well on the stem but heard a voice in 12% of the gaps, and pYIN in 37%. Use SwiftF0 for the stem.

This is one quiet, sparse recording and one plain vowel. Expect worse with loud guitars, backing vocals or a chorus effect. Harmony singing has no single right pitch, and wasn't tried.

## Headphones, speakers and delay

**Speakers.** The microphone hears the singer plus the song in a small room. The made-up singer sang three semitones off the tune, so the two can be told apart.

| Song, compared with the singer | Readings that follow the singer: pitchy / SwiftF0 | When nobody sings, readings that look like a correct note: pitchy / SwiftF0 |
|---|---|---|
| Headphones, no bleed | 100% / 100% | 0% / 0% |
| 30 dB quieter | 100% / 100% | 18% / 61% |
| 10 dB quieter | 80% / 100% | 18% / 74% |
| Equally loud | 1% / 88% | 18% / 77% |

**The last column is the problem: stay silent and you still score.** Ignoring anything much quieter than your singing fixes the "30 dB quieter" row, not the two below it. Muting the Vocals stem should help (not tried), but instruments that play the tune still bleed in. So: headphones.

Browsers also [process the microphone](https://developer.mozilla.org/en-US/docs/Web/API/MediaTrackConstraints/echoCancellation) for phone calls. Turn off echo cancelling, noise reduction and automatic level, which are meant for speech.

**Delay.** If your voice arrives late, it's compared with the wrong moment. A perfect copy of the clip's vocal, arriving late, counts as in tune:

| Late by | 0 | 20 ms | 50 ms | 100 ms | 200 ms |
|---|---|---|---|---|---|
| Within 50 cents | 100% | 88% | 76% | 66% | 51% |

So the delay has to be measured and taken out. Sliding one line along the other found it to within 10 ms in all five tries, from 0 to 250 ms, with a singer who was a little sharp, wobbled and dropped a tenth of the notes. Those were made-up singers. As with guitar, this can't tell a late singer from a late sound card, which matters less here: it's about pitch, not timing.

## Recommendation

**Later.** It works, but it's a new practice mode, not a fix to anything Riffkit does now. Nobody has yet found out whether seeing the line helps them sing.

### Try it first, without any code

In a Riffkit project, with headphones:

1. Put ReaTune on the Vocals track and open its **Correction** tab. Play: it [draws the pitch as a line](https://www.soundonsound.com/techniques/pitch-doctor). Leave automatic correction off.
2. Add a track for your microphone, with ReaTune on it too, and put the two windows one above the other.
3. Sing along to three songs.

I read about this and didn't run it. If you catch yourself looking at the lines, build the version below. If not, close #2.

### The smallest first version

**`sing.html`**, opened as `http://localhost:8080/sing.html` on the REAPER computer, with headphones:

- the tune as a scrolling line, your voice over it, green within 50 cents in any octave
- follows REAPER's position and the open project, as `karaoke.html` does
- one slider for the delay
- no score, no saving, no phone

| Part | Size |
|---|---|
| Python: SwiftF0 over the Vocals stem, saved beside the lyrics in `songs/` | About 60 lines, and `swift-f0` as a dependency (0.1 MB) |
| The page, with pitchy copied into it | About 300 lines of our own, plus pitchy's 33 KB |
| Tests: made-up tones through both, and the page with a stand-in for REAPER | About 150 lines |

A score per line, finding the delay by itself, and phones come after that, if at all.

### What would change the answer

- **To yes:** the ReaTune try-out above gets used.
- **To no:** REAPER and the browser can't share one microphone. Some audio drivers give it to a single program. That's the first thing to test, and it wasn't tested here.

## What I ran and what I only read

**Ran:** pitchy, SwiftF0 and librosa's pYIN in a separate test environment (582 MB, mostly librosa's), the built-in separation, and the microphone check in Chrome. The scripts weren't kept.

**Only read:** Firefox's and Safari's rules, the study, ReaTune. **Not tried:** a real person at a real microphone, a phone, or a second song.
