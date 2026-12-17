# agents/

Example agents you can read, run and copy.

| File | What it is |
|---|---|
| [`example_llm_agent.py`](example_llm_agent.py) | `ExampleLLMAgent`: asks an LLM (via `liars.llm.ask`) for every trade and robber decision, falls back to `SimpleTradeBot` on failure. |
| [`../liars/baselines.py`](../liars/baselines.py) | `NoTradeBot` and `SimpleTradeBot`, the two baselines. They live in the `liars` package so `evaluate.py` can use them by name (`--opponents NoTradeBot,SimpleTradeBot`). |

Your own agents go in `mentees/<your-name>/`, not here (see [CONTRIBUTING.md](../CONTRIBUTING.md)).
