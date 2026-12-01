# Update Ultron to the newest version (free). Started by "Update Ultron.bat".
#
# - Folder from "git clone": runs git pull.
# - Folder from a downloaded ZIP: downloads the newest ZIP from GitHub and copies it over,
#   keeping your data (data\), Ultron's Python environment (.venv) and installed voices.
# Then it refreshes the Python packages and restarts Ultron on the new version.
# Kept ASCII-only for Windows PowerShell 5.1.

$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"
$Repo = "ayush-kumar-24/Ultron"
$Branch = "main"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Venv = Join-Path $Root ".venv"
$VenvPython = Join-Path $Venv "Scripts\python.exe"
$VenvPythonW = Join-Path $Venv "Scripts\pythonw.exe"

function Step($text) { Write-Host ""; Write-Host "==> $text" -ForegroundColor Cyan }
function Ok($text) { Write-Host "    OK  $text" -ForegroundColor Green }

if (-not (Test-Path $VenvPython)) {
  throw "Ultron is not installed yet. Double-click 'Install Ultron.bat' first."
}

Step "Getting the newest Ultron"
$git = Get-Command git -ErrorAction SilentlyContinue
if ((Test-Path (Join-Path $Root ".git")) -and $git) {
  & git -C $Root pull --ff-only
  if ($LASTEXITCODE -ne 0) { throw "git pull failed (local changes?). See the message above." }
} else {
  $zip = Join-Path $env:TEMP "ultron-update.zip"
  $unpack = Join-Path $env:TEMP "ultron-update"
  if (Test-Path $unpack) { Remove-Item -Recurse -Force $unpack }
  Invoke-WebRequest -UseBasicParsing -Uri "https://github.com/$Repo/archive/refs/heads/$Branch.zip" -OutFile $zip
  Expand-Archive -Path $zip -DestinationPath $unpack -Force
  $source = (Get-ChildItem $unpack -Directory | Select-Object -First 1).FullName
  # /E: with subfolders. Your data, the Python environment and installed voices stay as they are.
  & robocopy $source $Root /E /NFL /NDL /NJH /NJS /NP /XD data .venv voice_envs .git | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "Copying the new files failed (robocopy code $LASTEXITCODE)." }
  Remove-Item -Recurse -Force $unpack, $zip -ErrorAction SilentlyContinue
}
Ok "Newest files in place"

Step "Updating Python packages"
$extras = "desktop"
$saved = Join-Path $Venv "ultron-extras.txt"
if (Test-Path $saved) { $extras = (Get-Content $saved -Raw).Trim() }
& $VenvPython -m pip install -e ($Root + "[" + $extras + "]") --disable-pip-version-check -q
if ($LASTEXITCODE -ne 0) { throw "Updating packages failed. See the messages above." }
Ok "Packages up to date"

Step "Restarting Ultron"
# Starting the new version asks the running one to quit and takes over.
Start-Process -FilePath $VenvPythonW -ArgumentList "`"$(Join-Path $Root 'ultron.pyw')`"" -WorkingDirectory $Root
Ok "Done. Ultron is on the newest version."
