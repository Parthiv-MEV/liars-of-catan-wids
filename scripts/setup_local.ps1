# Install Ollama and download the model for this project. Windows.
#
#     powershell -ExecutionPolicy Bypass -File scripts\setup_local.ps1
#     powershell -ExecutionPolicy Bypass -File scripts\setup_local.ps1 qwen3:8b
#
# Run it from your virtual environment, after `pip install -e .`.
param([string]$Model = "")
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$env:LIARS_LLM = "local"

if (-not $Model) { $Model = python -c "from llm import LLMConfig; print(LLMConfig.load().model)" }

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    Write-Host "Installing Ollama with winget..."
    winget install --id Ollama.Ollama -e
    Write-Host "Ollama is installed. Open a NEW terminal, activate your environment, and run this script again."
    exit
}

try { Invoke-RestMethod http://localhost:11434/api/version | Out-Null }
catch {
    Write-Host "Starting Ollama..."
    Start-Process ollama -ArgumentList "serve" -WindowStyle Hidden
    Start-Sleep -Seconds 5
}

Write-Host "Downloading $Model..."
ollama pull $Model
if ($LASTEXITCODE -ne 0) { throw "The download failed." }

Write-Host "Testing it..."
$env:LIARS_LLM_MODEL = $Model
python -c "from llm import LLM; print('The model answered:', LLM(cache=False, timeout=300).ask('What is 2 + 3?', {'answer': int}))"
ollama ps
Write-Host "Ready. PROCESSOR above should say 100% GPU."
Write-Host "Try: python -m tools.play llm_example trader trader trader"
