# Run from an extracted folder owned by your Windows account.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
function Assert-Exit([string]$Name) {
    if ($LASTEXITCODE -ne 0) { throw "$Name failed with exit code $LASTEXITCODE" }
}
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
& $Python -m pip install --disable-pip-version-check -r requirements.txt
Assert-Exit 'Python dependencies'
if (!(Test-Path 'web\dist\index.html')) {
    if (!(Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
        throw "This source checkout requires Node.js 22.12 or newer. Install it and rerun setup."
    }
    Push-Location web
    try {
        npm.cmd ci
        Assert-Exit 'JavaScript dependencies'
        npm.cmd run build
        Assert-Exit 'Interface build'
    } finally { Pop-Location }
}
& $Python -m alembic upgrade head
Assert-Exit 'Database migration'
Write-Host 'Setup complete. START_JOBFORGE.bat handles local Ollama setup.'
