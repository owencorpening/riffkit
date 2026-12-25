"""--my-part: the stem you play yourself, muted when the project opens.

`riffkit song.mp3 --my-part bass`, or once for every song in Riffkit's
settings file (settings_file() below):

    my_part: bass

A part is named the way stem files are (see reaper_project.STEM_TRACKS), so
piano is the Keys track. "guitar" mutes every guitar track; "guitar 2" only
the second one.
"""

from __future__ import annotations

import re
from pathlib import Path

import reaper_project

NONE = "none"  # --my-part none: no part this time, whatever the settings say

FOUR = ("Vocals", "Drums", "Bass", "Other")
# The tracks each stem model fills. A model that isn't listed is only checked
# once its stems exist.
MODEL_TRACKS = {
    "scnet-large": FOUR,
    "scnet": FOUR,
    "htdemucs": FOUR,
    "htdemucs_ft": FOUR,
    "htdemucs_6s": ("Vocals", "Drums", "Bass", "Guitar", "Keys", "Other"),
}
NAMES = ", ".join(name.lower() for name, _ in reaper_project.STEM_TRACKS)


def settings_file() -> Path:
    import usage_notice

    return usage_notice.config_dir() / "config.yaml"


def parse(value) -> list[str]:
    """Track names from "bass", "bass, drums" or a list of them. ValueError
    says what is wrong."""
    items = value if isinstance(value, list) else str(value).split(",")
    names = [" ".join(str(item).lower().split()) for item in items]
    names = [name for name in names if name]
    if names == [NONE]:
        return []
    parts = []
    for name in names:
        kind, number = re.fullmatch(r"(.*?)(?: (\d+))?", name).groups()
        # Not "lead guitar": the tracks are called Guitar and Guitar 2, so it
        # would mute the rhythm guitar too.
        track = None if " " in kind and kind != "bass guitar" else reaper_project._KEYWORDS.get(kind)
        if track is None or number == "0":
            raise ValueError(f"'{name}' isn't a part Riffkit knows. Parts: {NAMES} "
                             "(or, say, guitar 2 when there are two)")
        parts.append(f"{track} {int(number)}" if number else track)
    if not parts:
        raise ValueError(f"no part given. Parts: {NAMES}, or {NONE}")
    return list(dict.fromkeys(parts))


def from_settings(path: Path) -> list[str]:
    """my_part in the settings file; [] when there is no file or no such line."""
    import yaml

    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"can't read {path}: {error}") from None
    try:
        settings = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ValueError(f"{path} isn't valid YAML: {' '.join(str(error).split())}") from None
    if settings is not None and not isinstance(settings, dict):
        raise ValueError(f"{path} should have lines like 'my_part: bass'")
    value = (settings or {}).get("my_part")
    if value is None:
        return []
    try:
        return parse(value)
    except ValueError as error:
        raise ValueError(f"my_part in {path}: {error}") from None


def muted(part: str, tracks) -> list[str]:
    """The tracks that part mutes: "Guitar" is every guitar, "Guitar 2" one."""
    kind, _, number = part.partition(" ")
    if number:
        return [t for t in tracks if t == (kind if number == "1" else part)]
    return [t for t in tracks if t.split(" ")[0] == kind]


def missing(parts, tracks) -> list[str]:
    return [part for part in parts if not muted(part, tracks)]


def why_not(parts, model: str | None = None, stems: dict | None = None) -> str | None:
    """Why these parts can't be muted, or None if they can. Give the model that
    will separate the song, or the tracks of stems that are already there."""
    tracks = MODEL_TRACKS.get(model) if stems is None else tuple(stems)
    if tracks is None:
        return None
    lost = missing(parts, tracks)
    if not lost:
        return None
    asked = " and ".join(part.lower() for part in lost)
    have = ", ".join(track.lower() for track in tracks)
    if stems is not None:
        return f"there is no {asked} stem in that folder. Parts there: {have}."
    text = f"{model} doesn't make a separate {asked} stem. Parts it makes: {have}."
    if all(part in ("Guitar", "Keys") for part in lost):
        text += (" Guitar and keys are in 'other' there, together with everything else that isn't vocals, "
                 "drums or bass. For stems of their own, use --stem-model htdemucs_6s (its weights are for "
                 "research and personal use only), or --stems with stems from another service.")
    return text
