# Ultron one-click setup for Windows (free; no admin rights needed).
#
# Started by "Install Ultron.bat". It:
#   1. finds Python 3.10-3.12 (installs Python 3.12 with winget if missing),
#   2. makes a private Python environment in .venv and installs Ultron into it,
#   3. installs Ollama (the local AI) with winget if missing and downloads the model,
#   4. puts an "Ultron" icon on the Desktop and in the Start menu,
#   5. starts Ultron.
# Safe to run again: it repairs or updates what is already there.
#
# Kept ASCII-only: Windows PowerShell 5.1 misreads UTF-8 files without a BOM.

param(
  [switch]$Quick  # no questions: default answers (voice yes, start with Windows no)
)

# "Continue": native tools (pip, winget, Qt) print warnings on stderr; failures are checked
# through exit codes and thrown explicitly below.
$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"  # Invoke-WebRequest is 10x faster without it
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Venv = Join-Path $Root ".venv"
$VenvPython = Join-Path $Venv "Scripts\python.exe"
$VenvPythonW = Join-Path $Venv "Scripts\pythonw.exe"
$Model = "llama3.2"

function Step($text) { Write-Host ""; Write-Host "==> $text" -ForegroundColor Cyan }
function Ok($text) { Write-Host "    OK  $text" -ForegroundColor Green }
function Warn($text) { Write-Host "    !   $text" -ForegroundColor Yellow }

function Ask($question, $default) {
  if ($Quick) { return $default }
  $hint = "y/N"
  if ($default) { $hint = "Y/n" }
  $answer = Read-Host "$question [$hint]"
  if ([string]::IsNullOrWhiteSpace($answer)) { return $default }
  return $answer.Trim().ToLower().StartsWith("y")
}

function Refresh-Path {
  $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
  $user = [Environment]::GetEnvironmentVariable("Path", "User")
  $env:Path = "$machine;$user"
}

function Have-Winget { return [bool](Get-Command winget -ErrorAction SilentlyContinue) }

function Winget-Install($id, $extra) {
  $wingetArgs = @("install", "-e", "--id", $id, "--accept-package-agreements", "--accept-source-agreements") + $extra
  & winget @wingetArgs
  Refresh-Path
}

# Without winget (some Windows 10 PCs): download the official installer and run it quietly.
function Download-And-Run($url, $file, $installerArgs) {
  $target = Join-Path $env:TEMP $file
  Write-Host "    Downloading $url ..."
  Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $target
  $process = Start-Process -FilePath $target -ArgumentList $installerArgs -Wait -PassThru
  Refresh-Path
  return $process.ExitCode
}

function Install-Python {
  if (Have-Winget) {
    Winget-Install "Python.Python.3.12" @("--scope", "user")
  } else {
    Download-And-Run "https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe" "python-3.12.8-amd64.exe" `
      @("/quiet", "InstallAllUsers=0", "PrependPath=1", "Include_launcher=1") | Out-Null
  }
}

function Install-Ollama {
  if (Have-Winget) {
    Winget-Install "Ollama.Ollama" @()
  } else {
    Download-And-Run "https://ollama.com/download/OllamaSetup.exe" "OllamaSetup.exe" @("/SILENT") | Out-Null
  }
}

# Returns the path of a usable python.exe (3.10, 3.11 or 3.12), or $null.
function Find-Python {
  $candidates = @()
  if (Get-Command py -ErrorAction SilentlyContinue) {
    foreach ($v in @("3.12", "3.11", "3.10")) {
      try {
        $exe = & py "-$v" -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $exe) { $candidates += $exe.Trim() }
      } catch { }
    }
  }
  foreach ($v in @("312", "311", "310")) {
    $candidates += (Join-Path $env:LOCALAPPDATA "Programs\Python\Python$v\python.exe")
    $candidates += (Join-Path $env:ProgramFiles "Python$v\python.exe")
  }
  $onPath = Get-Command python -ErrorAction SilentlyContinue
  if ($onPath) { $candidates += $onPath.Source }
  foreach ($exe in $candidates) {
    if (-not $exe -or -not (Test-Path $exe)) { continue }
    if ($exe -like "*WindowsApps*") { continue }  # the Microsoft Store stub
    try {
      $ver = & $exe -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
      if ($ver -in @("3.10", "3.11", "3.12")) { return $exe }
    } catch { }
  }
  return $null
}

function Find-Ollama {
  $cmd = Get-Command ollama -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }
  $default = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
  if (Test-Path $default) { return $default }
  return $null
}

function Ollama-Running {
  try {
    Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "http://127.0.0.1:11434/api/tags" | Out-Null
    return $true
  } catch { return $false }
}

function Make-Shortcut($path, $icon) {
  $shell = New-Object -ComObject WScript.Shell
  $link = $shell.CreateShortcut($path)
  $link.TargetPath = $VenvPythonW
  $link.Arguments = "`"$(Join-Path $Root 'ultron.pyw')`""
  $link.WorkingDirectory = $Root
  $link.Description = "Ultron - your personal AI assistant"
  if ($icon -and (Test-Path $icon)) { $link.IconLocation = "$icon,0" }
  $link.Save()
}

Write-Host "Ultron setup - folder: $Root" -ForegroundColor White
Write-Host "Everything used here is free. Downloads: about 0.5 GB, plus 2 GB for the AI model,"
Write-Host "plus about 1.5 GB if you choose voice."

# --- 1. Python -------------------------------------------------------------------------
Step "Python"
$Python = Find-Python
if (-not $Python) {
  Warn "Python 3.10-3.12 not found. Installing Python 3.12 (free, from python.org via winget)..."
  Install-Python
  $Python = Find-Python
  if (-not $Python) { throw "Python was installed but not found. Close this window and run 'Install Ultron.bat' again." }
}
Ok "Using $Python"

# --- 2. Ultron's own Python environment ---------------------------------------------------
Step "Ultron's Python environment (.venv)"
if (-not (Test-Path $VenvPython)) {
  & $Python -m venv "$Venv"
  if ($LASTEXITCODE -ne 0) { throw "Could not create $Venv" }
}
& $VenvPython -m pip install --upgrade pip --disable-pip-version-check -q
$voice = Ask "Install voice (talk to Ultron, it answers aloud; about 1.5 GB)?" $true
$memory = Ask "Install smarter memory and document search (about 0.5 GB more)?" $false
$extras = @("desktop")
if ($voice) { $extras += "voice" }
if ($memory) { $extras += "memory" }
$spec = $Root + "[" + ($extras -join ",") + "]"
Write-Host "    Installing Ultron ($($extras -join ', ')). This can take 5-20 minutes..."
& $VenvPython -m pip install -e $spec --disable-pip-version-check
if ($LASTEXITCODE -ne 0) {
  Warn "Some optional parts failed to install. Installing the basic app only..."
  & $VenvPython -m pip install -e $Root --disable-pip-version-check
  if ($LASTEXITCODE -ne 0) { throw "Could not install Ultron. See the messages above." }
}
Set-Content -Path (Join-Path $Venv "ultron-extras.txt") -Value ($extras -join ",")  # for Update Ultron
Ok "Ultron installed"

# --- 3. Ollama (the local AI) ----------------------------------------------------------------
Step "Ollama (runs the AI on this laptop)"
$Ollama = Find-Ollama
if (-not $Ollama) {
  Warn "Ollama not found. Installing it (free, from ollama.com via winget)..."
  try { Install-Ollama } catch { Warn $_.Exception.Message }
  $Ollama = Find-Ollama
}
if ($Ollama) {
  if (-not (Ollama-Running)) {
    Start-Process -FilePath $Ollama -ArgumentList "serve" -WindowStyle Hidden
    for ($i = 0; $i -lt 30 -and -not (Ollama-Running); $i++) { Start-Sleep -Seconds 1 }
  }
  Write-Host "    Downloading the AI model '$Model' (about 2 GB, only the first time)..."
  & $Ollama pull $Model
  if ($LASTEXITCODE -eq 0) { Ok "AI model ready" } else { Warn "Model download failed. Later run: ollama pull $Model" }
} else {
  Warn "Install Ollama yourself from https://ollama.com/download, then run: ollama pull $Model"
}

# --- 4. Desktop and Start menu icons --------------------------------------------------------
Step "Shortcuts"
$icon = $null
try {
  $icon = (& $VenvPython (Join-Path $Root "scripts\windows\make_icon.py") 2>$null | Select-Object -Last 1)
} catch { }
$desktop = [Environment]::GetFolderPath("Desktop")
$startMenu = Join-Path ([Environment]::GetFolderPath("Programs")) "Ultron.lnk"
Make-Shortcut (Join-Path $desktop "Ultron.lnk") $icon
Make-Shortcut $startMenu $icon
Ok "Double-click 'Ultron' on your Desktop (or find it in the Start menu) to open it."

if (Ask "Start Ultron automatically when you turn on the laptop?" $false) {
  $command = "`"$VenvPythonW`" `"$(Join-Path $Root 'ultron.pyw')`" --background"
  # The Run key always exists; only Ultron's own value is written (other startup apps untouched).
  Set-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "Ultron" -Value $command
  Ok "Ultron will start hidden in the tray at sign-in (turn off: tray icon > Start with Windows)."
}

# --- 5. Start it ------------------------------------------------------------------------------
Step "Starting Ultron"
Start-Process -FilePath $VenvPythonW -ArgumentList "`"$(Join-Path $Root 'ultron.pyw')`"" -WorkingDirectory $Root
Ok "Done! Next time just double-click the Ultron icon. To update later: 'Update Ultron.bat'."
