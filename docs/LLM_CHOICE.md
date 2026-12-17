# Which model to use

**Status: not decided yet.** The benchmark hasn't been run, because the GPU of the test laptop wasn't working. The models in `llm.toml` are provisional guesses based on size, not on results.

## Shortlist

| Model | Download | Why it's on the list |
|---|---|---|
| `qwen3.5:4b` | 3.3 GB | Fits easily on 8 GB, with room for parallel requests. **Provisional choice for laptops** |
| `qwen3:8b` | 5.2 GB | A common choice for 8 GB cards |
| `qwen3.5:9b` | 6.6 GB | Probably the strongest, but tight on 8 GB. **Provisional choice for Colab** (about 15 GB) |

Sizes are from the Ollama library on 18 December 2026. Others of a similar size: `ministral-3:8b` (6.0 GB) and `gemma4:e4b-it-qat` (6.1 GB).

## Run the benchmark

```bash
bash scripts/setup_local.sh                # installs Ollama, if needed
python scripts/benchmark_llm.py --quick    # a first look, with short games
python scripts/benchmark_llm.py            # everything
```

It downloads, tests and removes one model at a time. It never removes a model you already had, and skips a model if the disk is too full. Results are written to `results/llm_benchmark/`, including a `summary.md` with a table to paste below.

What it measures:

- **Valid JSON**, on the first try and after one retry, on real prompts from whole games.
- **Seconds per call**, and **time, calls and tokens per game**, with one and with four LLM agents.
- **Trade sense:** 60 trades with an obvious right answer, half of them good and half bad (`llm/data/trade_scenarios.jsonl`). Guessing gives 50%.
- **Claims found:** how well the model extracts claims and promises from 40 labelled messages. The analysis depends on this (see [METRICS.md](METRICS.md)).
- **On GPU:** how much of the model fits in GPU memory. Below 100% it is much slower.

## How to choose

1. A model must pass: entirely on the GPU, at least 99% valid JSON after a retry, and at most 30 minutes for a game with four LLM agents.
2. Among those, take the one with the best trade sense. If two are close, prefer the better one at finding claims, and then the faster one.
3. Write the choice in `llm.toml` and above, and paste the table here.

With 60 questions, a difference of fewer than about 10 points in trade sense can be luck.

## Results

*None yet.*
