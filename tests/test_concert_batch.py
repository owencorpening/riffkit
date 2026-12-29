"""`riffkit batch`, with stand-ins for yt-dlp, MusicBrainz, Whisper and the splitting."""

import json
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

import concert_batch as cb
import musicbrainz_setlist as mb
import riffkit
import setlist_split

ROOT = Path(__file__).resolve().parent.parent
A, B, C = "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"
BIO = 'James "Jimi" Hendrix (born November 27, 1942 – September 18, 1970) was an American guitarist.'
LISTED = ("Jimi Hendrix Experience - Live at Boston Garden (1970) - Full Concert.\n\n- Stone Free\n- Red House\n- Fire\n\n"
          "Date: June 27, 1970.\n\nJimi Hendrix - guitar, vocals\nBilly Cox - bass\n\n" + BIO)
BOSTON = {"title": "JIMI HENDRIX - Live in Boston (1970) - Full Album", "description": LISTED}
real_run_process = cb.run_process


def url(video):
    return f"https://www.youtube.com/watch?v={video}"


class World:
    """Everything a show needs from outside. fail maps a step (download,
    transcribe, setlist, pauses) to (exit status, stderr), or to a list of them
    used up one per try; or to an exception."""

    def __init__(self, folder: Path):
        self.out, self.list = folder / "out", folder / "list.txt"
        self.videos, self.fail, self.steps, self.commands = {}, {}, [], []
        self.setlists = {}  # (artist, date) -> songs, or an error
        self.asked = []

    def run(self, *lines) -> int:
        self.list.write_text("\n".join(lines), encoding="utf-8")
        return cb.main([str(self.list), "--output", str(self.out)])

    def _step(self, name):
        self.steps.append(name)
        failing = self.fail.get(name)
        if isinstance(failing, list):
            failing = failing.pop(0) if failing else None
        if isinstance(failing, BaseException):
            raise failing
        return failing

    def process(self, command):
        self.commands.append(command)
        if command[0] == "yt-dlp":
            failing = self._step("download")
            if failing:
                return failing
            work = Path(command[command.index("-o") + 1]).parent
            (work / "concert.opus").write_bytes(b"sound")
            (work / "concert.info.json").write_text(json.dumps(self.videos.get(command[-1][-11:], BOSTON)))
            return 0, ""
        if command[2] == "transcribe":
            failing = self._step("transcribe")
            if failing:
                return failing
            Path(command[4]).write_text("{}")
            return 0, ""
        assert "--split-concert" in command
        by_setlist = "--setlist-mode" in command
        suffix = command[command.index("--format") + 1]
        made = Path(command[command.index("--output") + 1]) / "concert_songs"
        assert not made.exists()
        made.mkdir()
        (made / f"01 - half.{suffix}").touch()  # a failure leaves this behind
        failing = self._step("setlist" if by_setlist else "pauses")
        if failing:
            return failing
        (made / f"01 - half.{suffix}").unlink()
        titles = setlist_split.parse_setlist(Path(command[command.index("--song-list") + 1])) if by_setlist else ["song_01", "song_02"]
        for n, title in enumerate(titles, 1):
            (made / f"{n:02d} - {title}.{suffix}").touch()
        (made / "segments.json").write_text("[]")
        return 0, ""

    def fetch(self, _mb, what, artist):
        self.asked.append(tuple(what))
        found = self.setlists.get(tuple(what), mb.SetlistError("none there"))
        if isinstance(found, list) and found and isinstance(found[0], Exception):
            found = found.pop(0)
        if isinstance(found, Exception):
            raise found
        return "name", [("Artist", what[0])], found, []

    def folders(self):
        return sorted(p.name for p in self.out.iterdir() if p.is_dir() and p.name != cb.WORK)

    def songs(self, folder):
        return sorted(p.name for p in (self.out / folder).iterdir() if p.suffix != ".json")

    def log(self):
        path = self.out / cb.LOG
        return [line[18:] for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


@pytest.fixture
def world(tmp_path, monkeypatch):
    fake = World(tmp_path)
    monkeypatch.setattr(cb, "run_process", fake.process)
    monkeypatch.setattr(mb, "fetch_setlist", fake.fetch)
    monkeypatch.setattr(cb.shutil, "which", lambda tool: f"/bin/{tool}")
    monkeypatch.setattr("usage_notice.ensure_accepted", lambda: None)
    monkeypatch.setattr(cb.time, "sleep", lambda s: pytest.fail("waited"))
    return fake


# --- The list ---------------------------------------------------------------

@pytest.mark.parametrize("link, wanted", [
    (url(A), A), (url(A) + "&list=PLxyz&t=12s", A), (f"https://youtu.be/{A}?si=abc", A), (f"youtube.com/watch?v={A}", A),
    (f"https://m.youtube.com/watch?v={A}", A), (f"https://www.youtube.com/live/{A}", A),
    ("https://www.youtube.com/playlist?list=PLxyz", None), ("https://www.youtube.com/@someone", None),
    (f"https://example.com/watch?v={A}", None), (f"https://notyoutube.com/watch?v={A}", None), ("--exec", None), ("", None)])
def test_links(link, wanted):
    assert cb.video_id(link) == wanted


def test_lines(tmp_path):
    path = tmp_path / "list.txt"
    path.write_text(f"\ufeff{url(A)}\n\n# later\n{url(B)} |  Jimi   Hendrix | 1970-05-30 \n{url(C)} | | 1970-05-30\n", encoding="utf-8")
    shows = cb.read_list(path)
    assert [(s.video, s.artist, s.date, s.wrong) for s in shows] == [
        (A, "", "", ""), (B, "Jimi Hendrix", "1970-05-30", ""), (C, "", "1970-05-30", "")]


@pytest.mark.parametrize("line, says", [
    ("https://example.com/x", "not a link"), (f"{url(A)} | X | 30-05-1970", "YYYY-MM-DD"), (f"{url(A)} | X | 1970-02-30", "YYYY-MM-DD"),
    (f"{url(A)} | X | 1970-05-30 | y", "more than")])
def test_wrong_lines(line, says):
    assert says in cb.read_line(line).wrong


# --- Artist, date and songs from the video ----------------------------------

@pytest.mark.parametrize("title, artist, date", [
    ("Grateful Dead 8/27/72 Veneta (Full Show)", "Grateful Dead", "1972-08-27"),
    ("1970-05-30 Jimi Hendrix - Berkeley", "Jimi Hendrix", "1970-05-30"),
    ("Live at Winterland - Cream 1968-10-10", "Cream", "1968-10-10"),
    ("Led Zeppelin Live at the Royal Albert Hall, 9 January 1970", "Led Zeppelin", "1970-01-09"),
    ("The Who - Live At Leeds - February 14th, 1970 [HQ]", "The Who", "1970-02-14"),
    ("Phish | 12.31.95 | MSG", "Phish", "1995-12-31"),
    ("Grateful Dead - 5/8/77 - Barton Hall", "Grateful Dead", ""),  # May or August
    ("Machine Gun", "", ""), ("Pink Floyd: Live at Pompeii", "Pink Floyd", "")])
def test_from_the_title(title, artist, date):
    assert (cb.find_artists(title, "") or [""])[0] == artist
    assert cb.find_date(title, "")[0] == date


def test_from_the_description():
    title = BOSTON["title"]
    assert cb.find_artists(title, LISTED) == ["Jimi Hendrix", "Jimi Hendrix Experience"]
    assert cb.find_date(title, LISTED) == ("1970-06-27", "")
    assert cb.described_songs(LISTED) == ["Stone Free", "Red House", "Fire"]


@pytest.mark.parametrize("title, description, says", [
    ("X - Live (1970)", BIO, "several dates"),                          # born and died, not the show
    ("X - Live (1970)", "Date: 05-08-1970\n" + BIO, "two dates"),
    ("X - Live (1970)", "Uploaded on 2012-03-04", "the title says 1970"),
    ("X - Live", "", "no full date"),
    ("X - Live", "Date: 2999-01-01", "no full date")])
def test_a_date_that_is_not_clear_is_not_guessed(title, description, says):
    day, why = cb.find_date(title, description)
    assert day == "" and says in why


@pytest.mark.parametrize("description, songs", [
    ("0:00 Fire\n4:10 - Red House\n1:02:03 Hey Joe", ["Fire", "Red House", "Hey Joe"]),
    ("1. Fire\n2. Red House", ["Fire", "Red House"]),
    ("- Subscribe\n- Follow us\nhello", []), ("- Fire", []), ("Fire\nRed House", []),
    ("- Buy\n- It\n\nSongs\n- Fire\n\n- Red House\n- Hey Joe", ["Fire", "Red House", "Hey Joe"])])
def test_songs_in_a_description(description, songs):
    assert cb.described_songs(description) == songs


# --- A show -----------------------------------------------------------------

def test_a_show_with_the_setlist_from_musicbrainz(world):
    world.setlists["Jimi Hendrix Experience", "1970-06-27"] = ["Stone Free", "(jam)", "Fire"]
    assert world.run(url(A)) == 0
    assert world.asked == [("Jimi Hendrix", "1970-06-27"), ("Jimi Hendrix Experience", "1970-06-27")]
    assert world.steps == ["download", "transcribe", "setlist"]
    assert world.songs("Jimi Hendrix 1970-06-27") == ["01 - Stone Free.flac", "02 - (jam).flac", "03 - Fire.flac"]
    assert world.log() == ["ok        Jimi Hendrix 1970-06-27: 3 songs, setlist from MusicBrainz"]
    split = world.commands[-1]
    assert split[split.index("--transcript") + 1].endswith("transcript.json")


def test_the_description_has_the_setlist_when_musicbrainz_does_not(world):
    assert world.run(url(A)) == 0
    assert world.songs("Jimi Hendrix 1970-06-27") == ["01 - Stone Free.flac", "02 - Red House.flac", "03 - Fire.flac"]
    assert "setlist from the video's description" in world.log()[0]


def test_songs_as_wav(world):
    world.fail["setlist"] = (1, "RuntimeError: too few")
    world.list.write_text(url(A))
    assert cb.main([str(world.list), "--output", str(world.out), "--format", "wav"]) == 0
    assert world.songs("Jimi Hendrix 1970-06-27") == ["01 - song_01.wav", "02 - song_02.wav"]
    assert "2 songs" in world.log()[0]


def test_the_line_comes_before_the_video(world):
    world.setlists["Band of Gypsys", "1970-01-01"] = ["Who Knows", "Machine Gun"]
    assert world.run(f"{url(A)} | Band of Gypsys | 1970-01-01") == 0
    assert world.asked == [("Band of Gypsys", "1970-01-01")] and world.folders() == ["Band of Gypsys 1970-01-01"]


def test_without_a_date_only_pauses_are_used(world, capsys):
    world.videos[A] = {"title": "Jimi Hendrix - Live: Norman", "description": "- Fire\n- Red House\nDate: 05-08-1970"}
    assert world.run(url(A)) == 0
    assert world.steps == ["download", "pauses"] and world.asked == []
    assert world.folders() == ["Jimi Hendrix - Live_ Norman"]
    [line] = world.log()
    assert line.startswith("fell back") and "needs artist/date" in line and "05-08-1970" in line


def test_without_any_setlist_nothing_is_transcribed(world):
    world.videos[A] = {"title": "Cream - Winterland 1968-10-10", "description": ""}
    assert world.run(url(A)) == 0
    assert world.steps == ["download", "pauses"]
    assert "no setlist" in world.log()[0]


def test_musicbrainz_is_asked_again_when_it_is_busy_and_nothing_else_has_it(world, monkeypatch):
    waited = []
    world.videos[A] = {"title": "Cream - Winterland 1968-10-10", "description": ""}
    world.setlists["Cream", "1968-10-10"] = [mb.Unavailable("busy"), ["White Room", "Crossroads"]]
    get = cb.get_setlist
    monkeypatch.setattr(cb, "get_setlist", lambda *a: get(*a, sleep=waited.append))
    real_fetch = world.fetch

    def fetch(m, what, artist):
        answers = world.setlists[tuple(what)]
        if isinstance(answers[0], Exception):
            world.asked.append(tuple(what))
            raise answers.pop(0)
        world.setlists[tuple(what)] = answers[0]
        return real_fetch(m, what, artist)
    monkeypatch.setattr(mb, "fetch_setlist", fetch)
    assert world.run(url(A)) == 0
    assert waited == [60.0] and world.songs("Cream 1968-10-10") == ["01 - White Room.flac", "02 - Crossroads.flac"]


def test_musicbrainz_says_when_it_is_unavailable(monkeypatch, tmp_path):
    def offline(*args, **kwargs):
        raise OSError("no network")
    monkeypatch.setattr(mb, "_http_get", offline)
    with pytest.raises(mb.Unavailable):
        mb.MusicBrainz(folder=tmp_path).find_artist_ids("Cream")
    monkeypatch.setattr(mb, "_http_get", lambda *a, **k: (503, "", None))
    with pytest.raises(mb.Unavailable):
        mb.MusicBrainz(folder=tmp_path, sleep=lambda s: None, say=lambda t: None).find_artist_ids("Cream")


def test_setlist_mode_fails(world):
    world.fail["setlist"] = (1, "Traceback ...\nRuntimeError: Setlist mode found only 3 possible boundaries\n")
    assert world.run(url(A)) == 0
    assert world.steps == ["download", "transcribe", "setlist", "pauses"]
    assert world.songs("Jimi Hendrix 1970-06-27") == ["01 - song_01.flac", "02 - song_02.flac"]
    assert world.log()[0].endswith("because setlist mode: Setlist mode found only 3 possible boundaries")


def test_two_videos_of_one_show_get_a_folder_each(world):
    assert world.run(url(A), url(B)) == 0
    assert world.folders() == ["Jimi Hendrix 1970-06-27", "Jimi Hendrix 1970-06-27 (2)"]


def test_a_folder_of_the_users_is_left_alone(world):
    mine = world.out / "Jimi Hendrix 1970-06-27"
    mine.mkdir(parents=True)
    (mine / "mine.txt").write_text("notes")
    assert world.run(url(A)) == 0
    assert [p.name for p in mine.iterdir()] == ["mine.txt"] and len(world.folders()) == 2


# --- One failed show never stops the rest -----------------------------------

@pytest.mark.parametrize("step, failing, says", [
    ("download", (1, "WARNING: x\nERROR: [youtube] a: Video unavailable\n"), "download: [youtube] a: Video unavailable"),
    ("transcribe", (-9, ""), "out of memory"),
    ("transcribe", (1, "The first 10 minutes are kept\nError: The disk is full.\n"), "transcript: The disk is full."),
    ("download", ValueError("a bug"), "a bug"), ("download", OSError("no space"), "no space")])
def test_a_show_that_fails(world, step, failing, says):
    world.fail[step] = [failing]
    assert world.run("nonsense", url(A), url(B)) == 1
    log = world.log()
    assert [line.split()[0] for line in log] == ["failed", "failed", "ok"]
    assert "not a link" in log[0] and says in log[1]
    assert world.folders() == ["Jimi Hendrix 1970-06-27"]


def test_both_ways_of_splitting_fail(world):
    world.fail.update(setlist=(1, "RuntimeError: too few"), pauses=(1, "RuntimeError: no pauses"))
    assert world.run(url(A)) == 1
    assert "too few; then pause detection: no pauses" in world.log()[0] and world.folders() == []


@pytest.mark.skipif(sys.platform == "win32", reason="signals")
def test_a_gpu_driver_that_crashes_means_the_cpu(world):
    world.fail["transcribe"] = [(-signal.SIGABRT, "")]
    assert world.run(url(A)) == 0
    tries = [c for c in world.commands if c[2] == "transcribe"]
    assert len(tries) == 2 and tries[1][-2:] == ["--device", "cpu"]


# --- Stopping and running again ---------------------------------------------

def test_finished_shows_are_skipped(world):
    world.run(url(A))
    world.steps.clear()
    assert world.run(url(A), url(B)) == 0
    assert world.steps == ["download", "transcribe", "setlist"]  # B alone
    assert len(world.log()) == 2


@pytest.mark.parametrize("step, again", [
    ("download", ["download", "transcribe", "setlist"]), ("transcribe", ["transcribe", "setlist"]), ("setlist", ["setlist"])])
def test_a_stopped_run_goes_on(world, step, again):
    world.fail[step] = [KeyboardInterrupt()]
    assert world.run(url(A), url(B)) == 130
    assert world.folders() == [] and world.log() == []
    world.steps.clear()
    assert world.run(url(A)) == 0
    assert world.steps == again and world.folders() == ["Jimi Hendrix 1970-06-27"]


def test_a_failed_show_is_tried_again(world):
    world.fail["transcribe"] = [(1, "Error: x")]
    assert world.run(url(A)) == 1
    world.steps.clear()
    assert world.run(url(A)) == 0 and world.steps == ["transcribe", "setlist"]


def test_stopped_between_the_note_and_the_move(world, monkeypatch):
    def stop(self, target):
        raise KeyboardInterrupt
    with monkeypatch.context() as m:
        m.setattr(Path, "rename", stop)
        assert world.run(url(A)) == 130
    assert world.run(url(A)) == 0
    assert world.folders() == ["Jimi Hendrix 1970-06-27"]


def test_a_date_added_later_does_the_show_again(world):
    world.videos[A] = {"title": "Cream - Winterland", "description": "- White Room\n- Crossroads"}
    assert world.run(url(A)) == 0 and world.steps == ["download", "pauses"]
    world.steps.clear()
    assert world.run(f"{url(A)} | Cream | 1968-10-10") == 0
    assert world.steps == ["transcribe", "setlist"] and "Cream 1968-10-10" in world.folders()
    world.steps.clear()
    assert world.run(f"{url(A)} | Cream | 1968-10-10") == 0 and world.steps == []


def test_a_second_run_at_the_same_time_is_refused(world, capsys):
    (world.out / cb.WORK).mkdir(parents=True)
    with cb.lock(world.out):
        assert world.run(url(A)) == 1
    assert "another riffkit batch" in capsys.readouterr().err and world.steps == []
    assert world.run(url(A)) == 0


# --- The command ------------------------------------------------------------

def test_what_is_missing_is_said_before_anything_starts(world, monkeypatch, capsys):
    assert cb.main(["nowhere.txt"]) == 1 and "can't read" in capsys.readouterr().err
    assert world.run("# nothing") == 1 and "no links" in capsys.readouterr().err
    monkeypatch.setattr(cb.shutil, "which", lambda tool: None if tool == "yt-dlp" else tool)
    assert world.run(url(A)) == 1 and "yt-dlp" in capsys.readouterr().err
    assert world.steps == [] and not world.out.exists()


def test_the_riffkit_command_has_it(monkeypatch):
    given = []
    monkeypatch.setattr(cb, "main", lambda argv: given.append(argv) or 0)
    monkeypatch.setattr(sys, "argv", ["riffkit", "batch", "list.txt"])
    with pytest.raises(SystemExit) as end:
        riffkit.main()
    assert end.value.code == 0 and given == [["list.txt"]]
    assert '"concert_batch.py"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")


def test_a_process(capfd):
    code = "import sys; print('out'); print('one', file=sys.stderr); print('Error: two', file=sys.stderr); sys.exit(3)"
    status, said = real_run_process([sys.executable, "-c", code])
    assert (status, cb.why(status, said)) == (3, "two")
    seen = capfd.readouterr()
    assert "out" in seen.out and "one" in seen.err


def test_a_process_is_stopped_with_the_run(monkeypatch):
    started = []

    class Popen(subprocess.Popen):
        def wait(self, timeout=None):
            if self not in started:
                started.append(self)
                raise KeyboardInterrupt
            return super().wait(timeout)
    monkeypatch.setattr(cb.subprocess, "Popen", Popen)
    t0 = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        real_run_process([sys.executable, "-c", "import time; time.sleep(60)"])
    assert started[0].poll() is not None and time.monotonic() - t0 < 30
