# stem-separation: Isolate Parts for Practice

This workflow is the backbone of **Riffkit**'s **Learning** and **Rehearsal** modes, allowing you to quickly strip out an instrument or create customized backing tracks for your bandmates.

It focuses on automating the process of taking a single audio file and **stemming** it (splitting it into its component tracks: Vocals, Drums, Bass, Other).

---

### 💡 Core Function

The goal is to provide a seamless process to:

1.  **Extract** individual tracks (**stems**) from a stereo mix (MP3, WAV, etc.) using AI tools.
2.  **Import** those stems into a **REAPER Project Template** (`.RPP`) with tracks correctly labeled, routed, and ready for practice.

This transforms any song into a customizable practice tool where you can mute your own instrument, slow down the tempo, and start playing along.

---

### ⚙️ Workflow & Dependencies

This component acts as a **workflow wrapper** around powerful external AI models.

| Step | Action | Required Tool/Dependency | Output |
| :--- | :--- | :--- | :--- |
| **Step 1: Stemming** | Split your audio file with SCNet-large, or a Demucs model if you ask for one. | Installed with Riffkit | 4 WAV files: `vocals.wav`, `drums.wav`, `bass.wav`, `other.wav` |
| **Step 2: Project Creation** | Riffkit writes a `.RPP` with the stems on named tracks. | **`riffkit/reaper_project.py`** | A REAPER project: Vocals, Drums, Bass, Other, plus the original mix muted. |

#### Stem models and their licenses

SCNet-large is the default, and its weights are MIT-licensed. Demucs is
optional. Its weights have no clear license, and their author says he can't
grant one, so they are for research and personal use only: don't use stems
split with Demucs for anything commercial. [THIRD_PARTY.md](../THIRD_PARTY.md)
has the details for both.

* *Note: This repository does not host the stem separation code; it only provides the post-processing and REAPER integration steps.*

---

### 🚀 Usage Instructions

#### Option A: Automated (recommended)

Run `riffkit.py` from the repo root. It separates the stems (model
`scnet-large`, WAV output) and writes a project file next to them:

```bash
./riffkit.py song.mp3 --output ~/music/projects
```

Open `~/music/projects/scnet-large/song/song.RPP` in REAPER. The four stems
are on their tracks and the original song is on a muted last track, so
you can switch between the mix and the parts. Nothing to import.

Other models: `--stem-model scnet` is faster and smaller;
`--stem-model htdemucs_6s` (Demucs, see above) adds guitar and piano stems, on their own
Guitar and Keys tracks. Stems from Moises, LALAL.AI or the like: add
`--stems <folder>` and Riffkit skips separation (see the main README).

#### Option B: Manual

1.  Run `demucs -n htdemucs_ft song.mp3` directly (research and personal use only, see above). Stems land in `separated/htdemucs_ft/song/`.
2.  Open any REAPER project with tracks named Vocals, Drums, Bass and Other,
    such as `stem_template.RPP` in this folder.
3.  **Actions** → **Show Action List** → **Load ReaScript** → select `import_stems.lua`,
    run it and pick any one stem file. It places each stem on its matching track by
    the same names Riffkit uses, adds a Guitar, Keys or "Guitar 2" track when a stem
    needs one, and lists the files it skipped (`no_vocals`, `instrumental` and the like).

You now have a fully functional practice project. Mute your own instrument track to play along, or lower the Bass track for **Joey** to practice his part.

---

### 🛠️ Next Steps & Future Development

* **Batch Processing:** Developing tools to process an entire setlist of songs at once.
* **Model Configuration:** Still to document: Demucs `--shifts` and overlap settings, and whether UVR's RoFormer models do better on live recordings.
