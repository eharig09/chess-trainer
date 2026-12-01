# Builds Chess Lab.exe into dist\Chess Lab\ and adds Desktop and Start menu shortcuts.
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File packaging\build.ps1
# Re-run after changing the code; your data (data\, engines\, .env) stays in the project folder and isn't copied.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"
Set-Location $root

Write-Host "== Python build tools"
& $py -m pip install -q -r requirements-build.txt
if ($LASTEXITCODE) { throw "pip install failed" }

Write-Host "== Web UI"
Push-Location web
npm run build
if ($LASTEXITCODE) { Pop-Location; throw "web build failed" }
Pop-Location

Write-Host "== Chess Lab.exe"
& $py -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\chess_lab.spec
if ($LASTEXITCODE) { throw "PyInstaller failed" }

$appDir = Join-Path $root "dist\Chess Lab"
$exe = Join-Path $appDir "Chess Lab.exe"
# The app keeps using this project folder's data (database, Stockfish, .env): see analysis\common.py
[IO.File]::WriteAllText((Join-Path $appDir "home.txt"), $root)

Write-Host "== Shortcuts"
$shell = New-Object -ComObject WScript.Shell
$places = @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"))
foreach ($dir in $places) {
    $lnk = $shell.CreateShortcut((Join-Path $dir "Chess Lab.lnk"))
    $lnk.TargetPath = $exe
    $lnk.WorkingDirectory = $appDir
    $lnk.IconLocation = "$exe,0"
    $lnk.Description = "Chess Lab"
    $lnk.Save()
}
Write-Host "Done: $exe"
