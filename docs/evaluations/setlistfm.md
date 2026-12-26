# Song order from setlist.fm

Checked 2026-12-25 for [issue #27](https://github.com/owencorpening/riffkit/issues/27).
The question: can a command fetch a known show's setlist from setlist.fm and
save it as the file `--song-list` reads?

**No.** setlist.fm's terms don't allow keeping its data in a file, and the file
is the whole point. Nothing was built for setlist.fm.

**Since 2026-12-26, `riffkit setlist` does this with MusicBrainz instead**, for
the few shows that have a setlist there. See
[Setlist files](../../README.md#setlist-files) in the README.

## What the terms say

From the [terms of use](https://www.setlist.fm/help/terms), last updated
October 14, 2019, and the [API documentation](https://api.setlist.fm/docs/1.0/index.html):

| Subject | The terms | For riffkit |
|---|---|---|
| **Keeping data** | You may not "retain any copies of the Setlist.fm data, except for the purposes of retaining cached information for short periods" | **Doesn't fit.** The setlist file stays next to the concert, and people edit it and add hints |
| **Changing data** | You may not "reproduce, modify" or "create derivative works of" the content | **Doesn't fit.** Medleys, tapes and notes would be rewritten for the splitter |
| **Who and what for** | Non-commercial use only. An application is commercial if its main purpose is to make money | Riffkit is free, but its MIT licence lets others sell it. They couldn't use this part |
| **Keys** | Each call uses the key issued to you, and you may not share it | Fits: each user would bring their own |
| **Credit** | Show the link that comes with each setlist, wherever the data is used | Fits: a comment in the file |
| **Limits** | The terms give no number. Users report [2 requests a second and 1,440 a day](https://www.setlist.fm/forum/setlistfm/setlistfm-api/rate-limit-exceeded-bd67dc2) | Fits: one show takes one or two |

This is a plain reading, not legal advice. setlist.fm might see one person's
own file differently, but the terms don't say so.

## What to do instead

- **Now:** type the song order into a text file, as the README's
  [Setlist files](../../README.md#setlist-files) section shows.
- **Or try MusicBrainz:** `riffkit setlist "ARTIST" YYYY-MM-DD`. Its events can have a
  [setlist](https://musicbrainz.org/doc/Event/Setlist), which is
  [core data](https://musicbrainz.org/doc/MusicBrainz_Database) in the public
  domain (CC0), so keeping and changing it is fine. No key is needed. The catch
  is how few shows have one: 7 of 15 events for The Jimi Hendrix Experience, and
  3 of 32 for Grateful Dead. Built in [issue #81](https://github.com/owencorpening/riffkit/issues/81).

## What would reopen this

setlist.fm saying in writing that a free tool may save a setlist to a file on
the user's own computer. They take questions in their
[API forum](https://www.setlist.fm/forum/setlistfm/setlistfm-api).

**What I ran:** a few lookups on MusicBrainz, which was busy and refused some.
**What I didn't try:** setlist.fm's API, because that needs a key.
