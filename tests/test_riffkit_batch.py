"""Several songs in one run, and --job runs. Separation is a stand-in."""
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

import riffkit
import riffkit_batch as rb
import usage_notice

ROOT = Path(riffkit.__file__).parent


@pytest.fixture(autouse=True)
def _own_settings(tmp_path_factory, monkeypatch):
    """Never read or write the real usage-notice choice."""
    folder = tmp_path_factory.mktemp("config")
    monkeypatch.setattr(usage_notice, "config_dir", lambda *a, **k: folder)
    return folder


def songs(folder, *names):
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_bytes(name.encode())
    return [folder / name for name in names]


def fake_separate(audio_file, output_dir, model="m", device="auto"):
    if "bad" in audio_file.name:
        raise RuntimeError("SCNet failed (see the error above)")
    if "exit" in audio_file.name:
        sys.exit("Error: gave up")
    stems = output_dir / model / audio_file.stem
    stems.mkdir(parents=True, exist_ok=True)
    (stems / "vocals.wav").write_bytes(audio_file.read_bytes())
    return stems


def run(*argv, progress=None):
    with patch("riffkit.separate_stems", side_effect=fake_separate) as separate, \
         patch("reaper_project.media_duration", return_value=10.0):
        code = riffkit.run([str(a) for a in argv], progress)
    return code, [c.args[0].name for c in separate.call_args_list]


def test_several_files_make_a_project_each(tmp_path, capsys):
    a, b = songs(tmp_path, "a.mp3", "b.mp3")
    code, done = run(b, "--no-lyrics", a, "--output", tmp_path / "out")
    assert code == 0 and done == ["b.mp3", "a.mp3"]  # in the order given
    for name in "ab":
        assert (tmp_path / "out" / riffkit.STEM_MODEL / name / f"{name}.RPP").exists()
    assert "2 of 2 songs worked" in capsys.readouterr().out


def test_a_folder_takes_its_songs_in_name_order(tmp_path):
    folder = tmp_path / "set"
    songs(folder, "b.MP3", "A.wav", "c.flac", "notes.txt", "a.lrc", "._b.mp3", "old.RPP")
    songs(folder / "projects" / "scnet-large" / "x", "vocals.wav")  # not searched
    code, done = run(folder, "--no-lyrics", "--output", folder / "projects")
    assert code == 0 and done == ["A.wav", "b.MP3", "c.flac"]


def test_a_folder_leaves_out_stems_riffkit_made(tmp_path):
    songs(tmp_path, "vocals.wav", "drums.wav", "bass.wav", "other.wav", "original.wav", "Song.mp3")
    assert [p.name for p in rb.songs_in_folder(tmp_path)] == ["Song.mp3"]
    # a single file with such a name is a song
    songs(tmp_path / "x", "drums.wav", "Song.mp3")
    assert [p.name for p in rb.songs_in_folder(tmp_path / "x")] == ["drums.wav", "Song.mp3"]


def test_an_empty_folder_says_so(tmp_path):
    with pytest.raises(SystemExit) as exc:
        run(tmp_path)
    assert "no songs found" in str(exc.value.code)


@pytest.mark.parametrize("broken", ["bad.mp3", "exit.mp3", "missing.mp3"])
def test_a_failure_in_the_middle_does_not_stop_the_rest(tmp_path, capsys, broken):
    a, mid, z = songs(tmp_path, "a.mp3", broken, "z.mp3")
    if broken == "missing.mp3":
        mid.unlink()
    code, _ = run(a, mid, z, "--no-lyrics", "--output", tmp_path / "out")
    assert code == 1
    assert (tmp_path / "out" / riffkit.STEM_MODEL / "z" / "z.RPP").exists()
    out = capsys.readouterr().out
    assert "2 of 3 songs worked" in out and f"FAILED  {broken}: " in out


def test_the_command_exits_non_zero_if_any_failed(tmp_path):
    a, bad = songs(tmp_path, "a.mp3", "bad.mp3")
    argv = ["riffkit", str(a), str(bad), "--no-lyrics", "--output", str(tmp_path / "out")]
    with patch("sys.argv", argv), patch("riffkit.separate_stems", side_effect=fake_separate), \
         patch("reaper_project.media_duration", return_value=10.0), pytest.raises(SystemExit) as exc:
        riffkit.main()
    assert exc.value.code == 1


@pytest.mark.parametrize("option", [
    ["--title", "x"], ["--artist", "x"], ["--lyrics-offset", "0"], ["--stems", "d"],
    ["--split-concert"], ["--setlist-mode"], ["--boundaries", "b"], ["--song-list", "s"], ["--transcript", "t"]])
@pytest.mark.parametrize("folder", [True, False])
def test_options_for_one_song_are_refused(tmp_path, capsys, option, folder):
    files = songs(tmp_path / "set", "a.mp3", "b.mp3")
    with pytest.raises(SystemExit) as exc:
        run(*([tmp_path / "set"] if folder else files), *option)
    assert exc.value.code == 2
    message = capsys.readouterr().err.strip().splitlines()[-1]
    assert option[0] in message and "one song" in message


def test_every_one_song_option_exists():
    """A renamed option would make the check above fail with a traceback."""
    with patch.object(rb, "one_song_options", wraps=rb.one_song_options) as check, pytest.raises(SystemExit):
        run("a.mp3", "b.mp3", "--title", "x")
    assert set(rb.ONE_SONG_OPTIONS) <= set(vars(check.call_args.args[0]))


def test_same_name_songs_do_not_overwrite_each_other(tmp_path):
    one, = songs(tmp_path / "one", "Song.mp3")
    two, flac = songs(tmp_path / "two", "song.mp3", "Song.flac")
    (one).write_bytes(b"one"); two.write_bytes(b"two"); flac.write_bytes(b"flac")
    out = tmp_path / "out"
    assert run(one, two, flac, one, "--no-lyrics", "--output", out)[0] == 0  # `one` twice is once
    m = riffkit.STEM_MODEL
    assert (out / m / "Song" / "vocals.wav").read_bytes() == b"one"
    assert (out / "song (2)" / m / "song" / "vocals.wav").read_bytes() == b"two"
    assert (out / "Song (3)" / m / "Song" / "vocals.wav").read_bytes() == b"flac"


def test_one_song_still_raises_its_own_error(tmp_path):
    bad, = songs(tmp_path, "bad.mp3")
    with pytest.raises(RuntimeError):
        run(bad, "--output", tmp_path / "out")


# --- --job ------------------------------------------------------------------

AWKWARD = ["it's $HOME `x`.mp3", "Ünï ö 夜.mp3", "a & b; c %PATH%.mp3"]
if sys.platform != "win32":
    AWKWARD += ['say "hi"\\n.mp3', "tab\there\nline.mp3"]


def request(job, output, files):
    job.mkdir()
    lines = [rb.join_fields(("output", output))] + [rb.join_fields(("song", f)) for f in files]
    (job / "request.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def progress_lines(job):
    return [rb.split_fields(l) for l in (job / "progress.txt").read_text(encoding="utf-8").splitlines()]


def test_job_reports_progress_and_keeps_awkward_names(tmp_path, _own_settings):
    usage_notice._record(_own_settings)
    files = songs(tmp_path / "it's a \u00fc folder", *AWKWARD, "bad.mp3")
    job, out = tmp_path / "job", tmp_path / "my 'out'"
    request(job, out, files)
    with patch("riffkit.separate_stems", side_effect=fake_separate), \
         patch("riffkit.add_lyrics"), patch("reaper_project.media_duration", return_value=10.0):
        assert rb.run_job(job, riffkit.run, redirect=False) == 1
    lines = progress_lines(job)
    done = [Path(l[2]) for l in lines if l[0] == "done"]
    assert [p.name for p in done] == [Path(n).stem + ".RPP" for n in AWKWARD]
    assert all(p.exists() and p.is_relative_to(out) for p in done)
    assert ["step", "Separating stems"] in lines
    assert ["failed", str(len(files)), "bad.mp3", "SCNet failed (see the error above)"] in lines
    assert lines[-1] == ["end", "1"]


def test_job_needs_the_notice_accepted(tmp_path):
    files = songs(tmp_path, "a.mp3")
    request(tmp_path / "job", tmp_path / "out", files)
    assert rb.run_job(tmp_path / "job", riffkit.run, redirect=False) == 1
    lines = progress_lines(tmp_path / "job")
    assert lines[0][0] == "error" and "notice" in lines[0][1]
    assert lines[-1] == ["end", "1"] and not (tmp_path / "out").exists()


def test_job_as_a_command_logs_and_always_ends(tmp_path):
    env = {**os.environ, "HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path), "APPDATA": str(tmp_path)}
    (tmp_path / "job").mkdir()
    result = subprocess.run([sys.executable, str(ROOT / "riffkit.py"), "--job", str(tmp_path / "job")],
                            env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 1 and result.stdout == ""
    assert "request.txt" in (tmp_path / "job" / "log.txt").read_text(encoding="utf-8")
    assert progress_lines(tmp_path / "job")[-1] == ["end", "1"]


@pytest.mark.parametrize("text", ["plain", "a\tb\nc\r\\n\\", ""])
def test_fields_survive_a_round_trip(text):
    assert rb.split_fields(rb.join_fields((text, "x"))) == [text, "x"]
