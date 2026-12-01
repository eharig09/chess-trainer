# Builds Chess Lab.exe (one self-contained file) into dist\, and keeps your copies of it current.
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File packaging\build.ps1
# Re-run after changing the code; your data (data\, engines\, .env) stays in the project folder and isn't copied.
#
# The exe works from anywhere and always uses this project folder's data. After building:
#   - a "Chess Lab.exe" you copied to the Desktop is replaced with the new build (otherwise a Desktop shortcut is made)
#   - the Start menu gets a shortcut to dist\Chess Lab.exe
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"
Set-Location $root

$exe = Join-Path $root "dist\Chess Lab.exe"
$desktop = [Environment]::GetFolderPath("Desktop")
$desktopExe = Join-Path $desktop "Chess Lab.exe"

$running = Get-Process -Name "Chess Lab" -ErrorAction SilentlyContinue
if ($running) { throw "Chess Lab is running ($($running[0].Path)). Close it, then build again." }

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
# the older one-folder build (dist\Chess Lab\) is replaced by the single exe
$oldDir = Join-Path $root "dist\Chess Lab"
if (Test-Path $oldDir) { Remove-Item -Recurse -Force $oldDir }

Write-Host "== Desktop and Start menu"
$shell = New-Object -ComObject WScript.Shell
function New-Shortcut($path) {
    $lnk = $shell.CreateShortcut($path)
    $lnk.TargetPath = $exe
    $lnk.WorkingDirectory = Split-Path $exe
    $lnk.IconLocation = "$exe,0"
    $lnk.Description = "Chess Lab"
    $lnk.Save()
}
if (Test-Path $desktopExe) {
    Copy-Item -Force $exe $desktopExe          # keep the Desktop copy up to date
    Write-Host "Updated $desktopExe"
} else {
    New-Shortcut (Join-Path $desktop "Chess Lab.lnk")
}
New-Shortcut (Join-Path ([Environment]::GetFolderPath("Programs")) "Chess Lab.lnk")
# Explorer keeps showing an exe's old icon (Desktop, Start menu, taskbar) until its icon cache is refreshed
ie4uinit.exe -show
Write-Host "Done: $exe"
