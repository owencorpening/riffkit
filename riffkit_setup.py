#!/usr/bin/env python3
"""
riffkit doctor / riffkit setup-reaper, and the installer

    riffkit doctor          check Python, ffmpeg, ffprobe, REAPER, free memory and GPU
    riffkit setup-reaper    copy the karaoke and phone-remote pages into REAPER's
                            web root and print the URLs to open

    python3 riffkit_setup.py install
                            install riffkit; install.sh (Linux, macOS) and
                            install.ps1 (Windows) find a Python and run this

All work the same on Linux, Windows and macOS. Stdlib only, apart from an
optional torch import for the GPU check: the installer runs this file alone,
before anything else of riffkit is on the computer. Keep it importable on
older Pythons too, so that it can say the Python is too old.
"""

from __future__ import annotations

import argparse
import os
import platform
import re
import shlex
import shutil
import socket
import subprocess
import sys
from dataclasses import dataclass, replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAGES_DIR = HERE / "karaoke-display"
PAGES = ("karaoke.html", "remote.html")
ICONS = ("favicon.svg", "favicon.ico", "apple-touch-icon-180.png")
REAPER_SCRIPT = HERE / "scripts" / "reaper" / "riffkit_make_practice_projects.lua"
# REAPER's action list shows the file's name. (No colon: Windows doesn't allow it.)
REAPER_SCRIPT_NAME = "Riffkit - make practice projects.lua"
# The second action, which runs the first one's file.
ADD_SCRIPT = HERE / "scripts" / "reaper" / "riffkit_add_stems.lua"
ADD_SCRIPT_NAME = "Riffkit - add stems to this project.lua"
MIN_PYTHON = (3, 10)
# Newest Python the installer uses: onnxruntime (needed by faster-whisper) has
# no wheels for 3.15 yet. install.sh and install.ps1 have the same range.
MAX_PYTHON = (3, 14)
MIN_FREE_GB = 4.0
DEFAULT_PORT = 8080

# Install commands. pip can't pick PyTorch's build by itself, so the install
# names the index: the CPU wheels by default (no CUDA libraries), the CUDA
# 13.2 wheels for an NVIDIA GPU. macOS uses the normal wheels (MPS built in).
# The source is GitHub's zip, not git+https, so git isn't needed.
REPO_URL = "https://github.com/owencorpening/riffkit"
INSTALL_SOURCE = f"{REPO_URL}/archive/main.zip"
TORCH_INDEX = "https://download.pytorch.org/whl"
CPU_PIP_ARGS = f"--index-url {TORCH_INDEX}/cpu --extra-index-url https://pypi.org/simple"
GPU_PIP_ARGS = f"--index-url {TORCH_INDEX}/cu132 --extra-index-url https://pypi.org/simple"


# uv reads the CPU index from pyproject.toml, so the usual command needs no
# options. --no-sources leaves that out for the CUDA build. A riffkit from PyPI
# doesn't carry the setting and needs the option for both builds.
UV_SOURCE = f"git+{REPO_URL}"
UV_GPU_ARGS = "--no-sources --torch-backend cu132"
# Named, because uv otherwise often picks the newest Python, past MAX_PYTHON.
# uv downloads this one if it isn't there.
UV_PYTHON = "3.13"


def installed_with(prefix: str | Path = sys.prefix) -> str:
    """What installed this riffkit: "uv" (from the source), "uv-pypi" or "pipx",
    which is also the answer for a checkout or anything else."""
    try:
        receipt = (Path(prefix) / "uv-receipt.toml").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return "pipx"
    # requirements = [{ name = "riffkit", git = "https://..." }]
    own = re.search(r'\{[^{}]*name = "riffkit"[^{}]*\}', receipt)
    from_source = own and re.search(r'\b(git|url|path|directory|editable) = ', own.group())
    return "uv" if from_source else "uv-pypi"


def install_command(build: str = "cpu", force: bool = False, how: str | None = None) -> str:
    """The one-line command for the CPU or GPU (CUDA) build, for the program
    that installed this riffkit."""
    how = how or installed_with()
    if how != "pipx":
        pypi = how == "uv-pypi"
        args = UV_GPU_ARGS if build == "gpu" else "--torch-backend cpu" if pypi else ""
        return " ".join(["uv tool install", *(["--force"] if force else []), f"--python {UV_PYTHON}", *([args] if args else []),
                         "riffkit" if pypi else UV_SOURCE])
    args = GPU_PIP_ARGS if build == "gpu" else CPU_PIP_ARGS
    return f'pipx install{" --force" if force else ""} {INSTALL_SOURCE} --pip-args="{args}"'


def _system() -> str:
    return platform.system()  # "Linux", "Windows", "Darwin"


# ---------------------------------------------------------------------------
# doctor
# ---------------------------------------------------------------------------

@dataclass
class Check:
    name: str
    status: str          # "ok", "warn" or "fail"
    detail: str
    fix: str = ""        # one line, shown when status isn't ok


def check_python(version=None) -> Check:
    v = tuple(version or sys.version_info[:3])
    text = ".".join(str(x) for x in v)
    if v[:2] >= MIN_PYTHON:
        return Check("Python", "ok", text)
    return Check("Python", "fail", f"{text} (need {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer)",
                 "Install Python 3.10 to 3.14 from python.org (or your package manager), then run the installer again")


def _ffmpeg_fix(system: str) -> str:
    return {"Linux": "Install it: sudo apt install ffmpeg (or your distro's package manager)",
            "Darwin": "Install it: brew install ffmpeg",
            "Windows": "Install it: winget install Gyan.FFmpeg.Shared, then open a new terminal"}.get(
        system, "Install ffmpeg from ffmpeg.org and put it on your PATH")


def check_tool(tool: str, system: str | None = None, which=shutil.which) -> Check:
    path = which(tool)
    if path:
        return Check(tool, "ok", path)
    return Check(tool, "fail", "not found on PATH", _ffmpeg_fix(system or _system()))


def reaper_candidates(system: str, env=os.environ, home: Path | None = None) -> list[Path]:
    home = home or Path.home()
    if system == "Windows":
        roots = [env.get("ProgramFiles", r"C:\Program Files"), env.get("ProgramFiles(x86)", r"C:\Program Files (x86)")]
        return [Path(r) / d / "reaper.exe" for r in roots for d in ("REAPER (x64)", "REAPER")]
    if system == "Darwin":
        return [Path("/Applications/REAPER.app"), home / "Applications" / "REAPER.app"]
    return [Path("/opt/REAPER/reaper"), home / "opt" / "REAPER" / "reaper", Path("/usr/local/bin/reaper")]


def check_reaper(system: str | None = None, which=shutil.which, candidates=None) -> Check:
    system = system or _system()
    path = which("reaper")
    if not path:
        path = next((str(p) for p in (candidates if candidates is not None else reaper_candidates(system))
                     if p.exists()), None)
    if path:
        return Check("REAPER", "ok", path)
    return Check("REAPER", "fail", "not found",
                 "Install REAPER from https://www.reaper.fm/download.php (only needed to open the projects)")


def available_memory_gb(system: str | None = None) -> float | None:
    """Memory free for new programs, in GB, or None if it can't be read."""
    system = system or _system()
    try:
        if system == "Linux":
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024 / 1024
        elif system == "Darwin":
            out = subprocess.run(["vm_stat"], capture_output=True, text=True, check=True).stdout
            page = int(re.search(r"page size of (\d+)", out).group(1))
            pages = sum(int(m) for m in re.findall(
                r"Pages (?:free|inactive|speculative|purgeable):\s+(\d+)", out))
            return pages * page / 1024 ** 3
        elif system == "Windows":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(stat)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            return stat.ullAvailPhys / 1024 ** 3
    except Exception:
        return None
    return None


def check_memory(gb: float | None) -> Check:
    if gb is None:
        return Check("Free memory", "warn", "couldn't read it",
                     f"Make sure about {MIN_FREE_GB:.0f} GB is free before a run")
    text = f"{gb:.1f} GB available"
    if gb >= MIN_FREE_GB:
        return Check("Free memory", "ok", text)
    return Check("Free memory", "warn", f"{text} (a run peaks at about 3.5 GB)",
                 "Close a browser or other large programs before running riffkit")


def torch_info() -> dict:
    """What PyTorch build is installed and what it can use."""
    try:
        import torch
    except Exception as e:
        return {"error": f"{e.__class__.__name__}: {e}"}
    mps = getattr(torch.backends, "mps", None)
    cuda_ok = torch.cuda.is_available()
    return {"version": torch.__version__, "cuda": torch.version.cuda,
            "cuda_available": cuda_ok,
            "device_name": torch.cuda.get_device_name(0) if cuda_ok else None,
            "mps_available": bool(mps is not None and mps.is_available())}


def nvidia_gpu(which=shutil.which, run=subprocess.run) -> str | None:
    """The first NVIDIA GPU's name from nvidia-smi (which comes with the driver), or None."""
    smi = which("nvidia-smi")
    if not smi:
        return None
    try:
        out = run([smi, "-L"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"GPU \d+: ([^(\n]+)", out)
    return m.group(1).strip() if m else None


def check_torch_build(info: dict, system: str, nvidia: str | None) -> Check:
    """Which PyTorch build this is (CPU or CUDA), and whether it fits the machine."""
    if "error" in info:
        return Check("PyTorch", "fail", f"won't load ({info['error']})",
                     "Windows: install the Visual C++ Redistributable (below); otherwise reinstall: "
                     + install_command(force=True))
    version = info["version"]
    if system == "Darwin":
        return Check("PyTorch", "ok", f"{version} (macOS build; uses Apple Silicon's GPU through MPS)")
    if info.get("cuda"):
        text = f"{version} (CUDA {info['cuda']} build)"
        if not nvidia and not info.get("cuda_available"):
            return Check("PyTorch", "warn", text + ", but no NVIDIA GPU found",
                         "The CPU build is several GB smaller: " + install_command("cpu", force=True))
        return Check("PyTorch", "ok", text)
    text = f"{version} (CPU build)"
    if nvidia:
        return Check("PyTorch", "warn", f"{text}; this computer has an NVIDIA GPU ({nvidia})",
                     "To use it, switch to the GPU build: " + install_command("gpu", force=True))
    return Check("PyTorch", "ok", text)


def check_gpu(info: dict) -> Check:
    if "error" in info:
        return Check("GPU", "warn", "unknown (PyTorch won't load)", "Fix PyTorch first")
    if info.get("cuda_available"):
        return Check("GPU", "ok", f"CUDA: {info.get('device_name') or 'NVIDIA GPU'}")
    if info.get("mps_available"):
        return Check("GPU", "ok", "Apple Silicon (MPS)")
    return Check("GPU", "warn", "none in use; riffkit will use the CPU",
                 "Optional: it works on the CPU, just slower (a 4-minute song takes about 10 minutes)")


# --- Windows only ---------------------------------------------------------

def _vcredist_in_registry() -> bool | None:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64") as key:
            return winreg.QueryValueEx(key, "Installed")[0] == 1
    except Exception:
        return None


def check_vcredist(registry=_vcredist_in_registry, system32: Path | None = None) -> Check:
    """The Visual C++ Redistributable (x64): PyTorch won't load without it."""
    installed = registry()
    if installed is None:  # no registry answer: look for the DLLs PyTorch loads
        system32 = system32 or Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
        installed = all((system32 / dll).exists() for dll in ("vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll"))
    if installed:
        return Check("Visual C++ Redistributable", "ok", "installed")
    return Check("Visual C++ Redistributable", "fail", "not installed (PyTorch won't load without it)",
                 "Install it: winget install Microsoft.VCRedist.2015+.x64 "
                 "(or https://aka.ms/vs/17/release/vc_redist.x64.exe)")


def check_ffmpeg_shared(which=shutil.which, path_dirs: list[str] | None = None) -> Check:
    """A shared FFmpeg build: torchcodec loads FFmpeg's DLLs (avcodec-*.dll), not ffmpeg.exe."""
    dirs = []
    exe = which("ffmpeg")
    if exe:
        dirs.append(Path(exe).parent)
    dirs += [Path(d) for d in (path_dirs if path_dirs is not None else os.environ.get("PATH", "").split(os.pathsep)) if d]
    for d in dirs:
        try:
            if any(d.glob("avcodec-*.dll")):
                return Check("FFmpeg (shared build)", "ok", str(d))
        except OSError:
            continue
    detail = "ffmpeg.exe found but no FFmpeg DLLs (a static build)" if exe else "no FFmpeg DLLs on PATH"
    return Check("FFmpeg (shared build)", "fail", detail + "; torchcodec needs them",
                 "Install a shared build: winget install Gyan.FFmpeg.Shared, then open a new terminal")


def print_checks(checks: list[Check], out=print) -> None:
    marks = {"ok": "OK  ", "warn": "WARN", "fail": "FAIL"}
    for c in checks:
        out(f"  {marks[c.status]}  {c.name}: {c.detail}")
        if c.status != "ok" and c.fix:
            out(f"        fix: {c.fix}")


def run_doctor(checks: list[Check] | None = None, out=print, reaper: bool = True) -> int:
    if checks is None:
        system = _system()
        checks = [check_python(), check_tool("ffmpeg", system), check_tool("ffprobe", system)]
        if system == "Windows":
            checks += [check_ffmpeg_shared(), check_vcredist()]
        info = torch_info()
        checks += [check_reaper(system)] if reaper else []
        checks += [check_memory(available_memory_gb(system)),
                   check_torch_build(info, system, nvidia_gpu() if system != "Darwin" else None),
                   check_gpu(info)]
    print_checks(checks, out)
    failed = [c.name for c in checks if c.status == "fail"]
    out("")
    out(f"  {len(failed)} problem(s) to fix: {', '.join(failed)}" if failed else "  Ready to run riffkit.")
    return 1 if failed else 0


# ---------------------------------------------------------------------------
# install
# ---------------------------------------------------------------------------

# What each package manager calls the two programs riffkit needs.
LINUX_PACKAGES = {
    "apt-get": {"pipx": "pipx", "ffmpeg": "ffmpeg"},
    "dnf": {"pipx": "pipx", "ffmpeg": "ffmpeg-free"},
    "pacman": {"pipx": "python-pipx", "ffmpeg": "ffmpeg"},
}
WINGET = ["winget", "install", "--exact", "--source", "winget", "--accept-source-agreements",
          "--accept-package-agreements", "--id"]


def find_pipx(which=shutil.which, run=subprocess.run) -> list[str] | None:
    """The command that runs pipx: the program, or this Python's module."""
    path = which("pipx")
    if path:
        return [path]
    module = [sys.executable, "-m", "pipx"]
    try:
        if run(module + ["--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            return module
    except OSError:
        pass
    return None


def install_checks(system: str) -> tuple[list[Check], set[str]]:
    """Every prerequisite, and which programs to get: a subset of
    {"pipx", "ffmpeg", "vcredist"}. REAPER is a warning: riffkit runs without it."""
    python = check_python()
    if sys.version_info[:2] > MAX_PYTHON:
        python = Check("Python", "fail", f"{python.detail} (too new: a library riffkit needs doesn't support it yet)",
                       "Install Python 3.10 to 3.14 next to it, then run the installer again")
    pipx = find_pipx()
    checks = [python, Check("pipx", "ok", " ".join(pipx)) if pipx else Check("pipx", "fail", "not found")]
    # The fix for these is one command for everything missing, printed after the list.
    ffmpeg = [check_tool("ffmpeg", system), check_tool("ffprobe", system)]
    if system == "Windows":
        ffmpeg.append(check_ffmpeg_shared())
    checks += [replace(c, fix="") for c in ffmpeg]
    missing = set() if pipx else {"pipx"}
    if any(c.status == "fail" for c in ffmpeg):
        missing.add("ffmpeg")
    if system == "Windows":
        vcredist = check_vcredist()
        checks.append(replace(vcredist, fix=""))
        if vcredist.status == "fail":
            missing.add("vcredist")
    reaper = check_reaper(system)
    checks.append(reaper if reaper.status == "ok" else replace(reaper, status="warn"))
    return checks, missing


def get_commands(missing: set[str], system: str, which=shutil.which, root: bool | None = None) -> list[list[str]] | None:
    """The commands that install what's missing, or None if there's no package
    manager here that we know."""
    if system == "Windows":
        commands = []
        if "pipx" in missing:
            commands.append([sys.executable, "-m", "pip", "install", "--user", "pipx"])
        if missing & {"ffmpeg", "vcredist"} and not which("winget"):
            return None
        if "ffmpeg" in missing:
            commands.append(WINGET + ["Gyan.FFmpeg.Shared"])
        if "vcredist" in missing:
            commands.append(WINGET + ["Microsoft.VCRedist.2015+.x64"])
        return commands
    if system == "Darwin":
        return [["brew", "install", *sorted(missing)]] if which("brew") else None
    manager = next((m for m in LINUX_PACKAGES if which(m)), None)
    if manager is None:
        return None
    packages = [LINUX_PACKAGES[manager][name] for name in sorted(missing)]
    if root is None:
        root = os.geteuid() == 0
    sudo = [] if root else ["sudo"]
    return {
        "apt-get": [sudo + ["apt-get", "update"], sudo + ["apt-get", "install", "-y", *packages]],
        "dnf": [sudo + ["dnf", "install", "-y", *packages]],
        "pacman": [sudo + ["pacman", "-S", "--needed", "--noconfirm", *packages]],
    }[manager]


def ask_terminal(question: str) -> bool | None:
    """Yes or no from the person at the terminal (Enter means yes), or None if
    there is no terminal. stdin is no use here: in `wget ... | sh` it is the script."""
    try:
        if _system() == "Windows":
            if not sys.stdin.isatty():
                return None
            answer = input(question)
        else:
            with open("/dev/tty", "r") as tty_in, open("/dev/tty", "w") as tty_out:
                tty_out.write(question)
                tty_out.flush()
                answer = tty_in.readline()
                if not answer:
                    return None
    except (OSError, EOFError):
        return None
    return answer.strip().lower() in ("", "y", "yes")


def _refresh_windows_path() -> None:
    """Add the PATH entries that winget just wrote to the registry; this
    process still has the PATH it started with."""
    import winreg
    for hive, key in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                      (winreg.HKEY_CURRENT_USER, "Environment")):
        try:
            with winreg.OpenKey(hive, key) as k:
                value = os.path.expandvars(winreg.QueryValueEx(k, "Path")[0])
        except OSError:
            continue
        have = os.environ.get("PATH", "").split(os.pathsep)
        os.environ["PATH"] = os.pathsep.join(have + [d for d in value.split(os.pathsep) if d and d not in have])


def _show(command: list[str], system: str) -> str:
    return subprocess.list2cmdline(command) if system == "Windows" else shlex.join(command)


def _run(command: list[str]) -> int:
    # No stdin: in `wget ... | sh` it is the script. (sudo asks on the terminal itself.)
    sys.stdout.flush()
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL).returncode
    except OSError as e:
        print(f"  {e}")
        return 1


def installed_command(pipx: list[str], system: str) -> Path:
    """Where pipx put the riffkit command. (Its folder may not be on PATH yet.)"""
    try:
        folder = subprocess.run(pipx + ["environment", "--value", "PIPX_BIN_DIR"], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True).stdout.strip()
    except OSError:
        folder = ""
    # pipx older than 1.1 has no `environment`
    folder = folder or os.environ.get("PIPX_BIN_DIR") or str(Path.home() / ".local" / "bin")
    return Path(folder) / ("riffkit.exe" if system == "Windows" else "riffkit")


def run_install(yes: bool = False, build: str = "cpu", source: str | None = None, out=print,
                run=_run, ask=ask_terminal) -> int:
    """Check the prerequisites, get what's missing (after asking), install
    riffkit with pipx, and check that the installed riffkit starts."""
    system = _system()
    source = source or f"{REPO_URL}/archive/{os.environ.get('RIFFKIT_REF') or 'main'}.zip"
    if os.environ.get("SUDO_USER") and system != "Windows":
        out("Run the installer without sudo: riffkit goes in your own account. It asks before using sudo.")
        return 1

    out("Checking what riffkit needs:")
    checks, missing = install_checks(system)
    print_checks(checks, out)
    if checks[0].status == "fail":  # Python: nothing else can go on without it
        return 1

    if missing:
        commands = get_commands(missing, system)
        if commands is None:
            out(f"\nInstall these, then run the installer again: {', '.join(sorted(missing))}")
            out("  pipx:   https://pipx.pypa.io/stable/installation/")
            out("  ffmpeg: https://ffmpeg.org/download.html (with ffprobe"
                + ("; a shared build)" if system == "Windows" else ")"))
            if "vcredist" in missing:
                out("  Visual C++ Redistributable: https://aka.ms/vs/17/release/vc_redist.x64.exe")
            return 1
        out(f"\nMissing: {', '.join(sorted(missing))}. To get {'it' if len(missing) == 1 else 'them'}:")
        for command in commands:
            out(f"    {_show(command, system)}")
        go = True if yes else ask("Run this now? [Y/n] ")
        if not go:
            out("\nNothing was installed. Run the commands above, then run the installer again"
                + (" (or add --yes to let it run them)." if go is None else "."))
            return 1
        for command in commands:
            code = run(command)
            if code != 0:
                out(f"\nThis failed (exit code {code}): {_show(command, system)}")
                out("Fix that, then run the installer again.")
                return 1
        if system == "Windows":
            _refresh_windows_path()
        checks, missing = install_checks(system)
        if missing:
            out("\nStill missing after installing:")
            print_checks([c for c in checks if c.status == "fail"], out)
            out("Open a new terminal and run the installer again.")
            return 1

    pipx = find_pipx()
    # macOS: the normal wheels. --force: a second run updates or repairs.
    pip_args = [] if system == "Darwin" else ["--pip-args=" + (GPU_PIP_ARGS if build == "gpu" else CPU_PIP_ARGS)]
    out(f"\nInstalling riffkit with {'CUDA' if build == 'gpu' else 'CPU-only'} PyTorch. This is a big download "
        "and can take several minutes." if system != "Darwin" else "\nInstalling riffkit. This can take several minutes.")
    if run(pipx + ["install", "--force", "--python", sys.executable, *pip_args, source]) != 0:
        out("\npipx couldn't install riffkit; its message is above.")
        return 1
    run(pipx + ["ensurepath"])

    command = installed_command(pipx, system)
    out(f"\nChecking the installed riffkit ({command}):")
    if run([str(command), "doctor", "--skip-reaper"]) != 0:
        out("\nriffkit is installed, but the check above found a problem to fix.")
        return 1

    out("\nRiffkit is installed. Next:")
    if checks[-1].status != "ok":
        out("  - Install REAPER to open the projects: https://www.reaper.fm/download.php")
    if not shutil.which("riffkit"):
        out("  - Open a new terminal, so that it finds the riffkit command.")
    out('  - Make a project from a song: riffkit "My Song.wav" --output '
        + (r"$HOME\riffkit-projects" if system == "Windows" else "~/riffkit-projects"))
    out("    The first song also downloads the models.")
    out("  - For the karaoke screen and phone remote: riffkit setup-reaper")
    return 0


# ---------------------------------------------------------------------------
# setup-reaper
# ---------------------------------------------------------------------------

def reaper_resource_dir(system: str | None = None, env=os.environ, home: Path | None = None) -> Path:
    """REAPER's resource folder (where reaper.ini and reaper_www_root live) for a normal install."""
    system = system or _system()
    home = home or Path.home()
    if system == "Windows":
        return Path(env.get("APPDATA") or home / "AppData" / "Roaming") / "REAPER"
    if system == "Darwin":
        return home / "Library" / "Application Support" / "REAPER"
    return Path(env.get("XDG_CONFIG_HOME") or home / ".config") / "REAPER"


def web_port(resource_dir: Path) -> int | None:
    """The port of REAPER's web browser interface from reaper.ini, or None if it isn't set up."""
    try:
        text = (resource_dir / "reaper.ini").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        m = re.match(r"csurf_\d+=HTTP\s+\S+\s+(\d+)", line.strip())
        if m:
            return int(m.group(1))
    return None


def lan_ip() -> str:
    """This machine's address on the local network (no packets are sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))  # TEST-NET address: picks the outgoing interface only
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def _web_root_note() -> Path:
    import usage_notice
    return usage_notice.config_dir() / "reaper-web-root"


def remember_web_root(web_root: Path | None) -> None:
    """Keep a --web-root choice for later runs; None is the usual place."""
    note = _web_root_note()
    if web_root is None:
        note.unlink(missing_ok=True)
    else:
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text(str(Path(web_root).expanduser().resolve()), encoding="utf-8")


def web_root_in_use() -> Path:
    """The web root setup-reaper last used."""
    try:
        return Path(_web_root_note().read_text(encoding="utf-8").strip())
    except OSError:
        return reaper_resource_dir() / "reaper_www_root"


def songs_folder() -> Path | None:
    """Where the pages' lyrics files go, or None if setup-reaper hasn't been run."""
    folder = web_root_in_use() / "songs"
    return folder if folder.is_dir() else None


def install_pages(web_root: Path, pages_dir: Path = PAGES_DIR, out=print) -> list[str]:
    """Copy the pages and icons into web_root (and make songs/). Existing
    symlinks are left as they are (they already point at a copy of the pages)."""
    web_root.mkdir(parents=True, exist_ok=True)
    (web_root / "songs").mkdir(exist_ok=True)
    done = []
    for name in PAGES + ICONS:
        src, dest = pages_dir / name, web_root / name
        if not src.exists():
            continue
        if dest.is_symlink():
            out(f"  kept     {dest} (a link, left as it is)")
        elif dest.exists() and dest.read_bytes() == src.read_bytes():
            out(f"  same     {dest}")
        else:
            shutil.copyfile(src, dest)
            out(f"  copied   {dest}")
        done.append(name)
    return done


def riffkit_command(executable: str = sys.executable, here: Path = HERE) -> list[str]:
    """How a program without our PATH can start this riffkit: the command
    pip made beside this Python, or Python and riffkit.py in a checkout."""
    bin_dir = Path(executable).parent
    for name in ("riffkit", "riffkit.exe"):
        if (bin_dir / name).is_file() and not (here / "pyproject.toml").exists():
            return [str(bin_dir / name)]
    return [str(executable), str(here / "riffkit.py")]


def install_action(resource: Path, out=print) -> Path | None:
    """Put the two action scripts in REAPER's Scripts folder, and beside them the
    command that starts this riffkit. A link is left as it is. Returns the first."""
    if not REAPER_SCRIPT.exists():
        return None
    folder = resource / "Scripts" / "Riffkit"
    folder.mkdir(parents=True, exist_ok=True)
    for script, name in ((REAPER_SCRIPT, REAPER_SCRIPT_NAME), (ADD_SCRIPT, ADD_SCRIPT_NAME)):
        dest = folder / name
        if dest.is_symlink():
            out(f"  kept     {dest} (a link, left as it is)")
            continue
        same = dest.exists() and dest.read_bytes() == script.read_bytes()
        if not same:
            shutil.copyfile(script, dest)
        out(f"  {'same  ' if same else 'copied'}   {dest}")
    (folder / "riffkit_command.txt").write_text("\n".join(riffkit_command()) + "\n", encoding="utf-8", newline="\n")
    return folder / REAPER_SCRIPT_NAME


def run_setup_reaper(web_root: Path | None = None, system: str | None = None, out=print,
                     ip: str | None = None) -> int:
    system = system or _system()
    resource = reaper_resource_dir(system)
    root = Path(web_root) if web_root else resource / "reaper_www_root"
    out(f"REAPER web root: {root}")
    install_pages(root, out=out)
    action = install_action(resource if web_root is None else root.parent, out=out)
    if action:
        out(f"""
To use Riffkit from inside REAPER, once: Actions > Show action list > New
action > Load ReaScript, and choose these two in
  {action.parent}
Then run them from the action list:
  "{REAPER_SCRIPT_NAME.removesuffix('.lua')}"  a new project for each song
  "{ADD_SCRIPT_NAME.removesuffix('.lua')}"  a song's tracks in the project you have open""")
    port = web_port(resource) if web_root is None else web_port(root.parent)
    if port is None:
        out("\n  REAPER's web interface isn't turned on yet. In REAPER: Options > Preferences >")
        out("  Control/OSC/web > Add > Web browser interface, keep port 8080, OK.")
        port = DEFAULT_PORT
    ip = ip or lan_ip()
    out(f"""
Open these once. They follow the project that is open in REAPER:

  TV (karaoke):    http://{ip}:{port}/karaoke.html
  Phone (remote):  http://{ip}:{port}/remote.html

Projects made before riffkit could do this don't say which lyrics are theirs:
run riffkit on the song again, or add ?src=songs/<file>.json to the address.

The phone or TV must be on the same Wi-Fi as this computer, and REAPER must be running.""")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="riffkit", description="riffkit setup commands")
    sub = ap.add_subparsers(dest="command", required=True)
    dp = sub.add_parser("doctor", help="check that this computer is ready to run riffkit")
    dp.add_argument("--skip-reaper", action="store_true", help="leave REAPER out of the check")
    ip = sub.add_parser("install", help="install riffkit (run by install.sh and install.ps1)")
    ip.add_argument("--yes", action="store_true", help="install missing programs without asking")
    ip.add_argument("--gpu", action="store_true", help="the CUDA build of PyTorch, for an NVIDIA GPU")
    ip.add_argument("--source", help="what to install instead of the GitHub copy (e.g. a folder)")
    sp = sub.add_parser("setup-reaper", help="copy the karaoke and phone-remote pages, and the make-projects "
                                             "action, into REAPER")
    sp.add_argument("--web-root", type=Path, help="REAPER's web root, if not the usual place "
                                                   "(e.g. a portable install)")
    args = ap.parse_args(argv)
    if args.command == "doctor":
        return run_doctor(reaper=not args.skip_reaper)
    if args.command == "install":
        return run_install(yes=args.yes, build="gpu" if args.gpu else "cpu", source=args.source)
    remember_web_root(args.web_root)
    return run_setup_reaper(args.web_root)


if __name__ == "__main__":
    sys.exit(main())
