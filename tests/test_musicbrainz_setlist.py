"""`riffkit setlist`: song order from MusicBrainz, from saved answers and a fake clock.

tests/conftest.py fails any test that reaches the real network.
"""

import json
import re
import urllib.error
import urllib.parse
from pathlib import Path

import pytest

import musicbrainz_setlist as ms
import riffkit
import setlist_split

SAVED = Path(__file__).parent / "fixtures" / "musicbrainz"
HENDRIX = "33b3c323-77c2-417c-a5b4-af7e6a111cc9"
DEAD = "6faa7ca7-0d99-4a5e-bfa6-1fd5037520c6"
LATE_SHOW = "3c6aad36-c4e6-42be-bc17-84e92e43074c"
MONTEREY = "3221c046-2cb9-4b35-9ae2-7529b542cdba"
NO_SETLIST = "11c32f65-8cba-4ff4-a2ea-9ef4f621a46c"
CARNEGIE = "65196f6e-0a0e-48f0-b1ca-06fcb7fb7e93"
MADE_UP = "00000000-0000-4000-8000-00000000000"  # and one more digit


def saved(name):
    return json.loads((SAVED / f"{name}.json").read_text(encoding="utf-8"))["answer"]


class Clock:
    def __init__(self):
        self.now = 1_000_000.0
        self.slept = []

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


class Site:
    """Stands in for musicbrainz.org: answers by ID, and notes each request."""

    def __init__(self, clock):
        self.clock = clock
        self.requests = []       # (time, path, params, headers)
        self.busy = 0            # how many of the next requests get "busy"
        self.retry_after = None
        self.took = 0.0          # seconds each answer takes
        self.found = {"The Jimi Hendrix Experience": [HENDRIX], "Grateful Dead": [DEAD]}
        self.things = {}
        for path in SAVED.glob("*.json"):
            kind, mbid = re.match(r"(artist|event|events-of|release)-(.+)", path.stem).groups()
            self.things[kind, mbid] = saved(path.stem)

    def get(self, url, headers, timeout=30.0):
        parts = urllib.parse.urlsplit(url)
        params = dict(urllib.parse.parse_qsl(parts.query))
        path = parts.path.removeprefix("/ws/2/")
        self.requests.append((self.clock.now, path, params, headers))
        self.clock.now += self.took
        if self.busy:
            self.busy -= 1
            return 503, "", self.retry_after
        if path == "artist":
            name = re.match(r'artist:"(.*?)" OR', params["query"])[1]
            answer = {"artists": [{"id": i, "name": "FROM SEARCH", "tags": ["x"]} for i in self.found.get(name, [])]}
        elif path == "event":
            events = self.things["events-of", params["artist"]]["events"]
            start = int(params["offset"])
            answer = {"event-count": len(events), "events": events[start:start + int(params["limit"])]}
        else:
            answer = self.things.get(tuple(path.split("/")))
            if answer is None:
                return 404, "", None
            answer = {**answer, "annotation": "NOT CORE", "tags": [{"name": "NOT CORE"}], "rating": {"value": 5}}
        return 200, json.dumps(answer), None


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def site(clock, monkeypatch, tmp_path):
    site = Site(clock)
    monkeypatch.setattr(ms, "_http_get", site.get)
    monkeypatch.setattr(ms.MusicBrainz.__init__, "__defaults__", (None, False, clock.sleep, clock.time, None))
    monkeypatch.chdir(tmp_path)
    return site


def add_event(site, digit, setlist, artist=HENDRIX, day="1970-01-01", kind="main performer", **more):
    event = {"id": MADE_UP + digit, "name": f"Show {digit}", "setlist": setlist,
             "life-span": {"begin": day, "end": day},
             "relations": [{"type": kind, "artist": {"id": artist, "name": "x"}}], **more}
    site.things["event", event["id"]] = event
    site.things["events-of", artist]["events"].append(event)
    return event["id"]


def titles(path):
    """The titles as both readers give them, which must agree."""
    path = Path(path)
    split = setlist_split.parse_setlist(path)
    assert riffkit.parse_song_titles(path) == split
    assert riffkit.parse_song_cues(path) == []  # or the titles would be ignored
    return split


# --- An artist and a date ---------------------------------------------------------

def test_one_match_is_written(site, capsys):
    assert ms.main(["Grateful", "Dead", "1969-09-29"]) == 0
    assert titles("The Grateful Dead 1969-09-29.txt") == [
        "He Was a Friend of Mine", "Doin' That Rag", "The Seven", "Good Lovin'", "Drums", "Good Lovin'",
        "St. Stephen", "The Eleven"]
    text = Path("The Grateful Dead 1969-09-29.txt").read_text(encoding="utf-8")
    assert "Source: https://musicbrainz.org/event/f3a120b0-d1c7-4dc4-a387-af3c080b70e9\n" in text
    assert re.search(r"fetched \d{4}-\d\d-\d\d$", text, re.MULTILINE)
    assert "8. The Eleven" in capsys.readouterr().out


def test_two_shows_on_one_day_are_listed_not_guessed(site, capsys, tmp_path):
    assert ms.main(["The Jimi Hendrix Experience", "1968-10-12"]) == 1
    said = capsys.readouterr().err
    assert "early show" in said and "late show" in said
    assert said.count("https://musicbrainz.org/event/") == 2
    assert list(tmp_path.glob("*.txt")) == []


def test_a_tribute_band_is_not_the_artist(site, capsys, tmp_path):
    assert ms.main(["Grateful Dead", "2025-01-18"]) == 1
    said = capsys.readouterr().err
    assert "Black Throated Wind" in said and "https://musicbrainz.org/event/0128ae97" in said
    assert list(tmp_path.glob("*.txt")) == []


def test_no_event_that_day(site, capsys):
    assert ms.main(["Grateful Dead", "1977-05-08"]) == 1
    assert "none on 1977-05-08" in capsys.readouterr().err


def test_an_event_without_a_setlist(site, capsys, tmp_path):
    assert ms.main(["Grateful Dead", "1995-06-02"]) == 1
    said = capsys.readouterr().err
    assert "no setlist" in said and ms.link("event", NO_SETLIST) in said and "type the song order" in said
    assert list(tmp_path.glob("*.txt")) == []


def test_only_notes_is_no_setlist(site, capsys):
    assert ms.main([add_event(site, "1", "@ X\r\n# Set list unknown")]) == 1
    assert "no setlist" in capsys.readouterr().err


def test_a_day_of_a_festival_and_only_the_artist_asked_for(site):
    assert ms.main(["The Jimi Hendrix Experience", "1967-06-18"]) == 0
    songs = titles("The Jimi Hendrix Experience 1967-06-18.txt")
    assert songs[1:3] == ["Killing Floor", "Foxy Lady"] and songs[-1] == "Wild Thing" and len(songs) == 10


def test_an_event_known_only_by_its_year_is_offered_not_taken(site, capsys):
    mbid = add_event(site, "2", "* One\n* Two", day="1971")
    assert ms.main(["The Jimi Hendrix Experience", "1971-03-04"]) == 1
    said = capsys.readouterr().err
    assert mbid in said and "full date" in said


@pytest.mark.parametrize("begin, end, day, answer", [
    ("1968-10-12", "1968-10-12", "1968-10-12", "yes"),
    ("1968-10-12", None, "1968-10-12", "yes"),
    ("1968-10-12", "1968-10-12", "1968-10-13", None),
    ("1967-06-16", "1967-06-18", "1967-06-17", "yes"),
    ("1968-10", None, "1968-10-31", "maybe"),
    ("1968-10", None, "1968-11-01", None),
    ("1968", "1968", "1968-01-01", "maybe"),
    (None, None, "1968-01-01", None),
])
def test_event_dates(begin, end, day, answer):
    assert ms.event_on({"life-span": {"begin": begin, "end": end}}, day) == answer


def test_an_unknown_artist(site, capsys):
    assert ms.main(["Nobody At All", "1968-10-12"]) == 1
    assert "no artist called" in capsys.readouterr().err


def test_a_near_name_is_offered_not_taken(site, capsys):
    site.found["Hendrix Tribute"] = [HENDRIX]
    assert ms.main(["Hendrix Tribute", "1968-10-11"]) == 1
    said = capsys.readouterr().err
    assert ms.link("artist", HENDRIX) in said and "FROM SEARCH" not in said


def test_two_artists_with_one_name_are_both_looked_at(site, capsys):
    other = MADE_UP + "a"
    site.things["artist", other] = {"id": other, "name": "Grateful Dead", "aliases": []}
    site.things["events-of", other] = {"events": []}
    add_event(site, "3", "* One", artist=other, day="1969-09-29")
    site.found["Grateful Dead"] = [DEAD, other]
    assert ms.main(["Grateful Dead", "1969-09-29"]) == 1
    assert "2 events" in capsys.readouterr().err


def test_an_artist_link_needs_no_search(site):
    assert ms.main([ms.link("artist", DEAD), "1969-09-29"]) == 0
    assert "artist" not in [path for _, path, _, _ in site.requests]


def test_more_than_one_page_of_events(site):
    site.things["events-of", DEAD]["events"] = [
        {"id": f"{i:08d}-0000-4000-8000-000000000000", "name": "x", "life-span": {"begin": "1990-01-01"}}
        for i in range(205)]
    assert ms.main(["Grateful Dead", "1969-09-29"]) == 1
    assert [p["offset"] for _, path, p, _ in site.requests if path == "event"] == ["0", "100", "200"]


@pytest.mark.parametrize("what", [
    ["1968-10-12"], ["Grateful Dead"], ["Grateful Dead", "12/10/1968"], ["Grateful Dead", "1968-13-01"],
    ["Grateful Dead", "19681012"],
    [f"https://musicbrainz.org/recording/{LATE_SHOW}"], [f"https://musicbrainz.org/release-group/{LATE_SHOW}"],
    [f"https://musicbrainz.org/release/{CARNEGIE}", "1968-10-12"]])
def test_things_it_cannot_use_ask_for_nothing(site, what, capsys):
    assert ms.main(what) == 1
    assert capsys.readouterr().err and site.requests == []


# --- Links and IDs ------------------------------------------------------------------

@pytest.mark.parametrize("what", [
    f"https://musicbrainz.org/event/{LATE_SHOW}", f"http://beta.musicbrainz.org/event/{LATE_SHOW}/details",
    f"musicbrainz.org/event/{LATE_SHOW}?x=1", LATE_SHOW, LATE_SHOW.upper()])
def test_an_event_by_link_or_id(site, what):
    assert ms.main([what, "--output", "late.txt"]) == 0
    assert titles("late.txt") == [
        "Foxy Lady", "Manic Depression", "Sunshine of Your Love", "Little Wing", "Spanish Castle Magic", "Red House",
        "Voodoo Child (slight return)", "Star Spangled Banner", "Purple Haze"]


@pytest.mark.parametrize("what", [f"https://musicbrainz.org/release/{CARNEGIE}", CARNEGIE])
def test_a_release_has_every_disc_and_says_it_is_an_album(site, what, capsys):
    assert ms.main([what, "-o", "album.txt"]) == 0
    songs = titles("album.txt")
    assert len(songs) == 32
    assert songs[0] == "In the Country" and songs[8] == "It Better End Soon - 1st Movement"
    assert songs[-2:] == ["25 or 6 to 4", "I'm a Man"]
    for said in (capsys.readouterr().out, Path("album.txt").read_text(encoding="utf-8")):
        assert "may not be the show's order" in said and "leave songs out or mix shows" in said


def test_hidden_first_tracks_and_data_tracks(site, capsys):
    release = {"id": MADE_UP + "9", "title": "Odd", "artist-credit": [
        {"name": "A", "joinphrase": " & "}, {"name": "B"}],
        "media": [{"pregap": {"title": "Hidden"}, "tracks": [{"title": "One"}], "data-tracks": [{"title": "Video"}]}]}
    site.things["release", release["id"]] = release
    assert ms.main([ms.link("release", release["id"])]) == 0
    assert titles("A & B - Odd.txt") == ["Hidden", "One"]
    assert "1 data track" in capsys.readouterr().out


def test_nothing_with_that_id(site, capsys):
    assert ms.main([MADE_UP + "f"]) == 1
    assert "no event or release" in capsys.readouterr().err


# --- What a setlist can hold --------------------------------------------------------

BILL = ("* Before anyone\r\n@ [e1f1e33e-2e4c-4d43-b91b-7064068d3283|KISS]\r\n* Strutter\r\n# drum solo\r\n"
        "@ Leogun\r\n* Medicine\r\n# Encore\r\n@ [e1f1e33e-2e4c-4d43-b91b-7064068d3283|KISS]\r\n* Black Diamond")


def test_several_artists_are_listed_and_one_can_be_chosen(site, capsys):
    mbid = add_event(site, "4", BILL)
    assert ms.main([mbid]) == 1
    said = capsys.readouterr().err
    assert "KISS" in said and "Leogun" in said and "--artist" in said
    assert ms.main([mbid, "--artist", "kiss", "-o", "kiss.txt"]) == 0
    assert titles("kiss.txt") == ["Strutter", "Black Diamond"]
    said = capsys.readouterr().out
    assert "drum solo" in said and "Encore" not in said
    assert ms.main([mbid, "--artist", "ABBA"]) == 1
    assert "no songs for that artist" in capsys.readouterr().err


def test_the_wrong_artists_setlist_is_not_taken(site, capsys):
    add_event(site, "5", "@ Leogun\n* Medicine", day="1970-02-02")
    assert ms.main(["The Jimi Hendrix Experience", "1970-02-02"]) == 1
    assert "Leogun" in capsys.readouterr().err


def test_a_setlist_that_names_nobody(site, capsys):
    add_event(site, "6", "* Fire\n* Hey Joe", day="1970-03-03")
    assert ms.main(["The Jimi Hendrix Experience", "1970-03-03", "-o", "x.txt"]) == 0
    assert titles("x.txt") == ["Fire", "Hey Joe"]
    assert "doesn't name an artist" in capsys.readouterr().out


def test_links_escapes_and_notes():
    [part] = ms.parse_event_setlist(
        f"@ [{HENDRIX}|A &amp; B]\r\n"
        f"* [{LATE_SHOW}|Shock Me] / [{MONTEREY}|Outta This World]\r\n"
        f"* [{LATE_SHOW}|War Machine] (Gene breathes fire)\r\n"
        "* &#91;untitled&rsqb; R&B &amp;lsqb; &copy\r\n"
        "*   Bertha   >\r\n"
        "\r\n* \r\n# Encore\r\n* Encore\r\nno mark")
    assert part["label"] == "A & B"
    assert part["songs"] == ["Shock Me / Outta This World", "War Machine (Gene breathes fire)",
                             "[untitled] R&B &lsqb; &copy", "Bertha", "Encore"]
    assert part["notes"] == ["Encore", "no mark"]


@pytest.mark.parametrize("a, b", [
    ("The Jimi Hendrix Experience", "jimi hendrix experience"), ("Booker T. & the MG’s", "Booker T and the MGs"),
    ("Motörhead", "motorhead"), ("AC/DC", "ac dc")])
def test_names_that_are_the_same(a, b):
    assert ms.simple(a) == ms.simple(b)


def test_names_that_are_not_the_same():
    assert len({ms.simple(n) for n in ("The The", "The", "!!!", "???", "Нирвана", "Nirvana")}) == 6


# --- Titles the readers could trip over ------------------------------------------------

AWKWARD = ["25 or 6 to 4", "1999", "5:15", "10:15 Saturday Night", "7. Seventh", "A | B", "|", "(Reprise)",
           "(I Can't Get No) Satisfaction (live)", "(a | b)", "Back\\slash \\| both", "\\(odd)", "Songs:", "Date: today",
           "- Dash", "* Star", "#1 Crush", "Setlist:", "Ends in \\"]


def test_awkward_titles_survive_both_readers(tmp_path):
    path = tmp_path / "s.txt"
    path.write_text(ms.setlist_text([("Concert", "(odd)\nSongs:\n1. Not a song"), ("Notes", "x")], AWKWARD),
                    encoding="utf-8")
    assert titles(path) == AWKWARD
    assert setlist_split.parse_setlist_hints(path) == [[]] * len(AWKWARD)
    assert not any(setlist_split.is_skip_entry(t) for t in setlist_split.parse_setlist(path))


def test_hints_and_skips_added_to_an_escaped_file(tmp_path):
    path = tmp_path / "s.txt"
    text = ms.setlist_text([], ["(Reprise)", "A | B", "Fire"])
    path.write_text(text.replace("3. Fire", "(solo)\n3. Fire | stand next, to your").replace("B\n", "B | bee\n"),
                    encoding="utf-8")
    parsed = setlist_split.parse_setlist(path)
    assert parsed == ["(Reprise)", "A | B", "(solo)", "Fire"]
    assert [setlist_split.is_skip_entry(t) for t in parsed] == [False, False, True, False]
    assert setlist_split.parse_setlist_hints(path) == [[], ["bee"], [], ["stand next", "to your"]]


def test_a_song_in_parentheses_gets_a_file():
    split = setlist_split.SetlistSplit(titles=[setlist_split.SongTitle("(Reprise)"), "(solo)"], starts=[0, 9], end=20)
    assert split.segments() == [(0, 9, "(Reprise)")]


def test_ordinary_files_have_no_escapes_line_and_read_as_before(tmp_path):
    assert "Escapes" not in ms.setlist_text([], ["Fire", "Back\\slash"])
    path = tmp_path / "old.txt"
    path.write_text("Songs:\n1. A \\| b\n2. \\(c)\n(solo)\n", encoding="utf-8")
    assert setlist_split.parse_setlist(path) == ["A \\", "\\(c)", "(solo)"]
    assert setlist_split.parse_setlist_hints(path) == [["b"], [], []]
    assert riffkit.parse_song_titles(path) == ["A \\| b", "\\(c)", "(solo)"]


# --- Files ----------------------------------------------------------------------------

def test_it_never_writes_over_a_file_unasked(site, capsys):
    mine = Path("mine.txt")
    mine.write_text("1. Fire | my hint\n", encoding="utf-8")
    assert ms.main([LATE_SHOW, "-o", "mine.txt"]) == 1
    assert site.requests == [] and "left alone" in capsys.readouterr().err
    assert mine.read_text(encoding="utf-8") == "1. Fire | my hint\n"
    assert ms.main([LATE_SHOW, "-o", "mine.txt", "--force"]) == 0
    assert len(titles(mine)) == 9
    assert ms.main([LATE_SHOW]) == 0
    assert ms.main([LATE_SHOW]) == 1  # the default name too


def test_a_folder_as_output_and_one_that_is_missing(site, tmp_path, capsys):
    (tmp_path / "shows").mkdir()
    assert ms.main([LATE_SHOW, "-o", "shows"]) == 0
    assert (tmp_path / "shows" / "The Jimi Hendrix Experience 1968-10-12.txt").exists()
    assert ms.main([LATE_SHOW, "-o", "nowhere/x.txt"]) == 1
    assert "Couldn't write" in capsys.readouterr().err


# --- Being a good client ----------------------------------------------------------------

def gaps(site):
    times = [t for t, *_ in site.requests]
    return [b - a for a, b in zip(times, times[1:])]


def test_a_second_between_requests_and_between_runs(site):
    site.took = 0.3
    assert ms.main(["Grateful Dead", "1969-09-29"]) == 0
    assert ms.main([LATE_SHOW]) == 0  # a new run, straight after
    assert len(site.requests) == 5
    assert all(gap >= 1.0 + site.took for gap in gaps(site))  # counted from the end of the last one


def test_a_clock_set_back_does_not_wait_for_long(site, clock):
    folder = ms.cache_dir()
    (folder / "last-request").write_text(repr(clock.now + 9999), encoding="ascii")
    assert ms.main([LATE_SHOW]) == 0
    assert sum(clock.slept) <= 1.2


def test_the_user_agent_names_the_program_and_nobody(site):
    assert ms.main([LATE_SHOW]) == 0
    [(_, _, params, headers)] = site.requests
    assert re.fullmatch(r"riffkit/\d[\w.]* \(https://github\.com/owencorpening/riffkit\)", headers["User-Agent"])
    assert set(headers) == {"User-Agent", "Accept"} and set(params) == {"inc", "fmt"}


def test_busy_then_an_answer(site, clock, capsys):
    site.busy = 2
    assert ms.main([LATE_SHOW]) == 0
    assert len(site.requests) == 3
    assert gaps(site)[1] > gaps(site)[0] >= 2
    assert "busy" in capsys.readouterr().out


def test_busy_until_it_gives_up(site, capsys, tmp_path):
    site.busy = 99
    assert ms.main([LATE_SHOW]) == 1
    assert len(site.requests) == 5
    waits = gaps(site)
    assert waits == sorted(waits) and len({round(w) for w in waits}) == 4
    assert "too busy" in capsys.readouterr().err
    assert list(tmp_path.glob("*.txt")) == [] and not list(ms.cache_dir().glob("*.json"))


def test_it_waits_as_long_as_it_is_told_within_reason(site, capsys):
    site.busy, site.retry_after = 1, "30"
    assert ms.main([LATE_SHOW]) == 0
    assert gaps(site)[0] >= 30
    site.busy, site.retry_after = 1, "3600"
    assert ms.main([MONTEREY, "--artist", "The Who"]) == 1
    assert "too busy" in capsys.readouterr().err


@pytest.mark.parametrize("error", [
    urllib.error.URLError("Name or service not known"), TimeoutError("timed out"), ConnectionResetError()])
def test_offline_has_its_own_message(site, monkeypatch, capsys, error):
    def down(*args, **kwargs):
        raise error

    monkeypatch.setattr(ms, "_http_get", down)
    assert ms.main([LATE_SHOW]) == 1
    said = capsys.readouterr().err
    assert "online" in said and "busy" not in said


@pytest.mark.parametrize("answer", [(200, "<html>Sign in</html>", None), (200, "[]", None), (400, "", None)])
def test_an_answer_that_makes_no_sense(site, monkeypatch, capsys, answer):
    monkeypatch.setattr(ms, "_http_get", lambda *args, **kwargs: answer)
    assert ms.main([LATE_SHOW]) == 1
    assert "MusicBrainz" in capsys.readouterr().err


def test_a_repeat_asks_nothing_and_refresh_asks_again(site):
    assert ms.main([LATE_SHOW, "-o", "1.txt"]) == 0
    assert ms.main([CARNEGIE, "-o", "2.txt"]) == 0
    asked = len(site.requests)
    assert ms.main([LATE_SHOW, "-o", "3.txt"]) == 0
    assert ms.main([ms.link("release", CARNEGIE), "-o", "4.txt"]) == 0
    assert len(site.requests) == asked
    assert Path("1.txt").read_text(encoding="utf-8") == Path("3.txt").read_text(encoding="utf-8")
    assert ms.main([LATE_SHOW, "-o", "5.txt", "--refresh"]) == 0
    assert len(site.requests) == asked + 1


def test_a_damaged_saved_answer_is_fetched_again(site):
    assert ms.main([LATE_SHOW, "-o", "1.txt"]) == 0
    (ms.cache_dir() / f"event-{LATE_SHOW}.json").write_text("{", encoding="utf-8")
    assert ms.main([LATE_SHOW, "-o", "2.txt"]) == 0
    assert len(site.requests) == 2


def test_only_core_data_is_asked_for_and_kept(site):
    assert ms.main(["Grateful Dead", "1969-09-29"]) == 0
    assert ms.main([CARNEGIE]) == 0
    assert {p.get("inc") for _, _, p, _ in site.requests} == {
        None, "aliases", "artist-rels", "artist-credits+recordings"}
    kept = "".join(p.read_text(encoding="utf-8") for p in ms.cache_dir().iterdir())
    assert "NOT CORE" not in kept and "rating" not in kept
    assert "FROM SEARCH" not in kept  # search answers are never saved
    assert not list(ms.cache_dir().glob("*search*"))


def test_the_saved_answers_in_the_repo_are_core_data_with_a_source():
    for path in SAVED.glob("*.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        assert doc["source"].startswith("https://musicbrainz.org/") and doc["fetched"] == "2026-12-26"
        assert not {"annotation", "tags", "user-tags", "rating", "genres", "score"} & set(doc["answer"])


# --- The command --------------------------------------------------------------------------

def test_riffkit_setlist_runs_it(site, monkeypatch):
    monkeypatch.setattr("sys.argv", ["riffkit", "setlist", LATE_SHOW, "-o", "x.txt"])
    with pytest.raises(SystemExit) as done:
        riffkit.main()
    assert done.value.code == 0 and Path("x.txt").exists()


def test_the_wheel_has_the_module():
    listed = (Path(ms.__file__).parent / "pyproject.toml").read_text(encoding="utf-8")
    assert '"musicbrainz_setlist.py"' in listed
