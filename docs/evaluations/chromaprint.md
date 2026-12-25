# Audio fingerprints (Chromaprint, AcoustID) to confirm song names

Checked 2026-12-25 for [issue #28](https://github.com/owencorpening/riffkit/issues/28).
The question: after a concert is split, can a fingerprint confirm which song
each piece is?

## What it does

[Chromaprint](https://acoustid.org/chromaprint) turns audio into a short
fingerprint, about eight numbers a second. Its tool is `fpcalc`;
[pyacoustid](https://github.com/beetbox/pyacoustid) calls it from Python and
can compare two fingerprints. [AcoustID](https://acoustid.org/webservice) is
the online database that turns a fingerprint into a song name.

It is made to find
[near-identical audio](https://github.com/acoustid/chromaprint/blob/master/README.md),
not another performance of the same song. AcoustID's
[FAQ](https://acoustid.org/faq) says it identifies full audio files, not short
snippets.

## Licence

- **Chromaprint:** its own code is MIT, but it includes FFmpeg code, so the
  whole is [LGPL 2.1](https://github.com/acoustid/chromaprint/blob/master/LICENSE.md).
  Running `fpcalc` as a separate program would leave riffkit's MIT licence as it is.
- **pyacoustid:** [MIT](https://github.com/beetbox/pyacoustid/blob/master/LICENSE).
- **AcoustID's data:** [CC BY-SA 3.0](https://acoustid.org/license); its links to
  MusicBrainz are CC0.

This is not legal advice.

## Cost

- **Fingerprints on your own computer:** free, no account. `fpcalc` is a 5 MB
  file, and the 90-minute test show took 5 to 7 s.
- **AcoustID lookups:** need a registered application key. Free for
  [non-commercial use](https://acoustid.org/webservice), at up to 3 requests a
  second. Commercial use has [paid plans](https://acoustid.biz/) from €50 a
  month, with the first 10,000 searches free.

## Fit for this repo

I compared fingerprints directly, without the service. A score is the share of
the fingerprint that matches: 1 is identical, 0 is nothing. "pyacoustid" is its
own comparison, which only looks about 15 s either way. "Any shift" is the same
measure, trying every position. Each cell gives the lowest to highest score,
over whole songs.

| Compared with the right cut of the song | Pairs | pyacoustid | Any shift |
|---|---|---|---|
| Same show, another copy (78 and 192 kbit/s) | 13 | 0.78–0.84 | 0.78–0.84 |
| Same copy, re-encoded at 32 kbit/s | 13 | 0.90–0.93 | 0.90–0.93 |
| Cut 5 s late | 13 | 0.67–0.73 | 0.67–0.73 |
| Cut 15 s late | 13 | 0.07–0.11 | 0.95–0.98 |
| Cut 30 s late | 13 | 0.00 | 0.78–0.83 |
| Same recording played 0.5% fast | 7 | 0.02–0.08 | 0.02–0.08 |
| Same recording played 1% fast | 7 | 0.01–0.02 | 0.01–0.02 |
| **Another performance of the same piece** | 20 | 0.00–0.01 | 0.00–0.01 |
| Different songs, same show | 78 | 0.00 | 0.00–0.01 |

- **Same recording:** one threshold works if every shift is tried. Anything
  from about 0.1 to 0.6 separates it from everything else, even when the cut is
  30 s off. pyacoustid's own comparison fails from 15 s.
- **Another performance:** no threshold works. The scores are the same as for
  unrelated music. This was an easy case, too: bands playing the same march
  from similar scores.
- **Speed:** a copy that runs 1% fast, as an old tape might, is almost lost.

A 21st pair of performances scored 0.92. Both are by the same Air Force band,
published as 2001 and 2005, so they are probably one recording with two dates. I left it out
of the table.

So a fingerprint could only name a piece if riffkit had a named copy of that
same recording. A studio version won't do. For most shows there is no such
copy, and anyone who has one already has the songs split. Riffkit's lyrics and
setlist check doesn't depend on the recording.

## Recommendation

**No.** It recognises recordings, and riffkit needs to recognise songs.

What would reopen this: riffkit being used mostly on released live albums,
whose tracks may be in AcoustID. The test would then be to look up a few
correctly split songs with a key.

**What I ran:** fpcalc 1.6.2 and pyacoustid 1.3.1 in a throwaway environment.
The show is Gothenburg 1970, cut at the hand-marked times. The performances are seven
public-domain recordings of "The Stars and Stripes Forever" by US military
bands, from [Wikimedia Commons](https://commons.wikimedia.org/w/index.php?search=filetype%3Aaudio+%22Stars+and+Stripes+Forever%22&ns6=1).
Fingerprints of only the first 2 minutes, fpcalc's default, gave the same
picture; the 0.5% speed change did a little better (0.08–0.14).

**What I didn't try:** an AcoustID lookup, because the key needs an account, so I
don't know whether this show is in its database. Nor a studio song against a
live rock version. No audio or fingerprint was sent anywhere.
