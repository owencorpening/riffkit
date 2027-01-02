# The tempo of every live version

Made on 2027-01-02. `scripts/tempo_report.py` reads a folder of split shows and puts the tempo of
every version of a song side by side: a CSV, and one page that opens offline.

```bash
.venv/bin/python scripts/tempo_report.py                     # ~/Music/riffkit, all finished shows
.venv/bin/python scripts/tempo_report.py --title "Fire" --show 1970
```

**It only reads the shows.** Songs are decoded to memory. Everything it writes goes to
`~/oat-data/riffkit-tempo` or the folder after `--output`, and it refuses a folder inside the shows
or inside `~/Music`. It runs on one thread, at the lowest priority.

## What the numbers mean

| | |
| :--- | :--- |
| **BPM** | The middle of all the tempos in the song, each measured over 8 beats |
| **Start, end** | The same over the first and the last 20 seconds of steady playing |
| **Range** | From the slowest to the fastest part, without the outermost twentieth on each side |
| **How sure** | How much of the song, from its first steady beat to its last, has this tempo: sure from 75%, fairly sure from 50%, unsure below |
| **No steady beat** | Less than 30 seconds of it, or less than a quarter of the song |

- **Talk, tuning and applause** have no evenly spaced beats that the model hears clearly, so they drop
  out. A beat counts only if the 8 beats around it are evenly spaced and the model is at least 80% sure.
- **Counted another way.** The finder may hear one version at 90 and another at 180. A version at about
  2, 3, 1/2 or 1/3 times the tempo of most others is marked, and both numbers are shown. The chart and
  "fastest" use the one that compares, and say what was found.
- **Names** are joined by `titles.txt` in the output folder, which you can edit. Capitals and
  punctuation never matter. Names that look alike and aren't in it are listed, not joined.

The limits above were chosen on 16 real songs from three Hendrix shows, and then left alone.

## How well it does

- **Songs made in code** at 84, 120, 152 and drifting from 100 to 110: all within 2%, and no beat in
  hiss. They also have to pass in CI, with the real model.
- **Real songs:** nobody has checked them by ear yet. For 15 versions a second method, without the
  model, looked at how the sound repeats. In all 15 it repeats at a speed within 7% of the one found.
  That was the only range it looked in, so it can't rule out half, double or three times.
- **Time:** 24 seconds a song on average on an AMD Ryzen 7 5700U, one thread, with other work running.
  A second run only listens to new or changed files.

## Where it is weak

- **The whole song can be counted another way.** Red House was found at about 150. A slow blues is
  usually counted at a third of that, about 50. When every version is counted the same way, nothing shows it.
- **Half against half.** If as many versions are counted one way as another, the report says so, and
  doesn't know which is right.
- **Steps.** The model's times come in steps of 20 ms, so a tempo is about 1% off at 180 and less when slower.
- **The tape's speed.** An old recording that runs fast gives a faster tempo. The report can't tell.
- **A drum solo** makes a song unsure, because it has no steady beat.
- **Cuts and titles** come from the split, which can be wrong too.
