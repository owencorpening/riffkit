"""riffkit doctor and riffkit setup-reaper (riffkit_setup.py). No REAPER,
ffmpeg or GPU needed: every check takes its inputs as arguments."""

import re
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

import riffkit
import riffkit_setup as rs


# ---------------------------------------------------------------------------
# doctor
# ---------------------------------------------------------------------------

def test_python_version_check():
    assert rs.check_python((3, 12, 1)).status == "ok"
    old = rs.check_python((3, 9, 7))
    assert old.status == "fail" and "3.10" in old.detail and old.fix


@pytest.mark.parametrize("system, hint", [("Linux", "apt install ffmpeg"),
                                          ("Darwin", "brew install ffmpeg"),
                                          ("Windows", "winget install")])
def test_missing_ffmpeg_gets_a_platform_fix(system, hint):
    c = rs.check_tool("ffmpeg", system, which=lambda t: None)
    assert c.status == "fail" and hint in c.fix
    assert rs.check_tool("ffprobe", system, which=lambda t: "/usr/bin/ffprobe").status == "ok"


def test_reaper_found_on_path_or_in_a_usual_place(tmp_path):
    assert rs.check_reaper("Linux", which=lambda t: "/usr/local/bin/reaper").status == "ok"
    app = tmp_path / "REAPER.app"
    app.mkdir()
    assert rs.check_reaper("Darwin", which=lambda t: None, candidates=[app]).detail == str(app)
    missing = rs.check_reaper("Windows", which=lambda t: None, candidates=[tmp_path / "nope.exe"])
    assert missing.status == "fail" and "reaper.fm" in missing.fix


def test_reaper_candidates_per_platform(tmp_path):
    win = rs.reaper_candidates("Windows", env={"ProgramFiles": r"C:\PF"})
    assert any("REAPER (x64)" in str(p) and str(p).endswith("reaper.exe") for p in win)
    assert Path("/Applications/REAPER.app") in rs.reaper_candidates("Darwin", home=tmp_path)
    assert tmp_path / "opt" / "REAPER" / "reaper" in rs.reaper_candidates("Linux", home=tmp_path)


def test_memory_warns_under_4_gb():
    assert rs.check_memory(7.6).status == "ok"
    low = rs.check_memory(3.2)
    assert low.status == "warn" and "Close" in low.fix
    assert rs.check_memory(None).status == "warn"


def test_linux_memory_reads_proc_meminfo():
    gb = rs.available_memory_gb("Linux")
    assert gb is None or gb > 0


def test_gpu_check():
    assert rs.check_gpu({"cuda_available": True, "device_name": "RTX 4070"}).detail == "CUDA: RTX 4070"
    assert rs.check_gpu({"mps_available": True}).status == "ok"
    cpu = rs.check_gpu({"version": "2.15.0+cpu", "cuda": None})
    assert cpu.status == "warn" and "CPU" in cpu.fix
    assert rs.check_gpu({"error": "ImportError: x"}).status == "warn"


# PyTorch build (CPU or CUDA) and whether it fits the machine

CPU_BUILD = {"version": "2.15.0+cpu", "cuda": None, "cuda_available": False, "mps_available": False}
CUDA_BUILD = {"version": "2.15.0+cu132", "cuda": "13.2", "cuda_available": False, "mps_available": False}


def test_cpu_build_without_nvidia_is_fine():
    c = rs.check_torch_build(CPU_BUILD, "Linux", nvidia=None)
    assert c.status == "ok" and c.detail == "2.15.0+cpu (CPU build)"


@pytest.mark.parametrize("system", ["Linux", "Windows"])
def test_cpu_build_with_an_nvidia_gpu_says_how_to_switch(system):
    c = rs.check_torch_build(CPU_BUILD, system, nvidia="NVIDIA GeForce RTX 3060")
    assert c.status == "warn" and "RTX 3060" in c.detail
    assert c.fix.endswith(rs.install_command("gpu", force=True))
    assert "whl/cu132" in c.fix and "--force" in c.fix


def test_cuda_build_reports_its_cuda_version():
    on_gpu = dict(CUDA_BUILD, cuda_available=True)
    assert rs.check_torch_build(on_gpu, "Linux", nvidia="RTX 4070").detail == "2.15.0+cu132 (CUDA 13.2 build)"


def test_cuda_build_without_a_gpu_points_at_the_smaller_cpu_build():
    c = rs.check_torch_build(CUDA_BUILD, "Linux", nvidia=None)
    assert c.status == "warn" and "whl/cpu" in c.fix


def test_macos_build_is_reported_as_mps_capable():
    c = rs.check_torch_build({"version": "2.15.0", "cuda": None}, "Darwin", nvidia=None)
    assert c.status == "ok" and "MPS" in c.detail


def test_pytorch_that_wont_load_fails_with_a_hint():
    c = rs.check_torch_build({"error": "OSError: [WinError 126] c10.dll"}, "Windows", nvidia=None)
    assert c.status == "fail" and "Visual C++" in c.fix


def test_nvidia_gpu_from_nvidia_smi():
    out = "GPU 0: NVIDIA GeForce RTX 3060 (UUID: GPU-1234)\n"
    run = lambda cmd, **kw: type("R", (), {"stdout": out})()
    assert rs.nvidia_gpu(which=lambda t: "/usr/bin/nvidia-smi", run=run) == "NVIDIA GeForce RTX 3060"
    assert rs.nvidia_gpu(which=lambda t: None) is None


def test_install_commands():
    cpu, gpu = rs.install_command("cpu"), rs.install_command("gpu")
    # GitHub's zip, not git+https: a new computer often has no git
    assert cpu.startswith("pipx install https://github.com/owencorpening/riffkit/archive/main.zip --pip-args=")
    assert "download.pytorch.org/whl/cpu" in cpu and "--extra-index-url https://pypi.org/simple" in cpu
    assert "download.pytorch.org/whl/cu132" in gpu


def uv_install(folder, requirement):
    folder.mkdir(exist_ok=True)
    (folder / "uv-receipt.toml").write_text(
        f'[tool]\nrequirements = [{{ name = "numpy" }}, {requirement}]\npython = "3.13"\nentrypoints = [\n'
        '    { name = "riffkit", install-path = "/home/me/.local/bin/riffkit", from = "riffkit" },\n]\n', encoding="utf-8")
    return folder


@pytest.mark.parametrize("requirement, how", [
    ('{ name = "riffkit", git = "https://github.com/owencorpening/riffkit" }', "uv"),
    ('{ name = "riffkit", directory = "/home/me/riffkit" }', "uv"),
    ('{ name = "riffkit" }', "uv-pypi"),
    ('{ name = "riffkit", specifier = "==0.1.0" }', "uv-pypi")])
def test_what_installed_riffkit(tmp_path, requirement, how):
    assert rs.installed_with(tmp_path) == "pipx"
    assert rs.installed_with(uv_install(tmp_path, requirement)) == how


def test_advice_fits_how_riffkit_was_installed(monkeypatch):
    """A uv install gets uv commands, a pipx install pipx ones."""
    cpu = {"version": "2.16.0+cpu", "cuda": None, "cuda_available": False}
    cuda = {"version": "2.16.0+cu132", "cuda": "13.2", "cuda_available": False}
    git = "git+https://github.com/owencorpening/riffkit"
    for how, to_gpu, to_cpu in [
            ("uv", f"uv tool install --force --python 3.13 --no-sources --torch-backend cu132 {git}", f"uv tool install --force --python 3.13 {git}"),
            ("uv-pypi", "uv tool install --force --python 3.13 --no-sources --torch-backend cu132 riffkit",
             "uv tool install --force --python 3.13 --torch-backend cpu riffkit"),
            ("pipx", rs.install_command("gpu", force=True, how="pipx"), rs.install_command(force=True, how="pipx"))]:
        monkeypatch.setattr(rs, "installed_with", lambda: how)
        assert rs.check_torch_build(cpu, "Linux", "RTX 4090").fix.endswith(": " + to_gpu)
        assert rs.check_torch_build(cuda, "Linux", None).fix.endswith(": " + to_cpu)
        assert rs.check_torch_build({"error": "ImportError: x"}, "Linux", None).fix.endswith(": " + to_cpu)
        assert to_gpu.startswith("uv " if how != "pipx" else "pipx ")


def test_the_package_has_the_installer_s_python_range_and_uv_gets_the_cpu_build():
    text = (rs.HERE / "pyproject.toml").read_text(encoding="utf-8")
    low, high = rs.MIN_PYTHON, rs.MAX_PYTHON
    assert f'requires-python = ">={low[0]}.{low[1]},<{high[0]}.{high[1] + 1}"' in text
    assert f'url = "{rs.TORCH_INDEX}/cpu"' in text and "explicit = true" in text
    for name in ("torch", "torchcodec"):  # a source counts only for a package riffkit names itself
        assert re.search(rf'^{name} = {{ index = "pytorch-cpu", marker', text, re.M)
        assert re.search(rf'^    "{name}[">]', text, re.M)


# Windows: Visual C++ Redistributable and a shared FFmpeg build

def test_vcredist_from_the_registry():
    assert rs.check_vcredist(registry=lambda: True).status == "ok"
    missing = rs.check_vcredist(registry=lambda: False)
    assert missing.status == "fail" and "PyTorch won't load" in missing.detail
    assert "winget install Microsoft.VCRedist" in missing.fix and "aka.ms" in missing.fix


def test_vcredist_falls_back_to_the_dlls(tmp_path):
    assert rs.check_vcredist(registry=lambda: None, system32=tmp_path).status == "fail"
    for dll in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll"):
        (tmp_path / dll).touch()
    assert rs.check_vcredist(registry=lambda: None, system32=tmp_path).status == "ok"


def test_shared_ffmpeg_needs_the_dlls_next_to_ffmpeg_or_on_path(tmp_path):
    bin_dir = tmp_path / "ffmpeg" / "bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "ffmpeg.exe").touch()
    which = lambda t: str(bin_dir / "ffmpeg.exe")
    static = rs.check_ffmpeg_shared(which=which, path_dirs=[])
    assert static.status == "fail" and "static build" in static.detail
    assert "Gyan.FFmpeg.Shared" in static.fix
    (bin_dir / "avcodec-62.dll").touch()
    assert rs.check_ffmpeg_shared(which=which, path_dirs=[]).status == "ok"
    other = tmp_path / "dlls"
    other.mkdir()
    (other / "avcodec-61.dll").touch()
    assert rs.check_ffmpeg_shared(which=lambda t: None, path_dirs=[str(other)]).status == "ok"
    assert "no FFmpeg DLLs" in rs.check_ffmpeg_shared(which=lambda t: None, path_dirs=[]).detail


def test_doctor_adds_the_windows_checks_only_on_windows(monkeypatch):
    monkeypatch.setattr(rs, "torch_info", lambda: CPU_BUILD)
    monkeypatch.setattr(rs, "nvidia_gpu", lambda: None)
    monkeypatch.setattr(rs, "check_vcredist", lambda: rs.Check("Visual C++ Redistributable", "ok", "x"))
    monkeypatch.setattr(rs, "check_ffmpeg_shared", lambda: rs.Check("FFmpeg (shared build)", "ok", "x"))
    for system, expect in (("Windows", True), ("Linux", False), ("Darwin", False)):
        monkeypatch.setattr(rs, "_system", lambda s=system: s)
        lines = []
        rs.run_doctor(out=lines.append)
        text = "\n".join(lines)
        assert ("Visual C++ Redistributable" in text) is expect, system
        assert ("FFmpeg (shared build)" in text) is expect, system
        assert "PyTorch:" in text


def test_doctor_prints_one_fix_line_per_problem_and_exit_code():
    lines = []
    checks = [rs.Check("Python", "ok", "3.14"),
              rs.Check("ffmpeg", "fail", "not found on PATH", "Install it: brew install ffmpeg"),
              rs.Check("Free memory", "warn", "3.0 GB available", "Close a browser")]
    assert rs.run_doctor(checks, out=lines.append) == 1
    assert sum(l.strip().startswith("fix:") for l in lines) == 2
    assert any("1 problem(s) to fix: ffmpeg" in l for l in lines)
    assert rs.run_doctor([rs.Check("Python", "ok", "3.14")], out=[].append) == 0


# ---------------------------------------------------------------------------
# install
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("manager, last", [
    ("apt-get", "sudo apt-get install -y ffmpeg pipx"),
    ("dnf", "sudo dnf install -y ffmpeg-free pipx"),
    ("pacman", "sudo pacman -S --needed --noconfirm ffmpeg python-pipx")])
def test_get_commands_on_linux(manager, last):
    which = lambda t: "/usr/bin/" + t if t == manager else None
    commands = rs.get_commands({"pipx", "ffmpeg"}, "Linux", which=which, root=False)
    assert " ".join(commands[-1]) == last
    assert "sudo" not in rs.get_commands({"ffmpeg"}, "Linux", which=which, root=True)[-1]


def test_get_commands_on_windows_and_without_a_package_manager():
    commands = rs.get_commands({"pipx", "ffmpeg", "vcredist"}, "Windows", which=lambda t: "winget.exe")
    assert commands[0][1:] == ["-m", "pip", "install", "--user", "pipx"]
    assert [c[-1] for c in commands[1:]] == ["Gyan.FFmpeg.Shared", "Microsoft.VCRedist.2015+.x64"]
    assert rs.get_commands({"ffmpeg"}, "Windows", which=lambda t: None) is None
    assert rs.get_commands({"ffmpeg"}, "Linux", which=lambda t: None, root=True) is None


@pytest.fixture
def bare_linux(monkeypatch, tmp_path):
    """A Linux with apt but no pipx, ffmpeg or REAPER; a run() that records
    commands, and "installs" the programs when apt-get install runs."""
    have, ran = {"apt-get"}, []

    def run(command):
        ran.append(command)
        if "install" in command and "apt-get" in command:
            have.update({"pipx", "ffmpeg", "ffprobe"})
        return 0

    monkeypatch.delenv("SUDO_USER", raising=False)
    monkeypatch.delenv("RIFFKIT_REF", raising=False)
    monkeypatch.setattr(rs, "_system", lambda: "Linux")
    monkeypatch.setattr(rs.sys, "version_info", (3, 12, 3))
    monkeypatch.setattr(rs.os, "geteuid", lambda: 1000, raising=False)
    monkeypatch.setattr(rs, "find_pipx", lambda: ["pipx"] if "pipx" in have else None)
    monkeypatch.setattr(rs, "check_tool", lambda t, s: rs.Check(t, "ok" if t in have else "fail", "x", "fix"))
    monkeypatch.setattr(rs, "check_reaper", lambda s: rs.Check("REAPER", "fail", "not found", "reaper.fm"))
    monkeypatch.setattr(rs, "get_commands", lambda missing, system, get=rs.get_commands:
                        get(missing, system, which=lambda t: t if t in have else None))
    monkeypatch.setattr(rs, "installed_command", lambda pipx, system: tmp_path / "riffkit")
    return run, ran


def test_install_asks_then_gets_everything_missing(bare_linux):
    run, ran = bare_linux
    lines = []
    assert rs.run_install(out=lines.append, run=run, ask=lambda q: True) == 0
    assert ran[1] == ["sudo", "apt-get", "install", "-y", "ffmpeg", "pipx"]
    install = ran[2]
    assert install[:2] == ["pipx", "install"] and install[-1] == rs.INSTALL_SOURCE
    assert "--pip-args=" + rs.CPU_PIP_ARGS in install
    assert ran[-1][1:] == ["doctor", "--skip-reaper"]
    # REAPER isn't needed to install: it's what is left to do
    assert any("Install REAPER" in l for l in lines)


@pytest.mark.parametrize("answer", [False, None])  # said no; no terminal to ask on
def test_install_changes_nothing_without_a_yes(bare_linux, answer):
    run, ran = bare_linux
    lines = []
    assert rs.run_install(out=lines.append, run=run, ask=lambda q: answer) == 1
    assert ran == []
    assert any("sudo apt-get install -y ffmpeg pipx" in l for l in lines)


def test_install_stops_when_a_command_fails(bare_linux):
    ran = []
    assert rs.run_install(yes=True, out=[].append, run=lambda c: ran.append(c) or 100) == 1
    assert len(ran) == 1


@pytest.mark.parametrize("version, word", [((3, 9, 7), "need 3.10"), ((3, 15, 0), "too new")])
def test_install_stops_at_an_unsupported_python(bare_linux, monkeypatch, version, word):
    run, ran = bare_linux
    monkeypatch.setattr(rs.sys, "version_info", version)
    lines = []
    assert rs.run_install(yes=True, out=lines.append, run=run) == 1
    assert ran == [] and any(word in l for l in lines)


def test_bootstrap_scripts_match_the_installer():
    for name in ("install.sh", "install.ps1"):
        text = (rs.HERE / name).read_bytes().decode("ascii")  # PowerShell 5.1 misreads anything else
        assert f"{rs.MIN_PYTHON} <= sys.version_info[:2] <= {rs.MAX_PYTHON}" in text


# ---------------------------------------------------------------------------
# setup-reaper
# ---------------------------------------------------------------------------

def test_reaper_resource_dir_per_platform(tmp_path):
    assert rs.reaper_resource_dir("Linux", env={}, home=tmp_path) == tmp_path / ".config" / "REAPER"
    assert rs.reaper_resource_dir("Darwin", env={}, home=tmp_path) == \
        tmp_path / "Library" / "Application Support" / "REAPER"
    assert rs.reaper_resource_dir("Windows", env={"APPDATA": str(tmp_path / "Roaming")}) == \
        tmp_path / "Roaming" / "REAPER"


def test_web_port_from_reaper_ini(tmp_path):
    assert rs.web_port(tmp_path) is None
    (tmp_path / "reaper.ini").write_text("[REAPER]\ncsurf_cnt=1\ncsurf_0=HTTP 0 8090 '' 'index.html' 0 ''\n")
    assert rs.web_port(tmp_path) == 8090


def test_install_pages_copies_and_keeps_links(tmp_path):
    root = tmp_path / "reaper_www_root"
    out = []
    names = rs.install_pages(root, out=out.append)
    assert {"karaoke.html", "remote.html"} <= set(names)
    assert (root / "songs").is_dir()
    assert (root / "karaoke.html").read_bytes() == (rs.PAGES_DIR / "karaoke.html").read_bytes()
    # a second run changes nothing; a symlink someone made is left alone
    (root / "remote.html").unlink()
    (root / "remote.html").symlink_to(rs.PAGES_DIR / "remote.html")
    out.clear()
    rs.install_pages(root, out=out.append)
    assert any(l.startswith("  same") and "karaoke.html" in l for l in out)
    assert any(l.startswith("  kept") and "remote.html" in l for l in out)
    assert (root / "remote.html").is_symlink()


def test_setup_reaper_prints_lan_urls_with_the_configured_port(tmp_path):
    (tmp_path / "reaper.ini").write_text("csurf_0=HTTP 0 8085 '' 'index.html' 0 ''\n")
    out = []
    assert rs.run_setup_reaper(tmp_path / "reaper_www_root", out=out.append, ip="192.168.1.20") == 0
    text = "\n".join(out)
    assert "http://192.168.1.20:8085/karaoke.html\n" in text
    assert "http://192.168.1.20:8085/remote.html\n" in text
    assert "isn't turned on" not in text


def test_setup_reaper_says_how_to_turn_the_web_interface_on(tmp_path):
    out = []
    rs.run_setup_reaper(tmp_path / "reaper_www_root", out=out.append, ip="10.0.0.5")
    text = "\n".join(out)
    assert "Web browser interface" in text and "http://10.0.0.5:8080/remote.html" in text


def test_lan_ip_is_an_ipv4_address():
    parts = rs.lan_ip().split(".")
    assert len(parts) == 4 and all(p.isdigit() for p in parts)


# ---------------------------------------------------------------------------
# riffkit <command>
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("command", ["doctor", "setup-reaper"])
def test_riffkit_dispatches_setup_commands(command):
    with patch.object(sys, "argv", ["riffkit", command]), \
            patch("riffkit_setup.main", return_value=0) as main:
        with pytest.raises(SystemExit) as exit_:
            riffkit.main()
    main.assert_called_once_with([command])
    assert exit_.value.code == 0


# ---------------------------------------------------------------------------
# The "make practice projects" action
# ---------------------------------------------------------------------------

def test_setup_reaper_installs_the_action_and_how_to_start_riffkit(tmp_path):
    out = []
    rs.run_setup_reaper(tmp_path / "reaper_www_root", out=out.append, ip="10.0.0.5")
    folder = tmp_path / "Scripts" / "Riffkit"
    assert (folder / rs.REAPER_SCRIPT_NAME).read_bytes() == rs.REAPER_SCRIPT.read_bytes()
    assert (folder / rs.ADD_SCRIPT_NAME).read_bytes() == rs.ADD_SCRIPT.read_bytes()
    command = (folder / "riffkit_command.txt").read_text(encoding="utf-8").splitlines()
    assert command and all(Path(part).is_file() for part in command)
    assert "Load ReaScript" in "\n".join(out)


def test_a_linked_action_is_left_alone(tmp_path):
    folder = tmp_path / "Scripts" / "Riffkit"
    folder.mkdir(parents=True)
    try:
        (folder / rs.REAPER_SCRIPT_NAME).symlink_to(rs.REAPER_SCRIPT)
    except OSError:
        pytest.skip("can't make links here")
    rs.install_action(tmp_path, out=lambda _: None)
    assert (folder / rs.REAPER_SCRIPT_NAME).is_symlink()


def test_riffkit_command_installed_and_in_a_checkout(tmp_path):
    python, site = tmp_path / "bin" / "python", tmp_path / "site-packages"
    python.parent.mkdir(); site.mkdir()
    assert rs.riffkit_command(str(python), site) == [str(python), str(site / "riffkit.py")]
    (python.parent / "riffkit").touch()
    assert rs.riffkit_command(str(python), site) == [str(python.parent / "riffkit")]
    (site / "pyproject.toml").touch()  # a checkout runs its own copy
    assert rs.riffkit_command(str(python), site) == [str(python), str(site / "riffkit.py")]


def test_the_wheel_carries_every_module_and_the_action():
    listed = (rs.HERE / "pyproject.toml").read_text(encoding="utf-8")
    for name in ("riffkit_batch.py", rs.REAPER_SCRIPT.relative_to(rs.HERE).as_posix()):
        assert f'"{name}"' in listed
