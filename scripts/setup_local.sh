#!/usr/bin/env bash
# Install Ollama and download the model for this project. Linux and macOS.
#
#     bash scripts/setup_local.sh              # the model in llm.toml
#     bash scripts/setup_local.sh qwen3:8b     # another model
#
# Run it from your virtual environment, after `pip install -e .`.
set -euo pipefail
cd "$(dirname "$0")/.."

MODEL="${1:-$(LIARS_LLM=local python -c 'from llm import LLMConfig; print(LLMConfig.load().model)')}"
URL="http://localhost:11434"

if ! command -v ollama >/dev/null; then
    if [ "$(uname)" = "Darwin" ]; then
        echo "Please install Ollama from https://ollama.com/download, then run this again."
        exit 1
    fi
    echo "Ollama isn't installed. This runs its official installer (https://ollama.com/install.sh),"
    echo "which asks for your password."
    read -r -p "Continue? [y/N] " answer
    [ "$answer" = "y" ] || [ "$answer" = "Y" ] || exit 1
    command -v zstd >/dev/null || { echo "Please install zstd first, e.g.: sudo apt-get install zstd"; exit 1; }
    curl -fsSL https://ollama.com/install.sh | sh
fi

if ! curl -fsS "$URL/api/version" >/dev/null 2>&1; then
    echo "Starting Ollama in the background (log: ollama.log)..."
    nohup ollama serve >ollama.log 2>&1 &
    for _ in $(seq 30); do
        curl -fsS "$URL/api/version" >/dev/null 2>&1 && break
        sleep 1
    done
fi
curl -fsS "$URL/api/version" >/dev/null || { echo "Ollama didn't start. See ollama.log"; exit 1; }

echo "Downloading $MODEL..."
ollama pull "$MODEL"

echo "Testing it..."
LIARS_LLM=local LIARS_LLM_MODEL="$MODEL" python -c '
from llm import LLM
llm = LLM(cache=False, timeout=300)
print("The model answered:", llm.ask("What is 2 + 3?", {"answer": int}))'

echo
ollama ps
echo
echo "Ready. 'PROCESSOR' above should say 100% GPU. If it doesn't, the model is slow: choose a smaller one."
echo "Try: python -m tools.play llm_example trader trader trader"
