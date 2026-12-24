# Demucs: does it stay?

Checked 2026-12-24 for [issue #30](https://github.com/owencorpening/riffkit/issues/30).
Riffkit already offers Demucs as an option beside SCNet, the default. This
page covers whether to keep it, what it does better, and whether stems help
find song boundaries.

## What it does

[Demucs](https://github.com/adefossez/demucs) splits a song into vocals,
drums, bass and other. Its `htdemucs_6s` model also splits out guitar and
piano, which neither SCNet model does. The author rates the guitar "okay" and
says the piano has "a lot of bleeding and artifacts". The original
[Facebook repository](https://github.com/facebookresearch/demucs) is archived;
the author's own copy was last updated on October 26, 2026.

## Licence

**Code:** MIT. **Weights:** no licence that allows paid use.

- In 2022 the author [wrote](https://github.com/facebookresearch/demucs/issues/327)
  that the weights "are not covered by the MIT license, and are provided only
  for scientific purposes".
- On October 26, 2026 he [updated the README](https://github.com/adefossez/demucs#license):
  the weights' licence "is not clear", he "cannot help granting a license",
  and `htdemucs_6s`, trained only on Meta's internal data, is likely under a
  non-commercial Creative Commons licence. His full words are in
  [THIRD_PARTY.md](../../THIRD_PARTY.md#demucs-optional-stem-models).
- The Hugging Face page was once tagged MIT. He
  [removed the tag](https://huggingface.co/adefossez/HTDemucs/commits/main) on
  August 31, 2026.

**For a paid Patreon tier:** don't use Demucs stems. Nobody has given
permission, and the author says he can't.

**SCNet doesn't settle it either.** Its weights are MIT, but they were trained
on MUSDB18, whose [page](https://sigsep.github.io/datasets/musdb.html) says the
tracks "can only be used for academic purposes". The question about paid use is
[still unanswered](https://github.com/starrytong/SCNet/issues/35). Separately,
stems of someone else's recording need that owner's permission, whichever model
made them. This is not legal advice.

## Cost

Free, no account. I ran every model on the repo's public-domain test clip
(23.5 s) on this laptop's processor (Ryzen 7 5700U, no GPU), one run each, with
the weights already downloaded:

| Model | Time | Peak memory |
|---|---|---|
| `scnet` | 13 s | 1.5 GB |
| `htdemucs_6s` | 20 s | 1.6 GB |
| `htdemucs` | 21 s | 1.5 GB |
| `scnet-large` (default) | 49 s | 2.2 GB |
| `htdemucs_ft` | 74 s | 2.1 GB |

Times include loading the model, and other programs were running.

## Fit for this repo

**Where Demucs is better:** a guitar stem of its own. On the test clip,
`htdemucs_6s` put the guitar on the guitar stem and left piano and drums, which
aren't in the clip, close to silent. For four stems I found no job that needs
Demucs. I measured levels only; I didn't listen or score sound quality.

**Can stems help find song boundaries?** Probably, for applause. I joined the
end of that song to its beginning with
[CC0 concert applause](https://commons.wikimedia.org/wiki/File:Sound_Effects_-_Applause_after_a_concert.ogg)
between them, about as loud as the music. The mix's level barely changes across
the join. The stems' levels do:

| Stem | During applause | When the music returns |
|---|---|---|
| Vocals (all three models tried) | drops by about 40 dB or more | returns 3 s late, when the singing starts |
| Guitar (`htdemucs_6s`) | drops by about 50 dB or more | returns in the same second |
| Drums (`htdemucs`, `htdemucs_6s`) | jumps: the applause lands here | falls as the applause fades |
| Other (`scnet-large`) | stays loud: the applause lands mostly here | no clear change |

- **Vocal entries** show that a song is under way, not where it starts.
- **Drum stems** need care. The splitter reads drums as "the song has started",
  and Demucs hears applause as drums.
- **The hard cases are untested:** songs that run together, guitar feedback,
  and a crowd that shouts or sings. This was one artificial join with no drums
  in the song. The Gothenburg show wasn't used, because this test was limited
  to audio with a licence that allows it.

## Recommendation

**Adopt: keep Demucs as it is, optional and off by default.** The reason is
`htdemucs_6s`, the only built-in way to get a separate guitar stem. Keep SCNet
as the default, and use neither for a paid tier until the rights are clear.

- **Could go:** `htdemucs_ft`. It took 1.5 times as long as SCNet-large here
  and gives the same four stems.
- **Worth a try for boundaries:** the `htdemucs_6s` guitar and vocal stems, on
  short clips around each likely boundary, scored against a marked show.
- **Needs an update:** [THIRD_PARTY.md](../../THIRD_PARTY.md) says the author
  has made no later statement on the weights. He now has.

**What I ran:** the five timings, and the join through `htdemucs`,
`htdemucs_6s` and `scnet-large`. **What I only read:** the licences, the
author's statements and his notes on quality. No audio is committed.
