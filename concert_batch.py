"""
`riffkit batch`: concerts from a list of YouTube links, split into song files,
one show after the other. Made to run overnight.

    riffkit batch list.txt        (one show per line: LINK | artist | YYYY-MM-DD)

For each show: download the audio (yt-dlp), work out the artist and date, get the
setlist, transcribe, and split. The songs go to <output>/<artist> <date>/. What a
show needs on the way is kept in <output>/_work/<video ID>/, so a run that was
stopped goes on where it was, and a show that is finished is skipped.

The long steps run as processes of their own: one that runs out of memory or
crashes costs that show, not the night.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

OUTPUT = "~/Music/riffkit"
WORK, LOG = "_work", "shows.log"
NEEDS = "needs artist/date"
BUSY_WAITS = (60.0, 180.0)  # when MusicBrainz can't answer and nothing else has the setlist


class ShowError(Exception):
    """Why a show can't be done, in one line for the log."""


# --- The list ---------------------------------------------------------------

@dataclass
class Show:
    line: str
    video: str = ""    # YouTube's ID
    artist: str = ""
    date: str = ""     # YYYY-MM-DD
    wrong: str = ""    # what is wrong with the line

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.video}"


def video_id(link: str) -> str | None:
    """YouTube's ID of the one video a link is for."""
    parts = urllib.parse.urlsplit(link if "://" in link else f"https://{link}")
    host = (parts.hostname or "").lower()
    found = None
    if host == "youtu.be":
        found = parts.path.strip("/")
    elif host == "youtube.com" or host.endswith(".youtube.com"):
        folder, _, rest = parts.path.strip("/").partition("/")
        found = rest if folder in ("live", "shorts", "embed") else urllib.parse.parse_qs(parts.query).get("v", [""])[0]
    return found if found and re.fullmatch(r"[\w-]{11}", found, re.ASCII) else None


def read_line(line: str) -> Show:
    link, artist, date, *more = [" ".join(part.split()) for part in line.split("|")] + ["", ""]
    show = Show(line, video_id(link) or "", artist, date)
    if not show.video:
        show.wrong = "not a link to one YouTube video"
    elif any(more):
        show.wrong = "more than a link, an artist and a date"
    elif date and not (re.fullmatch(r"\d{4}-\d\d-\d\d", date, re.ASCII) and _day(*date.split("-"))):
        show.wrong = f"the date \"{date}\" isn't a day written as YYYY-MM-DD"
    return show


def read_list(path: Path) -> list[Show]:
    """Empty lines and lines that start with # are left out."""
    lines = (line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines())
    return [read_line(line) for line in lines if line and not line.startswith("#")]


# --- Artist and date --------------------------------------------------------

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = (r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
          r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?")
_YEAR_FIRST = re.compile(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")
_YEAR_LAST = re.compile(r"(?<![\d/.-])(\d{1,2})([-/.])(\d{1,2})\2(\d{4}|\d\d)(?![\d/-])")
_MONTH_FIRST = re.compile(rf"\b{_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.IGNORECASE)
_DAY_FIRST = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?:\s+of)?\s+{_MONTH},?\s+(\d{{4}})\b", re.IGNORECASE)
_LABEL = re.compile(r"^\W*(?:date|recorded|recorded on|show date|concert date)\s*[:\-–]\s*(.+)$", re.IGNORECASE | re.MULTILINE)


def _day(year, month, day) -> str | None:
    try:
        found = datetime.date(int(year), int(month), int(day))
    except ValueError:
        return None
    return found.isoformat() if 1900 <= found.year and found <= datetime.date.today() else None


def dates_in(text: str) -> tuple[set[str], list[str]]:
    """The days named in text, and the ones that can be read two ways (05-08-1970)."""
    days: set[str | None] = set()
    unclear = []
    for y, m, d in _YEAR_FIRST.findall(text):
        days.add(_day(y, m, d))
    for name, d, y in _MONTH_FIRST.findall(text):
        days.add(_day(y, _MONTHS.index(name[:3].lower()) + 1, d))
    for d, name, y in _DAY_FIRST.findall(text):
        days.add(_day(y, _MONTHS.index(name[:3].lower()) + 1, d))
    for match in _YEAR_LAST.finditer(text):
        a, _, b, y = match.groups()
        if len(y) == 2:
            this = datetime.date.today().year
            y = this - this % 100 + int(y)
            y = y if y <= this else y - 100
        read = {_day(y, a, b), _day(y, b, a)} - {None}
        if len(read) == 1:
            days |= read
        elif read:
            unclear.append(match[0])
    return days - {None}, unclear


def find_date(title: str, description: str) -> tuple[str, str]:
    """(day, why there is none). Only a day the text is clear about: a biography
    under the video has dates too, so those only count if one is marked as the
    show's, or there is no other."""
    unclear = []
    for text in (title, "\n".join(_LABEL.findall(description)), description):
        days, two_ways = dates_in(text)
        unclear += two_ways
        if len(days) == 1 and not two_ways:
            [day] = days
            years = set(re.findall(r"(?<!\d)(?:19|20)\d\d(?!\d)", title))
            if years and day[:4] not in years:
                return "", f"the title says {', '.join(sorted(years))}, but the date found is {day}"
            return day, ""
        if two_ways:
            break
        if days:
            return "", "the video gives several dates: " + ", ".join(sorted(days)[:4])
    if unclear:
        return "", f"\"{unclear[0]}\" can be read as two dates"
    return "", "the video gives no full date"


_NOISE = re.compile(r"^(?:live\b.*|(?:the )?(?:full|complete|entire)\b.*|(?:concert|show|audio|remastered|hd|hq|4k|sbd|aud|soundboard)\b.*|[\W\d]*)$",
                    re.IGNORECASE)
_SEPARATOR = re.compile(r"\s+[-–—|~]+\s+|\s*[|•]\s*|:\s+")
_PLACE = re.compile(r"\s+(?:(?:recorded )?live\b|in concert\b|full (?:concert|show)\b|(?:@|at the)\s).*$", re.IGNORECASE)


def _act(line: str) -> str:
    """Who plays, from a line such as "Artist - Live at Place (1970)"."""
    for pattern in (_YEAR_FIRST, _YEAR_LAST, _MONTH_FIRST, _DAY_FIRST):
        line = pattern.sub(" | ", line)
    line = re.sub(r"[\[(][^\])]*[\])]", " ", line)
    parts = _SEPARATOR.split(line)
    if len(parts) < 2 and not _PLACE.search(line):
        return ""  # one phrase: could be a song, a place or anything
    for part in parts:
        name = _PLACE.sub("", part).strip(" \t-–—|~,.:;\"'")
        if name and not _NOISE.match(name):
            return name
    return ""


def find_artists(title: str, description: str) -> list[str]:
    """The artist as the title has it, then the longer name the description
    opens with, if any ("Jimi Hendrix", "Jimi Hendrix Experience")."""
    artist = _act(title)
    if not artist:
        return []
    written = re.search(rf"(?<!\w){re.escape(artist)}(?!\w)", description, re.IGNORECASE)
    if artist.isupper() and written and not written[0].isupper():
        artist = written[0]  # "JIMI HENDRIX" in the title, "Jimi Hendrix" below it
    names = [artist]
    for line in description.splitlines():
        longer = _act(line) if _PLACE.search(line) else ""
        if artist.casefold() in longer.casefold() and len(longer) > len(artist):
            return [*names, longer]
    return names


# --- The setlist ------------------------------------------------------------

_ITEM = re.compile(r"^\s*(?:[-–—*•]\s+|\d{1,2}[.)]\s+|(?:\d{1,2}[.)]?\s+)?[\[(]?(?:\d+:)?\d{1,2}:\d\d[\])]?\s*[-–—|:]?\s*)(\S.*?)\s*$")
_NOT_A_SONG = re.compile(r"https?:|www\.|@|#\w|\b(?:subscribe|patreon|instagram|facebook|twitter|follow|donate)\b", re.IGNORECASE)


def described_songs(description: str) -> list[str]:
    """The songs, if the description lists them: "- Fire", "1. Fire" or "0:00 Fire"."""
    best: list[str] = []
    run: list[str] = []
    for line in [*description.splitlines(), "end"]:
        item = _ITEM.match(line)
        if item and len(item[1]) <= 80 and not _NOT_A_SONG.search(item[1]):
            run.append(item[1])
        elif line.strip():
            best, run = max(best, run, key=len), []
    return best if len(best) > 1 else []


def get_setlist(show: Show, names: list[str], description: str, path: Path, sleep=time.sleep) -> str:
    """Write the setlist file. Returns where it is from, or "" if nobody has it."""
    import musicbrainz_setlist as mb

    songs = described_songs(description)
    asked: list[str] = []
    for wait in (*(() if songs else BUSY_WAITS), None):
        busy = False
        for name in names:
            if name in asked:
                continue
            try:
                _, header, found, notes = mb.fetch_setlist(mb.MusicBrainz(), [name, show.date], None)
            except mb.Unavailable as error:
                print(error)
                busy = True
            except mb.SetlistError as error:
                print(error)
                asked.append(name)
            else:
                mb.write_file(str(path), "", mb.setlist_text(header, found), force=True)
                for note in notes:
                    print(f"Note: {note}")
                return "MusicBrainz"
        if not busy or wait is None:
            break
        print(f"Asking MusicBrainz again in {wait / 60:.0f} minutes ...", flush=True)
        sleep(wait)
    if songs:
        header = [("Concert", f"{show.artist} {show.date}"), ("Source", show.url),
                  ("Notes", "Song order from the video's description")]
        mb.write_file(str(path), "", mb.setlist_text(header, songs), force=True)
        return "the video's description"
    return ""


# --- Processes --------------------------------------------------------------

def run_process(command: list[str]) -> tuple[int, str]:
    """Run a command, showing what it prints. Returns its exit status and what it
    said on stderr. It doesn't outlive this program, unless that is killed outright."""
    said: list[str] = []
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                               encoding="utf-8", errors="replace",
                               env={**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"})

    def pass_on():
        for line in process.stderr:
            said.append(line)
            sys.stderr.write(line)
            sys.stderr.flush()

    reader = threading.Thread(target=pass_on, daemon=True)
    reader.start()
    try:
        status = process.wait()
    except BaseException:
        process.terminate()
        try:
            process.wait(15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        raise
    reader.join(5)
    return status, "".join(said)


def why(status: int, said: str) -> str:
    """The error in one line."""
    if status == -9:  # SIGKILL: Linux does this, with no message, when memory runs out
        return "the system stopped it, most likely out of memory"
    lines = [line.strip() for line in said.splitlines() if line.strip()]
    marked = [line for line in lines if re.match(r"(?i)(?:\w*error)\b.*?:", line)]
    line = (marked or lines or [f"exit code {status}"])[-1]
    return re.sub(r"^(?:(?:\w+\.)*\w*error:\s*)+", "", line, flags=re.IGNORECASE)[:300]


def riffkit_command(*arguments) -> list[str]:
    return [sys.executable, str(Path(__file__).resolve().with_name("riffkit.py")), *map(str, arguments)]


# --- One show ---------------------------------------------------------------

def read_json(path: Path) -> dict:
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def download(show: Show, work: Path) -> tuple[Path, dict]:
    """The audio and what YouTube says about the video. Done once; a download
    that was cut off goes on."""
    done = work / "download.json"
    audio = work / read_json(done).get("audio", "")
    if not audio.is_file():
        template = str(work / "concert").replace("%", "%%") + ".%(ext)s"
        status, said = run_process(["yt-dlp", "--no-playlist", "-f", "bestaudio/best", "-x", "--write-info-json",
                                    "--no-progress", "-o", template, show.url])
        found = [p for p in work.glob("concert.*") if p.suffix not in (".json", ".part", ".ytdl", ".temp")]
        if status != 0 or not found:
            raise ShowError(f"download: {why(status, said) if status else 'yt-dlp wrote no audio'}")
        audio = max(found, key=lambda p: p.stat().st_mtime)
        done.write_text(json.dumps({"audio": audio.name}), encoding="utf-8")
    return audio, read_json(work / "concert.info.json")


def transcribe(audio: Path, transcript: Path) -> None:
    """`riffkit transcribe`, which goes on after the last finished piece."""
    import riffkit

    if transcript.is_file():
        return
    status, said = run_process(riffkit_command("transcribe", audio, transcript))
    if riffkit._crashed(status):  # a GPU driver can take the process down
        print("Transcribing crashed; going on with the CPU.", flush=True)
        status, said = run_process(riffkit_command("transcribe", audio, transcript, "--device", "cpu"))
    if status != 0:
        raise ShowError(f"transcript: {why(status, said)} (a rerun goes on from there)")


def split(audio: Path, work: Path, *options) -> Path:
    """`riffkit --split-concert`, in the work folder. Raises ShowError."""
    made = work / f"{audio.stem}_songs"
    shutil.rmtree(made, ignore_errors=True)  # half of an earlier try
    status, said = run_process(riffkit_command(audio, "--split-concert", *options, "--output", work))
    if status != 0 or not made.is_dir():
        raise ShowError(why(status, said))
    return made


def free_folder(output: Path, name: str) -> Path:
    """A folder that isn't there yet: two videos can be of the same show."""
    from riffkit import sanitize_filename

    name = sanitize_filename(name)[:120].strip(" .") or "untitled"
    folder, n = output / name, 1
    while folder.exists():
        n += 1
        folder = output / f"{name} ({n})"
    return folder


def finished(show: Show, output: Path) -> dict | None:
    """What was noted about a show that is done. Not done: its folder is gone, or
    the line now has an artist or date it didn't have."""
    done = read_json(output / WORK / show.video / "done.json")
    if not done.get("folder") or not (output / done["folder"]).is_dir():
        return None
    changed = (show.artist and show.artist != done.get("artist")) or (show.date and show.date != done.get("date"))
    return None if changed else done


def do_show(show: Show, output: Path, audio_format: str = "flac") -> tuple[str, str]:
    """("ok" or "fell back", what to log). Raises ShowError."""
    work = output / WORK / show.video
    work.mkdir(parents=True, exist_ok=True)
    print(f"--- Download: {show.url}", flush=True)
    audio, info = download(show, work)
    title, description = str(info.get("title") or ""), str(info.get("description") or "")
    print(f"Video: {title}", flush=True)

    names, missing = [show.artist] if show.artist else find_artists(title, description), ""
    if not show.date:
        show.date, missing = find_date(title, description)
    if not names:
        missing = "; ".join(filter(None, ["the title doesn't say who plays", missing]))
    show.artist = names[0] if names else ""

    made, fell_back, source = None, "", ""
    if missing:
        fell_back = f"{NEEDS}: {missing}"
        print(f"{fell_back}. Add them to its line, as in: {show.url} | Artist | 1970-05-30", flush=True)
    else:
        print(f"--- Setlist: {show.artist}, {show.date}", flush=True)
        setlist = work / "setlist.txt"
        source = get_setlist(show, names, description, setlist)
        if not source:
            fell_back = "no setlist on MusicBrainz or in the video's description"
        else:
            print(f"Setlist from {source}\n--- Transcript", flush=True)
            transcript = work / "transcript.json"
            transcribe(audio, transcript)
            print("--- Split by setlist", flush=True)
            try:
                made = split(audio, work, "--setlist-mode", "--song-list", setlist, "--transcript", transcript,
                             "--format", audio_format)
            except ShowError as error:
                fell_back = f"setlist mode: {error}"
    if made is None:
        print(f"--- Split by pauses ({fell_back})", flush=True)
        try:
            made = split(audio, work, "--format", audio_format)
        except ShowError as error:
            raise ShowError(f"{fell_back}; then pause detection: {error}") from None

    folder = free_folder(output, f"{show.artist} {show.date}" if not missing else title or show.video)
    songs = sum(1 for p in made.iterdir() if p.suffix == f".{audio_format}")
    status = "fell back" if fell_back else "ok"
    # Noted before the move: with no folder it doesn't count yet (see finished()).
    (work / "done.json").write_text(json.dumps(
        {"folder": folder.name, "status": status, "why": fell_back, "artist": show.artist, "date": show.date},
        ensure_ascii=False), encoding="utf-8")
    made.rename(folder)
    if (folder / "boundaries.txt").exists():
        print(f"To cut again after changing times in {folder / 'boundaries.txt'}:\n"
              f"  riffkit \"{audio}\" --split-concert --boundaries \"{folder / 'boundaries.txt'}\" --output \"{folder}\" "
              f"--format {audio_format}")
    told = f"{folder.name}: {songs} songs"
    return status, f"{told}, by pauses, because {fell_back}" if fell_back else f"{told}, setlist from {source}"


# --- All of them ------------------------------------------------------------

def lock(output: Path):
    """Keeps a second run out of the same folder. Held until this program ends."""
    held = open(output / WORK / "lock", "a+")
    try:
        if os.name == "nt":
            import msvcrt
            held.seek(0)
            msvcrt.locking(held.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        held.close()
        return None
    return held


def run_all(shows: list[Show], output: Path, audio_format: str = "flac") -> int:
    results = []

    def note(status: str, text: str) -> None:
        line = f"{status:<9} {text}"
        results.append((status, line))
        print(f"=== {line}", flush=True)
        if status != "skipped":
            with open(output / LOG, "a", encoding="utf-8") as log:
                log.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M}  {line}\n")

    for number, show in enumerate(shows, 1):
        print(f"\n=== [{number}/{len(shows)}] {show.line}", flush=True)
        try:
            if show.wrong:
                raise ShowError(show.wrong)
            done = finished(show, output)
            if done:
                note("skipped", f"{done['folder']}: finished earlier ({done.get('status')})")
                continue
            note(*do_show(show, output, audio_format))
        except Exception as error:
            if not isinstance(error, (ShowError, OSError)):
                traceback.print_exc()  # not one of our own messages: show where
            reason = " ".join(str(error).split()) or type(error).__name__
            try:
                note("failed", f"{show.line}: {reason}")
            except OSError as full:  # the log can't be written either
                print(f"=== failed    {show.line}: {reason} ({full})", file=sys.stderr, flush=True)
    failed = sum(status == "failed" for status, _ in results)
    print(f"\n{len(shows) - failed} of {len(shows)} shows are done. Each show has a line in {output / LOG}")
    for _, line in results:
        print(f"  {line}")
    if failed:
        print("The same command tries the failed ones again.")
    return 1 if failed or len(results) < len(shows) else 0


def _stop(*_):
    raise KeyboardInterrupt


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="riffkit batch",
        description="Split concerts from YouTube into song files, one show after the other (beta). Needs yt-dlp. "
                    "For recordings you have the right to use. It can be stopped: the same command goes on where "
                    "it was, and skips shows that are finished.",
    )
    parser.add_argument("list", metavar="list.txt",
                        help="one show per line: a YouTube link, or LINK | artist | YYYY-MM-DD. Without them, the "
                             "artist and date come from the video's title and description")
    parser.add_argument("--output", default=OUTPUT, metavar="FOLDER",
                        help=f"where the shows' folders go (default: {OUTPUT})")
    parser.add_argument("--format", choices=("flac", "wav"), default="flac",
                        help="what the songs are written as (default: flac, which sounds the same as wav and is smaller)")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # in order, and at once, in a log file
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(line_buffering=True, errors="replace")
    try:
        shows = read_list(Path(args.list).expanduser())
    except (OSError, UnicodeDecodeError) as error:
        print(f"Error: can't read {args.list}: {error}", file=sys.stderr)
        return 1
    if not shows:
        print(f"Error: no links in {args.list}", file=sys.stderr)
        return 1
    missing = [tool for tool in ("yt-dlp", "ffmpeg", "ffprobe") if shutil.which(tool) is None]
    if missing:
        print(f"Error: {', '.join(missing)} not found. riffkit batch needs yt-dlp "
              "(https://github.com/yt-dlp/yt-dlp/wiki/Installation) and ffmpeg.", file=sys.stderr)
        return 1

    import usage_notice
    usage_notice.ensure_accepted()

    output = Path(args.output).expanduser().resolve()
    before = signal.signal(signal.SIGTERM, _stop)  # `kill`: stop the step that is running too
    try:
        (output / WORK).mkdir(parents=True, exist_ok=True)
        held = lock(output)
        if held is None:
            print(f"Error: another riffkit batch is working in {output}", file=sys.stderr)
            return 1
        with held:
            return run_all(shows, output, args.format)
    except KeyboardInterrupt:
        print("\nStopped. The same command goes on from here.", file=sys.stderr)
        return 130
    except OSError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    finally:
        signal.signal(signal.SIGTERM, before)
