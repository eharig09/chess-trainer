# Chess Lab setup: everything needed to run the app from a fresh copy of the repository.
#
#   Double-click Setup.cmd, or run:   powershell -ExecutionPolicy Bypass -File setup.ps1
#
# Safe to run again at any time (after a `git pull`, say): steps that are already done are skipped or brought up to
# date, and your data (data\trainer.db, data\profile.json, .env) is never touched.
#
# Options
#   -Yes              no questions: install Python/Node with winget if missing; the puzzle library only with -PuzzleLibrary
#   -PuzzleLibrary    also download and build the Lichess puzzle library (about 300 MB, 5-15 minutes)
#   -NoDesktopApp     skip building Chess Lab.exe (run the app from source instead: .venv\Scripts\python chess_lab.py)
param([switch]$Yes, [switch]$PuzzleLibrary, [switch]$NoDesktopApp)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"      # PowerShell's progress bar makes downloads much slower
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$root = $PSScriptRoot
Set-Location $root
$venvPy = Join-Path $root ".venv\Scripts\python.exe"

function Step($n, $text) { Write-Host ""; Write-Host "[$n/7] $text" -ForegroundColor Cyan }
function Ok($text) { Write-Host "      $text" -ForegroundColor Green }
function Note($text) { Write-Host "      $text" }
function Fail($text) { Write-Host ""; Write-Host "Setup stopped: $text" -ForegroundColor Red; exit 1 }
function Ask($question) {
    if ($Yes) { return $true }
    $a = Read-Host "      $question [Y/n]"
    return ($a -eq "" -or $a -match "^[yY]")
}
function Refresh-Path {
    # pick up programs winget just installed, without opening a new window
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}
function Winget-Install($id, $name) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Fail "$name is missing and winget isn't available to install it. Install $name yourself, then run setup again."
    }
    if (-not (Ask "$name isn't installed. Install it now with winget?")) { Fail "$name is needed. Install it, then run setup again." }
    winget install -e --id $id --accept-source-agreements --accept-package-agreements
    if ($LASTEXITCODE) { Fail "winget couldn't install $name." }
    Refresh-Path
}

Write-Host "Chess Lab setup" -ForegroundColor White
Write-Host "Folder: $root"

# ---------------------------------------------------------------- 1. Python
Step 1 "Python 3.11 or newer"
function Find-Python {
    foreach ($c in @(@("py", "-3"), @("python"))) {
        $exe = $c[0]
        if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
        $args_ = @($c | Select-Object -Skip 1) + @("-c", "import sys; print('%d.%d' % sys.version_info[:2]); print(sys.executable)")
        $out = & $exe @args_ 2>$null
        if ($LASTEXITCODE -eq 0 -and $out) {
            $ver = [version]($out | Select-Object -First 1)
            if ($ver -ge [version]"3.11") { return ($out | Select-Object -Last 1) }
        }
    }
    return $null
}
$python = if (Test-Path $venvPy) { $venvPy } else { Find-Python }
if (-not $python) {
    Winget-Install "Python.Python.3.12" "Python"
    $python = Find-Python
    if (-not $python) { Fail "Python was installed but can't be found yet. Close this window and run setup again." }
}
Ok "Python: $python"

# ---------------------------------------------------------------- 2. Node.js
Step 2 "Node.js (builds the app's web pages)"
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Winget-Install "OpenJS.NodeJS.LTS" "Node.js"
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { Fail "Node.js was installed but can't be found yet. Close this window and run setup again." }
}
Ok ("Node.js " + (node --version))

# ---------------------------------------------------------------- 3. Python packages
Step 3 "Python environment and packages (.venv)"
if (-not (Test-Path $venvPy)) {
    & $python -m venv .venv
    if ($LASTEXITCODE) { Fail "couldn't create the Python environment (.venv)." }
}
& $venvPy -m pip install -q --upgrade pip
$req = if ($NoDesktopApp) { "requirements.txt" } else { "requirements-build.txt" }   # the desktop app adds pywebview + PyInstaller
& $venvPy -m pip install -q -r $req
if ($LASTEXITCODE) { Fail "pip couldn't install the packages in $req." }
Ok "Packages from $req installed"

# ---------------------------------------------------------------- 4. Web pages
Step 4 "Web pages (npm install and build)"
Push-Location web
try {
    npm ci --no-audit --no-fund --loglevel=error
    if ($LASTEXITCODE) { Fail "npm couldn't install the web packages." }
    npm run build --silent
    if ($LASTEXITCODE) { Fail "the web build failed." }
} finally { Pop-Location }
Ok "Built into web\dist"

# ---------------------------------------------------------------- 5. Stockfish
Step 5 "Stockfish (the chess engine)"
$sf = Join-Path $root "engines\stockfish.exe"
if (Test-Path $sf) {
    Ok "Already there: engines\stockfish.exe"
} else {
    $arch = if ($env:PROCESSOR_ARCHITECTURE -eq "ARM64") { "arm64" } else { "x86-64" }
    $release = Invoke-RestMethod "https://api.github.com/repos/official-stockfish/Stockfish/releases/latest" -Headers @{ "User-Agent" = "chess-lab-setup" }
    $assets = @($release.assets | Where-Object { $_.name -like "stockfish-windows-$arch*.zip" })
    $pick = ($assets | Where-Object { $_.name -like "*universal*" } | Select-Object -First 1)
    if (-not $pick) { $pick = ($assets | Where-Object { $_.name -like "*avx2*" } | Select-Object -First 1) }
    if (-not $pick) { $pick = ($assets | Sort-Object { $_.name.Length } | Select-Object -First 1) }
    if (-not $pick) { Fail "couldn't find a Windows Stockfish download. Get one from https://stockfishchess.org/download/ and save it as engines\stockfish.exe." }
    Note "Downloading $($pick.name) ($($release.tag_name))..."
    $tmp = Join-Path $env:TEMP ("chess-lab-sf-" + [guid]::NewGuid())
    New-Item -ItemType Directory -Force $tmp | Out-Null
    try {
        $zip = Join-Path $tmp "sf.zip"
        Invoke-WebRequest $pick.browser_download_url -OutFile $zip -UseBasicParsing
        Expand-Archive $zip -DestinationPath $tmp
        $exe = Get-ChildItem $tmp -Recurse -Filter "stockfish*.exe" | Select-Object -First 1
        if (-not $exe) { Fail "the Stockfish download had no .exe in it." }
        New-Item -ItemType Directory -Force (Join-Path $root "engines") | Out-Null
        Copy-Item $exe.FullName $sf
    } finally { Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue }
    Ok "Saved as engines\stockfish.exe"
}

# ---------------------------------------------------------------- 6. Database and puzzle library
Step 6 "Database (data\trainer.db)"
& $venvPy -c "from analysis.common import connect; from analysis.names import load_names; c = connect(); load_names(c); c.close()"
if ($LASTEXITCODE) { Fail "couldn't create the database." }
Ok "Ready (your existing data, if any, is kept)"
$haveLib = (& $venvPy -c "from analysis.common import connect; c = connect(); t = c.execute('SELECT 1 FROM sqlite_master WHERE name=?', ('lib_puzzles',)).fetchone(); print(c.execute('SELECT COUNT(*) FROM lib_puzzles').fetchone()[0] if t else 0)" 2>$null)
if ($haveLib -and [int]$haveLib -gt 0) {
    Ok "Puzzle library: $haveLib puzzles"
} else {
    Note "Optional: the Lichess puzzle library (endgame puzzles and tactics by theme). It's a 300 MB download and takes 5-15 minutes."
    $want = $PuzzleLibrary -or ((-not $Yes) -and (Ask "Download and build it now? (You can do it later: setup.ps1 -PuzzleLibrary)"))
    if ($want) {
        $zst = Join-Path $root "data\raw\lichess_db_puzzle.csv.zst"
        New-Item -ItemType Directory -Force (Split-Path $zst) | Out-Null
        if (-not (Test-Path $zst)) {
            Note "Downloading lichess_db_puzzle.csv.zst..."
            Invoke-WebRequest "https://database.lichess.org/lichess_db_puzzle.csv.zst" -OutFile $zst -UseBasicParsing
        }
        & $venvPy -m analysis.puzzle_library $zst
        if ($LASTEXITCODE) { Fail "building the puzzle library failed (the download is kept in data\raw; run setup again to retry)." }
        Ok "Puzzle library built"
    } else {
        Note "Skipped."
    }
}

# ---------------------------------------------------------------- 7. Desktop app
Step 7 "Desktop app (Chess Lab.exe)"
if ($NoDesktopApp) {
    Note "Skipped. Start the app with:  .venv\Scripts\python chess_lab.py"
} else {
    if (Get-Process -Name "Chess Lab" -ErrorAction SilentlyContinue) { Fail "Chess Lab is running. Close it, then run setup again." }
    & powershell -ExecutionPolicy Bypass -File (Join-Path $root "packaging\build.ps1")
    if ($LASTEXITCODE) { Fail "building Chess Lab.exe failed (see above)." }
    Ok "Chess Lab is on your Desktop and in the Start menu"
}

Write-Host ""
Write-Host "Setup finished." -ForegroundColor Green
Write-Host @"

Next:
  1. Open Chess Lab (Desktop or Start menu$(if ($NoDesktopApp) { "; or .venv\Scripts\python chess_lab.py" })).
  2. The welcome box shows two steps: connect your Lichess account (Settings, Connect a token), then Load my games.
  3. The engine then analyses your games in the background; reports fill in as it goes.

After a 'git pull', run setup again to bring everything up to date.
"@
