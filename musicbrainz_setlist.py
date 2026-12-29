"""
`riffkit setlist`: a show's song order from MusicBrainz, as the text file that
--song-list reads.

    riffkit setlist "The Jimi Hendrix Experience" 1968-10-11
    riffkit setlist https://musicbrainz.org/event/<ID>
    riffkit setlist https://musicbrainz.org/release/<ID>   (an album's track list)

Nothing here runs unless the user runs this command. Licences (THIRD_PARTY.md):
only MusicBrainz's core data (CC0) is asked for, kept or written. Its search
indexes are not core data, so a search gives IDs and nothing else, and its
answer is never saved. Annotations, tags and ratings are never asked for.
"""

from __future__ import annotations

import argparse
import datetime
import http.client
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SITE = "https://musicbrainz.org"
API = SITE + "/ws/2/"
PROJECT = "https://github.com/owencorpening/riffkit"

MIN_GAP = 1.1                      # seconds between requests; they allow one a second
RETRY_WAITS = (2.0, 4.0, 8.0, 16.0)  # after "busy" answers, then give up
MAX_RETRY_AFTER = 60.0             # longer than this isn't worth waiting for
BUSY = (429, 502, 503, 504)
SEARCH_LIMIT = 5                   # artists looked at for a name
PAGE = 100                         # events per request, the most they give

_ID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
_ID_RE = re.compile(rf"^{_ID}$")
_LINK_RE = re.compile(rf"^(?:https?://)?(?:\w+\.)?musicbrainz\.org/([a-z-]+)/({_ID})(?:[/?#].*)?$")

BY_HAND = ("You can type the song order yourself: a text file with one song per line, in the\n"
           "order played, such as \"1. Fire\". See \"Setlist files\" in the README.")


class SetlistError(Exception):
    """A message for the user; no file was written."""


class Unavailable(SetlistError):
    """MusicBrainz can't be asked right now; later it may well have the answer."""


# --- Talking to MusicBrainz -----------------------------------------------------

def version() -> str:
    """Riffkit's version: from pyproject.toml in a clone, else the installed one."""
    try:
        text = Path(__file__).with_name("pyproject.toml").read_text(encoding="utf-8")
        return re.search(r'^version = "([^"]+)"', text, re.MULTILINE)[1]
    except (OSError, TypeError):
        pass
    import importlib.metadata

    try:
        return importlib.metadata.version("riffkit")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


def user_agent() -> str:
    """Says which program is asking, as MusicBrainz wants, and nothing about who."""
    return f"riffkit/{version()} ({PROJECT})"


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "riffkit" / "musicbrainz"


def _http_get(url: str, headers: dict, timeout: float = 30.0) -> tuple[int, str, str | None]:
    """(status, body, Retry-After) for a GET."""
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8"), None
    except urllib.error.HTTPError as err:
        return err.code, "", err.headers.get("Retry-After") if err.headers else None


def _pick(source: dict, *keys: str) -> dict:
    return {key: source[key] for key in keys if source.get(key) not in (None, "", [])}


# What is kept of each answer: core data that is used here, and nothing else.

def _keep_artist(doc: dict) -> dict:
    kept = _pick(doc, "id", "name", "disambiguation")
    kept["aliases"] = [_pick(alias, "name") for alias in doc.get("aliases") or []]
    return kept


def _keep_event(doc: dict) -> dict:
    kept = _pick(doc, "id", "name", "disambiguation", "cancelled", "setlist")
    kept["life-span"] = _pick(doc.get("life-span") or {}, "begin", "end")
    kept["relations"] = [
        {"type": rel.get("type"), "artist": _pick(rel["artist"], "id", "name")}
        for rel in doc.get("relations") or [] if rel.get("artist")]
    return kept


def _keep_release(doc: dict) -> dict:
    kept = _pick(doc, "id", "title", "date", "disambiguation")
    kept["artist-credit"] = [_pick(c, "name", "joinphrase") for c in doc.get("artist-credit") or []]
    kept["media"] = []
    for medium in doc.get("media") or []:
        disc = _pick(medium, "position", "format", "title")
        if medium.get("pregap"):
            disc["pregap"] = _pick(medium["pregap"], "title")
        for key in ("tracks", "data-tracks"):
            disc[key] = [_pick(track, "title") for track in medium.get(key) or []]
        kept["media"].append(disc)
    return kept


class MusicBrainz:
    """Lookups, at most one a second, with answers kept in a cache folder."""

    def __init__(self, folder: Path | None = None, refresh: bool = False,
                 sleep=time.sleep, clock=time.time, say=None):
        self.folder = folder or cache_dir()
        self.refresh = refresh
        self.sleep, self.clock = sleep, clock
        self.say = say or (lambda text: print(text, flush=True))
        self.last: float | None = None

    # The time of the last request is also kept in a file, so that two runs in a
    # row keep their distance too.

    def _last_request(self) -> float | None:
        try:
            saved = float((self.folder / "last-request").read_text(encoding="ascii"))
        except (OSError, ValueError):
            return self.last
        return saved if self.last is None else max(saved, self.last)

    def _note_request(self) -> None:
        self.last = self.clock()
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            (self.folder / "last-request").write_text(repr(self.last), encoding="ascii")
        except OSError:
            pass  # this run still keeps count by itself

    def _wait_turn(self) -> None:
        last = self._last_request()
        if last is None:
            return
        # A time in the future means the clock was changed: wait one gap, no more.
        wait = min(MIN_GAP, last + MIN_GAP - self.clock())
        if wait > 0:
            self.sleep(wait)

    def _request(self, path: str, params: dict) -> dict | None:
        """The answer, or None if MusicBrainz has no such thing."""
        url = API + path + "?" + urllib.parse.urlencode({**params, "fmt": "json"})
        headers = {"User-Agent": user_agent(), "Accept": "application/json"}
        for wait in (*RETRY_WAITS, None):
            self._wait_turn()
            self._note_request()
            try:
                status, body, retry_after = _http_get(url, headers)
            except (OSError, http.client.HTTPException) as err:
                raise Unavailable("Couldn't reach MusicBrainz. Check that you're online, then try again.\n"
                                  f"  ({getattr(err, 'reason', None) or err or type(err).__name__})") from err
            except ValueError as err:
                raise SetlistError("MusicBrainz sent an answer Riffkit can't read. Try again later.") from err
            finally:
                self._note_request()
            if status in BUSY:
                asked = float(retry_after) if (retry_after or "").isdigit() else 0.0
                if wait is None or asked > MAX_RETRY_AFTER:
                    break
                wait = max(wait, asked)
                self.say(f"MusicBrainz is busy; trying again in {wait:.0f} s ...")
                self.sleep(wait)
                continue
            if status == 404:
                return None
            if status != 200:
                raise SetlistError(f"MusicBrainz refused the request (HTTP {status}).")
            try:
                answer = json.loads(body)
            except ValueError:
                answer = None
            if not isinstance(answer, dict):
                raise SetlistError("MusicBrainz sent an answer Riffkit can't read. If this network has a "
                                   "sign-in page, sign in first.")
            return answer
        raise Unavailable("MusicBrainz is too busy to answer right now. It often is; try again in a few minutes.")

    def _cached(self, name: str, source: str, fetch) -> tuple[dict | None, str]:
        """(answer, date fetched), from the cache folder when it is there."""
        path = self.folder / f"{name}.json"
        if not self.refresh:
            try:
                saved = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(saved["answer"], dict):
                    return saved["answer"], str(saved["fetched"])
            except (OSError, ValueError, KeyError, TypeError):
                pass
        today = datetime.date.today().isoformat()
        answer = fetch()
        if answer is not None:
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                part = path.with_suffix(".part")
                part.write_text(json.dumps({"source": source, "fetched": today, "answer": answer},
                                           ensure_ascii=False, indent=1), encoding="utf-8")
                part.replace(path)
            except OSError:
                pass  # only means asking again next time
        return answer, today

    def _by_id(self, kind: str, mbid: str, inc: str, keep) -> tuple[dict | None, str]:
        def fetch():
            doc = self._request(f"{kind}/{mbid}", {"inc": inc})
            return None if doc is None else keep(doc)

        return self._cached(f"{kind}-{mbid}", link(kind, mbid), fetch)

    def artist(self, mbid: str):
        return self._by_id("artist", mbid, "aliases", _keep_artist)

    def event(self, mbid: str):
        return self._by_id("event", mbid, "artist-rels", _keep_event)

    def release(self, mbid: str):
        return self._by_id("release", mbid, "artist-credits+recordings", _keep_release)

    def events_of(self, artist_id: str) -> tuple[list[dict], str]:
        """Every event MusicBrainz has for an artist."""
        def fetch():
            events: list[dict] = []
            while True:
                doc = self._request("event", {"artist": artist_id, "inc": "artist-rels",
                                              "limit": PAGE, "offset": len(events)})
                page = (doc or {}).get("events") or []
                events += [_keep_event(event) for event in page]
                total = (doc or {}).get("event-count") or 0
                if not page or len(events) >= total:
                    return {"events": events}
                self.say(f"  {len(events)} of {total} events ...")

        answer, fetched = self._cached(f"events-of-{artist_id}", link("artist", artist_id) + "/events", fetch)
        return answer["events"], fetched

    def find_artist_ids(self, name: str) -> list[str]:
        """IDs only, and never saved: search answers aren't core data."""
        quoted = name.replace("\\", "\\\\").replace('"', '\\"')
        doc = self._request("artist", {"query": f'artist:"{quoted}" OR alias:"{quoted}"', "limit": SEARCH_LIMIT})
        return [a["id"] for a in (doc or {}).get("artists") or [] if _ID_RE.match(str(a.get("id")))]


def link(kind: str, mbid: str) -> str:
    return f"{SITE}/{kind}/{mbid}"


# --- Reading a setlist ------------------------------------------------------------

_LINKED_RE = re.compile(rf"\[({_ID})\|([^\]]+)\]")
_ESCAPES = {"lsqb": "[", "lbrack": "[", "#91": "[", "#x5b": "[",
            "rsqb": "]", "rbrack": "]", "#93": "]", "#x5d": "]",
            "amp": "&", "#38": "&", "#x26": "&"}
_ESCAPE_RE = re.compile(r"&(" + "|".join(_ESCAPES) + r");", re.IGNORECASE)


def one_line(text: str) -> str:
    """The text with line breaks, tabs and runs of spaces as single spaces."""
    return " ".join("".join(" " if unicodedata.category(c) == "Cc" else c for c in str(text)).split())


def plain(text: str) -> str:
    """Setlist text without links to other pages or escaped brackets."""
    text = _LINKED_RE.sub(lambda m: m[2], text)
    return one_line(_ESCAPE_RE.sub(lambda m: _ESCAPES[m[1].lower()], text))


def parse_event_setlist(text: str) -> list[dict]:
    """The parts that have songs. A part is one "@" line and what follows it:
    {"label": name or None, "artists": [(ID or None, name)], "songs": [...], "notes": [...]}.

    https://musicbrainz.org/doc/Event/Setlist: "@" artist, "*" song, "#" note.
    """
    parts = [{"label": None, "artists": [], "songs": [], "notes": []}]
    for raw in text.splitlines():
        line = raw.strip()
        mark, rest = line[:1], line[1:]
        said = plain(rest)
        if mark == "*":
            said = re.sub(r"\s+-?>$", "", said)  # "Bertha >" runs into the next song
            if said:
                parts[-1]["songs"].append(said)
        elif mark == "@" and said:
            artists = [(m[1].lower(), plain(m[2])) for m in _LINKED_RE.finditer(rest)]
            parts.append({"label": said, "artists": artists + [(None, said)], "songs": [], "notes": []})
        elif mark == "#" and said:
            parts[-1]["notes"].append(said)
        elif line and mark not in "@#":
            parts[-1]["notes"].append(plain(line))
    return [part for part in parts if part["songs"]]


def simple(name: str) -> str:
    """A name for comparing: no case, accents, punctuation or leading "the"."""
    text = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    text = re.sub(r"[\W_]+", " ", re.sub(r"['’]", "", text.casefold()).replace("&", " and ")).strip()
    return re.sub(r"^the (?!the$)(?=\w)", "", text) or name.strip().casefold()


def choose_parts(parts: list[dict], names: set[str], artist_id: str | None,
                 event_link: str) -> tuple[list[dict], str | None]:
    """(parts, artist as the setlist names them) for one artist on the bill.

    names (from simple()) and artist_id say who was asked for; both empty means
    nobody in particular. Never guesses between artists.
    """
    labels = list({simple(p["label"]): p["label"] for p in parts if p["label"]}.values())
    asked = bool(names or artist_id)
    if asked:
        theirs = [p for p in parts if any(
            (mbid and mbid == artist_id) or simple(name) in names for mbid, name in p["artists"])]
    else:
        theirs = parts
    if not labels:
        return parts, None
    if len(labels) == 1 and theirs:
        return parts, labels[0]
    if asked and theirs:
        return theirs, theirs[0]["label"]

    why = "This setlist has no songs for that artist." if asked else "Several artists are in this setlist."
    listed = "\n".join(f"  {label}" for label in labels)
    raise SetlistError(f"{why} It has:\n{listed}\nChoose one with:\n"
                       f"  riffkit setlist {event_link} --artist \"NAME\"")


# --- Finding the event ------------------------------------------------------------

def event_on(event: dict, day: str) -> str | None:
    """"yes", "maybe" (MusicBrainz knows only the month or year) or None."""
    span = event.get("life-span") or {}
    begin = span.get("begin") or span.get("end")
    if not begin:
        return None
    end = span.get("end") or begin
    first = begin + "-01-01"[len(begin) - 4:]
    last = end + "-12-31"[len(end) - 4:]
    if not first <= day <= last:
        return None
    return "yes" if len(begin) == len(end) == 10 else "maybe"


def describe_event(event: dict) -> str:
    parts = parse_event_setlist(event.get("setlist") or "")
    count = sum(len(p["songs"]) for p in parts)
    extra = f" ({event['disambiguation']})" if event.get("disambiguation") else ""
    had = f"{count} song{'s' if count != 1 else ''} listed" if count else "no setlist"
    off = ", cancelled" if event.get("cancelled") else ""
    begin = (event.get("life-span") or {}).get("begin", "no date")
    return one_line(f"{begin}  {event.get('name')}{extra}: {had}{off}") + f"\n      {link('event', event['id'])}"


def is_tribute(event: dict, artist_id: str) -> bool:
    """True when the artist's only part in the event is that others play their songs."""
    kinds = [rel["type"] for rel in event.get("relations") or [] if rel["artist"].get("id") == artist_id]
    return bool(kinds) and all(kind == "tribute to" for kind in kinds)


def read_link(text: str) -> tuple[str | None, str] | None:
    """(kind, ID) from a MusicBrainz link, (None, ID) from a bare ID, else None."""
    text = text.strip()
    if _ID_RE.match(text):
        return None, text.lower()
    found = _LINK_RE.match(text)
    return (found[1], found[2].lower()) if found else None


def names_of(artist: dict) -> set[str]:
    return {simple(n) for n in [artist.get("name"), *(a.get("name") for a in artist.get("aliases") or [])] if n}


def find_artists(mb: MusicBrainz, text: str) -> list[dict]:
    """The artists a name, link or ID stands for: several can share a name."""
    given = read_link(text)
    if given:
        kind, mbid = given
        if kind not in (None, "artist"):
            raise SetlistError(f"That link is for a MusicBrainz {kind}, not an artist. Give it without the date.")
        artist, _ = mb.artist(mbid)
        if artist is None:
            raise SetlistError(f"MusicBrainz has no artist at {link('artist', mbid)}")
        return [artist]
    found = [artist for artist, _ in map(mb.artist, mb.find_artist_ids(text)) if artist]
    same = [artist for artist in found if simple(text) in names_of(artist)]
    if same:
        return same
    if not found:
        raise SetlistError(f"MusicBrainz has no artist called \"{text}\".")
    listed = "\n".join(
        f"  {one_line(a['name'])}" + (f" ({one_line(a['disambiguation'])})" if a.get("disambiguation") else "")
        + f"\n      {link('artist', a['id'])}" for a in found)
    raise SetlistError(f"MusicBrainz has no artist called exactly \"{text}\". The nearest:\n{listed}\n"
                       "If it's one of these, use the artist's link in place of the name.")


def find_event(mb: MusicBrainz, text: str, day: str) -> tuple[str, dict]:
    """(event ID, artist) of the one event an artist played on a day."""
    artists = find_artists(mb, text)
    matches: dict[str, tuple[dict, dict, str]] = {}
    known, checked = 0, ""
    for artist in artists:
        events, checked = mb.events_of(artist["id"])
        known += len(events)
        for event in events:
            sure = event_on(event, day)
            if sure:
                matches.setdefault(event["id"], (event, artist, sure))
    who = one_line(artists[0]["name"])
    if not matches:
        raise SetlistError(
            f"MusicBrainz has {known} event{'s' if known != 1 else ''} for {who}, and none on {day}.\n"
            f"(Looked up on {checked}; --refresh asks again.)\n{BY_HAND}")
    if len(matches) == 1:
        [(event, artist, sure)] = matches.values()
        if sure == "yes" and not is_tribute(event, artist["id"]):
            return event["id"], artist
        why = (f"Others play {who}'s songs at this event" if sure == "yes"
               else "This event may be the one: MusicBrainz doesn't have its full date")
    else:
        why = f"MusicBrainz has {len(matches)} events for {who} that fit {day}"
    listed = "\n".join("  " + describe_event(event) for event, _, _ in
                       sorted(matches.values(), key=lambda m: describe_event(m[0])))
    then = "Choose one by its link" if len(matches) > 1 else "If you want it, give its link"
    raise SetlistError(f"{why}:\n{listed}\n{then}:\n  riffkit setlist LINK")


# --- Writing the file ---------------------------------------------------------------

def setlist_text(header: list[tuple[str, str]], songs: list[str]) -> str:
    """The file: "Name: value" lines, then numbered songs after "Songs:".

    Both readers (setlist_split.parse_setlist and riffkit.parse_song_titles)
    skip what is above "Songs:". Numbers keep a title such as "25 or 6 to 4"
    whole. A title with "|", or wholly in parentheses, means something else in a
    setlist file, so it is escaped; see setlist_split.ESCAPES_LINE.
    """
    import setlist_split

    lines = [f"{name}: {one_line(value)}" for name, value in header if value]
    if any(setlist_split.needs_escape(song) for song in songs):
        lines.append(setlist_split.ESCAPES_LINE)
        songs = [setlist_split.escape_title(song) for song in songs]
    lines += ["", "Songs:"] + [f"{i}. {song}" for i, song in enumerate(songs, start=1)]
    return "\n".join(lines) + "\n"


def write_file(output: str | None, name: str, text: str, force: bool) -> Path:
    from riffkit import sanitize_filename

    path = Path(output).expanduser() if output else Path()
    if output is None or path.is_dir():
        path /= sanitize_filename(name)[:100].strip(" .") + ".txt"
    try:
        # "x" fails if the file is there, even one made a moment ago.
        with path.open("w" if force else "x", encoding="utf-8") as out:
            out.write(text)
    except FileExistsError:
        raise exists_error(path) from None
    except OSError as err:
        raise SetlistError(f"Couldn't write {path}: {err.strerror or err}") from err
    return path


def exists_error(path: Path) -> SetlistError:
    return SetlistError(f"{path} is already there, and may have hints you added, so it was left alone.\n"
                        "Give another name with --output, or --force to write over it.")


def from_event(event: dict, fetched: str, names: set[str], artist_id: str | None,
               day: str | None = None):
    """(file name, header, songs, things to say) for an event."""
    page = link("event", event["id"])
    title = one_line(event.get("name") or "Event")
    if event.get("disambiguation"):
        title += f" ({one_line(event['disambiguation'])})"
    parts = parse_event_setlist(event.get("setlist") or "")
    if not parts:
        raise SetlistError(f"MusicBrainz has this event, but no setlist for it:\n  {title}\n  {page}\n"
                           f"(Looked up on {fetched}; --refresh asks again.)\n{BY_HAND}")
    parts, artist = choose_parts(parts, names, artist_id, page)
    songs = [song for part in parts for song in part["songs"]]
    notes = [note for part in parts for note in part["notes"]]
    say = []
    if artist is None and names:
        say.append("The setlist doesn't name an artist, so check that these are the right songs.")
    if event.get("cancelled"):
        say.append("MusicBrainz says this event was cancelled.")
    if notes:
        say.append("Left out, because MusicBrainz marks them as notes: " + "; ".join(notes))
    if any(re.search(r"\s(?:-?>|/)\s", song) for song in songs):
        say.append("A line with \">\" or \"/\" may be several songs. If you want a file for each, give each its own line.")
    day = day or (event.get("life-span") or {}).get("begin", "")
    header = [("Concert", title), ("Artist", artist or ""), ("Date", day), ("Source", page),
              ("Notes", f"Song order from MusicBrainz (CC0), fetched {fetched}")]
    return f"{artist or title} {day}", header, songs, say


def from_release(release: dict, fetched: str):
    """(file name, header, songs, things to say) for an album."""
    page = link("release", release["id"])
    title = one_line(release.get("title") or "Release")
    artist = one_line("".join(c.get("name", "") + c.get("joinphrase", "") for c in release["artist-credit"]))
    songs, say, discs = [], [], []
    for i, disc in enumerate(release["media"], start=1):
        tracks = ([disc["pregap"]] if disc.get("pregap") else []) + disc["tracks"]
        songs += [one_line(track["title"]) for track in tracks if track.get("title")]
        discs.append(f"disc {i} ({disc.get('format', 'unknown format')}): {len(tracks)}")
        if disc.get("data-tracks"):
            say.append(f"Left out: {len(disc['data-tracks'])} data track(s) on disc {i}, usually videos.")
    if not songs:
        raise SetlistError(f"MusicBrainz has no track list for this release:\n  {title}\n  {page}\n{BY_HAND}")
    warning = ("This is an album's track list. Its order may not be the show's order, and an album can "
               "leave songs out or mix shows")
    say.insert(0, warning + ". Check it against your recording.")
    if len(discs) > 1:
        say.insert(1, "Tracks on each disc: " + ", ".join(discs) + ". Some sets repeat the show on another disc.")
    header = [("Album", title), ("Artist", artist), ("Date", release.get("date", "")), ("Source", page),
              ("Notes", f"Track list from MusicBrainz (CC0), fetched {fetched}"), ("Notes", warning)]
    return f"{artist} - {title}" if artist else title, header, songs, say


def fetch_setlist(mb: MusicBrainz, what: list[str], artist: str | None):
    """(file name, header, songs, things to say) for what the user typed."""
    names = {simple(artist)} if artist else set()
    given = read_link(what[0]) if len(what) == 1 else None
    if given:
        kind, mbid = given
        if kind not in (None, "event", "release"):
            hint = " Open it and pick one release." if kind == "release-group" else ""
            raise SetlistError(f"That link is for a MusicBrainz {kind}. Riffkit needs an event or a release.{hint}")
        if kind != "release":
            event, fetched = mb.event(mbid)
            if event:
                return from_event(event, fetched, names, None)
        if kind != "event":
            release, fetched = mb.release(mbid)
            if release:
                return from_release(release, fetched)
        raise SetlistError(f"MusicBrainz has no {kind or 'event or release'} with the ID {mbid}")

    day = what[-1]
    try:
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", day):
            raise ValueError
        datetime.date.fromisoformat(day)
    except ValueError:
        raise SetlistError("Give an artist and the show's date as year-month-day, such as\n"
                           "  riffkit setlist \"The Jimi Hendrix Experience\" 1968-10-11\n"
                           "or a link to a MusicBrainz event or release.") from None
    if len(what) == 1:
        raise SetlistError("Give the artist too, before the date.")
    event_id, found = find_event(mb, " ".join(what[:-1]), day)
    event, fetched = mb.event(event_id)
    if event is None:
        raise SetlistError(f"MusicBrainz no longer has {link('event', event_id)}. Try again with --refresh.")
    if names:
        return from_event(event, fetched, names, None, day)
    return from_event(event, fetched, names_of(found), found["id"], day)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="riffkit setlist",
        description="Get a show's song order from MusicBrainz and write it to a text file for --song-list. "
                    "Few shows have a setlist there. This contacts musicbrainz.org; nothing about you or "
                    "your files is sent.",
    )
    parser.add_argument("what", nargs="+", metavar="ARTIST DATE | LINK",
                        help="an artist and a date (1968-10-11), or the link or ID of a MusicBrainz event or "
                             "release. A release gives an album's track list, which may not be the show's order")
    parser.add_argument("--artist", metavar="NAME", help="whose songs to take when several artists are on the bill")
    parser.add_argument("--output", "-o", metavar="FILE",
                        help="the file to write (default: named after the artist and date, in this folder)")
    parser.add_argument("--force", action="store_true", help="write over the file if it is already there")
    parser.add_argument("--refresh", action="store_true",
                        help="ask MusicBrainz again instead of using the answer saved last time")
    args = parser.parse_args(argv)
    try:
        if args.output and not args.force and Path(args.output).expanduser().is_file():
            raise exists_error(Path(args.output))  # before asking for anything
        name, header, songs, say = fetch_setlist(MusicBrainz(refresh=args.refresh), args.what, args.artist)
        path = write_file(args.output, name, setlist_text(header, songs), args.force)
    except SetlistError as err:
        print(err, file=sys.stderr)
        return 1
    for label, value in header:
        if value and label != "Notes":
            print(f"{label}: {value}")
    for i, song in enumerate(songs, start=1):
        print(f"{i:>3}. {song}")
    for line in say:
        print(f"Note: {line}")
    print(f"\nWrote {path}\nUse it with --song-list. You can edit it, and add hints after a \"|\".")
    return 0
