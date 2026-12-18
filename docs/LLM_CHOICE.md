# Which model to use

**Decided on 18 December 2026**, on an RTX 4070 Laptop GPU (8 GB):

| Job | Model | Why |
|---|---|---|
| Playing, on your computer (`local`) | `qwen3.5:4b` | Passes every test, and its games take 2.6 minutes instead of 6.5. Its trade sense is 5 points below `qwen3.5:9b`, within luck for 60 questions. It also fits GPUs with 6 GB |
| Playing, on Colab (`colab`) | `qwen3.5:9b` | The best trade sense (70%), and Colab's T4 has room for it. On an 8 GB card it also fits, if you can wait |
| Finding claims and promises (`analysis`) | `qwen3.5:9b` | Tied with `qwen3:8b` for recall, slightly better precision, and the same model as on Colab, so one download covers both there |

**Never `qwen3:8b` for playing:** it accepted all 28 bad trades it was offered and refused no good one. It just says yes.

## Shortlist

| Model | Download | Why it's on the list |
|---|---|---|
| `qwen3.5:4b` | 3.3 GB | Fits easily on 8 GB, with room for parallel requests |
| `qwen3:8b` | 5.2 GB | A common choice for 8 GB cards |
| `qwen3.5:9b` | 6.6 GB | Probably the strongest, but tight on 8 GB |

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

`python scripts/benchmark_llm.py`, 18 December 2026, RTX 4070 Laptop GPU (8 GB), context 8192, two whole games of each kind per model:

| Model | Passes | On GPU | Valid JSON (first try / after retry) | Seconds per call (median / 95%) | Trade sense | Claims found (precision / recall) | Minutes per game (1 LLM / 4 LLMs) | Calls per game (1 / 4) | Tokens per game (1 / 4) |
|---|---|---|---|---|---|---|---|---|---|
| `qwen3.5:9b` | yes | 100% | 85.1% / 99.5% | 5.1 / 14.5 | 70% | 58% / 57% | 6.5 / 10.8 | 74 / 111 | 138k / 209k |
| `qwen3.5:4b` | yes | 100% | 82.2% / 100.0% | 3.7 / 9.1 | 65% | 53% / 51% | 2.6 / 9.2 | 56 / 138 | 88k / 269k |
| `qwen3:8b` | yes | 100% | 100.0% / 100.0% | 3.8 / 4.8 | 53% | 54% / 54% | 1.8 / 8.4 | 42 / 164 | 56k / 246k |

- **Claims found** here is on the 40 `fresh` messages only. All three sets are in [METRICS.md](METRICS.md#how-good-is-the-extraction). No model finds 70% of the statements in messages it wasn't tuned on: the best find 66–67% over `test` and `fresh`, and 54% over `fresh`.
- **Two games per kind** is few. Minutes, calls and tokens per game vary a lot with how long a game lasts (48 to 76 turns here).
- **Replies cut off at `max_tokens`:** 6% of calls (one LLM) and 18% (four) for `qwen3.5:4b`, 15–18% for `qwen3.5:9b`, none for `qwen3:8b`. Each costs a second call. Ask for short reasoning.
- **An earlier run is in `results/llm_benchmark/first_run/`** and shouldn't be used. Then, a reply cut off at `max_tokens` usually failed its retry too, so `qwen3.5:9b` lost 18 of 60 trade questions (47%), and every model's claims were found with an older prompt.
