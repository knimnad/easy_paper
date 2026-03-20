$ErrorActionPreference = 'Stop'

if (Test-Path .venv) {
    $stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
    Rename-Item .venv ".venv_backup_$stamp"
}

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-stable.lock.txt

# Ensure runtime DLL bootstrap is active for every interpreter launch.
Copy-Item .\sitecustomize.py .\.venv\Lib\site-packages\sitecustomize.py -Force

Write-Host "Stable .venv is ready."
