# Installs dependencies and starts the meme generator.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

pip install -r .\requirements.txt
if ($LASTEXITCODE -ne 0) { throw "pip install failed (exit code $LASTEXITCODE)" }

python app.py
