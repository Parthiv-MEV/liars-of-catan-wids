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

function Test-Ollama {
    try { Invoke-RestMethod http://localhost:11434/api/version -TimeoutSec 2 | Out-Null; return $true } catch { return $false }
}
function Wait-Ollama {
    for ($i = 0; $i -lt 30; $i++) { if (Test-Ollama) { return $true }; Start-Sleep -Seconds 1 }
    return $false
}

# Start a server only if none is running. The Ollama app starts one itself, which can take a
# few seconds to answer: wait for it rather than start a second one.
if (-not (Test-Ollama)) {
    $listening = Get-NetTCPConnection -LocalPort 11434 -State Listen -ErrorAction SilentlyContinue
    $app = Get-Process -Name "ollama*" -ErrorAction SilentlyContinue
    if (-not ($listening -or $app)) {
        Write-Host "Starting Ollama..."
        Start-Process ollama -ArgumentList "serve" -WindowStyle Hidden
    } else {
        Write-Host "Waiting for the Ollama server that is already starting..."
    }
    if (-not (Wait-Ollama)) { throw "Ollama doesn't answer on port 11434." }
}

Write-Host "Downloading $Model..."
ollama pull $Model
if ($LASTEXITCODE -ne 0) { throw "The download failed." }

# The analysis may use another model on this computer (analysis = ... in llm.toml).
if (-not $PSBoundParameters.ContainsKey("Model")) {
    $Analysis = python -c "from llm import LLMConfig; c = LLMConfig.for_analysis(); print(c.model if c.api == 'ollama' and ('localhost' in c.url or '127.0.0.1' in c.url) else '')"
    if ($Analysis -and $Analysis -ne $Model) {
        Write-Host "Downloading $Analysis, for finding claims and promises after a game..."
        ollama pull $Analysis
        if ($LASTEXITCODE -ne 0) { throw "The download failed." }
    }
}

Write-Host "Testing it..."
$env:LIARS_LLM_MODEL = $Model
python -c "from llm import LLM; print('The model answered:', LLM(cache=False, timeout=300).ask('What is 2 + 3?', {'answer': int}))"
ollama ps
Write-Host "Ready. PROCESSOR above should say 100% GPU."
Write-Host "Try: python -m tools.play llm_example trader trader trader"
