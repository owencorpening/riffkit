# Audio fixtures

## star-spangled-banner-clip.mp3

23.5 seconds of real guitar, bass and singing, for `tests/test_pipeline.py`.

- **What:** the first lines of "The Star-Spangled Banner", played by the U.S.
  Army's Six-String Soldiers in 2015.
- **Source:** <https://commons.wikimedia.org/wiki/File:Star-Spangled_Banner_acoustic_string_and_vocals.ogg>
  (SHA-1 of the file used: `92406faf45ef1b32df996edf51a1254683d029e3`).
- **License:** public domain. The recording is a work of the U.S. federal
  government (Wikimedia Commons tags it PD-USGov-Military-Army); the words
  (1814) and the tune (1770s) are long out of copyright.
- **Line times:** `tests/fixtures/lyrics/star_spangled_marks.txt`.
- **Changes:** cut to the first 23.5 s with a short fade-out, tags removed,
  re-encoded as 128 kbit/s MP3:

  ```bash
  ffmpeg -i "Star-Spangled_Banner_acoustic_string_and_vocals.ogg" -t 23.5 \
      -af "afade=t=out:st=23.1:d=0.4" -map_metadata -1 -ar 44100 -ac 2 \
      -c:a libmp3lame -b:a 128k star-spangled-banner-clip.mp3
  ```
