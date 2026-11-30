#!/usr/bin/env python3
"""
riffkit doctor / riffkit setup-reaper

    riffkit doctor          check Python, ffmpeg, ffprobe, REAPER, free memory and GPU
    riffkit setup-reaper    copy the karaoke and phone-remote pages into REAPER's
                            web root and print the URLs to open

Both work the same on Linux, Windows and macOS. Stdlib only, apart from an
optional torch import for the GPU check.
"""

from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAGES_DIR = HERE / "karaoke-display"
PAGES = ("karaoke.html", "remote.html")
ICONS = ("favicon.svg", "favicon.ico", "apple-touch-icon-180.png")
MIN_PYTHON = (3, 10)
MIN_FREE_GB = 4.0
DEFAULT_PORT = 8080

# Install commands. pip can't pick PyTorch's build by itself, so the install
# names the index: the CPU wheels by default (no CUDA libraries), the CUDA
# 13.2 wheels for an NVIDIA GPU. macOS uses the normal wheels (MPS built in).
INSTALL_SOURCE = "git+https://github.com/owencorpening/riffkit"
TORCH_INDEX = "https://download.pytorch.org/whl"
CPU_PIP_ARGS = f"--index-url {TORCH_INDEX}/cpu --extra-index-url https://pypi.org/simple"
GPU_PIP_ARGS = f"--index-url {TORCH_INDEX}/cu132 --extra-index-url https://pypi.org/simple"


def install_command(build: str = "cpu", force: bool = False) -> str:
    """The one-line pipx command for the CPU or GPU (CUDA) build."""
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
                 "Install Python 3.10+ from python.org, then reinstall: pipx install --python python3.12 riffkit")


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


def run_doctor(checks: list[Check] | None = None, out=print) -> int:
    if checks is None:
        system = _system()
        checks = [check_python(), check_tool("ffmpeg", system), check_tool("ffprobe", system)]
        if system == "Windows":
            checks += [check_ffmpeg_shared(), check_vcredist()]
        info = torch_info()
        checks += [check_reaper(system), check_memory(available_memory_gb(system)),
                   check_torch_build(info, system, nvidia_gpu() if system != "Darwin" else None),
                   check_gpu(info)]
    marks = {"ok": "OK  ", "warn": "WARN", "fail": "FAIL"}
    for c in checks:
        out(f"  {marks[c.status]}  {c.name}: {c.detail}")
        if c.status != "ok" and c.fix:
            out(f"        fix: {c.fix}")
    failed = [c.name for c in checks if c.status == "fail"]
    out("")
    out(f"  {len(failed)} problem(s) to fix: {', '.join(failed)}" if failed else "  Ready to run riffkit.")
    return 1 if failed else 0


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


def run_setup_reaper(web_root: Path | None = None, system: str | None = None, out=print,
                     ip: str | None = None) -> int:
    system = system or _system()
    resource = reaper_resource_dir(system)
    root = Path(web_root) if web_root else resource / "reaper_www_root"
    out(f"REAPER web root: {root}")
    install_pages(root, out=out)
    port = web_port(resource) if web_root is None else web_port(root.parent)
    if port is None:
        out("\n  REAPER's web interface isn't turned on yet. In REAPER: Options > Preferences >")
        out("  Control/OSC/web > Add > Web browser interface, keep port 8080, OK.")
        port = DEFAULT_PORT
    ip = ip or lan_ip()
    out(f"""
For a song, copy its lyrics.json (riffkit writes it next to the .RPP) into
{root / 'songs'} as <song>.json, then open:

  TV (karaoke):    http://{ip}:{port}/karaoke.html?src=songs/<song>.json
  Phone (remote):  http://{ip}:{port}/remote.html?src=songs/<song>.json

The phone or TV must be on the same Wi-Fi as this computer, and REAPER must be running.""")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="riffkit", description="riffkit setup commands")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="check that this computer is ready to run riffkit")
    sp = sub.add_parser("setup-reaper", help="copy the karaoke and phone-remote pages into REAPER's web root")
    sp.add_argument("--web-root", type=Path, help="REAPER's web root, if not the usual place "
                                                   "(e.g. a portable install)")
    args = ap.parse_args(argv)
    if args.command == "doctor":
        return run_doctor()
    return run_setup_reaper(args.web_root)


if __name__ == "__main__":
    sys.exit(main())
