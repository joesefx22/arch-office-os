$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
Start-Process "http://127.0.0.1:8765"
& ".\.venv\Scripts\python.exe" "engines\intake\supervisor_hub.py"