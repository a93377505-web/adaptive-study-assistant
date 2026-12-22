$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8 = "1"
$env:UV_CACHE_DIR = Join-Path $PSScriptRoot ".uv-cache"
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw "Install uv: https://docs.astral.sh/uv/getting-started/installation/"
}
if (-not $env:STUDY_OLLAMA_URL) { $env:STUDY_OLLAMA_URL = "http://127.0.0.1:11434" }
try { $null = Invoke-RestMethod ($env:STUDY_OLLAMA_URL.TrimEnd("/") + "/api/tags") -TimeoutSec 3 } catch {
    $ollama = Get-Command ollama -ErrorAction SilentlyContinue
    if ($ollama -and $env:STUDY_OLLAMA_URL -eq "http://127.0.0.1:11434") { $env:OLLAMA_NO_CLOUD = "1"; Start-Process -FilePath $ollama.Source -ArgumentList serve -WindowStyle Hidden }
    else { Write-Warning "Install Ollama from https://ollama.com/download/windows" }
}
uv run --python 3.12 --no-project --with-requirements requirements.txt python app.py
exit $LASTEXITCODE


