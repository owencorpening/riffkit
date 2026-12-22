# Riffkit installer for Windows (in progress):
#
#   irm https://raw.githubusercontent.com/owencorpening/riffkit/main/install.ps1 | iex
#
# Finds a Python that riffkit can use, then hands over to riffkit_setup.py,
# which checks pipx, a shared FFmpeg build, the Visual C++ Redistributable and
# REAPER, asks before installing anything, and installs riffkit with CPU-only
# PyTorch. From a clone it takes options: .\install.ps1 --yes, --gpu
# $env:RIFFKIT_REF = "<branch or tag>" installs that version instead of main.
#
# No `exit` here: under iex it would close the person's terminal.

$riffkitPython = $null
# The same range as MIN_PYTHON and MAX_PYTHON in riffkit_setup.py. Without
# Python, "python" can be a stand-in for the Microsoft Store; it fails the test.
foreach ($candidate in @("python"), @("py", "-3.14"), @("py", "-3.13"), @("py", "-3.12"), @("py", "-3.11"), @("py", "-3.10")) {
    if (-not (Get-Command $candidate[0] -ErrorAction SilentlyContinue)) { continue }
    $rest = @($candidate | Select-Object -Skip 1)
    & $candidate[0] @rest -c "import sys; sys.exit(not (3, 10) <= sys.version_info[:2] <= (3, 14))" *> $null
    if ($LASTEXITCODE -eq 0) { $riffkitPython = $candidate; break }
}

if (-not $riffkitPython) {
    Write-Host "Riffkit needs Python 3.10 to 3.14, and this computer doesn't have one. Get it with:"
    Write-Host "    winget install --exact --id Python.Python.3.13"
    Write-Host "(or from https://www.python.org/downloads/), then open a new terminal and run this again."
    $global:LASTEXITCODE = 1
} else {
    $rest = @($riffkitPython | Select-Object -Skip 1)
    # In a clone, use the riffkit_setup.py next to this file.
    if ($PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot "riffkit_setup.py"))) {
        & $riffkitPython[0] @rest (Join-Path $PSScriptRoot "riffkit_setup.py") install @args
    } else {
        $ref = if ($env:RIFFKIT_REF) { $env:RIFFKIT_REF } else { "main" }
        $setup = Join-Path ([IO.Path]::GetTempPath()) "riffkit_setup_$PID.py"
        try {
            Invoke-WebRequest -UseBasicParsing "https://raw.githubusercontent.com/owencorpening/riffkit/$ref/riffkit_setup.py" -OutFile $setup -ErrorAction Stop
            & $riffkitPython[0] @rest $setup install @args
        } finally {
            Remove-Item $setup -ErrorAction SilentlyContinue
        }
    }
}
