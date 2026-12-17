# Prepare an extracted Windows checkout. START_JOBFORGE.bat uses the readiness marker from
# setup on later launches.
# Run from an extracted folder owned by your Windows account.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
function Assert-Exit([string]$Name) {
    if ($LASTEXITCODE -ne 0) { throw "$Name failed with exit code $LASTEXITCODE" }
}
# Keep Python dependencies in this installation's virtual environment so other projects can use
# different versions.
if (!(Test-Path '.venv\Scripts\python.exe')) {
    if (!(Get-Command py.exe -ErrorAction SilentlyContinue)) {
        if (!(Get-Command winget.exe -ErrorAction SilentlyContinue)) {
            throw "Install Python 3.12 x64 including the Python launcher, then run setup again."
        }
        winget.exe install --id Python.Python.3.12 --exact --scope user
        Assert-Exit 'Python setup'
        $env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")
    }
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        py.exe -3 -m venv .venv
    } else {
        & "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -m venv .venv
    }
    Assert-Exit 'Python virtual environment'
}
$Python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
& $Python -c "import sys;assert sys.version_info >= (3,11), 'Use Python 3.11 or newer'"
Assert-Exit 'Python version'
& $Python -m server.dependencies
Assert-Exit 'Python dependencies'
# The release ships the compiled UI. Check for the entry page before installing shortcuts.
if (!(Test-Path 'web\dist\index.html')) {
    throw "Missing Windows interface. Restore web/dist from the latest main branch or extract the full release ZIP, then rerun START_JOBFORGE.bat."
}
& $Python -m alembic upgrade head
Assert-Exit 'Database migration'
# Try the named host and retain a windowless fallback for machines without the compiler.
$Windowless = Join-Path $PSScriptRoot '.venv\Scripts\JobForge.exe'
$LaunchArgs = ''
& $Python -m server.windows_host
if ($LASTEXITCODE -ne 0) {
    Write-Warning 'JobForge.exe could not be built or verified. Using Python for this installation. Rerun setup to retry.'
    $Windowless = Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
    $LaunchArgs = '-m server.launch'
    if (!(Test-Path -LiteralPath $Windowless)) { throw 'A Windows Python installation with pythonw.exe is required.' }
}
# Point Windows shortcuts at the host selected above so the user can launch without a terminal.
$Shell = New-Object -ComObject WScript.Shell
function New-JobForgeShortcut([string]$Path, [string]$Arguments) {
    $Shortcut = $Shell.CreateShortcut($Path)
    $Shortcut.TargetPath = $Windowless
    $Shortcut.WorkingDirectory = $PSScriptRoot
    $Shortcut.Arguments = $Arguments
    $Shortcut.IconLocation = (Join-Path $PSScriptRoot '.venv\JobForge.ico') + ',0'
    $Shortcut.Description = 'JobForge personal job search'
    $Shortcut.Save()
}
New-JobForgeShortcut (Join-Path $PSScriptRoot '.venv\JobForge.background.lnk') ("$LaunchArgs --background".Trim())
& $Python -m server.desktop
Assert-Exit 'Windows startup configuration'
New-JobForgeShortcut (Join-Path $PSScriptRoot 'JobForge.lnk') $LaunchArgs
New-JobForgeShortcut (Join-Path ([Environment]::GetFolderPath('Programs')) 'JobForge.lnk') $LaunchArgs
Write-Host 'Preparing local Ollama. After setup, use JobForge from the Start menu.'
& $Python -m server.local_setup
Assert-Exit 'Local model setup'
Set-Content -LiteralPath '.venv\desktop-ready' -Value ([IO.Path]::GetFileName($Windowless)) -Encoding ASCII
Write-Host 'Setup complete. Use the JobForge shortcut for windowless launches.'
