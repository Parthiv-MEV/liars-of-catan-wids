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

server_up() { curl -fsS "$URL/api/version" >/dev/null 2>&1; }
port_taken() { (exec 3<>/dev/tcp/127.0.0.1/11434) 2>/dev/null; }
wait_for_server() {
    for _ in $(seq "$1"); do server_up && return 0; sleep 1; done
    return 1
}

# Start a server only if none is running. On Linux the installer starts Ollama as a
# service, which takes a few seconds to answer: wait for it rather than start a second one.
if ! server_up; then
    if port_taken || systemctl is-active --quiet ollama 2>/dev/null; then
        echo "Waiting for the Ollama server that is already starting..."
        wait_for_server 30 || {
            echo "Something holds port 11434 but doesn't answer like Ollama. Try: systemctl status ollama"
            exit 1
        }
    else
        echo "Starting Ollama in the background (log: ollama.log)..."
        nohup ollama serve >ollama.log 2>&1 &
        wait_for_server 30 || { echo "Ollama didn't start. See ollama.log"; exit 1; }
    fi
fi

echo "Downloading $MODEL..."
ollama pull "$MODEL"

# The analysis may use another model on this computer (analysis = ... in llm.toml).
if [ -z "${1:-}" ]; then
    ANALYSIS="$(LIARS_LLM=local python -c '
from llm import LLMConfig
c = LLMConfig.for_analysis()
print(c.model if c.api == "ollama" and ("localhost" in c.url or "127.0.0.1" in c.url) else "")')"
    if [ -n "$ANALYSIS" ] && [ "$ANALYSIS" != "$MODEL" ]; then
        echo "Downloading $ANALYSIS, for finding claims and promises after a game..."
        ollama pull "$ANALYSIS"
    fi
fi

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
