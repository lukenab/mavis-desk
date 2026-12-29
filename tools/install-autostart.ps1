# Creates the "MAVIS" shortcut in the Startup folder, then starts it once.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$python = python -c "import sys; print(sys.executable)"
$pythonw = Join-Path (Split-Path $python -Parent) 'pythonw.exe'
if (-not (Test-Path $pythonw)) { throw "pythonw.exe not found: $pythonw" }

$link = Join-Path ([Environment]::GetFolderPath('Startup')) 'MAVIS.lnk'
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$s.TargetPath = $pythonw
$s.Arguments = '"' + (Join-Path $root 'bridge\mavis.py') + '"'
$s.WorkingDirectory = $root
$s.Description = 'MAVIS bridge to the ESP32 display'
$s.Save()

explorer.exe $link   # same way Windows opens it at sign-in
Write-Output "INSTALLED $link"
